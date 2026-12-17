"""Physics and probing simulator for SHEETIQ Studio (Stage 1).

All outputs generated here are explicitly tagged SIMULATED and never presented
as physical STM32 measurements.
"""

from __future__ import annotations

import asyncio
import math
import random
from datetime import datetime, timezone
from typing import Any, Callable, Awaitable
from pydantic import BaseModel, Field

from .calibration import CalibrationConfig, load_calibration
from .config import IS_VERCEL
from .database import save_measurement_run, log_error
from .jobs import JobPreset
from .measurements import SheetMeasurementResult, compute_sheet_measurement
from .safety import (
    ErrorCode,
    HARDWARE_POWER_CUTOFF_NOTICE,
    MeasurementStage,
    OperatingMode,
    VerificationResult,
    evaluate_sheet_safety,
)


class SimulatedSheetParams(BaseModel):
    scenario_id: str = "aligned_mdf_pass"
    label: str = "Aligned 3mm MDF (PASS)"
    origin_x_mm: float = Field(28.0, ge=5.0, le=80.0)
    origin_y_mm: float = Field(24.0, ge=5.0, le=80.0)
    skew_deg: float = Field(0.08, ge=-10.0, le=10.0)
    thickness_mm: float = Field(3.02, ge=0.5, le=20.0)
    sheet_width_mm: float = Field(200.0, ge=50.0, le=230.0)
    sheet_height_mm: float = Field(150.0, ge=50.0, le=190.0)
    noise_mm: float = Field(0.015, ge=0.0, le=0.5)


SIMULATOR_SCENARIOS: dict[str, SimulatedSheetParams] = {
    "aligned_mdf_pass": SimulatedSheetParams(
        scenario_id="aligned_mdf_pass",
        label="Aligned 3mm MDF (PASS)",
        origin_x_mm=26.0,
        origin_y_mm=22.0,
        skew_deg=0.06,
        thickness_mm=3.02,
        noise_mm=0.015,
    ),
    "skewed_acrylic_pass": SimulatedSheetParams(
        scenario_id="skewed_acrylic_pass",
        label="Skewed 3mm Acrylic +1.35 deg (PASS)",
        origin_x_mm=31.5,
        origin_y_mm=25.0,
        skew_deg=1.35,
        thickness_mm=2.97,
        noise_mm=0.018,
    ),
    "excessive_skew_fail": SimulatedSheetParams(
        scenario_id="excessive_skew_fail",
        label="Excessive Skew -3.40 deg (FAIL)",
        origin_x_mm=34.0,
        origin_y_mm=27.0,
        skew_deg=-3.40,
        thickness_mm=3.05,
        noise_mm=0.02,
    ),
    "wrong_thickness_fail": SimulatedSheetParams(
        scenario_id="wrong_thickness_fail",
        label="Thin Sheet 1.45 mm (<2mm Safe Limit, FAIL)",
        origin_x_mm=27.0,
        origin_y_mm=23.0,
        skew_deg=0.25,
        thickness_mm=1.45,
        noise_mm=0.015,
    ),
    "unstable_probe_fail": SimulatedSheetParams(
        scenario_id="unstable_probe_fail",
        label="Unstable Probe Chatter (High Spread, FAIL)",
        origin_x_mm=28.0,
        origin_y_mm=24.0,
        skew_deg=0.45,
        thickness_mm=3.01,
        noise_mm=0.22,
    ),
}


class ProbePositions(BaseModel):
    A_y_mm: float = 0.0
    B_y_mm: float = 0.0
    L_x_mm: float = 0.0
    T_z_mm: float = 25.0
    active_axis: str | None = None


class MachineSnapshot(BaseModel):
    mode: OperatingMode = OperatingMode.SIMULATED
    data_source: str = "SIMULATION"
    is_simulated: bool = True
    stage: MeasurementStage = MeasurementStage.IDLE
    stage_index: int = 0
    total_stages: int = 7
    progress_percent: int = 0
    running: bool = False
    emergency_stop_active: bool = False
    status_message: str = "Simulator ready. Select a scenario and preset to run probing."
    error_code: str | None = None
    active_scenario: SimulatedSheetParams = Field(default_factory=lambda: SIMULATOR_SCENARIOS["aligned_mdf_pass"])
    active_preset_id: int | None = None
    active_preset_name: str = "MDF 3mm Standard"
    probes: ProbePositions = Field(default_factory=ProbePositions)
    measurement: SheetMeasurementResult | None = None
    verification: VerificationResult | None = None
    last_run_id: int | None = None
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    safety_notice: str = HARDWARE_POWER_CUTOFF_NOTICE


