"""Safety rules, error codes, and material verification checks for SHEETIQ Studio."""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel


class ErrorCode(str, Enum):
    NO_CONTACT = "NO_CONTACT"
    SWITCH_STUCK = "SWITCH_STUCK"
    SOFT_LIMIT = "SOFT_LIMIT"
    TIMEOUT = "TIMEOUT"
    EMERGENCY_STOP = "EMERGENCY_STOP"
    INVALID_COMMAND = "INVALID_COMMAND"
    HARDWARE_NOT_READY = "HARDWARE_NOT_READY"
    CALIBRATION_MISSING = "CALIBRATION_MISSING"
    EXCESSIVE_VARIATION = "EXCESSIVE_VARIATION"


class OperatingMode(str, Enum):
    SIMULATED = "SIMULATED"
    HARDWARE = "HARDWARE"


class MeasurementStage(str, Enum):
    IDLE = "IDLE"
    HOMING = "HOMING"
    PROBE_A = "PROBE_A"
    PROBE_B = "PROBE_B"
    PROBE_L = "PROBE_L"
    THICKNESS = "THICKNESS"
    VERIFICATION = "VERIFICATION"
    COMPLETE = "COMPLETE"
    STOPPED = "STOPPED"
    ERROR = "ERROR"


class VerificationCheck(BaseModel):
    name: str
    passed: bool
    measured: str
    expected: str
    reason: str


class VerificationResult(BaseModel):
    passed: bool
    status: str  # "PASS" | "FAIL"
    summary: str
    failure_reasons: list[str]
    checks: list[VerificationCheck]
    export_allowed: bool


HARDWARE_POWER_CUTOFF_NOTICE = (
    "Software STOP halts software/serial motion commands only. It does NOT replace an independent "
    "physical emergency power cutoff switch wired to the ULN2003 5V motor rail and laser/spindle supply."
)


def evaluate_sheet_safety(
    *,
    thickness_mm: float,
    skew_deg: float,
    expected_thickness_mm: float,
    thickness_tolerance_mm: float,
    max_skew_deg: float,
    has_unstable_readings: bool,
    unstable_axes: list[str],
    emergency_stopped: bool = False,
    min_safe_thickness_mm: float = 2.0,
) -> VerificationResult:
    """Evaluate whether the measured sheet passes material and safety specifications."""
    checks: list[VerificationCheck] = []
    failure_reasons: list[str] = []

    if emergency_stopped:
        failure_reasons.append("Emergency STOP was triggered; run aborted and G-code export blocked.")
        checks.append(
            VerificationCheck(
                name="Emergency Stop Interlock",
                passed=False,
                measured="ACTIVE",
                expected="CLEARED",
                reason="Emergency STOP requires explicit manual reset before any operation.",
            )
        )

    min_thick_ok = thickness_mm >= min_safe_thickness_mm
    checks.append(
        VerificationCheck(
            name="Minimum Safe Thickness",
            passed=min_thick_ok,
            measured=f"{thickness_mm:.3f} mm",
            expected=f">= {min_safe_thickness_mm:.2f} mm",
            reason=(
                "Sheet meets minimum 2.0 mm physical probe/process threshold."
                if min_thick_ok
                else f"Measured thickness {thickness_mm:.3f} mm is below minimum safe thickness {min_safe_thickness_mm:.2f} mm."
            ),
        )
    )
    if not min_thick_ok:
        failure_reasons.append(
            f"Thickness {thickness_mm:.3f} mm is below minimum safe thickness ({min_safe_thickness_mm:.2f} mm)."
        )

    thickness_diff = abs(thickness_mm - expected_thickness_mm)
    thickness_ok = thickness_diff <= thickness_tolerance_mm
    checks.append(
        VerificationCheck(
            name="Material Thickness Tolerance",
            passed=thickness_ok,
            measured=f"{thickness_mm:.3f} mm (delta {thickness_diff:.3f} mm)",
            expected=f"{expected_thickness_mm:.2f} +/- {thickness_tolerance_mm:.2f} mm",
            reason=(
                "Thickness is within preset tolerance."
                if thickness_ok
                else f"Thickness error {thickness_diff:.3f} mm exceeds +/-{thickness_tolerance_mm:.2f} mm tolerance."
            ),
        )
    )
    if not thickness_ok:
        failure_reasons.append(
            f"Measured thickness {thickness_mm:.3f} mm outside preset {expected_thickness_mm:.2f} +/- {thickness_tolerance_mm:.2f} mm."
        )

    abs_skew = abs(skew_deg)
    skew_ok = abs_skew <= max_skew_deg
    checks.append(
        VerificationCheck(
            name="Angular Skew Limit",
            passed=skew_ok,
            measured=f"{skew_deg:+.3f} deg",
            expected=f"|skew| <= {max_skew_deg:.2f} deg",
            reason=(
                "Sheet angular misalignment is within compensable limit."
                if skew_ok
                else f"Skew magnitude {abs_skew:.3f} deg exceeds preset maximum {max_skew_deg:.2f} deg."
            ),
        )
    )
    if not skew_ok:
        failure_reasons.append(
            f"Skew {skew_deg:+.3f} deg exceeds maximum permitted +/-{max_skew_deg:.2f} deg."
        )

    stability_ok = not has_unstable_readings
    checks.append(
        VerificationCheck(
            name="Probe Repeatability (3-Reading Spread)",
            passed=stability_ok,
            measured="Stable" if stability_ok else f"High variation on {', '.join(unstable_axes)}",
            expected="All axes within spread threshold",
            reason=(
                "All 3-reading probe spreads are within repeatability limits."
                if stability_ok
                else f"Excessive variation detected across 3 readings on axis/axes: {', '.join(unstable_axes)}."
            ),
        )
    )
    if not stability_ok:
        failure_reasons.append(
            f"Unstable probe readings detected on axis/axes {', '.join(unstable_axes)}."
        )

    passed = len(failure_reasons) == 0
    return VerificationResult(
        passed=passed,
        status="PASS" if passed else "FAIL",
        summary=(
            "All dimensional, skew, thickness, and repeatability checks passed."
            if passed
            else f"FAILED ({len(failure_reasons)} issue(s)): " + " ".join(failure_reasons)
        ),
        failure_reasons=failure_reasons,
        checks=checks,
        export_allowed=passed,
    )
