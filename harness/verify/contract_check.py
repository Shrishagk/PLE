"""Deterministic validation that generated deliverables satisfy the OutputContract."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from harness.intake.parsers import parse_file
from harness.tools.remote import is_local_session, open_for_read, resolve_remote_path
from harness.types import Check, Deliverable, OutputContract, VerifyReport

_PARSEABLE_EXTS = (".pdf", ".xlsx", ".xlsm", ".xls", ".docx", ".dxf", ".ifc", ".csv", ".tsv", ".json")


def _resolve_path(path_str: str, workdir: str) -> Path:
    p = Path(path_str)
    if p.is_absolute():
        return p
    return Path(workdir) / p


def validate_deliverable_file(d: Deliverable, workdir: str) -> tuple[Check, str]:
    """Check existence, non-zero size, and format integrity of a single deliverable."""
    target = _resolve_path(d.path, workdir)
    if not target.is_file():
        return (
            Check(
                f"deliverable:{d.path}",
                False,
                f"Missing required deliverable: {d.path}",
                "critical",
                f"Create and write {d.path} in {d.format or 'requested'} format.",
            ),
            f"Missing required deliverable: {d.path}",
        )
    try:
        size = target.stat().st_size
    except OSError as exc:
        return (
            Check(f"deliverable:{d.path}", False, f"Cannot stat {d.path}: {exc}", "critical"),
            f"Cannot stat deliverable {d.path}: {exc}",
        )
    if size == 0:
        return (
            Check(
                f"deliverable:{d.path}",
                False,
                f"Deliverable {d.path} is empty (0 bytes)",
                "critical",
                f"Populate {d.path} with the required engineering output.",
            ),
            f"Deliverable {d.path} is empty (0 bytes)",
        )

    ext = target.suffix.lower()
    # Format parse validation
    if ext in (".pdf", ".xlsx", ".xlsm", ".xls", ".docx", ".dxf", ".ifc", ".csv", ".tsv", ".json"):
        parsed = parse_file(target)
        if not parsed.get("ok"):
            err = parsed.get("error") or "failed to parse"
            return (
                Check(
                    f"deliverable:{d.path}",
                    False,
                    f"Deliverable {d.path} failed format check: {err}",
                    "error",
                    f"Regenerate {d.path} as a valid {ext} file.",
                ),
                f"Invalid {ext} deliverable {d.path}: {err}",
            )
        if ext == ".json":
            try:
                json.loads(target.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                msg = f"Deliverable {d.path} contains invalid JSON: {exc}"
                return (
                    Check(f"deliverable:{d.path}", False, msg, "error", f"Fix JSON syntax in {d.path}."),
                    msg,
                )

    return (
        Check(f"deliverable:{d.path}", True, f"exists ({size} bytes) and passed format check", "info"),
        "",
    )


def verify_contract_deliverables(contract: OutputContract, workdir: str) -> VerifyReport:
    """Validate every required deliverable in an OutputContract against disk."""
    required = [d for d in contract.deliverables if d.required]
    if not required:
        return VerifyReport(
            ok=True,
            score=1.0,
            checks=[Check("contract_deliverables", True, "no explicit file paths listed in contract", "info")],
        )
    checks: list[Check] = []
    defects: list[str] = []
    recs: list[str] = []
    for d in required:
        chk, defect = validate_deliverable_file(d, workdir)
        checks.append(chk)
        if defect:
            defects.append(defect)
            if chk.recommendation:
                recs.append(chk.recommendation)
    passed = sum(1 for c in checks if c.passed)
    score = round(passed / len(checks), 3) if checks else 1.0
    return VerifyReport(
        ok=(len(defects) == 0),
        score=score,
        defects=defects,
        checks=checks,
        recommendations=recs,
    )


async def verify_contract_remote(session: Any, contract: OutputContract) -> VerifyReport:
    """Validate required deliverables inside a remote task container via taskbridge."""
    required = [d for d in contract.deliverables if d.required]
    if not required:
        return VerifyReport(
            ok=True,
            score=1.0,
            checks=[Check("contract_deliverables", True, "no explicit file paths listed in contract", "info")],
        )
    workdir = getattr(session, "workdir", "") or ""
    resolved_pairs = [(d, resolve_remote_path(d.path, workdir)) for d in required]
    paths_json = json.dumps([rp for _, rp in resolved_pairs])
    script = f"""
