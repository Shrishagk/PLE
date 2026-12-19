"""Unit tests for planner, context, compute, critic, and contract parsing."""

from __future__ import annotations

import unittest

from harness.control.compute import Budget
from harness.control.context import NotesFile, compact, estimate_chars
from harness.control.planner import ordered_items, parse_plan
from harness.intake.contract import parse_contract
from harness.intake.router import classify
from harness.llm import clip, marked, shorten_tool_results
from harness.types import ProjectIndex, WorkItem
from harness.verify.critic import parse_verdict
from harness.verify.gate import decide


class PlannerTests(unittest.TestCase):
    def test_parse_json_plan(self):
        text = """```json
        {"discipline":"mechanical","items":[
          {"id":"a","title":"read drawings","depends_on":[]},
          {"id":"b","title":"write memo","depends_on":["a"]}
        ],"deliverables":[{"path":"/out/memo.md"}]}
        ```"""
        plan = parse_plan(text)
        self.assertEqual([i.id for i in plan.items], ["a", "b"])
        self.assertEqual(plan.discipline, "mechanical")
        self.assertEqual(ordered_items(plan)[0].id, "a")

    def test_fallback_single_item(self):
        plan = parse_plan("just do the work")
        self.assertEqual(len(plan.items), 1)
        self.assertEqual(plan.items[0].id, "1")

    def test_cycle_does_not_hang(self):
        plan = parse_plan("")
        plan.items = [
            WorkItem("1", "x", depends_on=["2"]),
            WorkItem("2", "y", depends_on=["1"]),
        ]
        ordered = ordered_items(plan)
        self.assertEqual(len(ordered), 2)


class ContextTests(unittest.TestCase):
    def test_compact_drops_old_turns(self):
        messages = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "task"},
        ]
        for i in range(20):
            messages.append({"role": "assistant", "content": "x" * 8000})
            messages.append({"role": "tool", "content": "y" * 8000, "tool_call_id": str(i)})
        notes = NotesFile()
        notes.set("contract", "deliver memo.md")
        before = estimate_chars(messages)
        self.assertTrue(compact(messages, notes))
        self.assertEqual(messages[0]["role"], "system")
        self.assertLess(estimate_chars(messages), before)

    def test_shorten_tool_results(self):
        messages = [
            {"role": "user", "content": "hi"},
            {"role": "tool", "content": "z" * 5000},
            {"role": "tool", "content": "w" * 5000},
        ]
        self.assertTrue(shorten_tool_results(messages))
        self.assertLess(len(messages[1]["content"]), 5000)


class ComputeTests(unittest.TestCase):
    def test_wrap_remaining(self):
        b = Budget(total_sec=1000, check_share=0.25, plan_share=0.1)
        self.assertEqual(b.work_until(), 250)
        self.assertEqual(b.plan_until(), 900)

    def test_plateau_and_gate(self):
        b = Budget(total_sec=None, reserve_sec=240)
        b.note_score(0.4)
        b.note_score(0.41)
        b.note_score(0.40)
        self.assertTrue(b.plateau())

        class Sess:
            def time_left(self):
                return None

        from harness.types import AgentState, OutputContract, Playbook, Plan, ProjectIndex
        from harness.control.context import NotesFile

        state = AgentState(
            index=ProjectIndex("/"),
            contract=OutputContract(),
            playbook=Playbook(),
            plan=Plan(),
            notes=NotesFile(),
        )
        verdict = decide(state, b, Sess(), None)
        self.assertTrue(verdict.finalize)


class IntakeTests(unittest.TestCase):
    def test_contract_json(self):
        c = parse_contract(
            '{"deliverables":[{"path":"/out/a.xlsx","kind":"xlsx","format":"xlsx",'
            '"requirements":"cost table"}],"quantities":["Q=1 kW"],'
            '"constraints":["no clashes"],"units":"SI"}'
        )
        self.assertEqual(c.deliverables[0].path, "/out/a.xlsx")
        self.assertIn("no clashes", c.constraints)

    def test_router_mechanical(self):
        idx = ProjectIndex("/", raw_listing="hvac.dxf")
        primary, _ = classify("size the cooling tower and chilled water piping", idx)
        self.assertEqual(primary, "mechanical")


class CriticTests(unittest.TestCase):
    def test_pass(self):
        r = parse_verdict("PASS")
        self.assertTrue(r.ok)

    def test_gaps(self):
        r = parse_verdict("1. missing memo\n2. wrong units")
        self.assertFalse(r.ok)
        self.assertEqual(len(r.defects), 2)


class LlmHelpersTests(unittest.TestCase):
    def test_clip_and_mark(self):
        self.assertIn("cut", clip("a" * 50, limit=10))
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
        out = marked(msgs, claude=True)
        self.assertIsInstance(out[0]["content"], list)
        self.assertEqual(out[0]["content"][0]["cache_control"]["type"], "ephemeral")


if __name__ == "__main__":
    unittest.main()
