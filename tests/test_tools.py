"""Unit tests for Member 3 tools: units, math, engineering calcs, readers, builders, sandbox."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

from harness.tools.builders import (
    build_docx_report,
    build_ifc4,
    build_markdown_report,
    build_pdf_report,
    build_xlsx,
)
from harness.tools.calc import (
    aci_rc_beam_flexure,
    are_compatible,
    consolidation_settlement,
    convert_value,
    darcy_weisbach_loss,
    elastic_settlement,
    electrical_load_current,
    equivalent_duct_diameter,
    euler_buckling,
    eval_expression,
    find_root,
    hazen_williams_loss,
    hydronic_cooling_load,
    interpolate_1d,
    lifecycle_cost_npv,
    numeric_summary,
    rational_runoff,
    simply_supported_beam_udl,
    solve_linear_system,
    terzaghi_bearing_capacity,
    transformer_fault_current,
    voltage_drop,
)
from harness.tools.readers import (
    extract_pdf_callouts,
    read_docx,
    read_dxf,
    read_ifc,
    read_pdf_text,
    read_spreadsheet,
    render_pdf_crop,
)
from harness.tools.registry import all_tools
from harness.tools.sandbox import run_python_local


class CalcToolsTests(unittest.TestCase):
    def test_units(self) -> None:
        self.assertAlmostEqual(convert_value(1.0, "ft", "m"), 0.3048, places=6)
        self.assertAlmostEqual(convert_value(1.0, "kip", "kN"), 4.4482216, places=5)
        self.assertAlmostEqual(convert_value(100.0, "C", "F"), 212.0, places=5)
        self.assertAlmostEqual(convert_value(1.0, "ton", "kW"), 3.51685, places=4)
        self.assertTrue(are_compatible("psi", "kPa"))
        self.assertFalse(are_compatible("kN", "m"))
        with self.assertRaises(ValueError):
            convert_value(1.0, "m", "kN")

    def test_math_tools(self) -> None:
        self.assertAlmostEqual(eval_expression("sqrt(a^2 + b^2)".replace("^", "**"), {"a": 3, "b": 4}).data["result"], 5.0)
        self.assertFalse(eval_expression("__import__('os').system('echo x')").ok)
        sol = solve_linear_system([[2, 1], [1, 3]], [1, 2])
        self.assertTrue(sol.ok)
        self.assertAlmostEqual(sol.data["solution"][0], 0.2, places=6)
        self.assertAlmostEqual(interpolate_1d([0, 10], [0, 100], 2.5).data["y_interp"], 25.0)
        rt = find_root("x**2 - 9", "x", 0, 5)
        self.assertTrue(rt.ok)
        self.assertAlmostEqual(rt.data["root"], 3.0, places=6)
        sm = numeric_summary([1, 2, 3, 4, 5])
        self.assertAlmostEqual(sm.data["mean"], 3.0)

    def test_civil_calcs(self) -> None:
        bc = terzaghi_bearing_capacity(c_kpa=20.0, phi_deg=30.0, gamma_kn_m3=18.0, depth_m=1.5, width_m=2.0, shape="square")
        self.assertTrue(bc.ok)
        self.assertGreater(bc.data["q_ult_kpa"], bc.data["q_all_kpa"] * 2.9)

        sc = consolidation_settlement(thickness_m=4.0, e0=0.8, sigma0_eff_kpa=100.0, delta_sigma_kpa=100.0, cc=0.3)
        expected_mm = (0.3 * 4.0 / 1.8) * math.log10(2.0) * 1000.0
        self.assertAlmostEqual(sc.data["settlement_mm"], expected_mm, places=4)
        self.assertEqual(sc.data["case"], "NC")

        se = elastic_settlement(150.0, 2.0, 25000.0)
        self.assertTrue(se.ok)
        self.assertGreater(se.data["settlement_mm"], 0)

        q = rational_runoff(0.7, 60.0, 2.0)
        self.assertAlmostEqual(q.data["Q_m3_s"], 0.7 * 60.0 * 2.0 / 360.0, places=6)

    def test_structural_calcs(self) -> None:
        bm = simply_supported_beam_udl(w_kn_m=20.0, span_m=6.0, e_mpa=200000.0, i_mm4=1e8)
        self.assertAlmostEqual(bm.data["M_max_knm"], 90.0, places=4)
        self.assertAlmostEqual(bm.data["V_max_kn"], 60.0, places=4)
        self.assertGreater(bm.data["delta_max_mm"], 0)

        bk = euler_buckling(e_mpa=200000.0, i_mm4=5e7, length_m=4.0, k_factor=1.0, area_mm2=5000.0)
        self.assertTrue(bk.ok)
        self.assertGreater(bk.data["P_cr_kn"], 0)

        rc = aci_rc_beam_flexure(b_mm=300, d_mm=500, as_mm2=1500, fc_mpa=30, fy_mpa=420)
        self.assertTrue(rc.ok)
        self.assertGreater(rc.data["phi_Mn_knm"], 200.0)

    def test_mechanical_calcs(self) -> None:
        dw = darcy_weisbach_loss(flow_m3_s=0.02, diameter_m=0.1, length_m=50.0, k_minor=2.5)
        self.assertTrue(dw.ok)
        self.assertGreater(dw.data["head_total_m"], dw.data["head_friction_m"])

        hw = hazen_williams_loss(flow_m3_s=0.02, diameter_m=0.1, length_m=50.0, c_factor=120)
        self.assertTrue(hw.ok)
        self.assertGreater(hw.data["head_loss_m"], 0)

        de = equivalent_duct_diameter(0.6, 0.3, airflow_m3_s=1.0)
        self.assertTrue(de.ok)
        self.assertGreater(de.data["equivalent_diameter_mm"], 400.0)

        hl = hydronic_cooling_load(flow_l_s=10.0, delta_t_c=5.5)
        self.assertAlmostEqual(hl.data["Q_kw"], 10.0 / 1000.0 * 998.2 * 4.186 * 5.5, places=2)

        lcca = lifecycle_cost_npv(capital_cost=100000, annual_opex=10000, years=25, discount_rate=0.05)
        self.assertTrue(lcca.ok)
        self.assertGreater(lcca.data["npv"], 200000.0)

    def test_electrical_calcs(self) -> None:
        cur = electrical_load_current(power_kw=100.0, voltage_v=480.0, phases=3, power_factor=0.85)
        self.assertTrue(cur.ok)
        self.assertAlmostEqual(cur.data["current_a"], 100000 / (0.85 * math.sqrt(3) * 480), places=2)

        vd = voltage_drop(current_a=150.0, length_m=60.0, voltage_v=480.0, r_ohm_per_km=0.25, x_ohm_per_km=0.15)
        self.assertTrue(vd.ok)
        self.assertTrue(vd.data["within_3pct"])

        sc = transformer_fault_current(kva=1000.0, secondary_voltage_v=480.0, impedance_pct=5.75)
        self.assertTrue(sc.ok)
        self.assertGreater(sc.data["I_sc_ka"], 20.0)


class BuildersAndReadersTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_xlsx_roundtrip(self) -> None:
        p = self.root / "calc.xlsx"
        res = build_xlsx(
            p,
            [{"name": "Summary", "headers": ["Item", "Cost"], "rows": [["Pump", 5000], ["Pipe", 3000], ["Total", "=SUM(B2:B3)"]]}],
            title="Test Cost",
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.data["formula_count"], 1)
        read = read_spreadsheet(p, data_only=False)
        self.assertTrue(read.ok)
        self.assertEqual(read.data["formulas_found"], 1)

    def test_reports_roundtrip(self) -> None:
        sections = [{"heading": "Results", "body": "Beam W14x90 shear 60 kN per AISC 360.", "table": {"headers": ["Param", "Value"], "rows": [["M_max", "90 kN*m"]]}}]
        md_p = self.root / "memo.md"
        self.assertTrue(build_markdown_report(md_p, "Beam Memo", sections, metadata={"Project": "Test"}).ok)
        self.assertIn("Beam W14x90", md_p.read_text(encoding="utf-8"))

        docx_p = self.root / "memo.docx"
        self.assertTrue(build_docx_report(docx_p, "Beam Memo", sections).ok)
        rd = read_docx(docx_p)
        self.assertTrue(rd.ok)
        self.assertEqual(rd.data["table_count"], 1)

        pdf_p = self.root / "memo.pdf"
        self.assertTrue(build_pdf_report(pdf_p, "Beam Memo", sections).ok)
        rp = read_pdf_text(pdf_p)
        self.assertTrue(rp.ok)
        self.assertIn("Beam", rp.data["pages"][0]["text"])
        callouts = extract_pdf_callouts(pdf_p, page_num=1)
        self.assertTrue(callouts.ok)
        self.assertGreaterEqual(callouts.data["count"], 1)
        crop = render_pdf_crop(pdf_p, 1, self.root / "page1.png", dpi=72)
        self.assertTrue(crop.ok)
        self.assertTrue((self.root / "page1.png").is_file())

    def test_ifc4_and_dxf_roundtrip(self) -> None:
        ifc_p = self.root / "building.ifc"
        res = build_ifc4(
            ifc_p,
            [
                {"type": "IfcBeam", "name": "B-1", "origin": [0, 0, 3.0], "size": [6.0, 0.3, 0.5], "properties": {"Grade": "A992"}},
                {"type": "IfcDuctSegment", "name": "D-1", "origin": [2.0, -1.0, 2.0], "size": [0.6, 3.0, 0.4]},
            ],
        )
        self.assertTrue(res.ok)
        rd = read_ifc(ifc_p)
        self.assertTrue(rd.ok)
        self.assertEqual(rd.data["schema"], "IFC4")
        self.assertGreaterEqual(len(rd.data["elements"]), 4)

        dxf_p = self.root / "plan.dxf"
        dxf_p.write_text("0\nSECTION\n2\nENTITIES\n0\nLINE\n8\nA-WALL\n0\nENDSEC\n0\nEOF\n", encoding="utf-8")
        rdxf = read_dxf(dxf_p)
        self.assertTrue(rdxf.ok)
        self.assertEqual(rdxf.data["metadata"]["entity_counts"]["LINE"], 1)

    def test_sandbox_and_registry(self) -> None:
        out = run_python_local("print(2 + 40)", workdir=self.root)
        self.assertTrue(out.ok)
        self.assertEqual(out.data["stdout"].strip(), "42")

        bad = run_python_local("raise RuntimeError('boom')", workdir=self.root)
        self.assertFalse(bad.ok)
        self.assertIn("boom", bad.error)

        tools = all_tools()
        names = {t.name for t in tools}
        for expected in ("bash", "read_file", "write_file", "convert_units", "engineering_calc", "build_xlsx", "build_ifc4", "read_pdf", "read_ifc", "run_python"):
            self.assertIn(expected, names)
        # Ensure every schema is valid OpenAI tool format
        for spec in tools:
            sc = spec.schema()
            self.assertEqual(sc["type"], "function")
            self.assertIn("name", sc["function"])


if __name__ == "__main__":
    unittest.main()
