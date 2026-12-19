"""Shared dataclasses for the agent loop and teammate modules."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ProvenanceRecord:
    """Tracks where an engineering quantity or claim originated."""

    name: str
    value: Any
    unit: str = ""
    source: str = ""  # e.g. "soil_boring.pdf:p3", "loads.xlsx:Sheet1!C4"
    is_assumption: bool = False
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ToolResult:
    """Structured result envelope returned by engineering tools."""

    ok: bool
    tool: str
    data: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    files: list[str] = field(default_factory=list)
    provenance: list[ProvenanceRecord] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "tool": self.tool,
            "data": self.data,
            "error": self.error,
            "files": self.files,
            "provenance": [p.to_dict() for p in self.provenance],
            "warnings": self.warnings,
        }


@dataclass
class FileRecord:
    path: str
    kind: str = "other"
    size: int = 0
    summary: str = ""
    parse_status: str = "listed"
    page_count: int = 0
    sheet_count: int = 0
    category: str = ""  # e.g. "drawing", "specification", "spreadsheet", "bim"
    metadata: dict[str, Any] = field(default_factory=dict)
    extracted_params: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProjectIndex:
    workdir: str
    files: list[FileRecord] = field(default_factory=list)
    raw_listing: str = ""
    parameters: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    unparsed_files: list[str] = field(default_factory=list)
    summary_stats: dict[str, Any] = field(default_factory=dict)

    def by_kind(self, kind: str) -> list[FileRecord]:
        return [f for f in self.files if f.kind == kind]

    def by_category(self, category: str) -> list[FileRecord]:
        return [f for f in self.files if f.category == category]

    def to_dict(self) -> dict[str, Any]:
        return {
            "workdir": self.workdir,
            "files": [f.to_dict() for f in self.files],
            "parameters": self.parameters,
            "unparsed_files": self.unparsed_files,
            "summary_stats": self.summary_stats,
        }

    def as_text(self, limit: int = 8000) -> str:
        if self.files:
            lines = []
            for f in self.files:
                extra = []
                if f.page_count:
                    extra.append(f"{f.page_count}p")
                if f.sheet_count:
                    extra.append(f"{f.sheet_count}sh")
                if f.parse_status != "listed":
                    extra.append(f.parse_status)
                meta = f" [{' '.join(extra)}]" if extra else ""
                lines.append(f"{f.kind}\t{f.path}\t{f.size}{meta}\t{f.summary}")
            text = "\n".join(lines)
            if self.unparsed_files:
                text += f"\nUnparsed ({len(self.unparsed_files)}): " + ", ".join(
                    self.unparsed_files[:20]
                )
        elif self.raw_listing:
            text = self.raw_listing
        else:
            text = "(empty project)"
        return text if len(text) <= limit else text[:limit] + "\n[... truncated]"


@dataclass
class Deliverable:
    path: str
    kind: str = "file"
    format: str = ""
    requirements: str = ""
    source: str = "prompt"
    required: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class OutputContract:
    deliverables: list[Deliverable] = field(default_factory=list)
    quantities: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    units: str = ""
    codes: list[str] = field(default_factory=list)
    rounding: str = ""
    task_objective: str = ""
    validation_errors: list[str] = field(default_factory=list)
    raw: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "deliverables": [d.to_dict() for d in self.deliverables],
            "quantities": list(self.quantities),
            "constraints": list(self.constraints),
            "units": self.units,
            "codes": list(self.codes),
            "rounding": self.rounding,
            "task_objective": self.task_objective,
            "validation_errors": list(self.validation_errors),
        }

    def as_text(self) -> str:
        if self.raw and not self.deliverables and not self.constraints:
            return self.raw
        parts = []
        if self.task_objective:
            parts.append(f"Objective: {self.task_objective}")
        for d in self.deliverables:
            fmt = f" {d.format}" if d.format else ""
            parts.append(f"- {d.path} ({d.kind}{fmt}): {d.requirements}")
        if self.quantities:
            parts.append("Quantities: " + "; ".join(self.quantities))
        if self.constraints:
            parts.append("Constraints: " + "; ".join(self.constraints))
        if self.codes:
            parts.append("Codes/Standards: " + "; ".join(self.codes))
        if self.units:
            parts.append("Units: " + self.units)
        if self.rounding:
            parts.append("Rounding/Reporting: " + self.rounding)
        return "\n".join(parts) or self.raw or "(no explicit contract)"


@dataclass
class Playbook:
    discipline: str = "general"
    secondary: str = ""
    text: str = ""
    confidence: float = 0.0
    scores: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "discipline": self.discipline,
            "secondary": self.secondary,
            "confidence": self.confidence,
            "scores": self.scores,
            "text": self.text,
        }

    def as_text(self, limit: int = 6000) -> str:
        head = f"Discipline: {self.discipline}"
        if self.secondary:
            head += f" (secondary: {self.secondary})"
        if self.confidence:
            head += f" [confidence={self.confidence:.2f}]"
        body = f"{head}\n{self.text}".strip()
        return body if len(body) <= limit else body[:limit] + "\n[... truncated]"


@dataclass
class WorkItem:
    id: str
    title: str
    goal: str = ""
    depends_on: list[str] = field(default_factory=list)
    done_when: str = ""
    status: str = "pending"

    def as_text(self) -> str:
        deps = ",".join(self.depends_on) or "none"
        return (
            f"[{self.id}] {self.title} (depends: {deps})\n"
            f"Goal: {self.goal}\n"
            f"Done when: {self.done_when or 'the goal is met'}"
        )


@dataclass
class Plan:
    items: list[WorkItem] = field(default_factory=list)
    deliverables: list[dict[str, str]] = field(default_factory=list)
    raw: str = ""
    discipline: str = ""

    def pending(self) -> list[WorkItem]:
        done = {i.id for i in self.items if i.status == "done"}
        ready = []
        for item in self.items:
            if item.status != "pending":
                continue
            if all(dep in done for dep in item.depends_on):
                ready.append(item)
        return ready

    def as_text(self) -> str:
        if self.raw and not self.items:
            return self.raw
        lines = [self.raw] if self.raw else []
        for item in self.items:
            lines.append(f"- {item.status.upper()} {item.as_text()}")
        return "\n".join(lines).strip()


@dataclass
class Check:
    name: str
    passed: bool
    message: str = ""
    severity: str = "error"  # "info", "warning", "error", "critical"
    recommendation: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class VerifyReport:
    ok: bool
    score: float = 0.0
    defects: list[str] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    raw: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "score": self.score,
            "defects": list(self.defects),
            "checks": [c.to_dict() for c in self.checks],
            "recommendations": list(self.recommendations),
            "raw": self.raw,
        }

    def as_text(self) -> str:
        if self.ok:
            return self.raw or "PASS"
        lines = []
        if self.defects:
            lines.extend(f"{n}. {d}" for n, d in enumerate(self.defects, 1))
        if self.recommendations:
            lines.append("Recommendations:")
            lines.extend(f"- {r}" for r in self.recommendations)
        return "\n".join(lines) or self.raw or "verification failed"


@dataclass
class GateVerdict:
    finalize: bool
    reason: str = ""
    items: list[str] = field(default_factory=list)


@dataclass
class AgentState:
    index: ProjectIndex
    contract: OutputContract
    playbook: Playbook
    plan: Plan
    notes: Any
    summary: str = ""
    last_report: VerifyReport | None = None
    extra: dict[str, Any] = field(default_factory=dict)
