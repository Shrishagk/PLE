"""Unit tests for monitoring, failure analysis, figure generation, and integrity checks."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from eval.analyze_runs import render_markdown
from eval.make_figures import generate_all_figures
from monitoring import RunTracker, classify_failure, estimate_cost_usd, load_jsonl_logs, summarize_logs


class MonitoringAndEvalTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_cost_and_taxonomy(self) -> None:
        c = estimate_cost_usd("google-cloud/gemini-3.8-flash", tokens_in=1_000_000, tokens_out=1_000_000)
        self.assertAlmostEqual(c, 0.75, places=4)
        self.assertEqual(classify_failure("Clash: IfcBeam vs IfcDuctSegment"), "F5")
        self.assertEqual(classify_failure("Unit mismatch: got psi expected kPa"), "F3")
        self.assertEqual(classify_failure("Missing required deliverable: memo.pdf"), "F4")
        self.assertEqual(classify_failure("Execution timed out after 60s"), "F8")

    def test_tracker_analyze_and_figures(self) -> None:
        log_file = self.root / "runs.jsonl"
        for cfg, mdl, disc, sc, outcome, note in [
            ("baseline", "gemini-3.8-flash", "mechanical", 0.2, "error", "Clash in IfcDuctSegment"),
            ("baseline", "gemini-3.8-flash", "civil", 0.3, "error", "Unit mismatch kPa vs psi"),
            ("full", "gemini-3.8-flash", "mechanical", 0.75, "ok", "passed"),
            ("full", "gemini-3.8-flash", "civil", 0.85, "ok", "passed"),
            ("full", "claude-opus-5-5", "electrical", 0.90, "ok", "passed"),
        ]:
            t = RunTracker(task_id=f"{disc}_1", config_id=cfg, model=mdl, discipline=disc, log_path=log_file)
            t.log_event(tool="verify", outcome=outcome, tokens_in=15000, tokens_out=3000, score=sc, note=note)

        events = load_jsonl_logs([log_file])
        self.assertEqual(len(events), 5)
        summary = summarize_logs(events)
        self.assertEqual(len(summary["configs"]), 3)
        self.assertEqual(len(summary["failed_tasks"]), 2)

        md = render_markdown(summary)
        self.assertIn("Failure Breakdown", md)
        self.assertIn("F5", md)

        figs = generate_all_figures(summary, self.root / "figs")
        self.assertEqual(len(figs), 6)  # 3 figures x (svg, png)
        for f in figs:
            self.assertTrue(f.is_file())
            self.assertGreater(f.stat().st_size, 500)


if __name__ == "__main__":
    unittest.main()
