"""OpenAI function-tool helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable

Handler = Callable[[Any, dict[str, Any]], Awaitable[str]]


def openai_tool(name: str, description: str, **params: str) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {k: {"type": v} for k, v in params.items()},
                "required": list(params),
            },
        },
    }


@dataclass
class ToolSpec:
    name: str
    description: str
    params: dict[str, str]
    handler: Handler
    read_only: bool = False
    raw_parameters: dict[str, Any] | None = None

    def schema(self) -> dict[str, Any]:
        if self.raw_parameters is not None:
            return {
                "type": "function",
                "function": {
                    "name": self.name,
                    "description": self.description,
                    "parameters": self.raw_parameters,
                },
            }
        return openai_tool(self.name, self.description, **self.params)
