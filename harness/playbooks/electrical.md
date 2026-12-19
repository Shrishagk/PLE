# Electrical Engineering Playbook

## Reading Order
1. **One-line (single-line) diagram** — utility service voltage, transformer ratings (`kVA`, `%Z`, vector group), switchgear/main breaker ratings, bus ratings, metering, emergency/standby generation, and grounding topology.
2. **Panel schedules & load summaries** — connected loads, demand factors, continuous vs non-continuous loads, power factors, spare/space allocations, and phase balance.
3. **Specifications & code references** — governing code edition (e.g., NEC / NFPA 70, IEEE, IEC), voltage tolerance limits, AIC/SCCR interrupting ratings, insulation types (e.g., THHN/XHHW), conductor material (Cu vs Al), and temperature rating (`60/75/90 °C`).
4. **Routing drawings & site constraints** — feeder lengths, conduit fill, raceway routing, ambient temperature zones, burial depth, and clearance envelopes.

## Standard Workflow & Calculations
- Compute **connected and demand loads** per applicable code articles (separate continuous loads at 125% where required, plus non-continuous at 100%, motor largest-unit rules, HVAC/lighting demand factors).
- Verify **phase balance** across phases A, B, and C for panelboards and feeders.
- Size **conductors and OCPD (breakers/fuses)** checking BOTH:
  - Ampacity after **ambient temperature** and **conduit bundling/grouping** derating factors.
  - Terminal temperature rating limitation (often 75 °C unless both ends are rated 90 °C).
  - **Voltage drop** (target typically `<= 3%` branch/feeder, `<= 5%` combined, using AC impedance `R*cos(theta) + X*sin(theta)` rather than DC resistance only for large feeders).
- Perform **short-circuit / available fault current** calculations (point-to-point method from utility MVA/transformer `%Z` through conductor impedances) and verify equipment `AIC / SCCR >= I_sc`.
- Size **equipment grounding conductors (EGC)** and **conduit fill** (40% max for 3+ conductors, 31% for 2, 53% for 1).
- Where lighting, solar, UPS, or battery storage is specified, cross-check efficiency, harmonics, autonomy, and inverter/transformer sizing.

## Common Pitfalls
- Forgetting demand factors or the `125%` continuous-load multiplier.
- Confusing **circular mils / kcmil** with **mm²** or American Wire Gauge (`AWG`) order (larger AWG number = smaller wire).
- Using single-phase factor `2` instead of three-phase `sqrt(3)` (or vice versa) in power and voltage-drop equations.
- Ignoring power factor (`PF`) when converting between `kW`, `kVA`, and `kVAR`, or ignoring reactance `X` for feeders `#1/0` and larger.
- Neglecting ambient temperature or conduit-grouping derating factors.
- Specifying a breaker with interrupting rating (`AIC`) below available fault current.

## Deliverable Checklist
- [ ] Nominal voltage, phase count, frequency, power factor, and code edition explicitly stated.
- [ ] Every panel/feeder lists connected load, demand load, FLA, OCPD size, conductor size/material/insulation, conduit size, voltage drop %, and AIC check.
- [ ] Phase balancing verified and phase-to-phase/neutral currents checked.
- [ ] All quantities carry units (`V`, `A`, `kA`, `kW`, `kVA`, `ohm/km` or `ohm/1000ft`, `%`).
- [ ] Requested spreadsheets contain live formulas (not hardcoded totals) and match the required schema.
