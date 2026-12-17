"""Configuration and path management for SHEETIQ Studio."""

from __future__ import annotations

import json
import os
from pathlib import Path

IS_VERCEL = bool(os.environ.get("VERCEL"))
BASE_DIR = Path(__file__).resolve().parents[2]
BUNDLED_CALIBRATION_PATH = BASE_DIR / "config" / "calibration.json"

if IS_VERCEL:
    CONFIG_DIR = Path("/tmp/sheetiq_config")
    DATA_DIR = Path("/tmp/sheetiq_data")
else:
    CONFIG_DIR = BASE_DIR / "config"
    DATA_DIR = BASE_DIR / "data"

CALIBRATION_PATH = CONFIG_DIR / "calibration.json"
DB_PATH = DATA_DIR / "sheetiq.db"

DEFAULT_SERIAL_BAUD = 115200
DEFAULT_API_HOST = "127.0.0.1"
DEFAULT_API_PORT = 8000

MACHINE_BED_WIDTH_MM = 260.0
MACHINE_BED_HEIGHT_MM = 220.0
NOMINAL_MM_PER_HALF_STEP = 0.0153
NOMINAL_STEPS_PER_MM = 1.0 / NOMINAL_MM_PER_HALF_STEP

DEFAULT_CALIBRATION: dict = {
    "calibration_status": "NOMINAL_UNCALIBRATED",
    "calibration_date": None,
    "notes": "Nominal initial estimates (0.0153 mm/half-step). Must be physically calibrated per axis.",
    "steps_per_mm": {
        "A": round(NOMINAL_STEPS_PER_MM, 6),
        "B": round(NOMINAL_STEPS_PER_MM, 6),
        "L": round(NOMINAL_STEPS_PER_MM, 6),
        "T": round(NOMINAL_STEPS_PER_MM, 6),
    },
    "direction_signs": {"A": 1, "B": 1, "L": 1, "T": 1},
    "probe_geometry": {
        "XA_mm": 40.0,
        "XB_mm": 180.0,
        "YL_mm": 90.0,
        "ab_spacing_mm": 140.0,
    },
    "probe_offsets": {
        "A_y_offset_mm": 0.0,
        "B_y_offset_mm": 0.0,
        "L_x_offset_mm": 0.0,
        "T_bed_steps": 1800,
    },
    "home_references": {
        "A_home_steps": 0,
        "B_home_steps": 0,
        "L_home_steps": 0,
        "T_top_reference_steps": 0,
    },
    "soft_limits_steps": {
        "A": 2700,
        "B": 2700,
        "L": 2700,
        "T": 2800,
    },
    "thickness_calibration_factor": 1.0,
    "max_spread_mm": 0.15,
}


def ensure_directories() -> None:
    """Create required local config and data directories if absent."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not CALIBRATION_PATH.exists():
        if BUNDLED_CALIBRATION_PATH.exists():
            CALIBRATION_PATH.write_text(
                BUNDLED_CALIBRATION_PATH.read_text(encoding="utf-8"), encoding="utf-8"
            )
        else:
            CALIBRATION_PATH.write_text(json.dumps(DEFAULT_CALIBRATION, indent=2), encoding="utf-8")
