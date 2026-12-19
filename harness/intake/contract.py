"""Output-contract extraction. Teammates can replace `extract_contract`."""

from __future__ import annotations

import json
import re
from typing import Any

from harness.control.context import conversation
from harness.prompts import INTAKE_CONTRACT_SYSTEM
from harness.types import Deliverable, OutputContract, ProjectIndex

JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)
JSON_OBJECT = re.compile(r"\{.*\}", re.S)


def parse_contract(text: str) -> OutputContract:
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
            deliverables.append(
                Deliverable(
                    path=str(raw["path"]),
                    kind=str(raw.get("kind") or "file"),
                    format=str(raw.get("format") or ""),
                    requirements=str(raw.get("requirements") or ""),
                )
            )
        elif isinstance(raw, str):
            deliverables.append(Deliverable(path=raw))
    return OutputContract(
        deliverables=deliverables,
        quantities=[str(q) for q in (data.get("quantities") or [])],
        constraints=[str(c) for c in (data.get("constraints") or [])],
        units=str(data.get("units") or ""),
        raw=text,
    )


async def extract_contract(
    session: Any,
    index: ProjectIndex,
    llm: Any,
    notes: Any,
    run_role,
    tools,
    until: float,
) -> OutputContract:
    user = (
        f"## Task\n{session.instruction}\n\n"
        f"## Project files\n{index.as_text()}\n\n"
        "Extract the output contract. JSON only."
    )
    messages = conversation(INTAKE_CONTRACT_SYSTEM, user)
    text = await run_role(session, llm, messages, tools, until, final=False)
    contract = parse_contract(text or "")
    notes.set("contract", contract.as_text())
    await notes.persist(session)
    return contract
