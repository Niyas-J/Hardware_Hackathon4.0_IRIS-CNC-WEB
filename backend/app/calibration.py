"""Persistent calibration configuration model and storage for SHEETIQ Studio."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field, model_validator

from .config import CALIBRATION_PATH, DEFAULT_CALIBRATION, ensure_directories


class AxisValues(BaseModel):
    A: float = Field(..., gt=0)
    B: float = Field(..., gt=0)
    L: float = Field(..., gt=0)
    T: float = Field(..., gt=0)


class DirectionSigns(BaseModel):
    A: Literal[1, -1] = 1
    B: Literal[1, -1] = 1
    L: Literal[1, -1] = 1
    T: Literal[1, -1] = 1


class ProbeGeometry(BaseModel):
    XA_mm: float = Field(..., ge=0)
    XB_mm: float = Field(..., gt=0)
    YL_mm: float = Field(..., ge=0)
    ab_spacing_mm: float = Field(..., gt=0)

    @model_validator(mode="after")
    def validate_spacing(self) -> "ProbeGeometry":
        if self.XB_mm <= self.XA_mm:
            raise ValueError("XB_mm must be strictly greater than XA_mm.")
        self.ab_spacing_mm = round(self.XB_mm - self.XA_mm, 4)
        return self


class ProbeOffsets(BaseModel):
    A_y_offset_mm: float = 0.0
    B_y_offset_mm: float = 0.0
    L_x_offset_mm: float = 0.0
    T_bed_steps: int = Field(1800, ge=100, le=2800)


class HomeReferences(BaseModel):
    A_home_steps: int = 0
    B_home_steps: int = 0
    L_home_steps: int = 0
    T_top_reference_steps: int = 0


class SoftLimitsSteps(BaseModel):
    A: int = Field(2700, ge=100, le=5000)
    B: int = Field(2700, ge=100, le=5000)
    L: int = Field(2700, ge=100, le=5000)
    T: int = Field(2800, ge=100, le=5000)


class CalibrationConfig(BaseModel):
    calibration_status: Literal["NOMINAL_UNCALIBRATED", "CALIBRATED"] = "NOMINAL_UNCALIBRATED"
    calibration_date: str | None = None
    notes: str = ""
    steps_per_mm: AxisValues
    direction_signs: DirectionSigns
    probe_geometry: ProbeGeometry
    probe_offsets: ProbeOffsets
    home_references: HomeReferences
    soft_limits_steps: SoftLimitsSteps
    thickness_calibration_factor: float = Field(1.0, gt=0)
    max_spread_mm: float = Field(0.15, gt=0)


def load_calibration() -> CalibrationConfig:
    """Load calibration config from disk, creating defaults if missing."""
    ensure_directories()
    raw = json.loads(CALIBRATION_PATH.read_text(encoding="utf-8"))
    return CalibrationConfig.model_validate(raw)


def save_calibration(config: CalibrationConfig, mark_calibrated: bool = False) -> CalibrationConfig:
    """Persist calibration config to config/calibration.json."""
    ensure_directories()
    if mark_calibrated:
        config.calibration_status = "CALIBRATED"
        config.calibration_date = datetime.now(timezone.utc).isoformat()
    CALIBRATION_PATH.write_text(config.model_dump_json(indent=2), encoding="utf-8")
    return config


def reset_calibration() -> CalibrationConfig:
    """Reset calibration file back to nominal uncalibrated estimates."""
    config = CalibrationConfig.model_validate(DEFAULT_CALIBRATION)
    return save_calibration(config, mark_calibrated=False)