def compute_simulated_probe_readings(
    params: SimulatedSheetParams,
    calib: CalibrationConfig,
    rng: random.Random | None = None,
) -> tuple[list[float], list[float], list[float], list[float], float, float, float]:
    """Generate realistic 3-reading probe arrays from ground-truth sheet geometry."""
    gen = rng or random.Random()
    xa = calib.probe_geometry.XA_mm
    xb = calib.probe_geometry.XB_mm
    yl = calib.probe_geometry.YL_mm
    m = math.tan(math.radians(params.skew_deg))

    # True contact positions along bottom and left sheet edges
    y_a_true = params.origin_y_mm + m * (xa - params.origin_x_mm)
    y_b_true = params.origin_y_mm + m * (xb - params.origin_x_mm)
    x_l_true = params.origin_x_mm - m * (yl - params.origin_y_mm)

    mm_per_step_t = (1.0 / calib.steps_per_mm.T) * calib.thickness_calibration_factor
    bed_steps = calib.probe_offsets.T_bed_steps
    sheet_steps_true = bed_steps - (params.thickness_mm / mm_per_step_t)

    def jitter_3(center: float, scale: float, force_unstable: bool = False) -> list[float]:
        if force_unstable:
            return [round(center - scale, 4), round(center, 4), round(center + scale * 1.15, 4)]
        return [
            round(center + gen.uniform(-scale, scale), 4),
            round(center + gen.uniform(-scale * 0.5, scale * 0.5), 4),
            round(center + gen.uniform(-scale, scale), 4),
        ]

    unstable_mode = params.noise_mm > 0.10
    y_a_readings = jitter_3(y_a_true, min(params.noise_mm, 0.04))
    y_b_readings = jitter_3(y_b_true, params.noise_mm, force_unstable=unstable_mode)
    x_l_readings = jitter_3(x_l_true, min(params.noise_mm, 0.04))

    thickness_readings_mm = jitter_3(params.thickness_mm, min(params.noise_mm, 0.03))
    sheet_steps_readings = [
        round(bed_steps - (t_mm / mm_per_step_t), 2) for t_mm in thickness_readings_mm
    ]
    return (
        y_a_readings,
        y_b_readings,
        x_l_readings,
        sheet_steps_readings,
        y_a_true,
        y_b_true,
        x_l_true,
    )


