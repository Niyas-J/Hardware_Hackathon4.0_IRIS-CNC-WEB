"""Unit tests for SHEETIQ measurement mathematics module."""

import math
import pytest

from app.measurements import (
    analyze_readings,
    calculate_median,
    calculate_skew,
    calculate_spread,
    calculate_thickness,
    calculate_workpiece_origin,
    compute_sheet_measurement,
    mm_to_steps,
    steps_to_mm,
)


def test_median_and_spread():
    assert calculate_median([10.3, 10.1, 10.2]) == 10.2
    assert calculate_median([5.0, 1.0, 3.0, 2.0]) == 2.5
    assert math.isclose(calculate_spread([10.3, 10.05, 10.2]), 0.25, rel_tol=1e-9)


def test_analyze_readings_flags_unstable():
    stable = analyze_readings([20.01, 20.02, 20.00], max_allowed_spread=0.15)
    assert stable.median == 20.01
    assert math.isclose(stable.spread, 0.02, abs_tol=1e-6)
    assert stable.unstable is False

    unstable = analyze_readings([20.00, 20.25, 20.10], max_allowed_spread=0.15)
    assert unstable.median == 20.10
    assert math.isclose(unstable.spread, 0.25, abs_tol=1e-6)
    assert unstable.unstable is True


def test_calibration_step_conversions():
    steps_per_mm = 1.0 / 0.0153
    mm = steps_to_mm(1000, steps_per_mm=steps_per_mm, offset_mm=2.0, direction_sign=1)
    assert math.isclose(mm, 17.3, abs_tol=1e-4)

    back = mm_to_steps(17.3, steps_per_mm=steps_per_mm, offset_mm=2.0, direction_sign=1)
    assert back == 1000

    neg = steps_to_mm(500, steps_per_mm=100.0, offset_mm=10.0, direction_sign=-1)
    assert math.isclose(neg, 5.0, abs_tol=1e-6)


def test_skew_positive_anticlockwise():
    # XA=40, XB=180 (spacing 140mm), yB > yA => positive anticlockwise skew
    m, rad, deg = calculate_skew(y_a=20.0, y_b=22.4438, x_a=40.0, x_b=180.0)
    assert m > 0
    assert math.isclose(deg, 1.0, abs_tol=1e-2)
    assert math.isclose(rad, math.radians(deg), abs_tol=1e-6)


def test_skew_zero_aligned():
    m, rad, deg = calculate_skew(y_a=25.0, y_b=25.0, x_a=40.0, x_b=180.0)
    assert m == 0.0
    assert rad == 0.0
    assert deg == 0.0


def test_workpiece_origin_exact_inverse():
    # Construct known sheet corner (30, 25) rotated +2 deg anticlockwise
    true_ox, true_oy = 30.0, 25.0
    skew_deg = 2.0
    m = math.tan(math.radians(skew_deg))
    xa, xb, yl = 40.0, 180.0, 90.0

    y_a = true_oy + m * (xa - true_ox)
    y_b = true_oy + m * (xb - true_ox)
    x_l = true_ox - m * (yl - true_oy)

    slope_m, _, calc_deg = calculate_skew(y_a, y_b, xa, xb)
    cx, cy = calculate_workpiece_origin(x_a=xa, y_a=y_a, y_l=yl, x_l=x_l, slope_m=slope_m)
    assert math.isclose(calc_deg, skew_deg, abs_tol=1e-6)
    assert math.isclose(cx, true_ox, abs_tol=1e-6)
    assert math.isclose(cy, true_oy, abs_tol=1e-6)


def test_thickness_calculation():
    steps_per_mm_t = 1.0 / 0.0153
    # 3.06 mm sheet => 200 steps above bed
    t = calculate_thickness(
        bed_steps=1800,
        sheet_steps=1600,
        steps_per_mm_t=steps_per_mm_t,
        thickness_calibration_factor=1.0,
    )
    assert math.isclose(t, 3.06, abs_tol=1e-4)


def test_compute_sheet_measurement_end_to_end():
    steps_per_mm_t = 1.0 / 0.0153
    res = compute_sheet_measurement(
        y_a_readings_mm=[24.99, 25.00, 25.02],
        y_b_readings_mm=[25.00, 25.01, 24.99],
        x_l_readings_mm=[29.98, 30.00, 30.01],
        sheet_steps_readings_t=[1600, 1602, 1599],
        xa_mm=40.0,
        xb_mm=180.0,
        yl_mm=90.0,
        bed_steps_t=1800,
        steps_per_mm_t=steps_per_mm_t,
        thickness_calibration_factor=1.0,
        max_spread_mm=0.15,
    )
    assert res.has_unstable_readings is False
    assert math.isclose(res.origin_x_mm, 30.0, abs_tol=0.05)
    assert math.isclose(res.origin_y_mm, 25.0, abs_tol=0.05)
    assert math.isclose(res.thickness_mm, 3.06, abs_tol=0.02)
