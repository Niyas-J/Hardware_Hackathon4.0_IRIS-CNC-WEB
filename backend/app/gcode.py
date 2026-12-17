"""Safe G-code parser, validator, and coordinate compensator for SHEETIQ Studio.

Supports:
- Motion: G0, G1, G2, G3 with I and J arc center offsets
- Units: G20 (inches), G21 (millimetres)
- Positioning: G90 (absolute), G91 (incremental)
- Plane: G17 (XY plane)
- Feed/Power/Program control: F, S, G94, M2, M3, M4, M5, M30, %, comments (...) and ;...

Safety rules:
- Never silently ignores unknown or unsupported G/M/axis codes.
- Rejects unsupported commands with exact line numbers and clear explanations.
- Never executes G-code automatically.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Literal
from pydantic import BaseModel, Field

SUPPORTED_G_CODES = {0, 1, 2, 3, 17, 20, 21, 90, 91, 94}
SUPPORTED_M_CODES = {2, 3, 4, 5, 30}
SUPPORTED_WORD_LETTERS = {"G", "M", "X", "Y", "Z", "I", "J", "F", "S"}

WORD_RE = re.compile(r"([A-Za-z])\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))")


class GcodeErrorDetail(BaseModel):
    line: int
    raw: str
    reason: str


class PreviewSegment(BaseModel):
    kind: Literal["rapid", "cut", "arc"]
    x1: float
    y1: float
    x2: float
    y2: float


class GcodeBounds(BaseModel):
    min_x: float
    min_y: float
    max_x: float
    max_y: float


class GcodeProcessResult(BaseModel):
    valid: bool
    errors: list[GcodeErrorDetail] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    line_count: int
    motion_count: int
    arc_count: int
    original_segments: list[PreviewSegment] = Field(default_factory=list)
    corrected_segments: list[PreviewSegment] = Field(default_factory=list)
    original_bounds: GcodeBounds | None = None
    corrected_bounds: GcodeBounds | None = None
    corrected_gcode: str = ""
    applied_origin_x_mm: float
    applied_origin_y_mm: float
    applied_skew_deg: float
    disclaimer: str = (
        "SHEETIQ G-code compensation transforms supported 2D XY G0/G1/G2/G3 (I/J) paths only. "
        "It does not guarantee full compatibility with every CNC/laser controller dialect."
    )


@dataclass
class _ModalState:
    motion: int = 0  # 0, 1, 2, 3
    absolute: bool = True  # G90 True, G91 False
    unit_scale_to_mm: float = 1.0  # G21 -> 1.0, G20 -> 25.4
    plane_xy: bool = True  # G17
    x_mm: float = 0.0
    y_mm: float = 0.0
    z_mm: float = 0.0


def _strip_comments(line: str) -> tuple[str, str]:
    """Extract code portion and preserve comment portion."""
    comments: list[str] = []
    out_chars: list[str] = []
    i = 0
    n = len(line)
    in_paren = False
    paren_buf: list[str] = []
    while i < n:
        ch = line[i]
        if in_paren:
            paren_buf.append(ch)
            if ch == ")":
                in_paren = False
                comments.append("".join(paren_buf))
                paren_buf = []
            i += 1
        elif ch == "(":
            in_paren = True
            paren_buf = ["("]
            i += 1
        elif ch == ";":
            comments.append(line[i:].rstrip("\r\n"))
            break
        else:
            out_chars.append(ch)
            i += 1
    if in_paren:
        raise ValueError("Unclosed parenthetical comment '('.")
    return "".join(out_chars).strip(), " ".join(comments).strip()


def _rotate_xy(x: float, y: float, cos_a: float, sin_a: float) -> tuple[float, float]:
    return (x * cos_a - y * sin_a, x * sin_a + y * cos_a)


def _fmt_coord(value: float) -> str:
    rounded = round(value, 4)
    if rounded == 0.0:
        rounded = 0.0
    return f"{rounded:.4f}"


def _interpolate_arc_segments(
    *,
    sx: float,
    sy: float,
    ex: float,
    ey: float,
    cx: float,
    cy: float,
    clockwise: bool,
    steps: int = 24,
) -> list[PreviewSegment]:
    r1 = math.hypot(sx - cx, sy - cy)
    r2 = math.hypot(ex - cx, ey - cy)
    r = (r1 + r2) / 2.0
    if r < 1e-6:
        return [PreviewSegment(kind="arc", x1=sx, y1=sy, x2=ex, y2=ey)]

    a_start = math.atan2(sy - cy, sx - cx)
    a_end = math.atan2(ey - cy, ex - cx)

    if clockwise:
        sweep = a_start - a_end
        if sweep <= 1e-9:
            sweep += 2.0 * math.pi
        dir_sign = -1.0
    else:
        sweep = a_end - a_start
        if sweep <= 1e-9:
            sweep += 2.0 * math.pi
        dir_sign = 1.0

    segs: list[PreviewSegment] = []
    px, py = sx, sy
    for i in range(1, steps + 1):
        frac = i / steps
        ang = a_start + dir_sign * sweep * frac
        nx = cx + r * math.cos(ang)
        ny = cy + r * math.sin(ang)
        if i == steps:
            nx, ny = ex, ey
        segs.append(PreviewSegment(kind="arc", x1=round(px, 4), y1=round(py, 4), x2=round(nx, 4), y2=round(ny, 4)))
        px, py = nx, ny
    return segs


def _compute_bounds(segments: list[PreviewSegment]) -> GcodeBounds | None:
    if not segments:
        return None
    xs = [s.x1 for s in segments] + [s.x2 for s in segments]
    ys = [s.y1 for s in segments] + [s.y2 for s in segments]
    return GcodeBounds(
        min_x=round(min(xs), 4),
        min_y=round(min(ys), 4),
        max_x=round(max(xs), 4),
        max_y=round(max(ys), 4),
    )


def process_gcode(
    gcode_text: str,
    *,
    origin_x_mm: float = 0.0,
    origin_y_mm: float = 0.0,
    skew_deg: float = 0.0,
) -> GcodeProcessResult:
    """Parse, validate, preview, and transform G-code using measured origin & skew.

    Transformation applied to workpiece coordinates (x, y) in mm:
        (x', y') = R(skew_rad) * (x, y) + (origin_x_mm, origin_y_mm)
    where positive skew_deg rotates anticlockwise.
    """
    theta = math.radians(skew_deg)
    cos_a = math.cos(theta)
    sin_a = math.sin(theta)

    lines = gcode_text.splitlines()
    state = _ModalState()
    errors: list[GcodeErrorDetail] = []
    warnings: list[str] = []
    original_segments: list[PreviewSegment] = []
    corrected_segments: list[PreviewSegment] = []
    output_lines: list[str] = []
    motion_count = 0
    arc_count = 0
    used_g91_warning = False

    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            output_lines.append("")
            continue
        if stripped == "%":
            output_lines.append("%")
            continue

        try:
            code_part, comment_part = _strip_comments(raw_line)
        except ValueError as exc:
            errors.append(GcodeErrorDetail(line=idx, raw=raw_line, reason=str(exc)))
            continue

        if not code_part:
            output_lines.append(comment_part)
            continue

        # Validate every token in code_part is matched by WORD_RE
        pos = 0
        words: list[tuple[str, float]] = []
        parse_ok = True
        for m in WORD_RE.finditer(code_part):
            gap = code_part[pos : m.start()].strip()
            if gap:
                errors.append(
                    GcodeErrorDetail(
                        line=idx,
                        raw=raw_line,
                        reason=f"Unexpected or malformed token '{gap}'.",
                    )
                )
                parse_ok = False
                break
            words.append((m.group(1).upper(), float(m.group(2))))
            pos = m.end()
        if parse_ok:
            tail = code_part[pos:].strip()
            if tail:
                errors.append(
                    GcodeErrorDetail(
                        line=idx,
                        raw=raw_line,
                        reason=f"Unexpected or malformed token '{tail}'.",
                    )
                )
                parse_ok = False
        if not parse_ok:
            continue

        # Check supported letters and G/M codes
        line_has_error = False
        g_codes_on_line: list[int] = []
        coords_present: dict[str, float] = {}
        non_motion_tokens: list[str] = []

        for letter, val in words:
            if letter not in SUPPORTED_WORD_LETTERS:
                if letter == "R":
                    reason = "Arc radius 'R' syntax is unsupported; use explicit I and J center offsets."
                elif letter == "K":
                    reason = "Z-axis arc offset 'K' is unsupported; only XY (G17) I/J arcs are supported."
                else:
                    reason = f"Unsupported word address '{letter}'."
                errors.append(GcodeErrorDetail(line=idx, raw=raw_line, reason=reason))
                line_has_error = True
                break

            if letter == "G":
                if not math.isclose(val, round(val), abs_tol=1e-6):
                    errors.append(
                        GcodeErrorDetail(line=idx, raw=raw_line, reason=f"Unsupported fractional G-code G{val}.")
                    )
                    line_has_error = True
                    break
                gcode_num = int(round(val))
                if gcode_num not in SUPPORTED_G_CODES:
                    errors.append(
                        GcodeErrorDetail(
                            line=idx,
                            raw=raw_line,
                            reason=f"Unsupported G-code G{gcode_num}. Supported: G0, G1, G2, G3, G17, G20, G21, G90, G91, G94.",
                        )
                    )
                    line_has_error = True
                    break
                g_codes_on_line.append(gcode_num)
                if gcode_num == 20:
                    state.unit_scale_to_mm = 25.4
                    non_motion_tokens.append("G20")
                elif gcode_num == 21:
                    state.unit_scale_to_mm = 1.0
                    non_motion_tokens.append("G21")
                elif gcode_num == 90:
                    state.absolute = True
                    non_motion_tokens.append("G90")
                elif gcode_num == 91:
                    state.absolute = False
                    if not used_g91_warning:
                        warnings.append(
                            "Incremental mode (G91) detected: deltas are rotated by skew angle; ensure initial G90 origin move is present if needed."
                        )
                        used_g91_warning = True
                    non_motion_tokens.append("G91")
                elif gcode_num == 17:
                    state.plane_xy = True
                    non_motion_tokens.append("G17")
                elif gcode_num == 94:
                    non_motion_tokens.append("G94")
                elif gcode_num in (0, 1, 2, 3):
                    state.motion = gcode_num

            elif letter == "M":
                mcode_num = int(round(val))
                if not math.isclose(val, mcode_num, abs_tol=1e-6) or mcode_num not in SUPPORTED_M_CODES:
                    errors.append(
                        GcodeErrorDetail(
                            line=idx,
                            raw=raw_line,
                            reason=f"Unsupported M-code M{val}. Supported: M2, M3, M4, M5, M30.",
                        )
                    )
                    line_has_error = True
                    break
                non_motion_tokens.append(f"M{mcode_num}")
            elif letter in ("X", "Y", "Z", "I", "J"):
                if letter in coords_present:
                    errors.append(
                        GcodeErrorDetail(
                            line=idx,
                            raw=raw_line,
                            reason=f"Duplicate axis word '{letter}' on single line.",
                        )
                    )
                    line_has_error = True
                    break
                coords_present[letter] = val
            elif letter in ("F", "S"):
                formatted_val = f"{val:g}"
                non_motion_tokens.append(f"{letter}{formatted_val}")

        if line_has_error:
            continue

        motion_g_on_line = [g for g in g_codes_on_line if g in (0, 1, 2, 3)]
        if len(motion_g_on_line) > 1:
            errors.append(
                GcodeErrorDetail(
                    line=idx,
                    raw=raw_line,
                    reason="Multiple motion G-codes on a single line are not permitted.",
                )
            )
            continue

        has_xy_or_arc = any(k in coords_present for k in ("X", "Y", "I", "J"))
        has_z = "Z" in coords_present

        if not has_xy_or_arc and not has_z:
            # Non-motion modal/control line
            tokens = ([f"G{motion_g_on_line[0]}"] if motion_g_on_line else []) + non_motion_tokens
            line_out = " ".join(tokens)
            if comment_part:
                line_out = f"{line_out} {comment_part}".strip()
            output_lines.append(line_out)
            continue

        # Validate arc center offsets when G2/G3 is active with XY motion
        if state.motion in (2, 3) and ("I" not in coords_present and "J" not in coords_present):
            errors.append(
                GcodeErrorDetail(
                    line=idx,
                    raw=raw_line,
                    reason=f"Arc command G{state.motion} requires I and/or J center offsets.",
                )
            )
            continue

        scale = state.unit_scale_to_mm
        start_x_mm = state.x_mm
        start_y_mm = state.y_mm

        if state.absolute:
            end_x_mm = coords_present["X"] * scale if "X" in coords_present else start_x_mm
            end_y_mm = coords_present["Y"] * scale if "Y" in coords_present else start_y_mm
            end_z_mm = coords_present["Z"] * scale if "Z" in coords_present else state.z_mm
        else:
            dx_mm = coords_present.get("X", 0.0) * scale
            dy_mm = coords_present.get("Y", 0.0) * scale
            dz_mm = coords_present.get("Z", 0.0) * scale
            end_x_mm = start_x_mm + dx_mm
            end_y_mm = start_y_mm + dy_mm
            end_z_mm = state.z_mm + dz_mm

        # Original preview geometry (in mm)
        t_start_x, t_start_y = _rotate_xy(start_x_mm, start_y_mm, cos_a, sin_a)
        t_start_x += origin_x_mm
        t_start_y += origin_y_mm

        t_end_x, t_end_y = _rotate_xy(end_x_mm, end_y_mm, cos_a, sin_a)
        t_end_x += origin_x_mm
        t_end_y += origin_y_mm

        if has_xy_or_arc:
            motion_count += 1
            if state.motion in (0, 1):
                kind: Literal["rapid", "cut"] = "rapid" if state.motion == 0 else "cut"
                original_segments.append(
                    PreviewSegment(
                        kind=kind,
                        x1=round(start_x_mm, 4),
                        y1=round(start_y_mm, 4),
                        x2=round(end_x_mm, 4),
                        y2=round(end_y_mm, 4),
                    )
                )
                corrected_segments.append(
                    PreviewSegment(
                        kind=kind,
                        x1=round(t_start_x, 4),
                        y1=round(t_start_y, 4),
                        x2=round(t_end_x, 4),
                        y2=round(t_end_y, 4),
                    )
                )
            elif state.motion in (2, 3):
                arc_count += 1
                i_mm = coords_present.get("I", 0.0) * scale
                j_mm = coords_present.get("J", 0.0) * scale
                orig_cx = start_x_mm + i_mm
                orig_cy = start_y_mm + j_mm
                ti_mm, tj_mm = _rotate_xy(i_mm, j_mm, cos_a, sin_a)
                corr_cx = t_start_x + ti_mm
                corr_cy = t_start_y + tj_mm
                cw = state.motion == 2
                original_segments.extend(
                    _interpolate_arc_segments(
                        sx=start_x_mm,
                        sy=start_y_mm,
                        ex=end_x_mm,
                        ey=end_y_mm,
                        cx=orig_cx,
                        cy=orig_cy,
                        clockwise=cw,
                    )
                )
                corrected_segments.extend(
                    _interpolate_arc_segments(
                        sx=t_start_x,
                        sy=t_start_y,
                        ex=t_end_x,
                        ey=t_end_y,
                        cx=corr_cx,
                        cy=corr_cy,
                        clockwise=cw,
                    )
                )

        # Build emitted corrected G-code line preserving unit mode & G90/G91 semantics
        out_tokens: list[str] = [tok for tok in non_motion_tokens if tok.startswith("G")]
        if motion_g_on_line:
            out_tokens.append(f"G{motion_g_on_line[0]}")
        elif has_xy_or_arc or has_z:
            out_tokens.append(f"G{state.motion}")

        if state.absolute:
            if "X" in coords_present or "Y" in coords_present:
                out_tokens.append(f"X{_fmt_coord(t_end_x / scale)}")
                out_tokens.append(f"Y{_fmt_coord(t_end_y / scale)}")
        else:
            if "X" in coords_present or "Y" in coords_present:
                dx_mm = coords_present.get("X", 0.0) * scale
                dy_mm = coords_present.get("Y", 0.0) * scale
                tdx_mm, tdy_mm = _rotate_xy(dx_mm, dy_mm, cos_a, sin_a)
                out_tokens.append(f"X{_fmt_coord(tdx_mm / scale)}")
                out_tokens.append(f"Y{_fmt_coord(tdy_mm / scale)}")

        if has_z:
            out_tokens.append(f"Z{_fmt_coord(coords_present['Z'])}")

        if state.motion in (2, 3) and ("I" in coords_present or "J" in coords_present):
            i_mm = coords_present.get("I", 0.0) * scale
            j_mm = coords_present.get("J", 0.0) * scale
            ti_mm, tj_mm = _rotate_xy(i_mm, j_mm, cos_a, sin_a)
            out_tokens.append(f"I{_fmt_coord(ti_mm / scale)}")
            out_tokens.append(f"J{_fmt_coord(tj_mm / scale)}")

        for tok in non_motion_tokens:
            if not tok.startswith("G"):
                out_tokens.append(tok)

        line_out = " ".join(out_tokens)
        if comment_part:
            line_out = f"{line_out} {comment_part}".strip()
        output_lines.append(line_out)

        state.x_mm = end_x_mm
        state.y_mm = end_y_mm
        state.z_mm = end_z_mm

    valid = len(errors) == 0
    return GcodeProcessResult(
        valid=valid,
        errors=errors,
        warnings=warnings,
        line_count=len(lines),
        motion_count=motion_count,
        arc_count=arc_count,
        original_segments=original_segments,
        corrected_segments=corrected_segments,
        original_bounds=_compute_bounds(original_segments),
        corrected_bounds=_compute_bounds(corrected_segments),
        corrected_gcode="\n".join(output_lines) if valid else "",
        applied_origin_x_mm=round(origin_x_mm, 4),
        applied_origin_y_mm=round(origin_y_mm, 4),
        applied_skew_deg=round(skew_deg, 4),
    )
