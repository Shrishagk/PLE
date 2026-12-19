# Civil & Geotechnical Engineering Playbook

## Reading Order
1. **Site survey, datum & coordinate system** — horizontal/vertical datums, benchmarks, property lines, easements, setbacks, and existing utilities.
2. **Geotechnical report & boring logs** — stratigraphy, soil classification (USCS), groundwater elevation, SPT N-values (check field vs corrected `N60` / `(N1)60`), shear strength (`c'`, `phi'`), unit weights (`gamma`, `gamma_sat`), and consolidation parameters (`Cc`, `Cr`, `e0`, `pc'`, `Cv`).
3. **Grading, drainage & watershed maps** — contours, subcatchment areas, slopes, imperviousness, runoff coefficients / CN values, and outfall invert elevations.
4. **Municipal / regulatory constraints** — setbacks, detention volume rules, stormwater quality standards, utility cover depths, and pavement/roadway codes (e.g., AASHTO).

## Standard Workflow & Calculations
- Sketch the soil profile with layer boundaries, total stress, pore water pressure, and **effective vertical stress** (`sigma'v`) at mid-layer depths.
- For **footing bearing capacity**, distinguish total vs effective stress, shallow vs deep failure, and apply required factor of safety (`FS >= 3.0` typical unless code specifies otherwise).
- For **settlement**, separate immediate elastic settlement from primary consolidation (checking NC vs OC against preconsolidation pressure `pc'`).
- For **stormwater / hydrology**, verify rainfall intensity/IDF curve, time of concentration, Rational or SCS/NRCS method applicability, and peak flow vs storage routing.
- For **earthwork / grading**, check cut/fill volumes, shrinkage/swell factors, maximum slopes, and positive drainage away from structures.

## Common Pitfalls
- Using the wrong groundwater table elevation or forgetting buoyant unit weight (`gamma' = gamma_sat - gamma_w`) below the water table.
- Treating raw SPT blow counts as corrected `N60` without hammer/overburden/borehole corrections.
- Confusing gross vs net bearing pressure or total vs effective consolidation stress.
- Using natural log (`ln`) instead of base-10 log (`log10`) in Terzaghi consolidation settlement (`Cc * H / (1 + e0) * log10(...)`).
- Missing utility conflicts, minimum pipe cover, or invert slope continuity.

## Deliverable Checklist
- [ ] Datum, coordinate system, and unit system match the project files and prompt.
- [ ] Soil parameters cite exact boring ID, sample depth, and lab test or correlation.
- [ ] Groundwater assumptions and stress-profile table are shown clearly.
- [ ] Pass/fail table for every municipal setback, clearance, slope, or hydraulic constraint.
- [ ] Deliverables exist in requested paths/formats and pass numeric & unit audits.
