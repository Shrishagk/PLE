# Structural Engineering Playbook

## Reading Order
1. **General notes & design criteria** — governing code edition (e.g., IBC, ASCE 7, ACI 318, AISC 360/341), material strengths (`f'c`, `fy`, `fu`, `E`), seismic design category, wind/snow parameters, and deflection limits.
2. **Grid, plan geometry & framing elevations** — confirm grid spacing, offsets, story heights, slab thicknesses, and boundary conditions against architectural drawings.
3. **Member & connection schedules** — beams, columns, shear walls, footings, rebar layouts, anchor bolts, and weld/bolt grades.
4. **Load diagrams & geotechnical reports** — dead, live, roof, snow, wind, seismic, earth pressure, and allowable bearing pressures / modulus of subgrade reaction.

## Standard Workflow & Calculations
- Establish the complete **gravity and lateral load path** before sizing any member.
- Enumerate governing **LRFD or ASD load combinations** explicitly; never mix LRFD factored loads with ASD capacities.
- Verify both **strength limit states** (flexure, shear, axial, P-M interaction, buckling, punching shear) and **serviceability** (deflection, drift, vibration, crack control).
- Cite the exact code clause/table and resistance/safety factor (`phi` or `omega`) for every check.
- Record utilization ratios (`demand / capacity <= 1.0`) for all controlling members.

## Common Pitfalls
- Mixing US customary (`kip`, `ksi`, `psf`, `in.`) and SI (`kN`, `MPa`, `kPa`, `mm`).
- Using wrong seismic response parameters (`R`, `Cd`, `Omega0`, `Ss`, `S1`, site class) or forgetting redundancy factor `rho`.
- Dropping strength reduction factors (`phi`) or effective length factors (`K`) for compression members.
- Inventing rebar sizes, steel sections, or plate thicknesses not on the project schedule or standard tables.
- Ignoring unbraced length (`Lb`) in lateral-torsional buckling checks or net section / block shear in connections.

## Deliverable Checklist
- [ ] Code editions, load combinations, and material properties stated up front.
- [ ] Every input value cites its drawing sheet, spec section, or soil boring ID (assumptions labeled explicitly).
- [ ] Units consistent on every intermediate and final quantity.
- [ ] Governing load case and maximum demand-to-capacity ratio clearly reported.
- [ ] Output files match requested paths/formats (memo, XLSX with live formulas, IFC/DXF).
