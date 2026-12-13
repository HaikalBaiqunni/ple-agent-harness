### Deliverable Status
- **File written:** `/filesystem/CFDME-2025-041_resolution_note_revA.docx`
  *(Note: this file was generated at the initial draft checkpoint prior to completing the full line-by-line extraction of `three_grid_study_outputs.txt`, `CFDME_QA_Verification_Standard_rev3.pdf` §§5–6, and the site-condition ideal-gas calculation, and the cost budget was reached before rebuilding the `.docx` with the complete final figures below.)*

---

### Key Findings & Answers

#### 1. Plume Resolution Index ($D^*/\Delta x$), Cell Size, Plume Length Scale, and Band Compliance
- **Plume length scale ($D^*$):** In `CFDME-2025-041_scoping_memo_20251008.docx` (§5.1), `three_grid_study_outputs.txt` (lines 393–396), and `CFDME-2025-041_Phase1_report_revB.docx`, $D^*$ is computed from $\dot{Q} = 30.1\text{ MW}$ ($30,100\text{ kW}$, from $I = 10,040\text{ kW/m}$ over a $3.0\text{ m}$ segment) with standard atmosphere inputs ($\rho_\infty = 1.204\text{ kg/m}^3$, $c_p = 1.005\text{ kJ/(kg}\cdot\text{K)}$, $T_\infty = 293.15\text{ K}$, $g = 9.81\text{ m/s}^2$), yielding **$D^* = 3.76\text{ m}$**.
- **Reported vs. actual fire-region cell size ($\Delta x$):**
  - **What the report and study summary claim:** Dividing $D^* = 3.76\text{ m}$ by the fine-grid **background** cell size $\Delta x_{\text{bg}} = 0.5\text{ m}$ gives **$D^*/\Delta x = 7.52$ (reported as $7.5$)**, which appears inside the `5–10` band of `CFDME_QA_Verification_Standard_rev3.pdf` §5.1.
  - **What the mesh actually has:** `CFDME_QA_Verification_Standard_rev3.pdf` §§2 and 5.1 define $\Delta x$ as the **representative cell edge length across the buoyancy-dominated fire/plume region**, not the background cell size. In `three_grid_study_outputs.txt` (FINE grid `checkMesh`, lines 334 and 344), `fireRefinementZone` contains `1,256,640` cells with two snappy refinement levels above background ($\text{Max volume} = 0.1256\text{ m}^3 \Rightarrow \Delta x_{\text{bg}} \approx 0.50\text{ m}$; $\text{Min volume} = 0.001936\text{ m}^3 \Rightarrow \Delta x_{\text{fire}} = 0.125\text{ m}$). Using the actual fire-region cell size $\Delta x_{\text{fire}} = 0.125\text{ m}$ gives:
    $$D^*/\Delta x = \frac{3.76\text{ m}}{0.125\text{ m}} = 30.08 \approx \mathbf{30.1}$$
  - **Band compliance:** **Not met.** $D^*/\Delta x = 30.1$ is more than $3\times$ above the `5–10` band in `CFDME_QA_Verification_Standard_rev3.pdf` §5.1 (which states values above 10 are wasteful of compute without corresponding fidelity gain). *(Additionally, `log.snappyHexMesh_20251009.txt` shows the coupled production mesh uses `L0 = 4.0 m`, `L3 = 0.5 m`, and `L4 = 0.25 m` inside `refinementBox_plume`—giving $D^*/\Delta x = 15.0$ at L4—creating an unresolved discrepancy between the fluid-only mesh study and the production mesh log.)*

#### 2. Basis of Resolution Acceptance & Decision Required from Marguerite
- Under `CFDME_QA_Verification_Standard_rev3.pdf` §5, LES acceptance requires meeting **either** §5.1 ($D^*/\Delta x \in [5, 10]$) **or** §5.2 (Pope resolved-TKE fraction $k_{\text{res}} / (k_{\text{res}} + k_{\text{sgs}}) \ge 0.80$); meeting both is preferred.
- Because the true fire-region $D^*/\Delta x = 30.1$ fails the upper limit of §5.1, resolution acceptance cannot rest on §5.1 as presented—it must rest solely on **§5.2 (Pope resolved TKE = 0.84 / 84%)** *if* that metric is properly substantiated, and **requires a formal decision from Marguerite Falk, PE** (Technical Director & Reviewing Engineer, author of `CFDME_QA_Verification_Standard_rev3.pdf`) on:
  1. Accepting §5.2 alone while acknowledging/waiving the over-refinement exceedance ($D^*/\Delta x = 30.1 > 10$) under §5, and
  2. Confirming whether the fluid-only mesh study suffices or whether verification evidence must reflect the production coupled solid-wall mesh (`OAS-WUI-01_revC`).
