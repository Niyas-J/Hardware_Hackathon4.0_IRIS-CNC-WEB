"""Pure measurement mathematics module for SHEETIQ Studio.

All spatial units are millimetres (mm) unless explicitly suffixed with `_steps` or `_deg`/`_rad`.
Coordinate system:
- X increases to the right.
- Y increases away from the operator.
- Positive skew angle is anticlockwise.
"""

from __future__ import annotations

import math
from typing import Sequence
from pydantic import BaseModel, Field


class PointReadingStats(BaseModel):
    """Statistics across three repeated probe readings at a single point."""

    readings: list[float] = Field(..., min_length=3, max_length=3)
    median: float
    minimum: float
    maximum: float
    spread: float
    max_allowed_spread: float
    unstable: bool
    unit: str = "mm"


class SheetMeasurementResult(BaseModel):
    """Complete computed sheet geometry and thickness measurement result."""

    yA_stats: PointReadingStats
    yB_stats: PointReadingStats
    xL_stats: PointReadingStats
    thickness_stats: PointReadingStats
    slope_m: float
    skew_rad: float
    skew_deg: float
    origin_x_mm: float
    origin_y_mm: float
    thickness_mm: float
    XA_mm: float
    XB_mm: float
    YL_mm: float
    has_unstable_readings: bool
    unstable_axes: list[str]


