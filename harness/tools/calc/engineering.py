"""Reusable, provenance-tracked engineering calculations across all 4 disciplines.

All formulas accept explicit SI (or clearly labeled) inputs and return structured
ToolResult objects with ProvenanceRecord entries so Member 4's verifier can
independently check them.
"""

from __future__ import annotations

import math
from typing import Any

from harness.types import ProvenanceRecord, ToolResult

# ---------------------------------------------------------------------------
# Civil / Geotechnical
# ---------------------------------------------------------------------------


def terzaghi_bearing_capacity(
    c_kpa: float,
    phi_deg: float,
    gamma_kn_m3: float,
    depth_m: float,
    width_m: float,
    *,
    shape: str = "strip",
    fos: float = 3.0,
    source: str = "calc:terzaghi",
) -> ToolResult:
    """Compute ultimate and allowable shallow footing bearing capacity (Terzaghi)."""
    if width_m <= 0 or fos <= 0 or gamma_kn_m3 <= 0 or depth_m < 0:
        return ToolResult(ok=False, tool="terzaghi_bearing_capacity", error="Invalid negative/zero geometry or soil input")
    if not (0.0 <= phi_deg < 50.0):
        return ToolResult(ok=False, tool="terzaghi_bearing_capacity", error="phi_deg must be in [0, 50)")

    phi = math.radians(phi_deg)
    q = gamma_kn_m3 * depth_m
    if phi_deg == 0.0:
        nc, nq, ng = 5.7, 1.0, 0.0
    else:
        kp_term = math.exp(2.0 * (0.75 * math.pi - 0.5 * phi) * math.tan(phi))
        nq = kp_term / (2.0 * (math.cos(math.radians(45.0) + 0.5 * phi) ** 2))
        nc = (nq - 1.0) / math.tan(phi)
        ng = 0.5 * math.tan(phi) * (
            (3.0 * (math.sin(math.radians(45.0) + 0.5 * phi) ** 2)) / (math.cos(phi) ** 2) - 1.0
        )
        # Ensure non-negative N_gamma via standard Vesic approximation if tiny
        if ng < 0:
            ng = 2.0 * (nq + 1.0) * math.tan(phi)

    shape_l = shape.lower()
    if shape_l == "square":
        sc, sg = 1.3, 0.8
    elif shape_l == "circle":
        sc, sg = 1.3, 0.6
    else:
        sc, sg = 1.0, 1.0

    q_ult = sc * c_kpa * nc + q * nq + 0.5 * sg * gamma_kn_m3 * width_m * ng
    q_all = q_ult / fos
    return ToolResult(
        ok=True,
        tool="terzaghi_bearing_capacity",
        data={
            "q_ult_kpa": q_ult,
            "q_all_kpa": q_all,
            "overburden_q_kpa": q,
            "Nc": nc,
            "Nq": nq,
            "Ngamma": ng,
            "shape": shape_l,
            "fos": fos,
        },
        provenance=[
            ProvenanceRecord("q_ult", q_ult, "kPa", source, note=f"Terzaghi {shape_l} footing"),
            ProvenanceRecord("q_all", q_all, "kPa", source, note=f"FS={fos}"),
        ],
    )