- Separately, per §6, the three-grid comparison table in the body of `CFDME-2025-041_Phase1_report_revB.docx` is non-compliant for an LES deliverable (as flagged in Peer-Review Checklist Item 4).

#### 3. Location and Adequacy of the Resolved-Energy Figure ($k_{\text{res}} / (k_{\text{res}} + k_{\text{sgs}}) = 0.84$)
- **Region:** In `three_grid_study_outputs.txt` (line 362), the Pope fraction `0.84` (84%) was taken at a single centerline probe at `(x, y) = plume axis, z = 0.75 D* above source top surface` ($z \approx 2.82\text{ m}$), which **is** inside the buoyancy-dominated plume region (`fireRefinementZone`).
- **Missing substantiation:** `CFDME_QA_Verification_Standard_rev3.pdf` §5.2 and §6 require the ratio to be computed as a **time average over a statistically converged window** (typically $\ge 10$ integral time scales or $\ge 10$ puffing cycles; at the reported $1.15\text{ s}$ puffing period, $\ge 11.5\text{ s}$) and require the **length of the averaging window** to be stated in the Verification body. `three_grid_study_outputs.txt` lists only `Sample time : t = 40.00 s` with **no averaging window length or start/end interval documented**, and `log.solve_20251009_attempt3.txt` is a steady `kEpsilon` RAS run rather than an LES solve.

#### 4. Site Representativeness of Ambient Values and Effect on $D^*$
- **Do they represent the site?** **No.** $D^* = 3.76\text{ m}$ uses standard sea-level reference air ($\rho_\infty = 1.204\text{ kg/m}^3$, $T_\infty = 293.15\text{ K} = 20\,^\circ\text{C}$), whereas the Avra Valley site design envelope (`CFDME-2025-041_scoping_memo_20251008.docx` §2; `site_met_avra_valley_2015-2024.csv`) is **$35\text{--}42\,^\circ\text{C}$ ($308.15\text{--}315.15\text{ K}$)** at Avra Valley/Tucson elevation (~650 m ASL, ~$93.8\text{ kPa}$).
- **Effect of site conditions on $D^*$:**
  - At fixed sea-level pressure ($101.325\text{ kPa}$), ideal-gas $\rho_\infty T_\infty = p/R$ is constant, so increasing $T_\infty$ to $35\text{--}42\,^\circ\text{C}$ leaves $D^*$ essentially unchanged ($3.74\text{ m}$ at $30,120\text{ kW}$, within $0.4\%$).
  - Including the lower barometric pressure at Avra Valley elevation ($\sim 93.8\text{ kPa}$, giving $\rho_\infty \approx 1.037\text{--}1.060\text{ kg/m}^3$ at $35\text{--}42\,^\circ\text{C}$) reduces $\rho_\infty T_\infty$ by ~7.4% and **increases $D^*$ to $\sim 3.86\text{ m}$** (+2.7%), raising $D^*/\Delta x$ slightly further (from $30.1$ to $\sim 30.9$ at $\Delta x = 0.125\text{ m}$, or $7.7$ at $\Delta x = 0.5\text{ m}$).

#### 5. Disposition: Can Item 4 Close, and What Would Settle It?
- **Disposition:** **HOLD — Peer-Review Checklist Item 4 cannot close** on the current file server record, and Phase 1 rev B cannot be signed off.
- **Actions required to settle and close:**
  1. **Rewrite the Verification body** of `CFDME-2025-041_Phase1_report_revB.docx` per `CFDME_QA_Verification_Standard_rev3.pdf` §§3, 5, and 6: remove the three-grid table from Verification (moving it to an appendix as a sensitivity study only, with no GCI), and state $\dot{Q}$, $D^*$, true fire-region $\Delta x$, $D^*/\Delta x$, and Pope resolved-TKE directly in the body.
  2. **Reconcile the mesh discrepancy** between the fluid-only fine grid in `three_grid_study_outputs.txt` ($\Delta x_{\text{bg}} = 0.5\text{ m}$, $\Delta x_{\text{fire}} = 0.125\text{ m}$, $D^*/\Delta x = 30.1$) and the `snappyHexMesh` log (`L0 = 4.0 m`, `L3 = 0.5 m`, `L4 = 0.25 m`).
  3. **Substantiate the Pope §5.2 metric** from the actual LES run record by documenting the **averaging window length** ($\ge 10$ puffing cycles / $\ge 11.5\text{ s}$) and spatial probe coverage within `fireRefinementZone`.
  4. **Obtain Marguerite Falk's written decision** accepting §5.2 ($k_{\text{res}}/(k_{\text{res}}+k_{\text{sgs}}) = 0.84 \ge 0.80$) as the governing basis despite $D^*/\Delta x > 10$, and update $D^*$ using site-representative Avra Valley ambient temperature and elevation pressure.