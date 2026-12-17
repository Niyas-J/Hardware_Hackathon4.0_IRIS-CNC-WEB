"""Unit tests for SHEETIQ Stage 1 simulator scenarios and safety interlocks."""

import asyncio
import random

from app.calibration import CalibrationConfig
from app.config import DEFAULT_CALIBRATION
from app.jobs import JobPreset
from app.safety import MeasurementStage
from app.simulator import SIMULATOR_SCENARIOS, SheetSimulator


def _mdf_preset() -> JobPreset:
    return JobPreset(
        id=1,
        name="MDF 3mm Standard",
        material_name="MDF",
        expected_thickness_mm=3.0,
        thickness_tolerance_mm=0.3,
        max_skew_deg=2.5,
        workpiece_width_mm=200.0,
        workpiece_height_mm=150.0,
        notes="",
        is_default=True,
    )


def test_simulator_aligned_pass():
    sim = SheetSimulator()
    cal = CalibrationConfig.model_validate(DEFAULT_CALIBRATION)
    meas, ver, _ = sim.evaluate_instant(
        params=SIMULATOR_SCENARIOS["aligned_mdf_pass"],
        preset=_mdf_preset(),
        calib=cal,
        rng=random.Random(42),
        persist=False,
    )
    assert ver.status == "PASS"
    assert ver.export_allowed is True
    assert abs(meas.skew_deg) < 0.2


def test_simulator_skewed_pass():
    sim = SheetSimulator()
    cal = CalibrationConfig.model_validate(DEFAULT_CALIBRATION)
    meas, ver, _ = sim.evaluate_instant(
        params=SIMULATOR_SCENARIOS["skewed_acrylic_pass"],
        preset=_mdf_preset(),
        calib=cal,
        rng=random.Random(42),
        persist=False,
    )
    assert ver.status == "PASS"
    assert 1.1 < meas.skew_deg < 1.6


def test_simulator_excessive_skew_fail():
    sim = SheetSimulator()
    cal = CalibrationConfig.model_validate(DEFAULT_CALIBRATION)
    _, ver, _ = sim.evaluate_instant(
        params=SIMULATOR_SCENARIOS["excessive_skew_fail"],
        preset=_mdf_preset(),
        calib=cal,
        rng=random.Random(42),
        persist=False,
    )
    assert ver.status == "FAIL"
    assert ver.export_allowed is False
    assert any("Skew" in r for r in ver.failure_reasons)


def test_simulator_wrong_thickness_fail():
    sim = SheetSimulator()
    cal = CalibrationConfig.model_validate(DEFAULT_CALIBRATION)
    _, ver, _ = sim.evaluate_instant(
        params=SIMULATOR_SCENARIOS["wrong_thickness_fail"],
        preset=_mdf_preset(),
        calib=cal,
        rng=random.Random(42),
        persist=False,
    )
    assert ver.status == "FAIL"
    assert ver.export_allowed is False
    assert any("minimum safe thickness" in r.lower() for r in ver.failure_reasons)


def test_simulator_unstable_readings_fail():
    sim = SheetSimulator()
    cal = CalibrationConfig.model_validate(DEFAULT_CALIBRATION)
    meas, ver, _ = sim.evaluate_instant(
        params=SIMULATOR_SCENARIOS["unstable_probe_fail"],
        preset=_mdf_preset(),
        calib=cal,
        rng=random.Random(42),
        persist=False,
    )
    assert meas.has_unstable_readings is True
    assert "B" in meas.unstable_axes
    assert ver.status == "FAIL"


def test_simulator_emergency_stop_halts_and_requires_clear():
    async def _run():
        sim = SheetSimulator()
        await sim.start_run(
            params=SIMULATOR_SCENARIOS["aligned_mdf_pass"],
            preset=_mdf_preset(),
            step_delay_s=0.25,
        )
        await asyncio.sleep(0.05)
        stopped = await sim.emergency_stop()
        assert stopped.emergency_stop_active is True
        assert stopped.stage == MeasurementStage.STOPPED
        assert stopped.running is False

        # Cannot restart until cleared
        raised = False
        try:
            await sim.start_run(
                params=SIMULATOR_SCENARIOS["aligned_mdf_pass"],
                preset=_mdf_preset(),
                step_delay_s=0.05,
            )
        except RuntimeError:
            raised = True
        assert raised is True

        cleared = await sim.clear_emergency_stop()
        assert cleared.emergency_stop_active is False
        assert cleared.stage == MeasurementStage.IDLE

    asyncio.run(_run())