def calculate_median(values: Sequence[float]) -> float:
    """Return the exact median of a non-empty numeric sequence."""
    if not values:
        raise ValueError("Cannot compute median of an empty sequence.")
    ordered = sorted(float(v) for v in values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def calculate_spread(values: Sequence[float]) -> float:
    """Return the spread (max - min) of a non-empty numeric sequence."""
    if not values:
        raise ValueError("Cannot compute spread of an empty sequence.")
    floats = [float(v) for v in values]
    return max(floats) - min(floats)


def analyze_readings(
    readings: Sequence[float],
    max_allowed_spread: float = 0.15,
    unit: str = "mm",
) -> PointReadingStats:
    """Compute median, spread, and excessive-variation flag for three readings."""
    if len(readings) != 3:
        raise ValueError(f"Expected exactly 3 readings per measurement point, got {len(readings)}.")
    floats = [round(float(r), 6) for r in readings]
    med = round(calculate_median(floats), 6)
    min_v = min(floats)
    max_v = max(floats)
    spread = round(max_v - min_v, 6)
    return PointReadingStats(
        readings=floats,
        median=med,
        minimum=min_v,
        maximum=max_v,
        spread=spread,
        max_allowed_spread=max_allowed_spread,
        unstable=spread > max_allowed_spread,
        unit=unit,
    )


def steps_to_mm(
    steps: float,
    steps_per_mm: float,
    offset_mm: float = 0.0,
    direction_sign: int = 1,
) -> float:
    """Convert raw motor step count into calibrated millimetres."""
    if steps_per_mm <= 0:
        raise ValueError("steps_per_mm must be strictly positive.")
    if direction_sign not in (1, -1):
        raise ValueError("direction_sign must be +1 or -1.")
    return (float(steps) * direction_sign) / float(steps_per_mm) + float(offset_mm)


def mm_to_steps(
    mm: float,
    steps_per_mm: float,
    offset_mm: float = 0.0,
    direction_sign: int = 1,
) -> int:
    """Convert millimetres into nearest integer motor steps."""
    if steps_per_mm <= 0:
        raise ValueError("steps_per_mm must be strictly positive.")
    if direction_sign not in (1, -1):
        raise ValueError("direction_sign must be +1 or -1.")
    return round(((float(mm) - float(offset_mm)) * float(steps_per_mm)) * direction_sign)


def calculate_skew(y_a: float, y_b: float, x_a: float, x_b: float) -> tuple[float, float, float]:
    """Compute bottom-edge slope m, skew in radians, and skew in degrees.

    m = (yB - yA) / (XB - XA)
    skew = atan(m)
    Positive skew means anticlockwise rotation.
    """
    dx = float(x_b) - float(x_a)
    if abs(dx) < 1e-9:
        raise ValueError("Probe spacing (XB - XA) must be non-zero.")
    if dx < 0:
        raise ValueError("XB must be greater than XA.")
    slope_m = (float(y_b) - float(y_a)) / dx
    skew_rad = math.atan(slope_m)
    skew_deg = math.degrees(skew_rad)
    return slope_m, skew_rad, skew_deg


def calculate_workpiece_origin(
    *,
    x_a: float,
    y_a: float,
    y_l: float,
    x_l: float,
    slope_m: float,
) -> tuple[float, float]:
    """Compute the true bottom-left workpiece corner (origin_x, origin_y).

    corner_x = (xL - m*(yA - YL) + m*m*XA) / (1 + m*m)
    corner_y = yA + m*(corner_x - XA)
    """
    m = float(slope_m)
    denom = 1.0 + m * m
    corner_x = (float(x_l) - m * (float(y_a) - float(y_l)) + (m * m) * float(x_a)) / denom
    corner_y = float(y_a) + m * (corner_x - float(x_a))
    return corner_x, corner_y


def calculate_thickness(
    *,
    bed_steps: float,
    sheet_steps: float,
    steps_per_mm_t: float,
    thickness_calibration_factor: float = 1.0,
) -> float:
    """Compute material thickness in mm from T-axis downward step counts.

    thickness = (bed_steps - sheet_steps) * mm_per_step_T
    where mm_per_step_T = (1 / steps_per_mm_t) * thickness_calibration_factor.
    """
    if steps_per_mm_t <= 0:
        raise ValueError("steps_per_mm_t must be strictly positive.")
    if thickness_calibration_factor <= 0:
        raise ValueError("thickness_calibration_factor must be strictly positive.")
    mm_per_step_t = (1.0 / float(steps_per_mm_t)) * float(thickness_calibration_factor)
    return (float(bed_steps) - float(sheet_steps)) * mm_per_step_t


def compute_sheet_measurement(
    *,
    y_a_readings_mm: Sequence[float],
    y_b_readings_mm: Sequence[float],
    x_l_readings_mm: Sequence[float],
    sheet_steps_readings_t: Sequence[float],
    xa_mm: float,
    xb_mm: float,
    yl_mm: float,
    bed_steps_t: float,
    steps_per_mm_t: float,
    thickness_calibration_factor: float = 1.0,
    max_spread_mm: float = 0.15,
) -> SheetMeasurementResult:
    """Aggregate 3-reading probe sets and compute full sheet geometry & thickness."""
    y_a_stats = analyze_readings(y_a_readings_mm, max_allowed_spread=max_spread_mm, unit="mm")
    y_b_stats = analyze_readings(y_b_readings_mm, max_allowed_spread=max_spread_mm, unit="mm")
    x_l_stats = analyze_readings(x_l_readings_mm, max_allowed_spread=max_spread_mm, unit="mm")

    thickness_readings = [
        round(
            calculate_thickness(
                bed_steps=bed_steps_t,
                sheet_steps=s,
                steps_per_mm_t=steps_per_mm_t,
                thickness_calibration_factor=thickness_calibration_factor,
            ),
            6,
        )
        for s in sheet_steps_readings_t
    ]
    thickness_stats = analyze_readings(
        thickness_readings, max_allowed_spread=max_spread_mm, unit="mm"
    )

    slope_m, skew_rad, skew_deg = calculate_skew(
        y_a=y_a_stats.median,
        y_b=y_b_stats.median,
        x_a=xa_mm,
        x_b=xb_mm,
    )
    origin_x, origin_y = calculate_workpiece_origin(
        x_a=xa_mm,
        y_a=y_a_stats.median,
        y_l=yl_mm,
        x_l=x_l_stats.median,
        slope_m=slope_m,
    )

    unstable_axes: list[str] = []
    if y_a_stats.unstable:
        unstable_axes.append("A")
    if y_b_stats.unstable:
        unstable_axes.append("B")
    if x_l_stats.unstable:
        unstable_axes.append("L")
    if thickness_stats.unstable:
        unstable_axes.append("T")

    return SheetMeasurementResult(
        yA_stats=y_a_stats,
        yB_stats=y_b_stats,
        xL_stats=x_l_stats,
        thickness_stats=thickness_stats,
        slope_m=round(slope_m, 8),
        skew_rad=round(skew_rad, 8),
        skew_deg=round(skew_deg, 4),
        origin_x_mm=round(origin_x, 4),
        origin_y_mm=round(origin_y, 4),
        thickness_mm=round(thickness_stats.median, 4),
        XA_mm=xa_mm,
        XB_mm=xb_mm,
        YL_mm=yl_mm,
        has_unstable_readings=len(unstable_axes) > 0,
        unstable_axes=unstable_axes,
    )
