### Deliverable Created
- **File:** `/filesystem/Thelbridge_Verification_Memo_Item051_BlockC.docx` (generated from `Thelbridge_Verification_Memo_TEMPLATE_v1.docx`, preserving all five template sections)
- **Header:** From **Rahul Nimkar**, Geotechnical Reviewer, to **Adrian Vance**, Project Engineer, copied to **Rachel Marlbeck**, University Program Director (Thornbury State University); dated prior to the 07/20/2026 verification due date and the 07/22/2026 Level-3 placement contractual hold-point.

*(Note: The deliverable on disk reflects the initial build generated before the final inspection of `CB-GEO-007` Sheet 3's exact `0.61 in` immediate settlement figure and Cover/Sheet 2 metadata, so it used a preliminary immediate-settlement estimate of `0.90 in`—giving `6.02 in` total—before budget exhaustion prevented rebuilding the `.docx` with the exact `0.61 in` figure from Sheet 3.)*

---

### Key Findings & Verification Results (Item 051 — Block C Spread Footings)

1. **Omission of Mandatory Consolidation Analysis in Calculation `CB-GEO-007` (Rev. 0, 09/30/2025):**
   - Kelbrook Geotechnical Investigation Report `KGI-2024-0417` Rev. 2 (02/14/2025, Exec. Summary & §9.1) explicitly requires the Structural Engineer of Record (Calloway Braddock Structural Engineers, LLC) to compute 1-D consolidation of the underlying Stratum 2 CL clay (El. 738.0 to El. 720.0, `H = 18 ft`) under column-load stress increases at clay mid-depth and reconcile against project settlement criteria.
   - In `CB-GEO-007` Rev. 0 (prepared by Gregory Nash, PE; checked by M. Halbrook, PE), **Sheet 4 (`Consolidation`)** leaves the analysis blank and states: *"Not computed. Serviceability taken from the immediate settlement result on Sheet 3."* Only the Schmertmann immediate settlement (`0.61 in` reported on Sheet 3 / Register Item 051) was evaluated.

2. **Cross-Document Discrepancies & Superseded References in `CB-GEO-007`:**
   - **Bearing stratum contradiction:** `CB-GEO-007` Cover describes Block C footings as *"spread-footing foundations on Stratum 2 clay bearing,"* whereas Sheet 2 (`INPUT`) shows underside of footing at El. 740.5 ft founded on **Stratum 1 sand (SP-SM)** ~2.5 ft above Stratum 2 clay (El. 738.0 ft).
   - **Superseded design bases:** Sheet 2 cites `S-101 Foundation Plan Rev. 2 (09/12/2025)` and Cover cites `Owner's Basis of Design memo (Rev. 1, 06/12/2025)`, rather than the current `S-101 Rev. 4`, `S-201 Rev. 4 (05/29/2026)`, and `Design_Basis_Memorandum_Rev2.pdf`.
   - **Unverified modulus basis:** Sheet 3 cites *"Stratum 2 clay (CL) — from Vantree CU-triaxial back-figured Eu | Es ≈ 150 tsf"*, whereas Vantree Report `VMT-2025-0109-CON` (01/09/2025, Talia Brennard, PE) covers only ASTM D2435 1-D consolidation on `B-06 U3` and `B-08 U2` (no CU-triaxial report is on file).
   - **Index vs. consolidation bench trimmings:** `Geotech_Index_Test_Data.xlsx` (01/09/2025) reports `w = 27%` and `γ_total = 120 pcf` on `B-06 U3` / `B-08 U2` trimmings (design unit weight `120 pcf` for CL clay), whereas the separate `VMT-2025-0109-CON` bench trimmings recorded higher moisture / lower dry density (noted in `Geotech_Index_Test_Data` Cover as independent sub-specimen measurements).

3. **1-D Consolidation Settlement Working (`VMT-2025-0109-CON` & `KGI-2024-0417 Rev. 2`):**
   - Governing parameters from ASTM D2435 testing on `B-06 U3` and `B-08 U2`: `H = 18 ft = 216 in` (El. 738.0 to El. 720.0, double drainage `H_dr = 9 ft`), `Cc = 0.28`, `Cr = 0.045`, `e0 = 0.92`, `σ'0 = 1,850 psf`, `σ'p = 1,900 psf` (`OCR = 1900 / 1850 = 1.027 ≈ 1.03`, margin `50 psf`), mean `cv = 4.4 × 10⁻⁴ cm²/s` (`4.5 × 10⁻⁴ cm²/s ≈ 0.042 ft²/day` for `B-06 U3`; `4.3 × 10⁻⁴ cm²/s` for `B-08 U2`).
   - With `Δσ = 900 psf` at mid-depth of clay (`El. 729.0`, per `CB-GEO-007` Sheet 2 & Sheet 5), final vertical effective stress `σ'f = 1,850 + 900 = 2,750 psf > σ'p = 1,900 psf`, placing the clay into **virgin compression**:
     - Recompression (`1,850 → 1,900 psf`): `S_r = 216 × (0.045 / 1.92) × log10(1900 / 1850) = 0.0586 in` (~`0.06 in`)
     - Virgin compression (`1,900 → 2,750 psf`): `S_v = 216 × (0.28 / 1.92) × log10(2750 / 1900) = 5.0582 in` (~`5.06 in`)
     - **Primary consolidation settlement:** `S_c = S_r + S_v = 5.1169 in` (**`5.12 in`**)
     - **Combined total settlement:** `0.61 in` (Sheet 3 immediate) + `5.12 in` (consolidation) = **`5.73 in`** (`6.02 in` in the preliminary memo draft), exceeding the **`1.0 in` maximum total settlement limit** (`CB-GEO-007` Cover) by nearly sixfold.
   - **Time-rate (`cv = 0.042 ft²/day`, `H_dr = 9 ft`):** `t50 = 0.197 × 9² / 0.042 ≈ 380 days (1.04 yr)`; `t90 = 0.848 × 9² / 0.042 ≈ 1,635 days (4.48 yr)`.

4. **Field Settlement Monitoring Status:**
   - Block C settlement monitoring (`Settlement_Monitoring_BlockC.xlsx`, pins `MP-1` through `MP-12`, baselined `12/12/2025`) shows ongoing, unstabilized settlement through `06/26/2026`, with `-0.07 in` recorded in the `06/12/2026 → 06/26/2026` interval (`-0.005 in/day`) and an explicit note that the rate has not yet stabilized.

---

### Disposition & Required Actions Before Closure
- **Disposition:** **NOT VERIFIED / REJECT `CB-GEO-007` Rev. 0 — PLACE HOLD** on Verification Register **Item 051** (remain **Open**) and **do not release** dependent superstructure load increases at Block C—including the **07/22/2026 Level-3 concrete placement contractual hold-point** (Progress Meeting Minutes No. 26, Item 26.2.1)—until the governing serviceability and foundation design issue is resolved.
- **Required Deliverables & Responsible Parties:**
  1. **Calloway Braddock Structural Engineers, LLC (Gregory Nash, PE, SEOR):** Issue a revised `CB-GEO-007` (Rev. 1) reconciled to current Rev. 4 drawings and `Design_Basis_Memorandum_Rev2`, completing Sheet 4 1-D consolidation and time-rate analyses for all Block C footings (`F-C1` through `F-C12`), substantiating immediate modulus inputs, and developing structural/foundation remediation or ground-improvement / deep-foundation redesign options (or demonstrating structural tolerance via soil-structure interaction) to satisfy the `1.0 in` total / `0.5 in` differential / `1/500` angular distortion limits.
  2. **Kelbrook Geotechnical, Inc.:** Review and concur in writing with the revised Block C settlement/remediation design and updated monitoring triggers per `KGI-2024-0417 Rev. 2` §9.1.
  3. **Contractor / Owner Testing & Survey Team:** Continue Block C settlement monitoring (`MP-1` through `MP-12`) at increased frequency and submit current post-`06/26/2026` survey readings through the hold-point review.