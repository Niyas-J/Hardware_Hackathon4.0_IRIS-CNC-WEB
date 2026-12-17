# SHEETIQ Studio — Stage 1 Simulator & Dashboard Guide

## Stage 1 Scope
Stage 1 provides a complete offline simulator, measurement math engine, SQLite persistence, G-code preview/compensation foundation, repeatability testing, and dark industrial dashboard **without STM32 firmware**.

## Quick Verification Flow
1. Launch with `scripts\start.bat` (or start backend & frontend manually).
2. Confirm the top bar shows **SIMULATED** and **STM32: NOT CONNECTED (STAGE 1)**.
3. On **Dashboard**:
   - Select **MDF 3mm Standard** and scenario **Aligned 3mm MDF (PASS)** -> Click **Start Simulated Probing Cycle** -> Watch the 7 stages animate and verify **PASS**.
   - Select **Skewed 3mm Acrylic +1.35 deg (PASS)** -> Toggle **Angle Exaggeration** on the top-view bed visualizer.
   - Select **Thin Sheet 1.45 mm (<2mm Safe Limit, FAIL)** -> Verify **FAIL** with clear failure reasons.
   - Start a run and click the red **STOP** button mid-run -> Confirm **EMERGENCY STOP LATCHED**, then click **Reset Emergency STOP**.
4. Open **G-Code Workbench** -> Parse sample G-code -> Inspect before/after preview -> Verify export is **blocked** after a FAIL run and **enabled** (after confirmation checkbox) on a PASS run.
5. Open **Repeatability** -> Run 10 simulated cycles -> Inspect Mean, Stdev, Range, and variation charts.
6. Open **History & Reports** -> Search/filter runs, click **Export CSV**, and test **Print Report**.
