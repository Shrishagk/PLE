"""Structured JSONL execution logging, failure taxonomy, and run aggregation."""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from monitoring.pricing import estimate_cost_usd

FAILURE_TAXONOMY: dict[str, str] = {
    "F1": "Misread drawing or callout",
    "F2": "Wrong code clause or table",
    "F3": "Unit or conversion error",
    "F4": "Stopped early or incomplete deliverable",
    "F5": "Geometry error (clash, invalid/missing IFC)",
    "F6": "Contract or format miss (filename, schema)",
    "F7": "Arithmetic or solver error",
    "F8": "Tool or environment failure (timeout, OOM, HTTP 400)",
    "F9": "Reasoning shortcut (assumed instead of verified)",
    "F10": "Other",
}

_TAXONOMY_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("F5", re.compile(r"\b(?:clash|ifc|schema|bounding\s+box|geometry|dxf|entity)\b", re.I)),
    ("F3", re.compile(r"\b(?:unit|conversion|dimension(?:al)?|mismatch|si|imperial|kpa|psi|cfm|gpm)\b", re.I)),
    ("F8", re.compile(r"\b(?:timeout|timed?\s*out|oom|memory|http\s*400|crash|exception|traceback)\b", re.I)),
    ("F4", re.compile(r"\b(?:missing\s+(?:required\s+)?deliverable|empty\s*\(0\s*bytes\)|stopped\s+early|incomplete|not\s+found)\b", re.I)),
    ("F6", re.compile(r"\b(?:format|invalid\s+json|parse\s+fail|wrong\s+filename|contract|corrupt)\b", re.I)),
    ("F1", re.compile(r"\b(?:callout|misread|ocr|drawing|annotation|scale)\b", re.I)),
    ("F2", re.compile(r"\b(?:code\s+clause|aci|aisc|asce|nec|ashrae|edition|wrong\s+table)\b", re.I)),
    ("F7", re.compile(r"\b(?:arithmetic|solver|non-finite|nan|mismatch\s+for|ln\b|log10|recompute)\b", re.I)),
    ("F9", re.compile(r"\b(?:assumption|assumed|no\s+citation|untraced|provenance|shortcut)\b", re.I)),
]


def classify_failure(message: str) -> str:
    """Map an error or defect description to failure taxonomy code F1–F10."""
    text = message or ""
    for code, pat in _TAXONOMY_RULES:
        if pat.search(text):
            return code
    return "F10"


@dataclass
class RunEvent:
    task_id: str
    run_id: str
    config_id: str
    model: str
    step: int = 0
    t_s: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0
    tool: str = ""
    outcome: str = "ok"  # "ok" | "error"
    discipline: str = "general"
    score: float | None = None
    failure_code: str = ""
    secondary_failure: str = ""
    checks: list[dict[str, Any]] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RunTracker:
    """Writes one JSONL line per step/event for monitoring and post-hoc evaluation."""

    def __init__(
        self,
        *,
        task_id: str = "unknown",
        config_id: str = "default",
        model: str = "",
        discipline: str = "general",
        log_path: str | Path | None = None,
        run_id: str | None = None,
    ) -> None:
        self.task_id = task_id
        self.config_id = config_id
        self.model = model
        self.discipline = discipline
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self._start = time.monotonic()
        self._step = 0
        self.events: list[RunEvent] = []
        default_dir = os.environ.get("PLE_LOG_DIR", "")
        if log_path:
            self.log_path: Path | None = Path(log_path)
        elif default_dir:
            self.log_path = Path(default_dir) / f"{self.config_id}.jsonl"
        else:
            self.log_path = None

    def elapsed_s(self) -> float:
        return round(time.monotonic() - self._start, 3)

    def log_event(
        self,
        *,
        tool: str = "",
        outcome: str = "ok",
        tokens_in: int = 0,
        tokens_out: int = 0,
        cached_tokens: int = 0,
        checks: list[dict[str, Any]] | None = None,
        score: float | None = None,
        failure_code: str = "",
        secondary_failure: str = "",
        note: str = "",
    ) -> RunEvent:
        self._step += 1
        cost = estimate_cost_usd(self.model, tokens_in, tokens_out, cached_tokens)
        if outcome == "error" and not failure_code:
            failure_code = classify_failure(note or " ".join(c.get("message", "") for c in (checks or [])))
        ev = RunEvent(
            task_id=self.task_id,
            run_id=self.run_id,
            config_id=self.config_id,
            model=self.model,
            step=self._step,
            t_s=self.elapsed_s(),
            tokens_in=int(tokens_in),
            tokens_out=int(tokens_out),
            cached_tokens=int(cached_tokens),
            cost_usd=cost,
            tool=tool,
            outcome=outcome,
            discipline=self.discipline,
            score=score,
            failure_code=failure_code,
            secondary_failure=secondary_failure,
            checks=list(checks or []),
            note=note[:500],
        )
        self.events.append(ev)
        if self.log_path is not None:
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev.to_dict()) + "\n")
            except OSError:
                pass
        return ev

    def summary(self) -> dict[str, Any]:
        total_in = sum(e.tokens_in for e in self.events)
        total_out = sum(e.tokens_out for e in self.events)
        total_cost = round(sum(e.cost_usd for e in self.events), 6)
        failures = Counter(e.failure_code for e in self.events if e.failure_code)
        scores = [e.score for e in self.events if e.score is not None]
        return {
            "task_id": self.task_id,
            "run_id": self.run_id,
            "config_id": self.config_id,
            "model": self.model,
            "discipline": self.discipline,
            "steps": len(self.events),
            "runtime_s": self.elapsed_s(),
            "tokens_in": total_in,
            "tokens_out": total_out,
            "total_cost_usd": total_cost,
            "final_score": scores[-1] if scores else None,
            "error_events": sum(1 for e in self.events if e.outcome == "error"),
            "failures": dict(failures),
        }


