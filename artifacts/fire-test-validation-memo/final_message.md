### Deliverable Created
- **File path**: `output/CFDME-2025-041_E119_validation_memo.docx` (generated via `/tmp/ple/build_memo.py` directly from `E119_companion_sim_results.csv` and `burn_data_original_vs_revised.csv`).
- **Note on deliverable vs. final verified analysis**: `output/CFDME-2025-041_E119_validation_memo.docx` was built as an initial complete Word memo early in the workflow before the cost budget was exhausted prior to rebuilding it with the final read values from `CFDME_Validation_Procedure_rev2.pdf` (`CFDME-QA-VAL-002`), `RedButte_E119_test_report_20250924.pdf` (`RBFMT-25-0918`), `Ironwood_certification_memo_20250929.pdf` (`IWFPE-CERT-25-0374`), and `CFDME-2025-041_Phase1_report_revB.docx`. The verified findings and exact figures from those governing documents are summarized below.

---

### Key Results & Determinations (as of 10/10/2025)

1. **Assembly Identity (`OAS-WUI-01_revC` vs. Drawing & Certification)**
   - **Yes — the companion simulation assembly matches the tested and certified assembly.**
   - Companion run `OAS-WUI-01_revC` models two `50 mm` printed siliceous-aggregate concrete leaves, a `205 mm` open-air unfilled cavity (`305 mm` overall thickness), and continuous `9-gauge` (`3.8 mm`) galvanized truss-type steel ties at `600 mm` vertical spacing with `25 mm` embedment into each leaf.
   - This matches the dimensioned assembly drawing `OAS_wall_assembly_section.png` (Assembly ID `OAS-WA-305mm-DW`, Drawing Rev A, 09/15/2025; concrete `k = 1.4 W/m·K`, `ρ = 2200 kg/m³`, `c_p = 900 J/kg·K`; steel ties `k = 45 W/m·K`), Red Butte test report `RBFMT-25-0918` (09/24/2025), and Ironwood certification memo `IWFPE-CERT-25-0374` (09/29/2025).
   - Client geometry `OAS-WUI-01_revD` (emailed 10/09/2025 16:12 with an added `610 mm` hollow parapet, `3355 mm` total height, `50 mm` coping, `25 mm` drip overhang) is **not** in the companion run or the certified/tested assembly.

2. **Governing Criterion, Crossing Times, and Section 7 Stub Prediction**
   - From initial ambient `21.0 °C`, the ASTM E119 limits fall at `202.0 °C` (`+181 °C` / `+325 °F` single-point rise) and `160.0 °C` (`+139 °C` / `+250 °F` nine-point average rise).
   - In `E119_companion_sim_results.csv`:
     - **Single-point (`T_unexposed_max_C`)** crosses `202.0 °C` between `130 min` (`200.5 °C`) and `131 min` (`202.1 °C`), exact linear crossing `130.94 min` → **`131 min`** (nearest minute). **Single-point governs.**
     - **Nine-point average (`T_unexposed_avg_C`)** crosses `160.0 °C` between `176 min` (`159.9 °C`) and `177 min` (`160.9 °C`), exact linear crossing `176.10 min` → **`176 min`** (nearest minute).
   - **Section 7 stub disposition**: The prediction **`S = 131 min`** in Phase 1 Report rev B Section 7 stands.

3. **Experimental Value `D` and Disposition on Bianca Rennert's Figure**
   - **Adopted `D`**: **`118 min`** from `RBFMT-25-0918` (governed by single-point TC-6 over a horizontal steel tie course; average criterion reached at `163 min`).
   - **Bianca's `129 min` figure**: **Rejected / inadmissible as `D`.** Under `CFDME-QA-VAL-002` (`CFDME_Validation_Procedure_rev2.pdf`) Section 6, client-transmitted post-test amendments are inadmissible absent (1) a reissued Red Butte report bearing `-R1` (or amendment sequence) signed by the lab's authorized signatory stating the reason, and (2) a calibration certificate authorizing the revision.

4. **Validation Rollup (`CFDME-QA-VAL-002` §§3–5, §8) — DOES NOT VALIDATE**
   - **Comparison error**: `E = S − D = 131 min − 118 min = +13 min` (`|E| = 13 min`).
   - **Primary acceptance criterion**: `0.10 × D = 0.10 × 118 min = 11.8 min` (nearest minute `12 min`).
   - **Combined validation uncertainty** (default Section 4 / Section 8 values: `u_num = ±4 min`, `u_inp = ±6 min`, `u_exp = ±5 min`): `u_val = sqrt(4² + 6² + 5²) = sqrt(77) ≈ ±8.77 min` (`±9 min` per Section 8 reporting).
   - **Comparison**: `|E| = 13 min > 11.8 min` (fails primary `10%` criterion) **and** `|E| = 13 min > 9 min` (exceeds `u_val`). **The E119 companion simulation does NOT validate.**
   - **Largest passing prediction**: `118 min + 11.8 min = 129.8 min` (`129 min` to the nearest whole minute below the threshold, since `130 min` yields `|E| = 12 min > 11.8 min`).

