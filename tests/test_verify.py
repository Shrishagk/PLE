"""Unit tests for Member 4 verification: numeric, provenance, geometry, contract, critic, gate."""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from harness.control.compute import Budget
from harness.control.context import NotesFile
from harness.tools.builders import build_ifc4, build_xlsx
from harness.types import (
    AgentState,
    Deliverable,
    OutputContract,
    Plan,
    Playbook,
    ProjectIndex,
    ProvenanceRecord,
)
from harness.verify import (
    audit_provenance_records,
    audit_report_text,
    build_rubric,
    check_unit_consistency,
    decide,
    parse_verdict,
    validate_ifc_file,
    verify_calculation,
    verify_contract_deliverables,
    verify_settlement_independent,
    verify_unit_conversion,
)


class VerifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_independent_settlement_and_ln_bug_detection(self) -> None:
        true_mm = (0.3 * 4.0 / 1.8) * math.log10(2.0) * 1000.0
        ln_mm = (0.3 * 4.0 / 1.8) * math.log(2.0) * 1000.0
        good = verify_settlement_independent(4.0, 0.8, 100.0, 100.0, 0.3, true_mm)
        self.assertTrue(good.ok)

        bad = verify_settlement_independent(4.0, 0.8, 100.0, 100.0, 0.3, ln_mm)
        self.assertFalse(bad.ok)
        self.assertTrue(any("ln" in r.lower() for r in bad.recommendations))

    def test_verify_calculation_and_units(self) -> None:
        rep = verify_calculation(
            "simply_supported_beam_udl",
            {"w_kn_m": 10.0, "span_m": 8.0},
            {"M_max_knm": 80.0, "V_max_kn": 40.0},
        )
        self.assertTrue(rep.ok)

        bad = verify_calculation(
            "simply_supported_beam_udl",
            {"w_kn_m": 10.0, "span_m": 8.0},
            {"M_max_knm": 160.0},
        )
        self.assertFalse(bad.ok)

        self.assertTrue(verify_unit_conversion(30.48, 100.0, "ft", "m").ok)
        self.assertFalse(verify_unit_conversion(10.0, 10.0, "kN", "m").ok)

    def test_provenance_and_unit_consistency(self) -> None:
        ok_rep = audit_provenance_records([
            ProvenanceRecord("f'c", 35, "MPa", "spec.pdf:p2"),
            ProvenanceRecord("nu", 0.3, "-", "", is_assumption=True, note="Typical clay"),
        ])
        self.assertTrue(ok_rep.ok)

        bad_rep = audit_provenance_records([ProvenanceRecord("q_all", 250, "kPa", "")])
        self.assertFalse(bad_rep.ok)

        self.assertTrue(check_unit_consistency([("length", "ft", "m"), ("stress", "psi", "kPa")]).ok)
        self.assertFalse(check_unit_consistency([("flow", "kN", "L/s")]).ok)

        self.assertFalse(audit_report_text("Result is 250 kPa and 12 mm.").ok)
        self.assertTrue(audit_report_text("Per boring B-1, settlement is 45 mm.").ok)
        self.assertFalse(audit_report_text("Per sheet S-1, load is 100 psi, 200 psi, 50 psf, 12 ft.", expected_unit_system="SI").ok)

    def test_ifc4_clash_detection(self) -> None:
        clean_p = self.root / "clean.ifc"
        build_ifc4(
            clean_p,
            [
                {"type": "IfcBeam", "name": "B-1", "origin": [0, 0, 3.0], "size": [6.0, 0.3, 0.5]},
                {"type": "IfcDuctSegment", "name": "D-1", "origin": [2.0, -1.0, 2.0], "size": [0.6, 3.0, 0.4]},
            ],
        )
        rep_clean = validate_ifc_file(clean_p, required_types=["IfcBeam", "IfcDuctSegment"])
        self.assertTrue(rep_clean.ok, rep_clean.defects)

        clash_p = self.root / "clash.ifc"
        build_ifc4(
            clash_p,
            [
                {"type": "IfcBeam", "name": "B-1", "origin": [0, 0, 3.0], "size": [6.0, 0.3, 0.5]},
                {"type": "IfcDuctSegment", "name": "D-1", "origin": [2.0, -1.0, 3.1], "size": [0.6, 3.0, 0.4]},
            ],
        )
        rep_clash = validate_ifc_file(clash_p, required_types=["IfcBeam", "IfcDuctSegment"])
        self.assertFalse(rep_clash.ok)
        self.assertTrue(any("Clash:" in d for d in rep_clash.defects))

    def test_contract_deliverables_and_gate(self) -> None:
        xlsx_p = self.root / "out.xlsx"
        build_xlsx(xlsx_p, [{"name": "Data", "headers": ["A"], "rows": [[1]]}])
        contract = OutputContract(
            deliverables=[
                Deliverable(path="out.xlsx", kind="spreadsheet", format="xlsx"),
                Deliverable(path="missing.pdf", kind="report", format="pdf"),
            ]
        )
        rep = verify_contract_deliverables(contract, str(self.root))
        self.assertFalse(rep.ok)
        self.assertEqual(len(rep.defects), 1)
        self.assertIn("missing.pdf", rep.defects[0])

        class LocalSess:
            workdir = str(self.root)

            def time_left(self):
                return 3600.0

        state = AgentState(
            index=ProjectIndex(str(self.root)),
            contract=contract,
            playbook=Playbook(),
            plan=Plan(),
            notes=NotesFile(),
        )
        verdict = decide(state, Budget(total_sec=3600), LocalSess(), None)
        self.assertFalse(verdict.finalize)
        self.assertEqual(verdict.reason, "missing deliverables")

        # Critic JSON + rubric
        rubric = build_rubric(contract)
        self.assertGreaterEqual(len(rubric), 2)
        jr = parse_verdict('```json\n{"ok": false, "score": 0.4, "defects": ["missing pdf"], "recommendations": ["generate pdf"]}\n```')
        self.assertFalse(jr.ok)
        self.assertAlmostEqual(jr.score, 0.4)
        self.assertEqual(jr.recommendations, ["generate pdf"])


if __name__ == "__main__":
    unittest.main()