def consolidation_settlement(
    thickness_m: float,
    e0: float,
    sigma0_eff_kpa: float,
    delta_sigma_kpa: float,
    cc: float,
    *,
    cr: float | None = None,
    preconsol_sigma_kpa: float | None = None,
    source: str = "calc:consolidation",
) -> ToolResult:
    """1D Terzaghi primary consolidation settlement (NC and OC clay layers)."""
    if thickness_m <= 0 or e0 < 0 or sigma0_eff_kpa <= 0 or delta_sigma_kpa < 0 or cc <= 0:
        return ToolResult(ok=False, tool="consolidation_settlement", error="Invalid consolidation input parameter")
    sigma_f = sigma0_eff_kpa + delta_sigma_kpa
    if sigma_f <= sigma0_eff_kpa:
        s_m = 0.0
        case = "zero_increment"
    elif preconsol_sigma_kpa is None or sigma0_eff_kpa >= preconsol_sigma_kpa:
        # Normally consolidated (NC)
        s_m = (cc * thickness_m / (1.0 + e0)) * math.log10(sigma_f / sigma0_eff_kpa)
        case = "NC"
    else:
        cr_eff = cr if (cr is not None and cr > 0) else cc / 6.0
        if sigma_f <= preconsol_sigma_kpa:
            # Fully overconsolidated (OC)
            s_m = (cr_eff * thickness_m / (1.0 + e0)) * math.log10(sigma_f / sigma0_eff_kpa)
            case = "OC_recompression"
        else:
            # Straddles preconsolidation pressure
            s_oc = (cr_eff * thickness_m / (1.0 + e0)) * math.log10(preconsol_sigma_kpa / sigma0_eff_kpa)
            s_nc = (cc * thickness_m / (1.0 + e0)) * math.log10(sigma_f / preconsol_sigma_kpa)
            s_m = s_oc + s_nc
            case = "OC_to_NC"

    s_mm = s_m * 1000.0
    return ToolResult(
        ok=True,
        tool="consolidation_settlement",
        data={
            "settlement_m": s_m,
            "settlement_mm": s_mm,
            "sigma0_eff_kpa": sigma0_eff_kpa,
            "sigma_final_kpa": sigma_f,
            "case": case,
        },
        provenance=[
            ProvenanceRecord("settlement", s_mm, "mm", source, note=f"Terzaghi 1D ({case}), log10 base"),
        ],
    )


def elastic_settlement(
    q_net_kpa: float,
    width_m: float,
    es_kpa: float,
    nu: float = 0.3,
    influence_factor: float = 0.88,
    *,
    source: str = "calc:elastic_settlement",
) -> ToolResult:
    """Immediate elastic footing settlement: S_e = q * B * (1 - nu^2) / Es * I_s."""
    if width_m <= 0 or es_kpa <= 0 or not (0.0 <= nu < 0.5):
        return ToolResult(ok=False, tool="elastic_settlement", error="Invalid elastic settlement parameters")
    s_m = q_net_kpa * width_m * ((1.0 - nu * nu) / es_kpa) * influence_factor
    return ToolResult(
        ok=True,
        tool="elastic_settlement",
        data={"settlement_m": s_m, "settlement_mm": s_m * 1000.0, "influence_factor": influence_factor},
        provenance=[ProvenanceRecord("elastic_settlement", s_m * 1000.0, "mm", source)],
    )


def rational_runoff(
    runoff_coeff: float,
    intensity_mm_hr: float,
    area_ha: float,
    *,
    source: str = "calc:rational_method",
) -> ToolResult:
    """Peak stormwater runoff (SI Rational Method): Q [m3/s] = C * i * A / 360."""
    if not (0.0 < runoff_coeff <= 1.0) or intensity_mm_hr < 0 or area_ha <= 0:
        return ToolResult(ok=False, tool="rational_runoff", error="Invalid Rational Method input")
    q_m3_s = runoff_coeff * intensity_mm_hr * area_ha / 360.0
    return ToolResult(
        ok=True,
        tool="rational_runoff",
        data={"Q_m3_s": q_m3_s, "Q_L_s": q_m3_s * 1000.0, "C": runoff_coeff, "i_mm_hr": intensity_mm_hr, "A_ha": area_ha},
        provenance=[ProvenanceRecord("Q_peak", q_m3_s, "m3/s", source)],
    )


# ---------------------------------------------------------------------------
# Structural
# ---------------------------------------------------------------------------


