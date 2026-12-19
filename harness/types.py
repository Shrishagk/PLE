"""Shared dataclasses for the agent loop and teammate modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FileRecord:
    path: str
    kind: str = "other"
    size: int = 0
    summary: str = ""
    parse_status: str = "listed"


@dataclass
class ProjectIndex:
    workdir: str
    files: list[FileRecord] = field(default_factory=list)
    raw_listing: str = ""

    def as_text(self, limit: int = 8000) -> str:
        if self.raw_listing:
            text = self.raw_listing
        else:
            lines = [f"{f.kind}\t{f.path}\t{f.size}\t{f.summary}" for f in self.files]
            text = "\n".join(lines) or "(empty project)"
        return text if len(text) <= limit else text[:limit] + "\n[... truncated]"


@dataclass
class Deliverable:
    path: str
    kind: str = "file"
    format: str = ""
    requirements: str = ""
    source: str = "prompt"


@dataclass
class OutputContract:
    deliverables: list[Deliverable] = field(default_factory=list)
    quantities: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    units: str = ""
    raw: str = ""

    def as_text(self) -> str:
        if self.raw:
            return self.raw
        parts = []
        for d in self.deliverables:
            parts.append(f"- {d.path} ({d.kind} {d.format}): {d.requirements}")
        if self.quantities:
            parts.append("Quantities: " + "; ".join(self.quantities))
        if self.constraints:
            parts.append("Constraints: " + "; ".join(self.constraints))
        if self.units:
            parts.append("Units: " + self.units)
        return "\n".join(parts) or "(no explicit contract)"


@dataclass
class Playbook:
    discipline: str = "general"
    secondary: str = ""
    text: str = ""

    def as_text(self, limit: int = 6000) -> str:
        head = f"Discipline: {self.discipline}"
        if self.secondary:
            head += f" (secondary: {self.secondary})"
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


@dataclass
class VerifyReport:
    ok: bool
    score: float = 0.0
    defects: list[str] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    raw: str = ""

    def as_text(self) -> str:
        if self.ok:
            return self.raw or "PASS"
        if self.defects:
            return "\n".join(f"{n}. {d}" for n, d in enumerate(self.defects, 1))
        return self.raw or "verification failed"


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
