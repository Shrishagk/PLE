"""Merge builtin tools with tools registered by teammate modules."""

from __future__ import annotations

from typing import Any

from harness.tools.builtin import builtin_tools
from harness.tools.schema import ToolSpec


def collect_extra_specs() -> list[ToolSpec]:
    """Load extra ToolSpec lists from intake/tools/verify packages if present."""
    extra: list[ToolSpec] = []
    for module_name, attr in (
        ("harness.tools.readers", "TOOLS"),
        ("harness.tools.calc", "TOOLS"),
        ("harness.tools.builders", "TOOLS"),
        ("harness.tools.sandbox", "TOOLS"),
        ("harness.verify.tools", "TOOLS"),
        ("harness.intake.tools", "TOOLS"),
    ):
        try:
            mod = __import__(module_name, fromlist=[attr])
        except ImportError:
            continue
        found = getattr(mod, attr, None)
        if isinstance(found, list):
            extra.extend(s for s in found if isinstance(s, ToolSpec))
    return extra


def all_tools() -> list[ToolSpec]:
    seen: set[str] = set()
    out: list[ToolSpec] = []
    for spec in builtin_tools() + collect_extra_specs():
        if spec.name in seen:
            continue
        seen.add(spec.name)
        out.append(spec)
    return out


def schemas(specs: list[ToolSpec], *, read_only: bool = False) -> list[dict[str, Any]]:
    chosen = [s for s in specs if s.read_only] if read_only else specs
    return [s.schema() for s in chosen]


def read_only_specs(specs: list[ToolSpec]) -> list[ToolSpec]:
    named = {s.name for s in specs if s.read_only} or {"bash", "read_file"}
    return [s for s in specs if s.name in named or s.read_only]
