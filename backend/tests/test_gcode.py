"""Unit tests for G-code parser, validator, and coordinate compensation."""

import math
import pytest

from app.gcode import process_gcode


def test_gcode_rotation_and_translation_g0_g1():
    sample = "\n".join(
        [
            "G21 G90 G17",
            "G0 X0 Y0 (Origin rapid)",
            "G1 X10 Y0 F600 ; Cut bottom edge",
            "M5",
            "M30",
        ]
    )
    # 90 deg rotation + origin (10, 20) makes verification easy
    res = process_gcode(sample, origin_x_mm=10.0, origin_y_mm=20.0, skew_deg=90.0)
    assert res.valid is True
    assert res.motion_count == 2
    assert len(res.original_segments) == 2
    assert len(res.corrected_segments) == 2

    # (0, 0) -> (10, 20); (10, 0) rotated 90 deg = (0, 10) + (10, 20) = (10, 30)
    seg = res.corrected_segments[1]
    assert math.isclose(seg.x1, 10.0, abs_tol=1e-3)
    assert math.isclose(seg.y1, 20.0, abs_tol=1e-3)
    assert math.isclose(seg.x2, 10.0, abs_tol=1e-3)
    assert math.isclose(seg.y2, 30.0, abs_tol=1e-3)
    assert "(Origin rapid)" in res.corrected_gcode
    assert "; Cut bottom edge" in res.corrected_gcode


def test_gcode_arc_ij_offset_rotation():
    sample = "\n".join(
        [
            "G21 G90 G17",
            "G0 X10 Y0",
            "G3 X0 Y10 I-10 J0 F400",
        ]
    )
    res = process_gcode(sample, origin_x_mm=5.0, origin_y_mm=5.0, skew_deg=90.0)
    assert res.valid is True
    assert res.arc_count == 1
    # I=-10, J=0 rotated +90 deg => I'=0, J'=-10
    assert "I0.0000 J-10.0000" in res.corrected_gcode


def test_gcode_g20_inches_and_g91_incremental():
    sample = "\n".join(
        [
            "G20 G90",
            "G0 X1.0 Y0.0",
            "G91",
            "G1 X1.0 Y0.0 F20",
        ]
    )
    res = process_gcode(sample, origin_x_mm=25.4, origin_y_mm=0.0, skew_deg=90.0)
    assert res.valid is True
    assert len(res.warnings) >= 1  # warns about G91
    # In G20, (1in, 0in) = (25.4mm, 0mm); rotated 90 deg = (0, 25.4mm) + (25.4, 0) = (25.4mm, 25.4mm) = (1in, 1in)
    assert "X1.0000 Y1.0000" in res.corrected_gcode
    # Incremental delta (1in, 0) rotated 90 deg => X0, Y1 in inches
    assert "X0.0000 Y1.0000" in res.corrected_gcode


def test_gcode_rejects_unsupported_commands_explicitly():
    bad = "\n".join(
        [
            "G21 G90",
            "G0 X0 Y0",
            "G2 X10 Y10 R5",  # R arc unsupported
            "G54",  # WCS unsupported
        ]
    )
    res = process_gcode(bad, origin_x_mm=0.0, origin_y_mm=0.0, skew_deg=0.0)
    assert res.valid is False
    assert res.corrected_gcode == ""
    assert len(res.errors) == 2
    assert res.errors[0].line == 3
    assert "R" in res.errors[0].reason
    assert res.errors[1].line == 4
    assert "G54" in res.errors[1].reason
