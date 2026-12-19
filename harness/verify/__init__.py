"""Verification layer: numeric, provenance, geometry, contract checks, critic, gate."""

from harness.verify import geometry, numeric, provenance
from harness.verify.contract_check import (
    validate_deliverable_file,
    verify_contract_deliverables,
    verify_contract_remote,
)
from harness.verify.critic import build_rubric, grade, parse_verdict
from harness.verify.gate import decide
from harness.verify.geometry import (
    detect_aabb_clashes,
    extract_ifc_boxes,
    validate_dxf_file,
    validate_ifc_file,
)
from harness.verify.numeric import (
    check_close,
    verify_calculation,
    verify_settlement_independent,
    verify_unit_conversion,
)
from harness.verify.provenance import (
    audit_provenance_records,
    audit_report_text,
    check_unit_consistency,
)

__all__ = [
    "audit_provenance_records",
    "audit_report_text",
    "build_rubric",
    "check_close",
    "check_unit_consistency",
    "decide",
    "detect_aabb_clashes",
    "extract_ifc_boxes",
    "geometry",
    "grade",
    "numeric",
    "parse_verdict",
    "provenance",
    "validate_deliverable_file",
    "validate_dxf_file",
    "validate_ifc_file",
    "verify_calculation",
    "verify_contract_deliverables",
    "verify_contract_remote",
    "verify_settlement_independent",
    "verify_unit_conversion",
]