def simply_supported_beam_udl(
    w_kn_m: float,
    span_m: float,
    e_mpa: float | None = None,
    i_mm4: float | None = None,
    *,
    source: str = "calc:beam_udl",
) -> ToolResult:
    """Simply supported beam with uniform load w: max shear, moment, and optional deflection."""
    if span_m <= 0:
        return ToolResult(ok=False, tool="simply_supported_beam_udl", error="span_m must be > 0")
    v_max_kn = w_kn_m * span_m / 2.0
    m_max_knm = w_kn_m * (span_m ** 2) / 8.0
    data: dict[str, Any] = {
        "reaction_kn": v_max_kn,
        "V_max_kn": v_max_kn,
        "M_max_knm": m_max_knm,
        "span_m": span_m,
        "w_kn_m": w_kn_m,
    }
    prov = [
        ProvenanceRecord("V_max", v_max_kn, "kN", source),
        ProvenanceRecord("M_max", m_max_knm, "kN*m", source),
    ]
    if e_mpa is not None and i_mm4 is not None:
        if e_mpa <= 0 or i_mm4 <= 0:
            return ToolResult(ok=False, tool="simply_supported_beam_udl", error="E and I must be > 0")
        # w [kN/m] == [N/mm], span [mm], E [N/mm2], I [mm4] -> delta [mm]
        l_mm = span_m * 1000.0
        delta_mm = 5.0 * w_kn_m * (l_mm ** 4) / (384.0 * e_mpa * i_mm4)
        data["delta_max_mm"] = delta_mm
        data["span_over_delta"] = (l_mm / delta_mm) if delta_mm else None
        prov.append(ProvenanceRecord("delta_max", delta_mm, "mm", source))
    return ToolResult(ok=True, tool="simply_supported_beam_udl", data=data, provenance=prov)


def euler_buckling(
    e_mpa: float,
    i_mm4: float,
    length_m: float,
    k_factor: float = 1.0,
    area_mm2: float | None = None,
    *,
    source: str = "calc:euler_buckling",
) -> ToolResult:
    """Euler critical buckling load P_cr = pi^2 * E * I / (K * L)^2."""
    if e_mpa <= 0 or i_mm4 <= 0 or length_m <= 0 or k_factor <= 0:
        return ToolResult(ok=False, tool="euler_buckling", error="All inputs must be positive")
    kl_mm = k_factor * length_m * 1000.0
    p_cr_n = (math.pi ** 2) * e_mpa * i_mm4 / (kl_mm ** 2)
    p_cr_kn = p_cr_n / 1000.0
    data: dict[str, Any] = {"P_cr_kn": p_cr_kn, "KL_m": k_factor * length_m}
    prov = [ProvenanceRecord("P_cr", p_cr_kn, "kN", source)]
    if area_mm2 and area_mm2 > 0:
        r_mm = math.sqrt(i_mm4 / area_mm2)
        slenderness = kl_mm / r_mm
        f_cr_mpa = p_cr_n / area_mm2
        data.update({"radius_gyration_mm": r_mm, "slenderness_ratio": slenderness, "f_cr_mpa": f_cr_mpa})
        prov.append(ProvenanceRecord("f_cr", f_cr_mpa, "MPa", source))
    return ToolResult(ok=True, tool="euler_buckling", data=data, provenance=prov)


