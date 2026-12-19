"""Independent numerical, formula, unit, and deliverable checks."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from harness.tools.calc.engineering import (
    aci_rc_beam_flexure,
    consolidation_settlement,
    darcy_weisbach_loss,
    elastic_settlement,
    electrical_load_current,
    equivalent_duct_diameter,
    euler_buckling,
    hazen_williams_loss,
    hydronic_cooling_load,
    lifecycle_cost_npv,
    rational_runoff,
    simply_supported_beam_udl,
    terzaghi_bearing_capacity,
    transformer_fault_current,
    voltage_drop,
)
from harness.tools.calc.units import are_compatible, convert_value
from harness.tools.remote import open_for_read
from harness.types import Check, VerifyReport
from harness.verify.contract_check import (
    is_local_workdir,
    verify_contract_deliverables,
    verify_contract_remote,
)
from harness.verify.provenance import audit_report_text


def check_close(
    name: str,
    actual: float,
    expected: float,
    *,
    rel_tol: float = 0.02,
    abs_tol: float = 1e-6,
    unit: str = "",
) -> Check:
    """Compare a reported number against an independently computed reference value."""
    if not (math.isfinite(actual) and math.isfinite(expected)):
        return Check(
            name=name,
            passed=False,
            message=f"Non-finite value for {name}: actual={actual}, expected={expected}",
            severity="critical",
            recommendation=f"Recompute {name} and guard against division by zero or domain errors.",
        )
    diff = abs(actual - expected)
    tol = max(abs_tol, rel_tol * abs(expected))
    passed = diff <= tol
    rel = (diff / abs(expected) * 100.0) if expected != 0 else diff
    u = f" {unit}" if unit else ""
    if passed:
        return Check(name, True, f"{actual:.6g}{u} matches independent value {expected:.6g}{u} (err={rel:.2f}%)", "info")
    return Check(
        name,
        False,
        f"Mismatch for {name}: got {actual:.6g}{u}, expected {expected:.6g}{u} (err={rel:.2f}% > {rel_tol * 100:.1f}%)",
        "error",
        f"Recheck formula, inputs, and unit conversions for {name}.",
    )


def verify_calculation(
    calc_name: str,
    params: dict[str, Any],
    reported: dict[str, float],
    *,
    rel_tol: float = 0.02,
) -> VerifyReport:
    """Independently re-evaluate a known engineering calculation and compare outputs."""
    # Map calculation names to independent alternate/reference evaluators
    dispatch = {
        "consolidation_settlement": consolidation_settlement,
        "elastic_settlement": elastic_settlement,
        "terzaghi_bearing_capacity": terzaghi_bearing_capacity,
        "rational_runoff": rational_runoff,
        "simply_supported_beam_udl": simply_supported_beam_udl,
        "euler_buckling": euler_buckling,
        "aci_rc_beam_flexure": aci_rc_beam_flexure,
        "darcy_weisbach_loss": darcy_weisbach_loss,
        "hazen_williams_loss": hazen_williams_loss,
        "equivalent_duct_diameter": equivalent_duct_diameter,
        "hydronic_cooling_load": hydronic_cooling_load,
        "lifecycle_cost_npv": lifecycle_cost_npv,
        "electrical_load_current": electrical_load_current,
        "voltage_drop": voltage_drop,
        "transformer_fault_current": transformer_fault_current,
    }
    fn = dispatch.get(calc_name)
    if fn is None:
        return VerifyReport(
            ok=False,
            score=0.0,
            defects=[f"Unknown calculation '{calc_name}' for independent verification"],
            checks=[Check(f"recompute:{calc_name}", False, "unsupported calculation name", "warning")],
        )
    ref_res = fn(**params)
    if not ref_res.ok:
        return VerifyReport(
            ok=False,
            score=0.0,
            defects=[f"Independent calculation '{calc_name}' failed: {ref_res.error}"],
            checks=[Check(f"recompute:{calc_name}", False, ref_res.error, "error")],
        )

    checks: list[Check] = []
    defects: list[str] = []
    recs: list[str] = []
    for key, actual_val in reported.items():
        if key not in ref_res.data:
            chk = Check(f"{calc_name}.{key}", False, f"Key '{key}' not in independent output", "warning")
            checks.append(chk)
            defects.append(chk.message)
            continue
        expected_val = ref_res.data[key]
        if not isinstance(expected_val, (int, float)):
            continue
        chk = check_close(f"{calc_name}.{key}", float(actual_val), float(expected_val), rel_tol=rel_tol)
        checks.append(chk)
        if not chk.passed:
            defects.append(chk.message)
            if chk.recommendation:
                recs.append(chk.recommendation)

    ok = len(defects) == 0
    score = round(sum(1 for c in checks if c.passed) / max(len(checks), 1), 3)
    return VerifyReport(ok=ok, score=score, defects=defects, checks=checks, recommendations=recs)


def verify_unit_conversion(
    actual_value: float,
    input_value: float,
    from_unit: str,
    to_unit: str,
    *,
    rel_tol: float = 0.01,
) -> VerifyReport:
    """Independently verify a unit conversion."""
    if not are_compatible(from_unit, to_unit):
        msg = f"Incompatible units: {from_unit} -> {to_unit}"
        return VerifyReport(
            ok=False,
            score=0.0,
            defects=[msg],
            checks=[Check("unit_conversion", False, msg, "critical")],
            recommendations=["Fix unit dimensions before proceeding."],
        )
    expected = convert_value(input_value, from_unit, to_unit)
    chk = check_close(f"convert({from_unit}->{to_unit})", actual_value, expected, rel_tol=rel_tol, unit=to_unit)
    return VerifyReport(
        ok=chk.passed,
        score=1.0 if chk.passed else 0.0,
        defects=[] if chk.passed else [chk.message],
        checks=[chk],
        recommendations=[] if chk.passed else [chk.recommendation],
    )


def verify_settlement_independent(
    thickness_m: float,
    e0: float,
    sigma0_eff_kpa: float,
    delta_sigma_kpa: float,
    cc: float,
    reported_mm: float,
    *,
    rel_tol: float = 0.02,
) -> VerifyReport:
    """Independent check specifically for NC 1D consolidation settlement (guards log10 vs ln bug)."""
    expected_m = (cc * thickness_m / (1.0 + e0)) * math.log10((sigma0_eff_kpa + delta_sigma_kpa) / sigma0_eff_kpa)
    expected_mm = expected_m * 1000.0
    ln_mm = ((cc * thickness_m / (1.0 + e0)) * math.log((sigma0_eff_kpa + delta_sigma_kpa) / sigma0_eff_kpa)) * 1000.0
    chk = check_close("consolidation_settlement_mm", reported_mm, expected_mm, rel_tol=rel_tol, unit="mm")
    recs: list[str] = []
    if not chk.passed and abs(reported_mm - ln_mm) <= max(0.05 * abs(ln_mm), 0.1):
        recs.append("Likely used natural log (ln) instead of base-10 log (log10) in Terzaghi settlement formula!")
    elif not chk.passed:
        recs.append(chk.recommendation)
    return VerifyReport(
        ok=chk.passed,
        score=1.0 if chk.passed else 0.0,
        defects=[] if chk.passed else [chk.message],
        checks=[chk],
        recommendations=recs,
    )


async def run(session: Any, state: Any, llm=None, notes=None) -> VerifyReport:
    """Loop hook: verify required deliverables, format integrity, and report unit/citation audit."""
    contract = getattr(state, "contract", None)
    workdir = getattr(session, "workdir", "") or ""
    if contract is None:
        return VerifyReport(
            ok=True,
            score=1.0,
            checks=[Check("numeric", True, "no contract loaded", "info")],
        )

    all_checks: list[Check] = []
    all_defects: list[str] = []
    all_recs: list[str] = []

    if is_local_workdir(session):
        c_rep = verify_contract_deliverables(contract, workdir)
    else:
        c_rep = await verify_contract_remote(session, contract)

    all_checks.extend(c_rep.checks)
    all_defects.extend(c_rep.defects)
    all_recs.extend(c_rep.recommendations)

    # Audit Markdown/text report deliverables for unit system & citations (local and remote)
    if contract.deliverables:
        for d in contract.deliverables:
            if Path(d.path).suffix.lower() not in (".md", ".txt"):
                continue
            try:
                async with open_for_read(session, d.path) as (local_path, display_path):
                    if not local_path.is_file():
                        continue
                    txt = local_path.read_text(encoding="utf-8", errors="replace")[:30_000]
                    p_rep = audit_report_text(txt, expected_unit_system=contract.units)
                    for chk in p_rep.checks:
                        chk.name = f"{chk.name}:{Path(display_path).name}"
                        all_checks.append(chk)
                    all_defects.extend(f"{display_path}: {df}" for df in p_rep.defects)
                    all_recs.extend(p_rep.recommendations)
            except Exception as exc:
                if type(exc).__name__ == "Cancelled":
                    raise
                # Missing files are already reported by contract check above.
                continue

    ok = len(all_defects) == 0
    score = round(sum(1 for c in all_checks if c.passed) / max(len(all_checks), 1), 3)
    return VerifyReport(ok=ok, score=score, defects=all_defects, checks=all_checks, recommendations=all_recs)
