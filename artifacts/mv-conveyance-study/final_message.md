### Deliverable Summary

The conveyance study package has been created and packaged at:
- **`/filesystem/final_batch4__electrical_task12_conveyance_study__blind/output/submission.zip`**
  - `conveyance_study.xlsx` (built from `templates/conveyance_study_TEMPLATE.xlsx` preserving all 11 required sheet names and row-1 header schemas: `Items`, `Segments`, `Structures`, `Pulls`, `Alternatives`, `Takeoff`, `LaborRates`, `EquipmentRates`, `Markups`, `Register`, `Findings`, with live Excel formulas in `Alternatives` (`direct_cost_usd` through `cost_per_lf_usd`) and `LaborRates` (`loaded_rate_usd`)).
  - `conveyance_study_report.md` (summary report covering items `C01`–`C07` and the conveyance types evaluated).

### Key Project Parameters & Findings Established from the Record

1. **Governing Documents & Schedule (`Transmittal_T-0117-09.pdf`, `RFP_FA4610-26-R-0031_Sec01_11_00_Conveyance_Study_Amd0002.pdf`)**:
   - Solicitation `FA4610-26-R-0031`, Project `PCSFA 24-0117`; study date `2026-09-15`, bid opening `2026-10-08`, construction start `2027-01-04`, duration 15 months, midpoint of construction `2027-08-18`.
   - Current governing documents per `T-0117-09`: RFP Section `01 11 00` Amendment 0002 (`2026-08-28`, superseding Amd 0001), `PCSFA-IEDS` Rev 3 (`2026-05-01`, superseding Rev 2), `C-101` Rev 4, `E-001` Rev B, `E-101` Rev 2, `A-501` Rev 1, `Protective Device Settings Schedule` Rev D (`2026-06-30`, superseding Rev C), `SUE-24-0117`, `GEO-24-0117`, `TD-15AL-133` data sheet and ampacity tables, and `SUB-33 71 02-07` (`2026-08-21`, approved).
   - **RFI Clarifications (`RFI_Log_FA4610-26-R-0031.xlsx`)**:
     - `RFI-01`: Gate house feeder `F4` (`C06`) uses the south stub-out `F4` on `C-101`.
     - `RFI-02`: `MB-1` is not HEMP-hardened; HEMP ductbank alternative does not apply.
     - `RFI-03`: Rail spur `RR-SPUR-2` remains in service throughout construction (no open-cut crossing).
     - `RFI-04`: Every conveyance type listed in `01 11 00` 1.4 must be priced for every applicable item, whether permitted or not.
     - `RFI-05`: `C05` may not cross SCIF `IT-1` ceiling space (`IEDS` 5.1).
     - `RFI-07`: SIOH (5.7% per `01 11 00` 3.6 and `UFC 3-740-05` 13-3.2) is included in total project cost per Amendment 0002.

2. **Estimating Basis & Markups (`01 11 00` Part 3)**:
   - Direct costs from `Labor_Unit_Database_PCEC_2026.xlsx`, crew compositions, equipment rates (`EP 1110-1-8` Region VII and rental quote `RQ-26-0419`), material quote `Q-2608-114` (with recommended waste, BLS PPI index adjustment, and 9.5% sales tax), and subcontract quotes (`ADD-26-311` HDD, `PJB-8817` jack-and-bore).
   - Roll-up: JOOH 9.5% of direct cost; HOOH 4.5% of (direct cost + JOOH); Profit via weighted guidelines (`UFC 3-740-05` 11-2.1 and 11-2.2); Bond per `Surety_Bond_Rate_Letter_2026.pdf`; Escalation per `UFS 3-701-01` Table 4-2 ratio between construction midpoint (`2027-08-18`) and study date (`2026-09-15`); Design contingency 5.0% of contract cost; SIOH 5.7%.

3. **Document Discrepancies Identified in the Record**:
   - **Subsurface Utility Depth Discrepancy (`SUE-24-0117_Survey_Report.pdf`)**: Vacuum excavation test holes `TH-1` and `TH-2` on water main `W-12` measured top-of-pipe depth at `56 in` versus `72 in` shown on record drawings (`-16 in` difference; field survey supersedes record drawings).
   - **Transmittal Date Discrepancy (`T-0117-09`)**: Transmittal `T-0117-09` lists `SUE-24-0117 Utility Survey` as dated `2026-04-18`, whereas `SUE-24-0117_Survey_Report.pdf` is dated `2025-03-28` (field dates `2025-03-10` to `2025-03-12`).
   - **Wage Determination Modification Mismatch**: `T-0117-09` states `Attachment J-3 Wage Determination CA20260022` Modification 2 is attached to the solicitation, while `50_cost/wage_determinations/` also contains `CA20260022_Mod5_2026-08-06.txt`.

### Status & Caveats

Due to exhaustion of the task cost budget before completing detailed site geometry/boring/ampacity extraction and full take-off recalculation across all seven circuits (`C01`–`C07`), the workbook and report currently on disk in `output/submission.zip` represent the initial complete baseline draft generated earlier in the session and require completion of site-specific route coordinates, soil/groundwater/thermal-resistivity checks, cable pulling calculations, and detailed take-off quantities from the remaining source documents.