import json, pathlib
paths = json.loads({json.dumps(paths_json)})
out = []
for p_str in paths:
    p = pathlib.Path(p_str)
    if not p.is_file():
        out.append({{"path": p_str, "ok": False, "reason": "missing"}})
    elif p.stat().st_size == 0:
        out.append({{"path": p_str, "ok": False, "reason": "empty (0 bytes)"}})
    else:
        out.append({{"path": p_str, "ok": True, "size": p.stat().st_size}})
print(json.dumps(out))
"""
    try:
        res = await session.exec(f"python3 - <<'PYEOF'\n{script}\nPYEOF")
        raw = (res.get("output") or "").strip().splitlines()
        statuses = json.loads(raw[-1]) if raw else []
    except Exception as exc:
        if type(exc).__name__ == "Cancelled":
            raise
        return VerifyReport(
            ok=False,
            score=0.0,
            defects=[f"Could not inspect deliverables: {exc}"],
            checks=[Check("contract_deliverables", False, str(exc), "error")],
        )
    by_path = {st.get("path"): st for st in statuses if isinstance(st, dict)}
    checks: list[Check] = []
    defects: list[str] = []
    recs: list[str] = []
    for d, rpath in resolved_pairs:
        st = by_path.get(rpath) or {"ok": False, "reason": "missing"}
        if not st.get("ok"):
            msg = f"Deliverable {d.path} {st.get('reason', 'invalid')}"
            checks.append(Check(f"deliverable:{d.path}", False, msg, "critical"))
            defects.append(msg)
            recs.append(f"Write a valid non-empty file to {d.path}.")
            continue

        size = int(st.get("size", 0))
        ext = os.path.splitext(rpath)[1].lower()
        if ext in _PARSEABLE_EXTS:
            try:
                async with open_for_read(session, rpath) as (local_path, _):
                    parsed = parse_file(local_path)
                    if not parsed.get("ok"):
                        err = parsed.get("error") or "failed to parse"
                        msg = f"Invalid {ext} deliverable {d.path}: {err}"
                        checks.append(
                            Check(
                                f"deliverable:{d.path}",
                                False,
                                f"Deliverable {d.path} failed format check: {err}",
                                "error",
                                f"Regenerate {d.path} as a valid {ext} file.",
                            )
                        )
                        defects.append(msg)
                        recs.append(f"Regenerate {d.path} as a valid {ext} file.")
                        continue
                    if ext == ".json":
                        try:
                            json.loads(local_path.read_text(encoding="utf-8"))
                        except json.JSONDecodeError as exc:
                            msg = f"Deliverable {d.path} contains invalid JSON: {exc}"
                            checks.append(Check(f"deliverable:{d.path}", False, msg, "error", f"Fix JSON syntax in {d.path}."))
                            defects.append(msg)
                            recs.append(f"Fix JSON syntax in {d.path}.")
                            continue
            except Exception as exc:
                if type(exc).__name__ == "Cancelled":
                    raise
                # Large remote files exceeding transfer cap should warn, not fail existence check.
                if "safety limit" in str(exc).lower() or "exec cap" in str(exc).lower():
                    checks.append(Check(f"deliverable:{d.path}", True, f"exists ({size} bytes); format check skipped ({exc})", "warning"))
                    continue
                msg = f"Could not read deliverable {d.path} for format check: {exc}"
                checks.append(Check(f"deliverable:{d.path}", False, msg, "error"))
                defects.append(msg)
                recs.append(f"Ensure {d.path} is readable and valid.")
                continue
            checks.append(Check(f"deliverable:{d.path}", True, f"exists ({size} bytes) and passed format check", "info"))
        else:
            checks.append(Check(f"deliverable:{d.path}", True, f"{size} bytes", "info"))
    score = round(sum(1 for c in checks if c.passed) / max(len(checks), 1), 3)
    return VerifyReport(ok=(len(defects) == 0), score=score, defects=defects, checks=checks, recommendations=recs)


def is_local_workdir(session: Any) -> bool:
    return is_local_session(session)