def load_jsonl_logs(paths: list[str | Path]) -> list[dict[str, Any]]:
    """Read JSONL log files into a list of event dicts."""
    records: list[dict[str, Any]] = []
    for p_raw in paths:
        p = Path(p_raw)
        if p.is_dir():
            files = sorted(p.glob("*.jsonl"))
        elif p.is_file():
            files = [p]
        else:
            continue
        for f in files:
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        records.append(obj)
                except json.JSONDecodeError:
                    continue
    return records


def summarize_logs(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate JSONL events across tasks, configs, models, and failure codes."""
    by_task: dict[tuple[str, str, str], dict[str, Any]] = {}
    for ev in events:
        key = (
            str(ev.get("config_id", "default")),
            str(ev.get("model", "unknown")),
            str(ev.get("task_id", "unknown")),
        )
        t = by_task.setdefault(
            key,
            {
                "config_id": key[0],
                "model": key[1],
                "task_id": key[2],
                "discipline": str(ev.get("discipline") or "general"),
                "tokens_in": 0,
                "tokens_out": 0,
                "cost_usd": 0.0,
                "runtime_s": 0.0,
                "score": None,
                "outcome": "ok",
                "failure_code": "",
                "errors": 0,
            },
        )
        t["tokens_in"] += int(ev.get("tokens_in") or 0)
        t["tokens_out"] += int(ev.get("tokens_out") or 0)
        t["cost_usd"] += float(ev.get("cost_usd") or 0.0)
        t["runtime_s"] = max(t["runtime_s"], float(ev.get("t_s") or 0.0))
        if ev.get("discipline"):
            t["discipline"] = str(ev["discipline"])
        if ev.get("score") is not None:
            t["score"] = float(ev["score"])
        if ev.get("outcome") == "error":
            t["errors"] += 1
            t["outcome"] = "error"
            if ev.get("failure_code"):
                t["failure_code"] = str(ev["failure_code"])
        elif ev.get("failure_code") and not t["failure_code"]:
            t["failure_code"] = str(ev["failure_code"])

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for t in by_task.values():
        grouped[(t["config_id"], t["model"])].append(t)

    configs_summary = []
    failure_by_discipline: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    failed_tasks = []

    for (cfg, mdl), tasks in sorted(grouped.items()):
        scores = [t["score"] for t in tasks if t["score"] is not None]
        mean_score = sum(scores) / len(scores) if scores else 0.0
        mean_cost = sum(t["cost_usd"] for t in tasks) / len(tasks)
        mean_time = sum(t["runtime_s"] for t in tasks) / len(tasks)
        mean_tokens = sum(t["tokens_in"] + t["tokens_out"] for t in tasks) / len(tasks)
        pass_rate = sum(1 for s in scores if s >= 0.5) / len(scores) if scores else 0.0
        configs_summary.append({
            "config_id": cfg,
            "model": mdl,
            "n_tasks": len(tasks),
            "mean_score": round(mean_score, 4),
            "pass_rate": round(pass_rate, 4),
            "mean_cost_usd": round(mean_cost, 6),
            "mean_tokens": round(mean_tokens, 1),
            "mean_runtime_s": round(mean_time, 2),
        })
        for t in tasks:
            sc = t["score"]
            if t["outcome"] == "error" or (sc is not None and sc < 0.5):
                fcode = t["failure_code"] or "F10"
                failure_by_discipline[t["discipline"]][fcode] += 1
                failed_tasks.append({
                    "config_id": cfg,
                    "model": mdl,
                    "task_id": t["task_id"],
                    "discipline": t["discipline"],
                    "score": sc,
                    "failure_code": fcode,
                    "failure_label": FAILURE_TAXONOMY.get(fcode, "Other"),
                    "errors": t["errors"],
                })

    return {
        "configs": configs_summary,
        "failure_by_discipline": {k: dict(v) for k, v in failure_by_discipline.items()},
        "failed_tasks": failed_tasks,
        "total_events": len(events),
        "total_task_runs": len(by_task),
    }
