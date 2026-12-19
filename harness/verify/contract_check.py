"""Deterministic validation that generated deliverables satisfy the OutputContract."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from harness.intake.parsers import parse_file
from harness.types import Check, Deliverable, OutputContract, VerifyReport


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
    """Validate required deliverables inside a remote task container via session.exec."""
    required = [d for d in contract.deliverables if d.required]
    if not required:
        return VerifyReport(
            ok=True,
            score=1.0,
            checks=[Check("contract_deliverables", True, "no explicit file paths listed in contract", "info")],
        )
    paths_json = json.dumps([d.path for d in required])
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
        return VerifyReport(
            ok=False,
            score=0.0,
            defects=[f"Could not inspect deliverables: {exc}"],
            checks=[Check("contract_deliverables", False, str(exc), "error")],
        )
    checks: list[Check] = []
    defects: list[str] = []
    recs: list[str] = []
    for st in statuses:
        if st.get("ok"):
            checks.append(Check(f"deliverable:{st['path']}", True, f"{st.get('size', 0)} bytes", "info"))
        else:
            msg = f"Deliverable {st['path']} {st.get('reason', 'invalid')}"
            checks.append(Check(f"deliverable:{st['path']}", False, msg, "critical"))
            defects.append(msg)
            recs.append(f"Write a valid non-empty file to {st['path']}.")
    score = round(sum(1 for c in checks if c.passed) / max(len(checks), 1), 3)
    return VerifyReport(ok=(len(defects) == 0), score=score, defects=defects, checks=checks, recommendations=recs)


def is_local_workdir(session: Any) -> bool:
    workdir = getattr(session, "workdir", "") or ""
    return bool(workdir and os.path.isdir(workdir) and not hasattr(session, "ws"))
