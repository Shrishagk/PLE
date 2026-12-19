"""Unit tests for Member 2 intake: indexing, parsers, parameter extraction, contract, router."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from harness.intake.contract import build_contract_from_prompt, validate_contract
from harness.intake.extractor import detect_unit_system, extract_parameters
from harness.intake.indexer import index_directory
from harness.intake.router import classify, route
from harness.tools.builders import build_docx_report, build_ifc4, build_pdf_report, build_xlsx
from harness.types import OutputContract, ProjectIndex


SAMPLE_DXF = """0
SECTION
2
TABLES
2
S-GRID
0
ENDSEC
0
SECTION
2
ENTITIES
0
LINE
8
S-BEAM
10
0.0
20
0.0
11
6.0
21
0.0
0
TEXT
8
S-ANNO
1
W14x90 BEAM 6.0 m
0
ENDSEC
0
EOF
"""


class IntakeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_index_and_parse_multiformat(self) -> None:
        # Generate real sample engineering files
        build_pdf_report(
            self.root / "soil_boring.pdf",
            "Geotechnical Boring B-1",
            [{"heading": "Clay Layer", "body": "Thickness 4.5 m, e0 = 0.85, Cc = 0.32, f'c = 30 MPa, ASCE 7-22. Must maintain FOS >= 3.0."}],
        )
        build_xlsx(
            self.root / "loads.xlsx",
            [{"name": "Loads", "headers": ["Item", "Load (kN/m2)"], "rows": [["Dead", 4.5], ["Live", 2.4]]}],
        )
        build_docx_report(
            self.root / "spec.docx",
            "Project Specification",
            [{"heading": "Materials", "body": "Concrete compressive strength 35 MPa per ACI 318-19. Max deflection L/360."}],
        )
        build_ifc4(
            self.root / "model.ifc",
            [{"type": "IfcBeam", "name": "B-101", "origin": [0, 0, 3], "size": [6, 0.3, 0.5]}],
        )
        (self.root / "framing.dxf").write_text(SAMPLE_DXF, encoding="utf-8")
        (self.root / "params.csv").write_text("item,flow\nAHU-1,1200 CFM\n", encoding="utf-8")
        (self.root / "notes.json").write_text(json.dumps({"voltage": "480V", "rating": "200 kVA"}), encoding="utf-8")
        (self.root / "legacy.dwg").write_bytes(b"AC1027")

        idx = index_directory(self.root, use_cache=False)
        self.assertEqual(len(idx.files), 8)
        self.assertGreaterEqual(idx.summary_stats["parsed_files"], 7)
        self.assertIn("legacy.dwg", idx.unparsed_files)

        # Verify extracted engineering parameters
        codes = {c["value"] for c in idx.parameters.get("codes", [])}
        self.assertTrue(any("ACI 318" in c for c in codes))
        self.assertTrue(any("ASCE 7" in c for c in codes))
        self.assertTrue(idx.parameters.get("dimensions"))
        self.assertTrue(idx.parameters.get("materials"))
        self.assertTrue(idx.to_dict()["summary_stats"]["total_files"] == 8)

    def test_extract_parameters_all_categories(self) -> None:
        text = (
            "Slab 6.5 m x 4.0 m, dead load 5.2 kN/m2, f'c = 35 MPa, A992 steel, "
            "chilled water 240 GPM at 7 °C, 480 V 3-phase 500 kVA transformer per NEC 2023. "
            "Must have no clashes and round to 2 decimals."
        )
        p = extract_parameters(text, source="prompt")
        self.assertTrue(p["dimensions"])
        self.assertTrue(p["loads"])
        self.assertTrue(p["materials"])
        self.assertTrue(p["mechanical"])
        self.assertTrue(p["electrical"])
        self.assertTrue(p["codes"])
        self.assertTrue(p["constraints"])

    def test_build_and_validate_contract(self) -> None:
        idx = ProjectIndex(workdir=str(self.root))
        prompt = (
            "Compute foundation consolidation settlement in SI units per ACI 318-19. "
            "Write output/memo.pdf and output/calcs.xlsx. Round to 2 decimal places. "
            "Factor of safety must be at least 3.0."
        )
        contract = build_contract_from_prompt(prompt, idx)
        paths = [d.path for d in contract.deliverables]
        self.assertIn("output/memo.pdf", paths)
        self.assertIn("output/calcs.xlsx", paths)
        self.assertEqual(contract.units, "SI")
        self.assertEqual(validate_contract(contract), [])
        self.assertTrue(detect_unit_system(prompt) == "SI")
        self.assertTrue(validate_contract(OutputContract()))

    def test_router_all_four_domains(self) -> None:
        empty = ProjectIndex(workdir="/")
        self.assertEqual(classify("Check seismic shear wall rebar per ACI 318", empty)[0], "structural")
        self.assertEqual(classify("Compute soil boring settlement and stormwater runoff", empty)[0], "civil")
        self.assertEqual(classify("Size feeder conduit, voltage drop and AIC fault current on panelboard", empty)[0], "electrical")
        self.assertEqual(classify("Route chilled water piping and ductwork to cooling tower with LCCA", empty)[0], "mechanical")

    def test_async_route_loads_playbook(self) -> None:
        import asyncio

        class Sess:
            instruction = "Perform HVAC ductwork and cooling tower lifecycle cost study"

        idx = ProjectIndex(workdir="/")
        pb = asyncio.run(route(Sess(), idx))
        self.assertEqual(pb.discipline, "mechanical")
        self.assertGreater(pb.confidence, 0.5)
        self.assertIn("ASHRAE", pb.text)


if __name__ == "__main__":
    unittest.main()
