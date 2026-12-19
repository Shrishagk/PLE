"""Discipline router. Playbooks must stay generic (no task IDs or answers)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.types import Playbook, ProjectIndex

PLAYBOOK_DIR = Path(__file__).resolve().parent.parent / "playbooks"

KEYWORDS = {
    "structural": (
        "shear wall", "seismic", "rebar", "concrete", "steel beam", "moment frame",
        "footing", "column schedule",
    ),
    "civil": (
        "geotech", "soil boring", "grading", "stormwater", "utility", "site plan",
        "settlement",
    ),
    "electrical": (
        "panelboard", "feeder", "one-line", "switchgear", "voltage drop", "fault current",
        "lighting", "conduit",
    ),
    "mechanical": (
        "hvac", "chilled", "duct", "cooling tower", "piping", "cfm", "ahu",
        "lifecycle cost", "sprinkler",
    ),
}


def _load_playbook(discipline: str) -> str:
    path = PLAYBOOK_DIR / f"{discipline}.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    general = PLAYBOOK_DIR / "general.md"
    if general.is_file():
        return general.read_text(encoding="utf-8")
    return ""


def classify(prompt: str, index: ProjectIndex) -> tuple[str, str]:
    text = (prompt + "\n" + index.as_text()).lower()
    scores = {
        name: sum(1 for kw in kws if kw in text) for name, kws in KEYWORDS.items()
    }
    ranked = sorted(scores, key=scores.get, reverse=True)
    primary = ranked[0] if scores[ranked[0]] else "general"
    secondary = ranked[1] if len(ranked) > 1 and scores[ranked[1]] else ""
    if primary == "general":
        secondary = ""
    return primary, secondary


async def route(session: Any, index: ProjectIndex, llm=None, notes=None) -> Playbook:
    primary, secondary = classify(session.instruction, index)
    playbook = Playbook(
        discipline=primary,
        secondary=secondary,
        text=_load_playbook(primary if primary != "general" else "general"),
    )
    if notes is not None:
        notes.append("findings", f"Routed as {primary}" + (f" / {secondary}" if secondary else ""))
    return playbook
