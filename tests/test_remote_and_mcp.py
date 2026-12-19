"""End-to-end tests for remote taskbridge mode (readers, builders, verify, MCP)."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import posixpath
import tempfile
import unittest
from pathlib import Path
from typing import Any

import taskbridge

from harness.tools.builders import (
    TOOLS as BUILDER_TOOLS,
    build_docx_report,
    build_ifc4,
    build_pdf_report,
    build_xlsx,
)
from harness.tools.builtin import run_named
from harness.tools.mcp import DIRECT_MCP_CHARS, MCPRegistry, connect_mcp
from harness.tools.readers import TOOLS as READER_TOOLS
from harness.tools.registry import all_tools
from harness.types import (
    AgentState,
    Deliverable,
    OutputContract,
    Plan,
    Playbook,
    ProjectIndex,
)
from harness.verify import geometry, numeric


class FakeRemoteSession:
    """Simulates a real taskbridge.Session backed by an in-memory task container."""

    def __init__(
        self,
        *,
        workdir: str = "/app",
        files: dict[str, bytes] | None = None,
        mcp_servers: list[dict[str, Any]] | None = None,
        mcp_handlers: dict[str, Any] | None = None,
        fail_writes: bool = False,
    ) -> None:
        self.ws = object()  # marks session as remote, just like taskbridge.Session
        self.workdir = workdir
        self.files: dict[str, bytes] = dict(files or {})
        self.mcp_servers: list[dict[str, Any]] = list(mcp_servers or [])
        self._mcp_handlers = dict(mcp_handlers or {})
        self.fail_writes = fail_writes
        self.limits: dict[str, Any] = {"max_output_bytes": 100_000, "exec_timeout_sec": 600}
        self.calls: list[tuple[str, Any]] = []
        self.logs: list[str] = []
        self._mcp_sessions: dict[str, str] = {}

    def _norm(self, path: str) -> str:
        return path if posixpath.isabs(path) else posixpath.normpath(posixpath.join(self.workdir, path))

    async def read_file(self, path: str) -> bytes:
        p = self._norm(path)
        self.calls.append(("read_file", p))
        if p not in self.files:
            raise taskbridge.TaskError(f"file not found: {p}")
        data = self.files[p]
        if len(data) > 10_000_000:
            raise taskbridge.TaskError(
                f"{p} is {len(data)} bytes, over the 10 MB a read returns; read it in parts"
            )
        return data

    async def write_file(self, path: str, data: bytes | str, append: bool = False) -> int:
        p = self._norm(path)
        self.calls.append(("write_file", p))
        if self.fail_writes:
            raise taskbridge.TaskError("disk full")
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        if append and p in self.files:
            self.files[p] = self.files[p] + raw
        else:
            self.files[p] = raw
        return len(self.files[p])

    async def exec(self, command: str, timeout_sec: int = 120) -> dict[str, Any]:
        self.calls.append(("exec", command[:120]))
        # Handle verify_contract_remote existence/size probe script
        if "out.append" in command and "is_file()" in command:
            import re

            m = re.search(r"paths = json\.loads\((.+)\)", command)
            paths = json.loads(json.loads(m.group(1))) if m else []
            out = []
            for p_str in paths:
                p = self._norm(p_str)
                if p not in self.files:
                    out.append({"path": p_str, "ok": False, "reason": "missing"})
                elif len(self.files[p]) == 0:
                    out.append({"path": p_str, "ok": False, "reason": "empty (0 bytes)"})
                else:
                    out.append({"path": p_str, "ok": True, "size": len(self.files[p])})
            return {"exit_code": 0, "output": json.dumps(out), "truncated": False, "timed_out": False}

        # Handle chunked base64 fallback read from harness/tools/remote.py
        if "os.path.getsize" in command:
            import re

            m = re.search(r"p = (.+)", command)
            p = self._norm(json.loads(m.group(1))) if m else ""
            if p not in self.files:
                return {"exit_code": 0, "output": "ERR:missing\n", "truncated": False, "timed_out": False}
            return {"exit_code": 0, "output": f"{len(self.files[p])}\n", "truncated": False, "timed_out": False}
        if "base64.b64encode" in command and "f.seek(" in command:
            import re

            pm = re.search(r"with open\((.+), 'rb'\)", command)
            om = re.search(r"f\.seek\((\d+)\)", command)
            cm = re.search(r"f\.read\((\d+)\)", command)
            p = self._norm(json.loads(pm.group(1)))
            offset = int(om.group(1))
            count = int(cm.group(1))
            chunk = self.files[p][offset : offset + count]
            return {
                "exit_code": 0,
                "output": base64.b64encode(chunk).decode("ascii") + "\n",
                "truncated": False,
                "timed_out": False,
            }

        return {"exit_code": 1, "output": "unsupported mock exec", "truncated": False, "timed_out": False}

    async def http(
        self,
        url: str,
        method: str = "POST",
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        timeout_sec: int = 120,
    ) -> dict[str, Any]:
        self.calls.append(("http", url))
        handler = self._mcp_handlers.get(url)
        if handler is None:
            raise taskbridge.TaskError(f"http: {url} unreachable")
        return handler(method, headers or {}, body)

    async def log(self, text: str) -> None:
        self.logs.append(text)


def _make_mcp_handler(tools: list[dict[str, Any]], *, sse: bool = False, fail_tool: str = ""):
    session_id = "mcp-sess-42"

    def handler(method: str, headers: dict[str, str], body: bytes) -> dict[str, Any]:
        msg = json.loads(body.decode("utf-8"))
        rpc_method = msg.get("method")
        if rpc_method == "notifications/initialized":
            return {"status": 202, "headers": {"Mcp-Session-Id": session_id}, "body": b"", "truncated": False}
        assert "id" in msg
        if rpc_method == "initialize":
            result = {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "mock-mcp", "version": "1.0"},
            }
        elif rpc_method == "tools/list":
            assert headers.get("Mcp-Session-Id") == session_id
            assert headers.get("MCP-Protocol-Version") == "2025-06-18"
            result = {"tools": tools}
        elif rpc_method == "tools/call":
            assert headers.get("Mcp-Session-Id") == session_id
            tname = msg["params"]["name"]
            targs = msg["params"].get("arguments") or {}
            if tname == fail_tool:
                result = {
                    "content": [{"type": "text", "text": "boom from mcp"}],
                    "isError": True,
                }
            else:
                result = {
                    "content": [{"type": "text", "text": f"called {tname} with {json.dumps(targs, sort_keys=True)}"}],
                    "isError": False,
                }
        else:
            return {
                "status": 400,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "unknown"}}).encode(),
                "truncated": False,
            }
        payload = json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result})
        if sse:
            return {
                "status": 200,
                "headers": {"Content-Type": "text/event-stream", "Mcp-Session-Id": session_id},
                "body": f"event: message\ndata: {payload}\n\n".encode("utf-8"),
                "truncated": False,
            }
        return {
            "status": 200,
            "headers": {"Content-Type": "application/json", "Mcp-Session-Id": session_id},
            "body": payload.encode("utf-8"),
            "truncated": False,
        }

    return handler


def _sample_state(deliverables: list[Deliverable], *, units: str = "") -> AgentState:
    return AgentState(
        index=ProjectIndex(workdir="/app"),
        contract=OutputContract(deliverables=deliverables, units=units),
        playbook=Playbook(discipline="structural"),
        plan=Plan(),
        notes=None,
    )


class RemoteToolsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    async def test_readers_fetch_from_remote_task_container(self) -> None:
        # Build real sample files in a staging dir, load their bytes into FakeRemoteSession
        pdf_src = self.tmp / "spec.pdf"
        build_pdf_report(pdf_src, "Design Spec", [{"heading": "Loads", "body": "Beam W14x30, f'c = 35 MPa TYP"}])
        xlsx_src = self.tmp / "loads.xlsx"
        build_xlsx(xlsx_src, [{"name": "Loads", "headers": ["ID", "kN"], "rows": [["B-1", 120]]}])
        docx_src = self.tmp / "memo.docx"
        build_docx_report(docx_src, "Memo", [{"heading": "Scope", "body": "Concrete footing per ACI 318."}])
        ifc_src = self.tmp / "model.ifc"
        build_ifc4(
            ifc_src,
            [{"type": "IfcBeam", "name": "B-1", "origin": [0, 0, 3.0], "size": [4.0, 0.3, 0.5]}],
        )
        dxf_bytes = b"0\nSECTION\n2\nENTITIES\n0\nTEXT\n8\nANNO\n1\nW12x26\n0\nENDSEC\n0\nEOF\n"

        session = FakeRemoteSession(
            files={
                "/app/inputs/spec.pdf": pdf_src.read_bytes(),
                "/app/inputs/loads.xlsx": xlsx_src.read_bytes(),
                "/app/inputs/memo.docx": docx_src.read_bytes(),
                "/app/inputs/model.ifc": ifc_src.read_bytes(),
                "/app/inputs/plan.dxf": dxf_bytes,
            }
        )

        # Confirm these paths do NOT exist on the host filesystem
        self.assertFalse(Path("/app/inputs/spec.pdf").exists())

        pdf_out = json.loads(await run_named(session, READER_TOOLS, {"name": "read_pdf", "arguments": json.dumps({"path": "inputs/spec.pdf", "start_page": 1, "end_page": 1})}))
        self.assertTrue(pdf_out["ok"], pdf_out)
        self.assertEqual(pdf_out["data"]["path"], "/app/inputs/spec.pdf")
        self.assertIn("W14x30", pdf_out["data"]["pages"][0]["text"])

        callouts_out = json.loads(await run_named(session, READER_TOOLS, {"name": "extract_pdf_callouts", "arguments": json.dumps({"path": "/app/inputs/spec.pdf", "page_num": 1})}))
        self.assertTrue(callouts_out["ok"], callouts_out)
        self.assertEqual(callouts_out["data"]["path"], "/app/inputs/spec.pdf")
        self.assertGreaterEqual(callouts_out["data"]["count"], 1)

        sheet_out = json.loads(await run_named(session, READER_TOOLS, {"name": "read_spreadsheet", "arguments": json.dumps({"path": "/app/inputs/loads.xlsx", "sheet_name": "Loads"})}))
        self.assertTrue(sheet_out["ok"], sheet_out)
        self.assertEqual(sheet_out["data"]["active_sheet"], "Loads")
        self.assertEqual(sheet_out["data"]["rows"][1][0], "B-1")

        docx_out = json.loads(await run_named(session, READER_TOOLS, {"name": "read_docx", "arguments": json.dumps({"path": "/app/inputs/memo.docx"})}))
        self.assertTrue(docx_out["ok"], docx_out)
        self.assertGreaterEqual(docx_out["data"]["paragraph_count"], 1)

        ifc_out = json.loads(await run_named(session, READER_TOOLS, {"name": "read_ifc", "arguments": json.dumps({"path": "/app/inputs/model.ifc"})}))
        self.assertTrue(ifc_out["ok"], ifc_out)
        self.assertEqual(ifc_out["data"]["schema"], "IFC4")

        dxf_out = json.loads(await run_named(session, READER_TOOLS, {"name": "read_dxf", "arguments": json.dumps({"path": "/app/inputs/plan.dxf"})}))
        self.assertTrue(dxf_out["ok"], dxf_out)

        # Missing file returns clean error
        miss_out = json.loads(await run_named(session, READER_TOOLS, {"name": "read_pdf", "arguments": json.dumps({"path": "/app/inputs/nope.pdf", "start_page": 1, "end_page": 1})}))
        self.assertFalse(miss_out["ok"])
        self.assertIn("not found", miss_out["error"].lower())

        # Every reader made protocol read_file calls
        read_paths = [p for kind, p in session.calls if kind == "read_file"]
        self.assertIn("/app/inputs/spec.pdf", read_paths)
        self.assertIn("/app/inputs/loads.xlsx", read_paths)
        self.assertIn("/app/inputs/model.ifc", read_paths)

    async def test_builders_write_to_remote_task_container(self) -> None:
        session = FakeRemoteSession()
        target_xlsx = "/app/out/remote_calc.xlsx"
        target_ifc = "/app/out/remote_model.ifc"
        target_md = "/app/out/remote_memo.md"

        r_xlsx = json.loads(
            await run_named(
                session,
                BUILDER_TOOLS,
                {
                    "name": "build_xlsx",
                    "arguments": json.dumps({
                        "output_path": target_xlsx,
                        "title": "Calc",
                        "sheets_json": json.dumps([{"name": "S1", "headers": ["A", "B"], "rows": [[1, "=A2*2"]]}]),
                    }),
                },
            )
        )
        self.assertTrue(r_xlsx["ok"], r_xlsx)
        self.assertEqual(r_xlsx["data"]["path"], target_xlsx)
        self.assertEqual(r_xlsx["files"], [target_xlsx])
        self.assertIn(target_xlsx, session.files)
        self.assertGreater(len(session.files[target_xlsx]), 1000)
        # Must NOT leak to harness host disk
        self.assertFalse(Path(target_xlsx).exists())

        r_ifc = json.loads(
            await run_named(
                session,
                BUILDER_TOOLS,
                {
                    "name": "build_ifc4",
                    "arguments": json.dumps({
                        "output_path": target_ifc,
                        "project_name": "Remote Test",
                        "elements_json": json.dumps([
                            {"type": "IfcBeam", "name": "B-1", "origin": [0, 0, 3.0], "size": [5.0, 0.3, 0.5]}
                        ]),
                    }),
                },
            )
        )
        self.assertTrue(r_ifc["ok"], r_ifc)
        self.assertIn(target_ifc, session.files)
        self.assertIn(b"FILE_SCHEMA(('IFC4'))", session.files[target_ifc])

        r_md = json.loads(
            await run_named(
                session,
                BUILDER_TOOLS,
                {
                    "name": "build_report",
                    "arguments": json.dumps({
                        "output_path": target_md,
                        "title": "Engineering Memo",
                        "sections_json": json.dumps([{"heading": "Summary", "body": "All checks passed."}]),
                    }),
                },
            )
        )
        self.assertTrue(r_md["ok"], r_md)
        self.assertIn(target_md, session.files)
        self.assertIn(b"# Engineering Memo", session.files[target_md])

        # Failed remote write MUST return ok=False (never falsely report success)
        bad_session = FakeRemoteSession(fail_writes=True)
        r_fail = json.loads(
            await run_named(
                bad_session,
                BUILDER_TOOLS,
                {
                    "name": "build_xlsx",
                    "arguments": json.dumps({
                        "output_path": target_xlsx,
                        "title": "Calc",
                        "sheets_json": json.dumps([{"name": "S1", "headers": ["A"], "rows": [[1]]}]),
                    }),
                },
            )
        )
        self.assertFalse(r_fail["ok"])
        self.assertIn("disk full", r_fail["error"].lower())

    async def test_geometry_run_executes_in_remote_session(self) -> None:
        clash_p = self.tmp / "clash.ifc"
        build_ifc4(
            clash_p,
            [
                {"type": "IfcBeam", "name": "B-1", "origin": [0, 0, 3.0], "size": [6.0, 0.3, 0.5]},
                {"type": "IfcDuctSegment", "name": "D-1", "origin": [2.0, -1.0, 3.1], "size": [0.6, 3.0, 0.4]},
            ],
        )
        clean_p = self.tmp / "clean.ifc"
        build_ifc4(
            clean_p,
            [
                {"type": "IfcBeam", "name": "B-1", "origin": [0, 0, 3.0], "size": [6.0, 0.3, 0.5]},
                {"type": "IfcDuctSegment", "name": "D-1", "origin": [2.0, -1.0, 2.0], "size": [0.6, 3.0, 0.4]},
            ],
        )

        # Clashing remote IFC MUST FAIL (not vacuous PASS 1.0!)
        clash_session = FakeRemoteSession(files={"/app/out/model.ifc": clash_p.read_bytes()})
        state = _sample_state([Deliverable(path="/app/out/model.ifc", kind="bim", format="ifc")])
        rep_clash = await geometry.run(clash_session, state)
        self.assertFalse(rep_clash.ok)
        self.assertLess(rep_clash.score, 1.0)
        self.assertTrue(any("Clash:" in d for d in rep_clash.defects), rep_clash.defects)

        # Clean remote IFC passes with real checks
        clean_session = FakeRemoteSession(files={"/app/out/model.ifc": clean_p.read_bytes()})
        rep_clean = await geometry.run(clean_session, state)
        self.assertTrue(rep_clean.ok, rep_clean.defects)
        self.assertEqual(rep_clean.score, 1.0)
        self.assertTrue(any(c.name == "ifc_clashes" for c in rep_clean.checks))

        # Missing required remote IFC fails
        miss_session = FakeRemoteSession(files={})
        rep_miss = await geometry.run(miss_session, state)
        self.assertFalse(rep_miss.ok)
        self.assertEqual(rep_miss.score, 0.0)

    async def test_numeric_run_audits_remote_text_and_formats(self) -> None:
        # Missing citations and wrong unit system in remote markdown report MUST fail!
        bad_md = b"Load is 100 psi, 200 psi, 50 psf, 12 ft."
        session = FakeRemoteSession(
            files={
                "/app/out/memo.md": bad_md,
                "/app/out/bad.xlsx": b"not actually a zip/xlsx file",
            }
        )
        state = _sample_state(
            [
                Deliverable(path="/app/out/memo.md", kind="report", format="md"),
                Deliverable(path="/app/out/bad.xlsx", kind="spreadsheet", format="xlsx"),
            ],
            units="SI",
        )
        rep = await numeric.run(session, state)
        self.assertFalse(rep.ok)
        joined = " | ".join(rep.defects).lower()
        self.assertIn("invalid .xlsx", joined)
        self.assertIn("citation", joined)
        self.assertIn("si", joined)

    async def test_large_remote_file_exec_fallback(self) -> None:
        # Simulate a file that triggers read_file's 10 MB TaskError and falls back to exec chunks
        csv_bytes = b"col1,col2\n" + b"1,2\n" * 200

        class LargeFallbackSession(FakeRemoteSession):
            async def read_file(self, path: str) -> bytes:
                raise taskbridge.TaskError(f"{path} is 12000000 bytes, over the 10 MB a read returns; read it in parts")

        session = LargeFallbackSession(files={"/app/big.csv": csv_bytes})
        out = json.loads(
            await run_named(
                session,
                READER_TOOLS,
                {"name": "read_spreadsheet", "arguments": json.dumps({"path": "/app/big.csv", "sheet_name": ""})},
            )
        )
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["data"]["rows"][0], ["col1", "col2"])
        self.assertTrue(any(k == "exec" for k, _ in session.calls))


class MCPIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_direct_mode_with_sse(self) -> None:
        url = "http://127.0.0.1:8000/mcp/"
        tools = [
            {
                "name": "list_sheets",
                "description": "List all sheets in a workbook",
                "inputSchema": {
                    "type": "object",
                    "properties": {"workbook_id": {"type": "string"}},
                    "required": ["workbook_id"],
                },
            },
            {
                "name": "send_email",
                "description": "Send an email",
                "inputSchema": {
                    "type": "object",
                    "properties": {"to": {"type": "string"}, "body": {"type": "string"}},
                    "required": ["to", "body"],
                },
            },
        ]
        session = FakeRemoteSession(
            mcp_servers=[{"name": "apps", "url": url, "transport": "streamable-http"}],
            mcp_handlers={url: _make_mcp_handler(tools, sse=True, fail_tool="send_email")},
        )
        registry = await connect_mcp(session)
        specs = registry.tool_specs(base_tool_count=len(all_tools()))
        self.assertEqual(registry.mode, "direct")
        self.assertEqual(len(specs), 2)
        self.assertIn("apps__list_sheets", [s.name for s in specs])
        self.assertIn("<server>__<tool>", registry.prompt_section())

        res = await run_named(
            session,
            specs,
            {"name": "apps__list_sheets", "arguments": json.dumps({"workbook_id": "wb-1"})},
        )
        self.assertIn('called list_sheets with {"workbook_id": "wb-1"}', res)

        err_res = await run_named(
            session,
            specs,
            {"name": "apps__send_email", "arguments": json.dumps({"to": "a@b.c", "body": "hi"})},
        )
        self.assertTrue(err_res.startswith("error:"), err_res)
        self.assertIn("boom from mcp", err_res)

    async def test_mcp_catalog_mode_for_large_tool_sets(self) -> None:
        url = "http://127.0.0.1:8001/mcp/"
        big_desc = "D" * 500
        tools = [
            {
                "name": f"cad_tool_{i}",
                "description": f"{big_desc} drawing operation {i}",
                "inputSchema": {
                    "type": "object",
                    "properties": {"arg": {"type": "string"}},
                    "required": ["arg"],
                },
            }
            for i in range(135)
        ]
        session = FakeRemoteSession(
            mcp_servers=[{"name": "cad", "url": url, "transport": "streamable-http"}],
            mcp_handlers={url: _make_mcp_handler(tools, sse=False)},
        )
        registry = await connect_mcp(session)
        specs = registry.tool_specs(base_tool_count=10)
        self.assertEqual(registry.mode, "catalog")
        self.assertGreater(len(json.dumps(tools)), DIRECT_MCP_CHARS)
        self.assertEqual({s.name for s in specs}, {"mcp_find", "mcp_call"})
        self.assertIn("cad__cad_tool_42", registry.prompt_section())

        found = await run_named(
            session,
            specs,
            {"name": "mcp_find", "arguments": json.dumps({"query": "cad_tool_42"})},
        )
        self.assertIn("cad__cad_tool_42", found)
        self.assertIn('"arg"', found)

        called = await run_named(
            session,
            specs,
            {
                "name": "mcp_call",
                "arguments": json.dumps({"tool": "cad__cad_tool_42", "arguments": {"arg": "beam-1"}}),
            },
        )
        self.assertIn('called cad_tool_42 with {"arg": "beam-1"}', called)

    async def test_mcp_unavailable_server_does_not_crash(self) -> None:
        session = FakeRemoteSession(
            mcp_servers=[{"name": "down", "url": "http://127.0.0.1:9999/mcp/", "transport": "streamable-http"}],
            mcp_handlers={},
        )
        registry = await connect_mcp(session)
        self.assertEqual(registry.tool_specs(), [])
        self.assertEqual(registry.prompt_section(), "")
        self.assertTrue(any("unavailable" in line for line in session.logs))


class WireProtocolSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_taskbridge_session_roundtrip(self) -> None:
        """Exercise real taskbridge.Session frame serialization against a fake WS."""
        store: dict[str, bytes] = {}
        mcp_url = "http://127.0.0.1:8002/mcp/"
        mcp_handler = _make_mcp_handler(
            [{"name": "ping", "description": "Ping app", "inputSchema": {"type": "object", "properties": {}}}],
            sse=False,
        )

        class InMemoryWS:
            def __init__(self) -> None:
                self.inbox: asyncio.Queue[str] = asyncio.Queue()

            async def send(self, frame: str) -> None:
                msg = json.loads(frame)
                mtype = msg.get("type")
                if mtype in ("log", "usage", "done", "error"):
                    return
                rid = msg["id"]
                if mtype == "write_file":
                    data = base64.b64decode(msg["content_b64"])
                    p = msg["path"]
                    store[p] = (store.get(p, b"") + data) if msg.get("append") else data
                    reply = {"type": "result", "id": rid, "ok": True, "size": len(store[p])}
                elif mtype == "read_file":
                    p = msg["path"]
                    if p not in store:
                        reply = {"type": "result", "id": rid, "ok": False, "error": f"missing {p}"}
                    else:
                        data = store[p]
                        reply = {
                            "type": "result",
                            "id": rid,
                            "ok": True,
                            "content_b64": base64.b64encode(data).decode("ascii"),
                            "size": len(data),
                            "truncated": False,
                        }
                elif mtype == "http":
                    res = mcp_handler(msg.get("method", "POST"), msg.get("headers") or {}, base64.b64decode(msg.get("body_b64") or ""))
                    reply = {
                        "type": "result",
                        "id": rid,
                        "ok": True,
                        "status": res["status"],
                        "headers": res["headers"],
                        "body_b64": base64.b64encode(res["body"]).decode("ascii"),
                        "truncated": res["truncated"],
                    }
                else:
                    reply = {"type": "result", "id": rid, "ok": False, "error": f"unexpected {mtype}"}
                await self.inbox.put(json.dumps(reply))

            def __aiter__(self):
                return self

            async def __anext__(self) -> str:
                return await self.inbox.get()

        ws = InMemoryWS()
        session = taskbridge.Session(
            ws,
            {
                "instruction": "Build remote xlsx and ping MCP",
                "workdir": "/app",
                "mcp_servers": [{"name": "app", "url": mcp_url, "transport": "streamable-http"}],
            },
        )
        reader_task = asyncio.create_task(session._read())
        try:
            res_w = json.loads(
                await run_named(
                    session,
                    BUILDER_TOOLS,
                    {
                        "name": "build_xlsx",
                        "arguments": json.dumps({
                            "output_path": "/app/out/wire.xlsx",
                            "title": "Wire",
                            "sheets_json": json.dumps([{"name": "S", "headers": ["K"], "rows": [[42]]}]),
                        }),
                    },
                )
            )
            self.assertTrue(res_w["ok"], res_w)
            self.assertIn("/app/out/wire.xlsx", store)

            res_r = json.loads(
                await run_named(
                    session,
                    READER_TOOLS,
                    {"name": "read_spreadsheet", "arguments": json.dumps({"path": "/app/out/wire.xlsx", "sheet_name": "S"})},
                )
            )
            self.assertTrue(res_r["ok"], res_r)
            self.assertEqual(res_r["data"]["rows"][1][0], 42)

            reg = await connect_mcp(session)
            specs = reg.tool_specs()
            ping_out = await run_named(session, specs, {"name": "app__ping", "arguments": "{}"})
            self.assertIn("called ping", ping_out)
        finally:
            reader_task.cancel()
            try:
                await reader_task
            except asyncio.CancelledError:
                pass


class RequirementsTests(unittest.TestCase):
    def test_required_engineering_packages_declared(self) -> None:
        req_text = Path("requirements.txt").read_text(encoding="utf-8").lower()
        for pkg in ("ifcopenshell", "ezdxf", "reportlab", "xlrd", "pdfplumber", "openpyxl", "pymupdf", "python-docx", "pint"):
            self.assertIn(pkg, req_text, f"{pkg} missing from requirements.txt")


if __name__ == "__main__":
    unittest.main()
