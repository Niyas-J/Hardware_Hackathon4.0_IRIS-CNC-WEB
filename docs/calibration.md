# SHEETIQ Calibration & Measurement Mathematics Guide

All dimensions are in **millimetres (mm)**.
- **+X**: to the right.
- **+Y**: away from the operator.
- **Positive skew**: anticlockwise rotation.

## 1. Skew Calculation
Given bottom-left contact `yA` at `XA` and bottom-right contact `yB` at `XB`:
- `m = (yB - yA) / (XB - XA)`
- `skew_rad = atan(m)`
- `skew_deg = degrees(skew_rad)`

## 2. Workpiece Origin Calculation
Given left-edge contact `xL` at `YL`:
- `corner_x = (xL - m * (yA - YL) + m * m * XA) / (1 + m * m)`
- `corner_y = yA + m * (corner_x - XA)`

## 3. Thickness Calculation
Axis T has no automatic home switch. Manually position it near the top reference (`0` steps) before measuring:
- `thickness = (bed_steps - sheet_steps) * mm_per_step_T`
- Nominal initial estimate: `0.0153 mm / half-step` (`~65.3595 steps/mm`).

## 4. Three-Reading Rule
At every probing point, SHEETIQ takes **3 independent touches**, records all 3 values, computes the **median**, and checks **spread = max - min**. If spread exceeds `max_spread_mm` (default `0.15 mm`), the run is flagged **UNSTABLE** and fails safety verification.

## 5. Persistent Calibration File
Saved in `config/calibration.json`. In Stage 1, `calibration_status` remains `NOMINAL_UNCALIBRATED` until physical squared-sheet and caliper validation is performed in Stage 4.