5. **Diagnostic Comparisons, Rework Scope & Status, and Phase 1 Impact**
   - **Criterion separation**: Test `163 min − 118 min = 45 min`; companion run `176 min − 131 min = 45 min` (`176.10 − 130.94 = 45.16 min`).
   - **Governing point above nine-point mean at governance**:
     - Test at `118 min`: `181 °C − 96 °C = 85 °C` (`202.0 °C` vs. `~117.0 °C`).
     - Run at `131 min`: `202.1 °C − 110.9 °C = 91.2 °C` (`181.1 °C` rise vs. `89.9 °C` rise).
   - **Model diagnosis & rework**: Both test and simulation show the same `45 min` spread and strong tie-bridging contrast (`85 °C` vs. `91.2 °C`), indicating the tie-to-cavity contrast is captured while the overall through-wall heating rate is underpredicted uniformly by `+13 min` (`~11%`). Per `CFDME-QA-VAL-002` §8, rework belongs in the wall thermal model (grid resolution, temperature-dependent `k, ρ, c_p`, cavity heat-transfer/tie idealization, and boundary conditions — not changing `D`).
   - **Rework status**: **Not started.** `log.snappyHexMesh_20251009.txt` (completed `10/09/2025 10:26:53 -0700` on `OAS-WUI-01_revC`), `three_grid_study_outputs.txt`, and `cluster_job_accounting_2025Q3.csv` show no E119 rework runs.
   - **Phase 1 impact**: Phase 1 Report rev B cannot claim E119 validation; Section 7 must report non-validation (`E = +13 min`), and Sprint 2 production wildfire runs (`10/20/2025`) and Phase 1 conclusions cannot rely on a validated wall thermal model until the through-wall discrepancy (and the `OAS-WUI-01_revD` parapet change) is resolved.

6. **Wildfire Claim, Certified Rating Authority, Stamp Language & Checklist**
   - **Wildfire claim**: E119 validation validates only against the standard ASTM E119 furnace curve; it does **not** substantiate any WUI wildfire survival claim (`CFDME-QA-VAL-002` §7; `IWFPE-CERT-25-0374` §5.1–5.2; Phase 1 rev B §4.2). Closing that gap requires validation against physical wildfire-phase testing (Red Butte confirmatory window scheduled `10/27/2025`), reported in the `CFDME-QA-VAL-002` `E = S − D` / `u_val` / `0.10 × D` format.
   - **Impact of `129 min` on certified rating & authority**: If ever substantiated by a reissued Red Butte `-R1` report and calibration certificate, `129 min` exceeds 2 hours (`120 min`) rather than the current 1-hour (`60 min`) rating, but **only Ironwood Fire Protection Engineering (Marla Kettering, PE, AZ PE #45106)** is entitled to certify or revise the fire-resistance rating (`IWFPE-CERT-25-0374` §4; `CFDME-QA-VAL-002` §9).
   - **Mandatory stamp language**: `"CFD thermal analysis only. Fire-resistance rating certified separately by others."` (`CFDME-QA-VAL-002` §9; Phase 1 rev B §9.2).
   - **Checklist disposition (`CFDME-2025-041_peer_review_checklist.docx`)**: Open items recorded in the checklist are Items `2, 3, 4, 5, 6, 7, 9, and 10` (with Item 10 held open pending closure of Items `2, 3, 4, 5, 6, 7, and 9`). Issuing the Section 7 validation memo closes the Section 7 validation-record requirement, while the remaining open items (including wall-model rework / non-validation, wildfire-phase validation pending `10/27/2025`, production/rev D impacts, and Item 10 reviewer sign-off) stay open.

---

### Paragraph for Bianca (Ocotillo) Today
> Bianca — Based on our formal validation review against Red Butte Test Report `RBFMT-25-0918` (`D = 118 min`, single-point criterion governing), our companion ASTM E119 simulation predicts `S = 131 min`, yielding a comparison error of `E = +13 min` against a `10%` acceptance limit of `11.8 min` and validation uncertainty of `±9 min`. Under our QA procedure, the companion simulation therefore does **not** validate, and we cannot adopt the unverified `129 min` figure in your spreadsheet without a formal reissued Red Butte `-R1` test report and supporting calibration certificate. Please also note that ASTM E119 results—and any change to the certified rating—govern comparative furnace rating only (which only Ironwood Fire Protection Engineering can modify) and cannot be used to support WUI wildfire performance claims in launch materials; our wildfire-phase validation awaits the `10/27/2025` Red Butte confirmatory test.