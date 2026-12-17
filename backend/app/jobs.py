"""Job preset definitions for material verification in SHEETIQ Studio."""

from __future__ import annotations

from pydantic import BaseModel, Field


class JobPresetBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    material_name: str = Field(..., min_length=1, max_length=60)
    expected_thickness_mm: float = Field(..., ge=0.5, le=50.0)
    thickness_tolerance_mm: float = Field(..., ge=0.02, le=5.0)
    max_skew_deg: float = Field(..., ge=0.1, le=15.0)
    workpiece_width_mm: float | None = Field(default=200.0, gt=0, le=2000.0)
    workpiece_height_mm: float | None = Field(default=150.0, gt=0, le=2000.0)
    notes: str = ""


class JobPreset(JobPresetBase):
    id: int
    is_default: bool = False


DEFAULT_JOB_PRESETS: list[dict] = [
    {
        "name": "MDF 3mm Standard",
        "material_name": "MDF",
        "expected_thickness_mm": 3.0,
        "thickness_tolerance_mm": 0.3,
        "max_skew_deg": 2.5,
        "workpiece_width_mm": 200.0,
        "workpiece_height_mm": 150.0,
        "notes": "Standard laser-cuttable 3mm MDF test sheet (200x150 mm).",
        "is_default": 1,
    },
    {
        "name": "Cast Acrylic 3mm",
        "material_name": "Acrylic",
        "expected_thickness_mm": 3.0,
        "thickness_tolerance_mm": 0.25,
        "max_skew_deg": 2.0,
        "workpiece_width_mm": 200.0,
        "workpiece_height_mm": 150.0,
        "notes": "Cast PMMA sheet; tighter skew limit for precision parts.",
        "is_default": 1,
    },
    {
        "name": "Birch Plywood 4mm",
        "material_name": "Plywood",
        "expected_thickness_mm": 4.0,
        "thickness_tolerance_mm": 0.4,
        "max_skew_deg": 2.5,
        "workpiece_width_mm": 200.0,
        "workpiece_height_mm": 150.0,
        "notes": "Multi-ply birch sheet with wider thickness tolerance.",
        "is_default": 1,
    },
    {
        "name": "Aluminium 2mm",
        "material_name": "Aluminium",
        "expected_thickness_mm": 2.0,
        "thickness_tolerance_mm": 0.15,
        "max_skew_deg": 1.5,
        "workpiece_width_mm": 200.0,
        "workpiece_height_mm": 150.0,
        "notes": "Minimum safe thickness (2.0 mm) CNC routing sheet.",
        "is_default": 1,
    },
]
