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

IRIS_Q_DIR = Path(
    os.environ.get("IRIS_Q_DIR", r"C:\Users\anees\STM32CubeIDE\workspace_2.3.0\IRIS-Q")
)
FIRMWARE_BIN_PATH = IRIS_Q_DIR / "Debug" / "IRIS-Q.bin"
FIRMWARE_ELF_PATH = IRIS_Q_DIR / "Debug" / "IRIS-Q.elf"
BUNDLED_FIRMWARE_BIN_PATH = BASE_DIR / "firmware" / "bin" / "IRIS-Q.bin"
FIRMWARE_FLASH_ADDR = "0x08000000"
STM32_PROGRAMMER_CLI_PATH = Path(
    os.environ.get(
        "STM32_PROGRAMMER_CLI",
        r"C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe",
    )
)

RP2040_SKETCH_DIR = BASE_DIR / "firmware" / "rp2040" / "iris_iq_rp2040"
RP2040_BIN_DIR = BASE_DIR / "firmware" / "rp2040" / "bin"
RP2040_UF2_PATH = RP2040_BIN_DIR / "iris_iq_rp2040.ino.uf2"
RP2040_FQBN = os.environ.get("RP2040_FQBN", "rp2040:rp2040:pcbcupid_glyph_2040")
ARDUINO_CLI_DEFAULT_PATH = Path(
    os.environ.get(
        "ARDUINO_CLI",
        r"C:\Users\anees\AppData\Local\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe",
    )
)
ARDUINO_CLI_CONFIG_PATH = Path(
    os.environ.get("ARDUINO_CLI_CONFIG", r"C:\Users\anees\.arduinoIDE\arduino-cli.yaml")
)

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
