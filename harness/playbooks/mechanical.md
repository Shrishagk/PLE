# Mechanical & MEP Engineering Playbook

## Reading Order
1. **Architectural & structural grids/levels** — floor-to-floor heights, slab soffits, beam depths, ceiling plenums, shaft locations, offsets in structural grids, and column exclusions.
2. **HVAC / plumbing / fire-protection zoning & design criteria** — outdoor/indoor design conditions, occupancy, ventilation rates (e.g., ASHRAE 62.1), energy code targets (e.g., ASHRAE 90.1), noise limits, and pressure/temperature setpoints.
3. **Equipment schedules** — chillers, cooling towers, boilers, AHUs, VAVs, pumps, fans, heat exchangers, sprinkler risers, capacities, flow rates, heads/static pressures, electrical requirements, and physical clearances.
4. **Routing drawings & BIM/IFC models** — ductwork, chilled/condenser water piping, domestic/sanitary piping, sprinkler heads, and structural steel/concrete framing.
5. **Economic / lifecycle assumptions** (when cost studies are requested) — analysis period (years), discount rate, inflation/escalation, utility tariffs, maintenance, replacement schedule, and salvage value.

## Standard Workflow & Calculations
- **Thermal / HVAC Loads**: verify sensible and latent loads separately, diversity factors, safety margins, and unit consistency (`BTU/h`, `MBH`, `ton = 12,000 BTU/h`, `kW_th = 3.517 * ton`).
- **Hydronic Piping & Pumping**:
  - Compute flow rate (`Q = P / (rho * cp * delta_T)` — in US units `GPM = BTU/h / (500 * delta_T_F)` for water).
  - Size pipes checking both **velocity limits** (noise/erosion) and **friction loss** (Darcy-Weisbach with Moody/Colebrook or Swamee-Jain, or Hazen-Williams for water) plus **minor losses** (fittings, valves, coils, strainers).
  - Verify pump head, efficiency, BHP/kW, and **NPSH available vs required**.
- **Ductwork & Airflow**:
  - Compute airflow (`CFM = BTU/h_sens / (1.08 * delta_T_F)` or SI `Vdot = Q / (rho * cp * delta_T)`).
  - Size round or rectangular ducts using **equivalent diameter** (`d_e = 1.30 * (a*b)^0.625 / (a+b)^0.25`), checking velocity, friction rate (in. w.g./100 ft or Pa/m), and aspect ratio (`<= 4:1` preferred).
- **Spatial Coordination & Clash Avoidance (IFC4 / CAD)**:
  - Model pipes, ducts, equipment, and insulation envelopes against structural beams, slabs, columns, and sprinkler heads.
  - Check **minimum vertical clearances**, maintenance access zones, and hanger space.
  - Run automated **bounding-box (AABB) clash detection** after every routing update and resolve every hard clash.
- **Lifecycle Cost Analysis (LCCA)**:
  - Include **all** capital items (equipment, piping/ductwork, valves, pumps, cooling towers, controls, installation), annual energy (pumps, fans, chillers, towers at part-load), water/chemical treatment, O&M, periodic replacements, and residual value.
  - Report **NPV / present worth**, equivalent annual cost (EAC), simple/discounted payback, and sensitivity to discount rate or energy tariff.

## Common Pitfalls
- Routing ducts or chilled-water pipes through structural beams, slabs, or sprinkler-head spray patterns.
- Mixing `L/s`, `m³/h`, and `CFM` / `GPM`, or confusing `ton` (refrigeration) with metric ton (mass).
- Omitting minor losses (elbows, tees, coils, control valves), pipe insulation thickness, or elevation head in open loops (e.g., cooling towers).
- Forgetting pumps, fans, condenser-water loop, or makeup-water/chemical costs in cooling-tower lifecycle cost studies.
- Confusing nominal vs real discount rates, or forgetting to include replacement costs at end of useful life inside the analysis horizon.
- Invalid IFC4 schema headers, missing spatial containment (`IfcProject → IfcSite → IfcBuilding → IfcBuildingStorey`), or detached element placements.

## Deliverable Checklist
- [ ] All IFC/XLSX/DXF/memo deliverables exist at the exact paths requested.
- [ ] Every calculation states assumptions, fluid properties, code/standard basis, and consistent units.
- [ ] Pipe/duct schedules show flow, size, velocity, friction/pressure drop, and governing run total.
- [ ] IFC4 geometry validated for schema integrity, required entity types, and zero unresolved clashes.
- [ ] Cost studies state analysis period, discount rate, tariff basis, and include live Excel formulas.
