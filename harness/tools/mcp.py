"""MCP (Streamable HTTP) discovery and tool dispatch via taskbridge.MCPClient.

Twelve of the 29 PLE dev tasks serve project applications (documents,
spreadsheets, email, CAD, etc.) over MCP inside the task container. This
module connects to `session.mcp_servers` via the serve protocol's `http`
request channel:

- Small catalogs (<= 40,000 chars of schema JSON and <= 128 total tools) are
  exposed directly as `<server>__<tool>` function tools.
- Larger catalogs (hundreds of tools / ~500 KB) expose `mcp_find` and
  `mcp_call` plus a concise server/tool catalog in the prompt.
"""

from __future__ import annotations

import json
import re
from typing import Any

import taskbridge

from harness.llm import RESULT_CHARS, clip
from harness.tools.schema import ToolSpec

DIRECT_MCP_CHARS = 40_000
MAX_TOTAL_TOOLS = 128

MCP_DIRECT_PROMPT = (
    "\n\n## Task MCP Tools\n"
    "The task exposes application tools directly as functions named `<server>__<tool>`. "
    "Use them to inspect or modify task documents, spreadsheets, emails, CAD models, and app state."
)

MCP_CATALOG_PROMPT = (
    "\n\n## Task MCP Tools\n"
    "The task exposes application tools over MCP, listed below by server. "
    "Call `mcp_find` with keywords or a tool name to view a tool's description and parameter schema, "
    "then call `mcp_call` to run it.\n{catalog}"
)


def _unique_name(name: str, taken: Any) -> str:
    candidate, n = name[:64], 1
    while candidate in taken:
        n += 1
        candidate = f"{name[:63 - len(str(n))]}_{n}"
    return candidate


def _clean_schema(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"type": "object", "properties": {}}
    cleaned = {k: v for k, v in raw.items() if k != "$schema"}
    if not cleaned:
        return {"type": "object", "properties": {}}
    cleaned.setdefault("type", "object")
    if cleaned.get("type") == "object":
        cleaned.setdefault("properties", {})
    return cleaned


class MCPServer(taskbridge.MCPClient):
    """Wrapper around a single task MCP server and its discovered tools."""

    def __init__(self, session: Any, spec: dict[str, Any], *, timeout_sec: int = 300):
        super().__init__(
            session,
            str(spec.get("url") or ""),
            client="ple-harness",
            timeout_sec=timeout_sec,
        )
        self.name = str(spec.get("name") or "mcp")
        self.tools: list[dict[str, Any]] = []

    async def start(self) -> None:
        """Perform the MCP initialize handshake and fetch all tool definitions."""
        await self.initialize()
        self.tools = await self.list_tools()

    async def call(self, tool_name: str, arguments: dict[str, Any]) -> str:
        """Invoke `tool_name` on this MCP server and format the response as text."""
        result = await self.call_tool(tool_name, arguments)
        parts: list[str] = []
        content = result.get("content") if isinstance(result.get("content"), list) else []
        for item in content:
            kind = item.get("type") if isinstance(item, dict) else None
            if kind == "text":
                parts.append(str(item.get("text", "")))
            elif kind == "resource":
                parts.append(json.dumps(item.get("resource"))[:RESULT_CHARS])
            elif kind == "resource_link":
                parts.append(json.dumps(item)[:RESULT_CHARS])
            else:
                parts.append(f"[{kind or 'unknown'} content not shown]")
        if not parts and result.get("structuredContent") is not None:
            parts.append(json.dumps(result["structuredContent"]))
        text = clip("\n".join(parts) or "(no content)")
        return f"error: {text}" if result.get("isError") else text