def aci_rc_beam_flexure(
    b_mm: float,
    d_mm: float,
    as_mm2: float,
    fc_mpa: float,
    fy_mpa: float,
    *,
    phi: float = 0.90,
    source: str = "calc:aci318_flexure",
) -> ToolResult:
    """Rectangular singly reinforced concrete beam flexural capacity (ACI 318 Whitney block)."""
    if min(b_mm, d_mm, as_mm2, fc_mpa, fy_mpa) <= 0:
        return ToolResult(ok=False, tool="aci_rc_beam_flexure", error="All inputs must be positive")
    a_mm = (as_mm2 * fy_mpa) / (0.85 * fc_mpa * b_mm)
    mn_nmm = as_mm2 * fy_mpa * (d_mm - 0.5 * a_mm)
    mn_knm = mn_nmm / 1e6
    phi_mn_knm = phi * mn_knm
    beta1 = 0.85 if fc_mpa <= 28.0 else max(0.65, 0.85 - 0.05 * ((fc_mpa - 28.0) / 7.0))
    c_mm = a_mm / beta1
    eps_t = 0.003 * (d_mm - c_mm) / c_mm if c_mm > 0 else 0.0
    warnings = []
    if eps_t < 0.005:
        warnings.append(f"Net tensile strain eps_t={eps_t:.4f} < 0.005 (not tension-controlled; check phi)")
    return ToolResult(
        ok=True,
        tool="aci_rc_beam_flexure",
        data={
            "a_mm": a_mm,
            "c_mm": c_mm,
            "beta1": beta1,
            "eps_t": eps_t,
            "Mn_knm": mn_knm,
            "phi_Mn_knm": phi_mn_knm,
            "phi": phi,
            "tension_controlled": eps_t >= 0.005,
        },
        provenance=[ProvenanceRecord("phi_Mn", phi_mn_knm, "kN*m", source, note="ACI 318 Whitney block")],
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Mechanical / MEP
# ---------------------------------------------------------------------------


def darcy_weisbach_loss(
    flow_m3_s: float,
    diameter_m: float,
    length_m: float,
    roughness_m: float = 4.6e-5,
    *,
    kinematic_visc_m2_s: float = 1.004e-6,
    density_kg_m3: float = 998.2,
    k_minor: float = 0.0,
    source: str = "calc:darcy_weisbach",
) -> ToolResult:
    """Pipe friction & minor head loss using Swamee-Jain friction factor."""
    if min(diameter_m, length_m, kinematic_visc_m2_s, density_kg_m3) <= 0 or flow_m3_s < 0:
        return ToolResult(ok=False, tool="darcy_weisbach_loss", error="Invalid pipe or fluid parameter")
    g = 9.80665
    area = math.pi * (diameter_m ** 2) / 4.0
    v = flow_m3_s / area
    re = v * diameter_m / kinematic_visc_m2_s
    if re == 0:
        f = 0.0
    elif re < 2300.0:
        f = 64.0 / re
    else:
        f = 0.25 / (math.log10((roughness_m / (3.7 * diameter_m)) + (5.74 / (re ** 0.9))) ** 2)
    h_fric = f * (length_m / diameter_m) * (v ** 2) / (2.0 * g)
    h_minor = k_minor * (v ** 2) / (2.0 * g)
    h_total = h_fric + h_minor
    dp_pa = density_kg_m3 * g * h_total
    return ToolResult(
        ok=True,
        tool="darcy_weisbach_loss",
        data={
            "velocity_m_s": v,
            "reynolds": re,
            "friction_factor": f,
            "head_friction_m": h_fric,
            "head_minor_m": h_minor,
            "head_total_m": h_total,
            "pressure_drop_kpa": dp_pa / 1000.0,
        },
        provenance=[
            ProvenanceRecord("head_total", h_total, "m", source, note="Darcy-Weisbach + Swamee-Jain"),
            ProvenanceRecord("pressure_drop", dp_pa / 1000.0, "kPa", source),
        ],
    )


def hazen_williams_loss(
    flow_m3_s: float,
    diameter_m: float,
    length_m: float,
    c_factor: float = 120.0,
    *,
    source: str = "calc:hazen_williams",
) -> ToolResult:
    """SI Hazen-Williams head loss: h_f = 10.67 * L * Q^1.852 / (C^1.852 * D^4.8704)."""
    if min(diameter_m, length_m, c_factor) <= 0 or flow_m3_s < 0:
        return ToolResult(ok=False, tool="hazen_williams_loss", error="Invalid Hazen-Williams parameter")
    h_f = 10.67 * length_m * (flow_m3_s ** 1.852) / ((c_factor ** 1.852) * (diameter_m ** 4.8704))
    area = math.pi * (diameter_m ** 2) / 4.0
    v = flow_m3_s / area
    return ToolResult(
        ok=True,
        tool="hazen_williams_loss",
        data={"head_loss_m": h_f, "pressure_drop_kpa": h_f * 9.80665, "velocity_m_s": v, "C": c_factor},
        provenance=[ProvenanceRecord("head_loss", h_f, "m", source, note=f"Hazen-Williams C={c_factor}")],
    )


def equivalent_duct_diameter(
    width_m: float,
    height_m: float,
    airflow_m3_s: float | None = None,
    *,
    source: str = "calc:duct_eq_diam",
) -> ToolResult:
    """ASHRAE rectangular-to-round equivalent duct diameter: d_e = 1.30*(ab)^0.625 / (a+b)^0.25."""
    if width_m <= 0 or height_m <= 0:
        return ToolResult(ok=False, tool="equivalent_duct_diameter", error="Duct dimensions must be > 0")
    d_eq = 1.30 * ((width_m * height_m) ** 0.625) / ((width_m + height_m) ** 0.25)
    aspect = max(width_m, height_m) / min(width_m, height_m)
    warnings = []
    if aspect > 4.0:
        warnings.append(f"High duct aspect ratio ({aspect:.2f}:1 > 4:1 recommended)")
    data: dict[str, Any] = {
        "equivalent_diameter_m": d_eq,
        "equivalent_diameter_mm": d_eq * 1000.0,
        "area_m2": width_m * height_m,
        "aspect_ratio": aspect,
    }
    if airflow_m3_s is not None and airflow_m3_s >= 0:
        data["velocity_m_s"] = airflow_m3_s / (width_m * height_m)
    return ToolResult(
        ok=True,
        tool="equivalent_duct_diameter",
        data=data,
        provenance=[ProvenanceRecord("d_eq", d_eq * 1000.0, "mm", source, note="ASHRAE equal friction")],
        warnings=warnings,
    )


def hydronic_cooling_load(
    flow_l_s: float,
    delta_t_c: float,
    *,
    density_kg_m3: float = 998.2,
    cp_kj_kg_k: float = 4.186,
    source: str = "calc:hydronic_load",
) -> ToolResult:
    """Cooling/heating thermal capacity Q = m_dot * cp * delta_T."""
    if flow_l_s < 0 or delta_t_c < 0:
        return ToolResult(ok=False, tool="hydronic_cooling_load", error="flow and delta_t must be >= 0")
    m_dot_kg_s = (flow_l_s / 1000.0) * density_kg_m3
    q_kw = m_dot_kg_s * cp_kj_kg_k * delta_t_c
    q_tons = q_kw / 3.5168528421
    q_btuh = q_kw * 3412.141633
    return ToolResult(
        ok=True,
        tool="hydronic_cooling_load",
        data={"Q_kw": q_kw, "Q_tons": q_tons, "Q_btu_h": q_btuh, "mass_flow_kg_s": m_dot_kg_s},
        provenance=[ProvenanceRecord("Q_th", q_kw, "kW", source)],
    )


def lifecycle_cost_npv(
    capital_cost: float,
    annual_opex: float,
    years: int,
    discount_rate: float,
    *,
    salvage_value: float = 0.0,
    escalation_rate: float = 0.0,
    replacements: dict[int, float] | None = None,
    source: str = "calc:lcca_npv",
) -> ToolResult:
    """Lifecycle cost analysis (NPV & equivalent annual cost) with optional escalation & replacements."""
    if years <= 0 or discount_rate <= -1.0:
        return ToolResult(ok=False, tool="lifecycle_cost_npv", error="years must be > 0 and discount_rate > -1")
    pv_opex = 0.0
    pv_repl = 0.0
    cashflows = [{"year": 0, "cost": capital_cost, "pv": capital_cost}]
    repl_map = replacements or {}
    for t in range(1, years + 1):
        df = 1.0 / ((1.0 + discount_rate) ** t)
        op = annual_opex * ((1.0 + escalation_rate) ** (t - 1))
        rp = float(repl_map.get(t, 0.0))
        sv = -salvage_value if t == years else 0.0
        pv_opex += op * df
        pv_repl += rp * df
        cashflows.append({"year": t, "cost": op + rp + sv, "pv": (op + rp + sv) * df})
    pv_salvage = salvage_value / ((1.0 + discount_rate) ** years)
    npv = capital_cost + pv_opex + pv_repl - pv_salvage
    if discount_rate == 0:
        eac = npv / years
    else:
        crf = (discount_rate * (1.0 + discount_rate) ** years) / (((1.0 + discount_rate) ** years) - 1.0)
        eac = npv * crf
    return ToolResult(
        ok=True,
        tool="lifecycle_cost_npv",
        data={
            "npv": npv,
            "equivalent_annual_cost": eac,
            "pv_capital": capital_cost,
            "pv_opex": pv_opex,
            "pv_replacements": pv_repl,
            "pv_salvage": pv_salvage,
            "years": years,
            "discount_rate": discount_rate,
            "cashflows": cashflows,
        },
        provenance=[
            ProvenanceRecord("NPV", npv, "currency", source, note=f"{years}y @ {discount_rate*100:.2f}%"),
        ],
    )


# ---------------------------------------------------------------------------
# Electrical
# ---------------------------------------------------------------------------


def electrical_load_current(
    power_kw: float,
    voltage_v: float,
    *,
    phases: int = 3,
    power_factor: float = 0.85,
    efficiency: float = 1.0,
    source: str = "calc:elec_current",
) -> ToolResult:
    """Compute full-load current, apparent power (kVA), and reactive power (kVAR)."""
    if voltage_v <= 0 or power_factor <= 0 or power_factor > 1.0 or efficiency <= 0 or phases not in (1, 3):
        return ToolResult(ok=False, tool="electrical_load_current", error="Invalid electrical parameters")
    p_in_kw = power_kw / efficiency
    kva = p_in_kw / power_factor
    kvar = math.sqrt(max(0.0, kva ** 2 - p_in_kw ** 2))
    denom = math.sqrt(3.0) * voltage_v if phases == 3 else voltage_v
    amps = (kva * 1000.0) / denom
    return ToolResult(
        ok=True,
        tool="electrical_load_current",
        data={
            "current_a": amps,
            "design_current_125pct_a": amps * 1.25,
            "p_input_kw": p_in_kw,
            "apparent_kva": kva,
            "reactive_kvar": kvar,
            "phases": phases,
            "voltage_v": voltage_v,
            "power_factor": power_factor,
        },
        provenance=[ProvenanceRecord("I_fl", amps, "A", source, note=f"{phases}-phase {voltage_v}V PF={power_factor}")],
    )


def voltage_drop(
    current_a: float,
    length_m: float,
    voltage_v: float,
    r_ohm_per_km: float,
    x_ohm_per_km: float = 0.0,
    *,
    phases: int = 3,
    power_factor: float = 0.85,
    parallel_sets: int = 1,
    source: str = "calc:voltage_drop",
) -> ToolResult:
    """AC voltage drop using effective impedance Z_eff = R*cos(theta) + X*sin(theta)."""
    if voltage_v <= 0 or length_m < 0 or parallel_sets < 1 or phases not in (1, 3) or not (0.0 < power_factor <= 1.0):
        return ToolResult(ok=False, tool="voltage_drop", error="Invalid voltage drop inputs")
    sin_t = math.sqrt(max(0.0, 1.0 - power_factor ** 2))
    z_eff = r_ohm_per_km * power_factor + x_ohm_per_km * sin_t
    k_phase = math.sqrt(3.0) if phases == 3 else 2.0
    vd_v = k_phase * current_a * (length_m / 1000.0) * z_eff / parallel_sets
    vd_pct = (vd_v / voltage_v) * 100.0
    warnings = []
    if vd_pct > 5.0:
        warnings.append(f"Total voltage drop {vd_pct:.2f}% exceeds 5% NEC recommendation")
    elif vd_pct > 3.0:
        warnings.append(f"Feeder/branch voltage drop {vd_pct:.2f}% exceeds 3% recommendation")
    return ToolResult(
        ok=True,
        tool="voltage_drop",
        data={
            "voltage_drop_v": vd_v,
            "voltage_drop_pct": vd_pct,
            "z_eff_ohm_per_km": z_eff,
            "within_3pct": vd_pct <= 3.0,
            "within_5pct": vd_pct <= 5.0,
        },
        provenance=[ProvenanceRecord("vd_pct", vd_pct, "%", source, note=f"{phases}-ph AC impedance")],
        warnings=warnings,
    )


def transformer_fault_current(
    kva: float,
    secondary_voltage_v: float,
    impedance_pct: float,
    *,
    phases: int = 3,
    source: str = "calc:fault_current",
) -> ToolResult:
    """Bolted short-circuit current at transformer secondary terminals (infinite primary)."""
    if min(kva, secondary_voltage_v, impedance_pct) <= 0 or phases not in (1, 3):
        return ToolResult(ok=False, tool="transformer_fault_current", error="Inputs must be positive")
    denom = math.sqrt(3.0) * secondary_voltage_v if phases == 3 else secondary_voltage_v
    i_fla = (kva * 1000.0) / denom
    i_sc = i_fla / (impedance_pct / 100.0)
    return ToolResult(
        ok=True,
        tool="transformer_fault_current",
        data={"I_fla_a": i_fla, "I_sc_a": i_sc, "I_sc_ka": i_sc / 1000.0, "impedance_pct": impedance_pct},
        provenance=[ProvenanceRecord("I_sc", i_sc / 1000.0, "kA", source, note="Infinite primary bus")],
    )
