"""Weighted engineering discipline router. Playbooks stay generic (no task IDs/answers)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from harness.types import Playbook, ProjectIndex

PLAYBOOK_DIR = Path(__file__).resolve().parent.parent / "playbooks"

# (keyword, weight) pairs for each discipline
KEYWORDS: dict[str, tuple[tuple[str, float], ...]] = {
    "structural": (
        ("shear wall", 3.0),
        ("seismic", 2.5),
        ("moment frame", 3.0),
        ("braced frame", 3.0),
        ("rebar", 2.5),
        ("reinforcement", 1.8),
        ("column schedule", 3.0),
        ("steel beam", 2.5),
        ("wide flange", 2.5),
        ("concrete", 1.5),
        ("aci 318", 3.0),
        ("aisc", 3.0),
        ("asce 7", 2.5),
        ("footing", 2.0),
        ("drift", 2.0),
        ("buckling", 2.5),
        ("truss", 2.0),
        ("slab", 1.5),
        ("deflection", 1.5),
        ("base shear", 3.0),
        ("load combination", 2.0),
    ),
    "civil": (
        ("geotech", 3.0),
        ("soil boring", 3.0),
        ("boring log", 3.0),
        ("settlement", 3.0),
        ("consolidation", 2.5),
        ("bearing capacity", 2.5),
        ("grading", 2.5),
        ("stormwater", 3.0),
        ("culvert", 2.5),
        ("watershed", 2.5),
        ("retention", 2.0),
        ("detention", 2.0),
        ("utility", 1.8),
        ("site plan", 2.5),
        ("earthwork", 2.5),
        ("cut and fill", 2.5),
        ("retaining wall", 2.0),
        ("water table", 2.0),
        ("spt", 2.5),
        ("aashto", 2.5),
        ("sewer", 2.0),
        ("runoff", 2.5),
    ),
    "electrical": (
        ("panelboard", 3.0),
        ("one-line", 3.0),
        ("single-line", 3.0),
        ("switchgear", 3.0),
        ("feeder", 2.5),
        ("voltage drop", 3.0),
        ("short-circuit", 3.0),
        ("fault current", 3.0),
        ("aic", 2.5),
        ("nec", 2.5),
        ("transformer", 2.5),
        ("conductor", 2.0),
        ("conduit", 2.5),
        ("ampacity", 3.0),
        ("breaker", 2.0),
        ("lighting", 2.0),
        ("grounding", 2.0),
        ("power factor", 2.0),
        ("kva", 2.0),
        ("ieee", 1.8),
        ("busbar", 2.5),
        ("harmonic", 2.0),
        ("arc flash", 3.0),
    ),
    "mechanical": (
        ("hvac", 3.0),
        ("chilled water", 3.0),
        ("chilled", 2.0),
        ("cooling tower", 3.0),
        ("chiller", 2.5),
        ("ahu", 2.5),
        ("vav", 2.5),
        ("duct", 2.5),
        ("ductwork", 3.0),
        ("piping", 2.5),
        ("pump", 1.8),
        ("cfm", 2.5),
        ("gpm", 2.5),
        ("ashrae", 3.0),
        ("sprinkler", 2.5),
        ("fire protection", 2.5),
        ("lifecycle cost", 2.5),
        ("lcca", 2.5),
        ("pressure drop", 2.5),
        ("head loss", 2.5),
        ("plumbing", 2.5),
        ("thermal", 1.8),
        ("heat exchanger", 2.5),
        ("refrigerant", 2.5),
        ("boiler", 2.0),
        ("ventilation", 2.0),
        ("boiler", 2.0),
        ("machin", 1.5),
        ("shaft", 2.0),
        ("bearing", 1.5),
        ("gear", 2.0),
        ("compressor", 2.0),
    ),
}

# Weak filename prefix cues (e.g. S-101 structural, E-201 electrical, M-101 mech, C-101 civil)
SHEET_PREFIX_RE = {
    "structural": re.compile(r"\bS[-_ ]?\d{2,3}\b", re.I),
    "civil": re.compile(r"\bC[-_ ]?\d{2,3}\b", re.I),
    "electrical": re.compile(r"\bE[-_ ]?\d{2,3}\b", re.I),
    "mechanical": re.compile(r"\b[MP][-_ ]?\d{2,3}\b", re.I),
}


def _load_playbook(discipline: str) -> str:
    path = PLAYBOOK_DIR / f"{discipline}.md"
    if path.is_file():
        return path.read_text(encoding="utf-8")
    general = PLAYBOOK_DIR / "general.md"
    if general.is_file():
        return general.read_text(encoding="utf-8")
    return ""


def score_disciplines(prompt: str, index: ProjectIndex) -> dict[str, float]:
    """Return weighted scores across the four engineering disciplines."""
    prompt_l = (prompt or "").lower()
    files_l = index.as_text().lower()
    scores: dict[str, float] = {}
    for name, kws in KEYWORDS.items():
        s = 0.0
        seen: set[str] = set()
        for kw, weight in kws:
            if kw in seen:
                continue
            seen.add(kw)
            # Prompt hits count full weight; file listing/content hits count 0.5x
            if kw in prompt_l:
                s += weight
            elif kw in files_l:
                s += weight * 0.5
        # Sheet prefix cue (e.g. S-101, E-201, M-101)
        prefix_pat = SHEET_PREFIX_RE.get(name)
        if prefix_pat:
            hits = len(prefix_pat.findall(files_l))
            if hits:
                s += min(hits * 0.75, 3.0)
        scores[name] = round(s, 3)

    # Parameter category cues from structured index
    params = getattr(index, "parameters", None) or {}
    if params.get("electrical"):
        scores["electrical"] = round(scores["electrical"] + min(len(params["electrical"]) * 0.25, 2.0), 3)
    if params.get("mechanical"):
        scores["mechanical"] = round(scores["mechanical"] + min(len(params["mechanical"]) * 0.25, 2.0), 3)
    return scores


def classify(prompt: str, index: ProjectIndex) -> tuple[str, str]:
    """Return (primary_discipline, secondary_discipline)."""
    scores = score_disciplines(prompt, index)
    ranked = sorted(scores, key=scores.get, reverse=True)
    primary = ranked[0] if scores[ranked[0]] > 0 else "general"
    secondary = ranked[1] if len(ranked) > 1 and scores[ranked[1]] > 0 else ""
    if primary == "general":
        secondary = ""
    return primary, secondary


async def route(session: Any, index: ProjectIndex, llm=None, notes=None) -> Playbook:
    """Classify the task domain and load the matching generic engineering playbook."""
    scores = score_disciplines(session.instruction, index)
    ranked = sorted(scores, key=scores.get, reverse=True)
    total = sum(scores.values())
    primary = ranked[0] if scores[ranked[0]] > 0 else "general"
    secondary = (
        ranked[1]
        if primary != "general" and len(ranked) > 1 and scores[ranked[1]] >= max(1.5, scores[primary] * 0.35)
        else ""
    )
    confidence = (scores[primary] / total) if (primary != "general" and total > 0) else 0.0
    text = _load_playbook(primary)
    if secondary:
        sec_text = _load_playbook(secondary)
        if sec_text:
            text += f"\n\n---\n\n{sec_text}"
    playbook = Playbook(
        discipline=primary,
        secondary=secondary,
        text=text,
        confidence=round(confidence, 3),
        scores=scores,
    )
    if notes is not None:
        sec = f" / {secondary}" if secondary else ""
        notes.append("findings", f"Routed as {primary}{sec} (confidence={confidence:.2f})")
    return playbook