class MCPRegistry:
    """Manages all MCP servers attached to a single task session."""

    def __init__(self) -> None:
        self.servers: list[MCPServer] = []
        self.tools: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
        self.mode: str = "none"  # "none" | "direct" | "catalog"

    def __bool__(self) -> bool:
        return bool(self.tools)

    async def connect_all(self, session: Any) -> None:
        """Initialize and list tools from every server in `session.mcp_servers`."""
        specs = getattr(session, "mcp_servers", None) or []
        for spec in specs:
            if not isinstance(spec, dict) or not spec.get("url"):
                continue
            server = MCPServer(session, spec)
            try:
                await server.start()
            except (taskbridge.TaskError, taskbridge.MCPError, RuntimeError, ValueError) as exc:
                await session.log(f"MCP server {server.name} unavailable: {exc}")
                continue
            self.servers.append(server)
            for tool_def in server.tools:
                raw_name = f"{server.name}__{tool_def['name']}"
                sanitized = re.sub(r"[^A-Za-z0-9_-]", "_", raw_name)
                reg_name = _unique_name(sanitized, self.tools)
                self.tools[reg_name] = (server, tool_def)
            await session.log(f"MCP server {server.name}: {len(server.tools)} tools")

    def find(self, query: str) -> str:
        """Keyword-search discovered MCP tools and return descriptions + schemas."""
        if not self.tools:
            return "No MCP tools are available for this task."
        words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

        def score(item: tuple[str, tuple[MCPServer, dict[str, Any]]]) -> int:
            name, (_, tdef) = item
            text = f"{name} {tdef.get('description') or ''}".lower()
            return (
                (100 if query == name else 0)
                + sum(3 for w in words if w in name.lower())
                + sum(1 for w in words if w in text)
            )

        best = [
            item
            for item in sorted(self.tools.items(), key=score, reverse=True)[:8]
            if score(item) > 0
        ]
        if not best:
            return f"no MCP tool matches {query!r}; check the tool catalog in the prompt"
        found = [
            f"{name}: {(tdef.get('description') or '')[:400]}\nparameters: "
            f"{json.dumps(_clean_schema(tdef.get('inputSchema')))}"
            for name, (_, tdef) in best
        ]
        while len(found) > 1 and len("\n\n".join(found)) > RESULT_CHARS:
            found.pop()
        return "\n\n".join(found)

    def _resolve_tool(self, tool_name: str) -> tuple[MCPServer, dict[str, Any]] | None:
        if tool_name in self.tools:
            return self.tools[tool_name]
        # Allow calling by exact unprefixed name when unambiguous.
        matches = [entry for entry in self.tools.values() if entry[1].get("name") == tool_name]
        if len(matches) == 1:
            return matches[0]
        return None

    async def call(self, tool_name: str, arguments: dict[str, Any]) -> str:
        """Execute a registered MCP tool by name."""
        entry = self._resolve_tool(tool_name)
        if entry is None:
            return f"error: no MCP tool named {tool_name!r}; use mcp_find"
        server, tdef = entry
        if not isinstance(arguments, dict):
            return "error: MCP arguments must be a JSON object"
        try:
            return await server.call(tdef["name"], arguments)
        except (taskbridge.TaskError, taskbridge.MCPError) as exc:
            return f"error: {type(exc).__name__}: {exc}"

    def _make_direct_specs(self) -> list[ToolSpec]:
        specs: list[ToolSpec] = []
        for reg_name, (server, tdef) in self.tools.items():
            unprefixed = tdef["name"]

            async def _handler(
                _session: Any,
                args: dict[str, Any],
                _srv: MCPServer = server,
                _tname: str = unprefixed,
            ) -> str:
                return await _srv.call(_tname, args)

            specs.append(
                ToolSpec(
                    name=reg_name,
                    description=(tdef.get("description") or unprefixed)[:1024],
                    params={},
                    handler=_handler,
                    read_only=False,
                    raw_parameters=_clean_schema(tdef.get("inputSchema")),
                )
            )
        return specs

    def _make_catalog_specs(self) -> list[ToolSpec]:
        async def _handle_find(_session: Any, args: dict[str, Any]) -> str:
            return self.find(str(args.get("query") or ""))

        async def _handle_call(_session: Any, args: dict[str, Any]) -> str:
            raw_args = args.get("arguments")
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args or "{}")
                except ValueError as exc:
                    return f"error: arguments must be a JSON object ({exc})"
            if raw_args is None:
                raw_args = {}
            if not isinstance(raw_args, dict):
                return "error: arguments must be a JSON object"
            return await self.call(str(args.get("tool") or ""), raw_args)

        return [
            ToolSpec(
                name="mcp_find",
                description="Show the description and parameter schema of task MCP tools matching a query.",
                params={},
                handler=_handle_find,
                read_only=True,
                raw_parameters={
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "A tool name or keywords describing what you need.",
                        }
                    },
                    "required": ["query"],
                },
            ),
            ToolSpec(
                name="mcp_call",
                description="Call one of the task's MCP tools discovered via mcp_find or the prompt catalog.",
                params={},
                handler=_handle_call,
                read_only=False,
                raw_parameters={
                    "type": "object",
                    "properties": {
                        "tool": {
                            "type": "string",
                            "description": "The tool's name as listed in the catalog.",
                        },
                        "arguments": {
                            "type": "object",
                            "description": "Arguments matching the tool's parameter schema.",
                        },
                    },
                    "required": ["tool", "arguments"],
                },
            ),
        ]

    def tool_specs(self, *, base_tool_count: int = 0) -> list[ToolSpec]:
        """Build OpenAI tool specs for either direct mode or catalog mode."""
        if not self.tools:
            self.mode = "none"
            return []
        direct = self._make_direct_specs()
        schema_size = len(json.dumps([s.schema() for s in direct]))
        if schema_size <= DIRECT_MCP_CHARS and base_tool_count + len(direct) <= MAX_TOTAL_TOOLS:
            self.mode = "direct"
            return direct
        self.mode = "catalog"
        return self._make_catalog_specs()

    def catalog_summary(self) -> str:
        """Compact server -> tool-list string for prompts and notes."""
        by_server: dict[str, list[str]] = {}
        for reg_name, (server, _) in self.tools.items():
            by_server.setdefault(server.name, []).append(reg_name)
        return "\n".join(f"- {srv}: {', '.join(names)}" for srv, names in by_server.items())

    def prompt_section(self) -> str:
        """Prompt text describing available MCP tools (empty if none)."""
        if not self.tools:
            return ""
        if self.mode == "direct":
            return MCP_DIRECT_PROMPT
        return MCP_CATALOG_PROMPT.format(catalog=self.catalog_summary())


async def connect_mcp(session: Any) -> MCPRegistry:
    """Connect to all MCP servers declared on `session`."""
    registry = MCPRegistry()
    if getattr(session, "mcp_servers", None):
        await registry.connect_all(session)
    return registry


__all__ = [
    "DIRECT_MCP_CHARS",
    "MAX_TOTAL_TOOLS",
    "MCPRegistry",
    "MCPServer",
    "connect_mcp",
]
