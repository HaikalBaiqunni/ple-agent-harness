### Summary of Work Performed & Delivered

#### 1. Deliverable Created
- **File path:** `/filesystem/Commissioning/Municipal/Municipal_Witness_Test_Package.docx` (and `/tmp/ple/Municipal_Witness_Test_Package.docx`), generated via `/tmp/ple/build_package.py`.
- **Note on completeness & pending external actions:** The cost budget was exhausted before the document could be rebuilt with the full site-by-site determinations, uploaded to the Nextcloud document store (`/DER_Program/Commissioning/Municipal/Municipal_Witness_Test_Package.docx`), or used to log scheduling items and close Work Package `#45` (`Process the municipal witness-test waiver batch`) in OpenProject. The file currently on disk is the initial draft created early in the session and does not yet reflect the full verified checklist and CEL comparison.

---

#### 2. Key Governing Records & Findings Verified Before Budget Exhaustion

1. **Batch Scope as of 07/14/2025:**
   - **OpenProject WP#45** (`Process the municipal witness-test waiver batch`) establishes that six municipal arrays submitted commissioning checklists pre-marked as waiver eligible, and that **Tresbay Community Center** (`Checklist_Tresbay_Community_Center.pdf`) **withdrew its request on 07/09/2025 and is out of this batch**.
   - The five remaining municipal arrays in scope are:
     1. `Checklist_Cravenwood_High.pdf` (Doc no. `COMM-CK-CRV-HS-01`, Rev 0, 06/18/2025 — Cravenwood High School Array)
     2. `Checklist_Darnwick_Elementary.pdf` (Darnwick Elementary School Array)
     3. `Checklist_Holcott_Library.pdf` (Doc no. `CX-HOL-LIB-01`, Rev 0 — Holcott Library Array, field engineer sign-off 06/17/2025)
     4. `Checklist_Lockmere_Middle.pdf` (Doc no. `COMM-LKM-MS-2025-06`, 06/18/2025 — Lockmere Middle School Array, Application `PXA-2024-0793`, 720 kW, Feeder `ALN-152`, 4 × Torvane Electric `TE-180K`, FW `4.11.02 (SB-profile)`)
     5. `Checklist_Marden_Falls_WRF.pdf` (Marden Falls Water Reclamation Facility)

2. **Governing Procedure & CEL Rules (`ENG-PRC-014 Rev 3`, `DER Witness Test & Waiver Procedure`, 04/30/2025):**
   - **§3 (Waiver Eligibility Rule):** Witness-test waivers apply **only** to equipment listed in the body of the **current** edition of the Certified Equipment List (`CEL-2025-Q2`, published 04/30/2025, which supersedes `CEL-2024-Q4` published 10/31/2024) at the waiver date. Models listed solely on a superseded CEL edition (`CEL-2024-Q4`), or referenced only in front-matter footnotes/historical annotations, do **not** confer waiver eligibility and require an on-site witness test prior to PTO.
   - **§4.1:** Waiver disposition remains at the discretion of **Standards Engineering** (`Evan Solberg`); a positive §4.1 check only yields a `"waiver eligible"` checklist determination forwarded to Standards Engineering.
   - **§4.2 (On-Site Witness Test Scope & Roles):** Where a witness test is required, testing is performed per **IEEE 1547.1** and must include, at minimum, the **protective-function trip tests**, **anti-islanding test**, and **ride-through verifications** specified in **DIS-01 Rev 4 §6**. The **customer or commissioning agent** supplies the test plan, calibrated instrumentation, and qualified personnel to operate the equipment; the **Alleniom Utilities witness engineer** observes, records, and dispositions the test per §4.3. Witness testing cannot be deferred post-PTO, and conditional PTO is prohibited.
   - **§4.3 (Required Record Prior to PTO):** The facility commissioning record must include the completed checklist (with CEL edition and row references), either (a) a signed witness-test record/disposition (with instrument IDs, measured values, and pass/fail per test point) or (b) a signed Standards Engineering waiver disposition, plus manufacturer certificate of conformance / factory test report and scheduling correspondence.

3. **SOC Release / Permission to Operate Prerequisite (`TCS-02 §5`):**
   - Under **TCS-02 §5**, facilities `≥ 500 kW` require a utility-owned RTU and **live SCADA telemetry** to the System Operations Center (confirmed by the SOC Shift Supervisor) as a mandatory condition of PTO. For example, on `Checklist_Holcott_Library.pdf` (`CX-HOL-LIB-01`), Section E items E-1, E-2, and E-4 are marked **Pending** (`RTU allocation pending - equipment not allocated`), blocking SOC release for PTO regardless of witness-test disposition.

4. **Remaining Unfinished Verification:**
   - The full CEL-2025-Q2 vs. CEL-2024-Q4 inverter-by-inverter comparison for all five in-scope checklists (captured in `/tmp/ple/verified_dump.txt` and `/tmp/ple/out/30.txt`), the final updated `.docx` build and Nextcloud upload, and the OpenProject WP#45 scheduling items/closure remain incomplete due to budget exhaustion.