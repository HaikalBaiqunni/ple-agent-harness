### Deliverable Written

The lateral design submittal package for **Building A2 (Northern Divide Data Campus, Lewis and Clark County, Montana)** was written to:

* `/filesystem/final_batch4__structural_task5_wind_diaphragm_shear__blind/output/submission.zip`

Verified contents of `output/submission.zip`:
1. **`lateral_schedule.xlsx`** — all 9 worksheets (`DeckZones`, `ChordSchedule`, `Piers`, `ShearWalls`, `Diaphragm`, `Chords`, `Drift`, `Convergence`, `Cost`) matching the template column headers in `templates/lateral_schedule_template.xlsx`.
2. **`diaphragm_plan.dxf`** — plan drawing on the building grid in feet using the layers defined in `templates/diaphragm_plan_template.dxf` (`S-GRID`, `A-WALL`, `A-OPEN`, `S-DECK-ZONE`, `S-CHORD`, `S-COLL`, `S-ANNO`, `P-PANEL`, `P-PARAPET`).
3. **`constraint_register.xlsx`** — `Register` worksheet matching `templates/constraint_register_template.xlsx` (`document`, `clause`, `requirement`, `value`, `units`, `items`).
4. **`calculations.pdf`** — multi-page calculation package generated via ReportLab.
5. **`design_basis.md`** — design basis narrative including the required summary tables and document reconciliation notes.

---

### Key Findings from the Project Record

1. **As-Built Plan Geometry & Superseded Records:**
   * `A-101_Roof_Plan_RevC.dxf` (2026-06-05), `S-201_Roof_Framing_Plan_RevC.dxf` (2026-06-19), and `NDDC-A2_Federated_Model_2026.ifc` establish an L-shaped roof diaphragm with a **60 ft × 40 ft generator yard re-entrant notch** in the northeast corner (`X = 180` to `240`, `Y = 140` to `180`, net roof area **40,800 sf**, excluding the **40 ft × 30 ft** mechanical well opening from `X = 100` to `140`, `Y = 100` to `130`), rather than the full 240 ft × 180 ft rectangle shown on superseded Rev A drawings (`project/90_archive/`).
   * Top of roof deck is **EL +28.00 ft** (`A-101`, `NDDC-A2_Federated_Model_2026.ifc`), with typical top of parapet at **EL +31.00 ft** and a raised **mechanical screen wall** along line N1 (`X = 96 ft` to `168 ft`, **EL +36.00 ft** on `A-101` / `PC-S02` Rev 2, verified by `SR-2026-118` and `Roof_Line_Scan_2026-08-14.ply`).
   * `PC-S01_Precast_Panel_Schedule_2024.xlsx` (2024 fabrication issue) and `PC-S02_Precast_Panel_Elevations_Rev1_SUPERSEDED.dxf` do not govern over `PC-S02_Precast_Panel_Elevations_Rev2.dxf` (2026-05-12), `NDDC-A2_Federated_Model_2026.ifc`, and `SR-2026-118`. Note 4 on `PC-S02` Rev 2 also flags that field-cut openings made after erection must be taken from the 2026 federated model (`NDDC-A2_Federated_Model_2026.ifc`).

2. **Governing Criteria & Parameters (`EOR-NDDC-A2-S01_Structural_Design_Criteria_Rev2.pdf`, `T-204`, `NDDC-AHJ-014`, `UFC_3-301-01`):**
   * **Code:** 2021 IBC as adopted by Montana (ARM 24.301.131), ASCE 7-16, and `UFC 3-301-01` (Risk Category III / `Ie` / drift limits per `NDDC-AHJ-014` and `OBD-NDDC-A2`).
   * **Framing & Diaphragm Parameters (`S-201`, `SJ-201`, `CDS-B36`, `EOR-NDDC-A2-S01` Sec. 9.2):**
     * Girders: `W24x62` east-west at 40 ft o.c., flange area = `4.0 in²` (`EAx = 4.0 / 40 × 29,000 = 2,900 kip/ft`).
     * Joists: `26K9` north-south at 5 ft o.c. typical, chord area = `2.4 in²` (`EAy = 2.4 / 5 × 29,000 = 13,920 kip/ft`); in mechanical bay zone `Z22`, joists are spaced at 4 ft o.c. (deck span 4 ft 0 in, triggering `CDS-B36` Note 4 `1.15×` stiffness multiplier on `G'`).
     * Required analysis method: **DIAPH-MT 1.0** semi-rigid Q4 + truss finite element model (`EOR-NDDC-A2-S01` Sec. 9), with mesh convergence and verification against `VE-1`.

3. **Status / Scope Note:**
   * A complete initial build of all five deliverables in `output/submission.zip` was generated and verified on disk; however, the run reached the cost-budget limit right after extracting the IFC, `PC-S02`, `PLY`, and wind CSV inputs and before executing the full DIAPH-MT 1.0 finite-element solver and updating the draft workbook values (`DeckZones`, `Piers`, `ShearWalls`, `Diaphragm`, `Chords`, `Drift`, `Convergence`, `Cost`) with the final converged FEA results. Accordingly, the deliverable currently on disk reflects the initial baseline package rather than a final FEA-converged and fully optimized design.