class SheetSimulator:
    """Async state machine simulating sequential 4-axis probing & safety interlocks."""

    def __init__(self) -> None:
        self._snapshot = MachineSnapshot()
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()
        self._broadcast_cb: Callable[[dict[str, Any]], Awaitable[None]] | None = None

    def set_broadcaster(self, cb: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
        self._broadcast_cb = cb

    def get_snapshot(self) -> MachineSnapshot:
        return self._snapshot

    async def _emit(self) -> None:
        self._snapshot.updated_at = datetime.now(timezone.utc).isoformat()
        if self._broadcast_cb is not None:
            await self._broadcast_cb(
                {"type": "state", "payload": self._snapshot.model_dump(mode="json")}
            )

    def evaluate_instant(
        self,
        *,
        params: SimulatedSheetParams,
        preset: JobPreset,
        calib: CalibrationConfig | None = None,
        rng: random.Random | None = None,
        persist: bool = True,
        repeatability_batch_id: str | None = None,
    ) -> tuple[SheetMeasurementResult, VerificationResult, int | None]:
        """Execute a synchronous simulated measurement calculation (used by tests & repeatability)."""
        cal = calib or load_calibration()
        y_a, y_b, x_l, sheet_steps, _, _, _ = compute_simulated_probe_readings(params, cal, rng=rng)
        meas = compute_sheet_measurement(
            y_a_readings_mm=y_a,
            y_b_readings_mm=y_b,
            x_l_readings_mm=x_l,
            sheet_steps_readings_t=sheet_steps,
            xa_mm=cal.probe_geometry.XA_mm,
            xb_mm=cal.probe_geometry.XB_mm,
            yl_mm=cal.probe_geometry.YL_mm,
            bed_steps_t=cal.probe_offsets.T_bed_steps,
            steps_per_mm_t=cal.steps_per_mm.T,
            thickness_calibration_factor=cal.thickness_calibration_factor,
            max_spread_mm=cal.max_spread_mm,
        )
        ver = evaluate_sheet_safety(
            thickness_mm=meas.thickness_mm,
            skew_deg=meas.skew_deg,
            expected_thickness_mm=preset.expected_thickness_mm,
            thickness_tolerance_mm=preset.thickness_tolerance_mm,
            max_skew_deg=preset.max_skew_deg,
            has_unstable_readings=meas.has_unstable_readings,
            unstable_axes=meas.unstable_axes,
            emergency_stopped=False,
        )
        run_id = None
        if persist:
            run_id = save_measurement_run(
                mode=OperatingMode.SIMULATED.value,
                scenario_name=params.label,
                preset_id=preset.id,
                preset_name=preset.name,
                material_name=preset.material_name,
                thickness_mm=meas.thickness_mm,
                skew_deg=meas.skew_deg,
                origin_x_mm=meas.origin_x_mm,
                origin_y_mm=meas.origin_y_mm,
                status=ver.status,
                failure_reasons=ver.failure_reasons,
                details={
                    "data_source": "SIMULATION",
                    "measurement": meas.model_dump(mode="json"),
                    "verification": ver.model_dump(mode="json"),
                    "scenario": params.model_dump(mode="json"),
                },
                repeatability_batch_id=repeatability_batch_id,
            )
        return meas, ver, run_id

    async def start_run(
        self,
        *,
        params: SimulatedSheetParams,
        preset: JobPreset,
        step_delay_s: float = 0.35,
    ) -> MachineSnapshot:
        """Start an animated simulated probing cycle through all 7 stages."""
        if self._snapshot.emergency_stop_active:
            raise RuntimeError(
                "Emergency STOP is active. Clear/reset Emergency STOP explicitly before starting."
            )
        if self._snapshot.running:
            raise RuntimeError("A simulated measurement is already running.")

        self._stop_event.clear()
        self._snapshot.active_scenario = params
        self._snapshot.active_preset_id = preset.id
        self._snapshot.active_preset_name = preset.name
        self._snapshot.error_code = None

        if IS_VERCEL:
            # Serverless run executes deterministically within the single HTTP request
            meas, ver, run_id = self.evaluate_instant(
                params=params,
                preset=preset,
                persist=True,
            )
            self._snapshot.running = False
            self._snapshot.stage = MeasurementStage.COMPLETE
            self._snapshot.stage_index = 7
            self._snapshot.progress_percent = 100
            self._snapshot.probes = ProbePositions(
                A_y_mm=round(meas.yA_stats.median, 2),
                B_y_mm=round(meas.yB_stats.median, 2),
                L_x_mm=round(meas.xL_stats.median, 2),
                T_z_mm=25.0,
                active_axis=None,
            )
            self._snapshot.measurement = meas
            self._snapshot.verification = ver
            self._snapshot.last_run_id = run_id
            self._snapshot.status_message = f"SIMULATED COMPLETE: {ver.status} — {ver.summary}"
            self._snapshot.updated_at = datetime.now(timezone.utc).isoformat()
            return self._snapshot

        self._snapshot.running = True
        self._snapshot.measurement = None
        self._snapshot.verification = None
        self._snapshot.last_run_id = None
        self._snapshot.stage = MeasurementStage.HOMING
        self._snapshot.stage_index = 1
        self._snapshot.progress_percent = 10
        self._snapshot.status_message = "SIMULATED: Homing axes A -> B -> L sequentially..."
        await self._emit()

        self._task = asyncio.create_task(self._run_sequence(params, preset, step_delay_s))
        return self._snapshot

    async def _sleep_or_stop(self, duration: float) -> bool:
        """Sleep for duration unless emergency stop event fires. Returns True if stopped."""
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=duration)
            return True
        except asyncio.TimeoutError:
            return False

    async def _run_sequence(
        self,
        params: SimulatedSheetParams,
        preset: JobPreset,
        step_delay_s: float,
    ) -> None:
        cal = load_calibration()
        try:
            # Stage 1: Homing A -> B -> L sequentially
            for axis_label, attr, home_val in [
                ("A", "A_y_mm", 0.0),
                ("B", "B_y_mm", 0.0),
                ("L", "L_x_mm", 0.0),
            ]:
                if self._stop_event.is_set():
                    return
                self._snapshot.probes.active_axis = axis_label
                setattr(self._snapshot.probes, attr, home_val)
                self._snapshot.status_message = (
                    f"SIMULATED: Homing axis {axis_label} (shared HOME switch check & retract)..."
                )
                await self._emit()
                if await self._sleep_or_stop(step_delay_s):
                    return

            y_a, y_b, x_l, sheet_steps, y_a_true, y_b_true, x_l_true = compute_simulated_probe_readings(
                params, cal
            )

            # Stage 2: Probe A
            self._snapshot.stage = MeasurementStage.PROBE_A
            self._snapshot.stage_index = 2
            self._snapshot.progress_percent = 28
            self._snapshot.probes.active_axis = "A"
            self._snapshot.probes.A_y_mm = round(y_a_true * 0.5, 2)
            self._snapshot.status_message = "SIMULATED: Probing bottom-left edge (Axis A, 3 readings)..."
            await self._emit()
            if await self._sleep_or_stop(step_delay_s):
                return
            self._snapshot.probes.A_y_mm = round(y_a_true, 2)
            await self._emit()
            if await self._sleep_or_stop(step_delay_s * 0.6):
                return

            # Stage 3: Probe B
            self._snapshot.stage = MeasurementStage.PROBE_B
            self._snapshot.stage_index = 3
            self._snapshot.progress_percent = 45
            self._snapshot.probes.active_axis = "B"
            self._snapshot.probes.B_y_mm = round(y_b_true * 0.5, 2)
            self._snapshot.status_message = "SIMULATED: Probing bottom-right edge (Axis B, 3 readings)..."
            await self._emit()
            if await self._sleep_or_stop(step_delay_s):
                return
            self._snapshot.probes.B_y_mm = round(y_b_true, 2)
            await self._emit()
            if await self._sleep_or_stop(step_delay_s * 0.6):
                return

            # Stage 4: Probe L
            self._snapshot.stage = MeasurementStage.PROBE_L
            self._snapshot.stage_index = 4
            self._snapshot.progress_percent = 62
            self._snapshot.probes.active_axis = "L"
            self._snapshot.probes.L_x_mm = round(x_l_true * 0.5, 2)
            self._snapshot.status_message = "SIMULATED: Probing left edge (Axis L, 3 readings)..."
            await self._emit()
            if await self._sleep_or_stop(step_delay_s):
                return
            self._snapshot.probes.L_x_mm = round(x_l_true, 2)
            await self._emit()
            if await self._sleep_or_stop(step_delay_s * 0.6):
                return

            # Stage 5: Thickness Measurement (Axis T)
            self._snapshot.stage = MeasurementStage.THICKNESS
            self._snapshot.stage_index = 5
            self._snapshot.progress_percent = 78
            self._snapshot.probes.active_axis = "T"
            self._snapshot.probes.T_z_mm = round(params.thickness_mm, 2)
            self._snapshot.status_message = (
                "SIMULATED: Measuring thickness with Axis T (returning to top reference after touch)..."
            )
            await self._emit()
            if await self._sleep_or_stop(step_delay_s):
                return
            self._snapshot.probes.T_z_mm = 25.0

            # Stage 6: Verification
            self._snapshot.stage = MeasurementStage.VERIFICATION
            self._snapshot.stage_index = 6
            self._snapshot.progress_percent = 90
            self._snapshot.probes.active_axis = None
            self._snapshot.status_message = f"SIMULATED: Verifying geometry against preset '{preset.name}'..."
            await self._emit()
            if await self._sleep_or_stop(step_delay_s * 0.6):
                return

            meas = compute_sheet_measurement(
                y_a_readings_mm=y_a,
                y_b_readings_mm=y_b,
                x_l_readings_mm=x_l,
                sheet_steps_readings_t=sheet_steps,
                xa_mm=cal.probe_geometry.XA_mm,
                xb_mm=cal.probe_geometry.XB_mm,
                yl_mm=cal.probe_geometry.YL_mm,
                bed_steps_t=cal.probe_offsets.T_bed_steps,
                steps_per_mm_t=cal.steps_per_mm.T,
                thickness_calibration_factor=cal.thickness_calibration_factor,
                max_spread_mm=cal.max_spread_mm,
            )
            ver = evaluate_sheet_safety(
                thickness_mm=meas.thickness_mm,
                skew_deg=meas.skew_deg,
                expected_thickness_mm=preset.expected_thickness_mm,
                thickness_tolerance_mm=preset.thickness_tolerance_mm,
                max_skew_deg=preset.max_skew_deg,
                has_unstable_readings=meas.has_unstable_readings,
                unstable_axes=meas.unstable_axes,
                emergency_stopped=False,
            )
            run_id = save_measurement_run(
                mode=OperatingMode.SIMULATED.value,
                scenario_name=params.label,
                preset_id=preset.id,
                preset_name=preset.name,
                material_name=preset.material_name,
                thickness_mm=meas.thickness_mm,
                skew_deg=meas.skew_deg,
                origin_x_mm=meas.origin_x_mm,
                origin_y_mm=meas.origin_y_mm,
                status=ver.status,
                failure_reasons=ver.failure_reasons,
                details={
                    "data_source": "SIMULATION",
                    "measurement": meas.model_dump(mode="json"),
                    "verification": ver.model_dump(mode="json"),
                    "scenario": params.model_dump(mode="json"),
                },
            )

            # Stage 7: Final Result
            self._snapshot.stage = MeasurementStage.COMPLETE
            self._snapshot.stage_index = 7
            self._snapshot.progress_percent = 100
            self._snapshot.running = False
            self._snapshot.measurement = meas
            self._snapshot.verification = ver
            self._snapshot.last_run_id = run_id
            self._snapshot.status_message = f"SIMULATED COMPLETE: {ver.status} — {ver.summary}"
            await self._emit()
        except asyncio.CancelledError:
            pass

    async def emergency_stop(self) -> MachineSnapshot:
        """Immediately halt any active motion and lock the system in EMERGENCY_STOP."""
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
        self._snapshot.running = False
        self._snapshot.emergency_stop_active = True
        self._snapshot.stage = MeasurementStage.STOPPED
        self._snapshot.probes.active_axis = None
        self._snapshot.error_code = ErrorCode.EMERGENCY_STOP.value
        self._snapshot.status_message = (
            "EMERGENCY STOP TRIGGERED: Motion halted. Explicit manual reset required before resuming."
        )
        if self._snapshot.measurement is not None:
            self._snapshot.verification = evaluate_sheet_safety(
                thickness_mm=self._snapshot.measurement.thickness_mm,
                skew_deg=self._snapshot.measurement.skew_deg,
                expected_thickness_mm=3.0,
                thickness_tolerance_mm=0.3,
                max_skew_deg=2.5,
                has_unstable_readings=self._snapshot.measurement.has_unstable_readings,
                unstable_axes=self._snapshot.measurement.unstable_axes,
                emergency_stopped=True,
            )
        log_error(
            mode=OperatingMode.SIMULATED.value,
            stage=self._snapshot.stage.value,
            error_code=ErrorCode.EMERGENCY_STOP.value,
            message=self._snapshot.status_message,
        )
        await self._emit()
        return self._snapshot

    async def clear_emergency_stop(self) -> MachineSnapshot:
        """Explicitly clear Emergency STOP latch (never called automatically)."""
        self._stop_event.clear()
        self._snapshot.emergency_stop_active = False
        self._snapshot.error_code = None
        self._snapshot.stage = MeasurementStage.IDLE
        self._snapshot.stage_index = 0
        self._snapshot.progress_percent = 0
        self._snapshot.probes = ProbePositions()
        self._snapshot.status_message = "Emergency STOP cleared manually. System idle in SIMULATED mode."
        await self._emit()
        return self._snapshot

    async def stop_and_reset_for_live_mode(self) -> MachineSnapshot:
        """Stop simulator engine and clear active simulated session data when entering LIVE HARDWARE mode."""
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
        self._snapshot.running = False
        self._snapshot.stage = MeasurementStage.IDLE
        self._snapshot.stage_index = 0
        self._snapshot.progress_percent = 0
        self._snapshot.measurement = None
        self._snapshot.verification = None
        self._snapshot.probes = ProbePositions()
        self._snapshot.status_message = "Simulation engine stopped. Live Hardware mode active."
        await self._emit()
        return self._snapshot
