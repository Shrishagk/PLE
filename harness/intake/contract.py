"""Structured output-contract extraction and deterministic validation."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from harness.control.context import conversation
from harness.intake.extractor import (
    detect_unit_system,
    extract_mentioned_deliverables,
    extract_parameters,
)
from harness.prompts import INTAKE_CONTRACT_SYSTEM
from harness.types import Deliverable, OutputContract, ProjectIndex

JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)
JSON_OBJECT = re.compile(r"\{.*\}", re.S)

KNOWN_FORMATS = {
    "pdf", "xlsx", "xls", "csv", "docx", "doc", "ifc", "dxf", "dwg",
    "md", "markdown", "txt", "json", "png", "svg", "html", "step", "stp", "report", "memo",
}


def _infer_format(path: str, explicit: str = "") -> str:
    if explicit:
        return explicit.lower().lstrip(".")
    ext = Path(path).suffix.lower().lstrip(".")
    return ext if ext else ""


def _infer_kind(path: str, fmt: str = "") -> str:
    f = (fmt or Path(path).suffix.lstrip(".")).lower()
    if f in ("xlsx", "xls", "csv"):
        return "spreadsheet"
    if f in ("pdf", "docx", "md", "markdown", "txt", "html"):
        return "report"
    if f in ("ifc", "step", "stp"):
        return "bim"
    if f in ("dxf", "dwg", "png", "svg"):
        return "drawing"
    if f == "json":
        return "data"
    return "file"


def validate_contract(contract: OutputContract) -> list[str]:
    """Run deterministic sanity checks on an OutputContract."""
    errors: list[str] = []
    seen_paths: set[str] = set()
    for i, d in enumerate(contract.deliverables):
        p = (d.path or "").strip()
        if not p:
            errors.append(f"deliverable[{i}] has empty path")
            continue
        if p.lower() in seen_paths:
            errors.append(f"duplicate deliverable path: {p}")
        seen_paths.add(p.lower())
        fmt = (d.format or "").lower().lstrip(".")
        if fmt and fmt not in KNOWN_FORMATS:
            errors.append(f"deliverable '{p}' has unrecognized format '{d.format}'")
    if not contract.deliverables:
        errors.append("no required deliverables identified in contract")
    contract.validation_errors = errors
    return errors


def build_contract_from_prompt(
    prompt: str,
    index: ProjectIndex | None = None,
) -> OutputContract:
    """Deterministically extract a baseline OutputContract from prompt text + index."""
    params = extract_parameters(prompt, source="prompt")
    input_names = {Path(f.path).name.lower() for f in (index.files if index else [])}
    input_paths = {f.path.lower().replace("\\", "/") for f in (index.files if index else [])}

    deliverables: list[Deliverable] = []
    for path in extract_mentioned_deliverables(prompt):
        norm = path.lower().replace("\\", "/")
        # Skip files that are already project inputs unless explicitly written to output
        is_output_path = any(seg in norm for seg in ("/output", "output/", "/out/", "out/", "deliverable", "report", "memo", "schedule", "result", "model"))
        if (norm in input_paths or Path(path).name.lower() in input_names) and not is_output_path:
            continue
        fmt = _infer_format(path)
        deliverables.append(
            Deliverable(
                path=path,
                kind=_infer_kind(path, fmt),
                format=fmt,
                requirements="Deliverable path referenced in task prompt",
                source="prompt",
            )
        )

    quantities: list[str] = []
    for cat in ("dimensions", "loads", "materials", "mechanical", "electrical"):
        for item in params.get(cat, [])[:10]:
            label = f"{item['label']}=" if item.get("label") else ""
            unit = f" {item['unit']}" if item.get("unit") else ""
            quantities.append(f"{label}{item['value']}{unit}")

    constraints = [c["value"] for c in params.get("constraints", [])[:15]]
    codes = [c["value"] for c in params.get("codes", [])[:15]]
    units = detect_unit_system(prompt)

    rounding = ""
    rm = re.search(r"(round(?:ed)?\s+to\s+[^.,;\n]+)", prompt or "", re.I)
    if rm:
        rounding = rm.group(1).strip()

    first_sentence = re.split(r"(?<=[.!?])\s+", (prompt or "").strip(), maxsplit=1)[0][:300]

    contract = OutputContract(
        deliverables=deliverables,
        quantities=quantities,
        constraints=constraints,
        units=units,
        codes=codes,
        rounding=rounding,
        task_objective=first_sentence,
        raw=prompt or "",
    )
    validate_contract(contract)
    return contract


def parse_contract(text: str) -> OutputContract:
    """Parse an OutputContract from model JSON output (with graceful fallback)."""
    blob = None
    m = JSON_BLOCK.search(text or "")
    if m:
        blob = m.group(1)
    else:
        m = JSON_OBJECT.search(text or "")
        if m:
            blob = m.group(0)
    if not blob:
        return OutputContract(raw=text or "")
    try:
        data = json.loads(blob)
    except json.JSONDecodeError:
        return OutputContract(raw=text or "")
    if not isinstance(data, dict):
        return OutputContract(raw=text or "")

    deliverables = []
    for raw in data.get("deliverables") or []:
        if isinstance(raw, dict) and raw.get("path"):
            p = str(raw["path"]).strip()
            fmt = _infer_format(p, str(raw.get("format") or ""))
            kind = str(raw.get("kind") or _infer_kind(p, fmt))
            deliverables.append(
                Deliverable(
                    path=p,
                    kind=kind,
                    format=fmt,
                    requirements=str(raw.get("requirements") or ""),
                    source=str(raw.get("source") or "prompt"),
                    required=bool(raw.get("required", True)),
                )
            )
        elif isinstance(raw, str) and raw.strip():
            p = raw.strip()
            fmt = _infer_format(p)
            deliverables.append(
                Deliverable(path=p, kind=_infer_kind(p, fmt), format=fmt, source="prompt")
            )

    contract = OutputContract(
        deliverables=deliverables,
        quantities=[str(q) for q in (data.get("quantities") or [])],
        constraints=[str(c) for c in (data.get("constraints") or [])],
        units=str(data.get("units") or ""),
        codes=[str(c) for c in (data.get("codes") or [])],
        rounding=str(data.get("rounding") or ""),
        task_objective=str(data.get("objective") or data.get("task_objective") or ""),
        raw=text,
    )
    validate_contract(contract)
    return contract


def _merge_contracts(primary: OutputContract, fallback: OutputContract) -> OutputContract:
    """Enrich LLM-extracted contract with deterministically discovered items."""
    seen = {d.path.lower().replace("\\", "/") for d in primary.deliverables}
    for d in fallback.deliverables:
        key = d.path.lower().replace("\\", "/")
        if key not in seen:
            primary.deliverables.append(d)
            seen.add(key)
    for attr in ("quantities", "constraints", "codes"):
        cur = getattr(primary, attr)
        existing = {x.lower() for x in cur}
        for val in getattr(fallback, attr):
            if val.lower() not in existing:
                cur.append(val)
                existing.add(val.lower())
    if not primary.units and fallback.units:
        primary.units = fallback.units
    if not primary.rounding and fallback.rounding:
        primary.rounding = fallback.rounding
    if not primary.task_objective and fallback.task_objective:
        primary.task_objective = fallback.task_objective
    validate_contract(primary)
    return primary


async def extract_contract(
    session: Any,
    index: ProjectIndex,
    llm: Any,
    notes: Any,
    run_role,
    tools,
    until: float,
) -> OutputContract:
    """Extract and validate a structured OutputContract via LLM + deterministic cross-check."""
    heuristic = build_contract_from_prompt(session.instruction, index)
    user = (
        f"## Task\n{session.instruction}\n\n"
        f"## Project files\n{index.as_text()}\n\n"
        f"## Detected baseline hints\n{heuristic.as_text()}\n\n"
        "Extract the output contract. JSON only."
    )
    messages = conversation(INTAKE_CONTRACT_SYSTEM, user)
    text = await run_role(session, llm, messages, tools, until, final=False)
    contract = parse_contract(text or "")
    contract = _merge_contracts(contract, heuristic)
    notes.set("contract", contract.as_text())
    await notes.persist(session)
    return contract
