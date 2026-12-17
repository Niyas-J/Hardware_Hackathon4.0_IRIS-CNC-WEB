"""SQLite database setup and data access helpers for SHEETIQ Studio."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DB_PATH, ensure_directories
from .jobs import DEFAULT_JOB_PRESETS, JobPreset, JobPresetBase


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path | None = None) -> None:
    """Create database tables and seed default job presets if empty."""
    if db_path is None:
        ensure_directories()
    conn = _connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS job_presets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                material_name TEXT NOT NULL,
                expected_thickness_mm REAL NOT NULL,
                thickness_tolerance_mm REAL NOT NULL,
                max_skew_deg REAL NOT NULL,
                workpiece_width_mm REAL,
                workpiece_height_mm REAL,
                notes TEXT DEFAULT '',
                is_default INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS measurement_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                mode TEXT NOT NULL,
                scenario_name TEXT NOT NULL,
                preset_id INTEGER,
                preset_name TEXT NOT NULL,
                material_name TEXT NOT NULL,
                thickness_mm REAL NOT NULL,
                skew_deg REAL NOT NULL,
                origin_x_mm REAL NOT NULL,
                origin_y_mm REAL NOT NULL,
                status TEXT NOT NULL,
                failure_reasons_json TEXT NOT NULL,
                details_json TEXT NOT NULL,
                repeatability_batch_id TEXT
            );

            CREATE TABLE IF NOT EXISTS error_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                mode TEXT NOT NULL,
                stage TEXT NOT NULL,
                error_code TEXT NOT NULL,
                message TEXT NOT NULL
            );
            """
        )
        count = conn.execute("SELECT COUNT(*) FROM job_presets").fetchone()[0]
        if count == 0:
            now = datetime.now(timezone.utc).isoformat()
            for p in DEFAULT_JOB_PRESETS:
                conn.execute(
                    """
                    INSERT INTO job_presets (
                        name, material_name, expected_thickness_mm, thickness_tolerance_mm,
                        max_skew_deg, workpiece_width_mm, workpiece_height_mm, notes,
                        is_default, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        p["name"],
                        p["material_name"],
                        p["expected_thickness_mm"],
                        p["thickness_tolerance_mm"],
                        p["max_skew_deg"],
                        p["workpiece_width_mm"],
                        p["workpiece_height_mm"],
                        p["notes"],
                        p["is_default"],
                        now,
                    ),
                )
        conn.commit()
    finally:
        conn.close()


def list_presets(db_path: Path | None = None) -> list[JobPreset]:
    conn = _connect(db_path)
    try:
        rows = conn.execute("SELECT * FROM job_presets ORDER BY id ASC").fetchall()
        return [
            JobPreset(
                id=r["id"],
                name=r["name"],
                material_name=r["material_name"],
                expected_thickness_mm=r["expected_thickness_mm"],
                thickness_tolerance_mm=r["thickness_tolerance_mm"],
                max_skew_deg=r["max_skew_deg"],
                workpiece_width_mm=r["workpiece_width_mm"],
                workpiece_height_mm=r["workpiece_height_mm"],
                notes=r["notes"] or "",
                is_default=bool(r["is_default"]),
            )
            for r in rows
        ]
    finally:
        conn.close()


def get_preset(preset_id: int, db_path: Path | None = None) -> JobPreset | None:
    conn = _connect(db_path)
    try:
        r = conn.execute("SELECT * FROM job_presets WHERE id = ?", (preset_id,)).fetchone()
        if not r:
            return None
        return JobPreset(
            id=r["id"],
            name=r["name"],
            material_name=r["material_name"],
            expected_thickness_mm=r["expected_thickness_mm"],
            thickness_tolerance_mm=r["thickness_tolerance_mm"],
            max_skew_deg=r["max_skew_deg"],
            workpiece_width_mm=r["workpiece_width_mm"],
            workpiece_height_mm=r["workpiece_height_mm"],
            notes=r["notes"] or "",
            is_default=bool(r["is_default"]),
        )
    finally:
        conn.close()


def create_preset(data: JobPresetBase, db_path: Path | None = None) -> JobPreset:
    conn = _connect(db_path)
    try:
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO job_presets (
                name, material_name, expected_thickness_mm, thickness_tolerance_mm,
                max_skew_deg, workpiece_width_mm, workpiece_height_mm, notes,
                is_default, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                data.name,
                data.material_name,
                data.expected_thickness_mm,
                data.thickness_tolerance_mm,
                data.max_skew_deg,
                data.workpiece_width_mm,
                data.workpiece_height_mm,
                data.notes,
                now,
            ),
        )
        conn.commit()
        return get_preset(int(cur.lastrowid), db_path=db_path)  # type: ignore[return-value]
    finally:
        conn.close()


def delete_preset(preset_id: int, db_path: Path | None = None) -> bool:
    conn = _connect(db_path)
    try:
        cur = conn.execute("DELETE FROM job_presets WHERE id = ? AND is_default = 0", (preset_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def save_measurement_run(
    *,
    mode: str,
    scenario_name: str,
    preset_id: int | None,
    preset_name: str,
    material_name: str,
    thickness_mm: float,
    skew_deg: float,
    origin_x_mm: float,
    origin_y_mm: float,
    status: str,
    failure_reasons: list[str],
    details: dict[str, Any],
    repeatability_batch_id: str | None = None,
    db_path: Path | None = None,
) -> int:
    conn = _connect(db_path)
    try:
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO measurement_runs (
                created_at, mode, scenario_name, preset_id, preset_name, material_name,
                thickness_mm, skew_deg, origin_x_mm, origin_y_mm, status,
                failure_reasons_json, details_json, repeatability_batch_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now,
                mode,
                scenario_name,
                preset_id,
                preset_name,
                material_name,
                thickness_mm,
                skew_deg,
                origin_x_mm,
                origin_y_mm,
                status,
                json.dumps(failure_reasons),
                json.dumps(details),
                repeatability_batch_id,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_measurement_runs(
    *,
    search: str | None = None,
    status: str | None = None,
    mode: str | None = None,
    limit: int = 200,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        query = "SELECT * FROM measurement_runs WHERE 1=1"
        params: list[Any] = []
        if status and status in ("PASS", "FAIL"):
            query += " AND status = ?"
            params.append(status)
        if mode and mode in ("SIMULATED", "HARDWARE"):
            query += " AND mode = ?"
            params.append(mode)
        if search:
            like = f"%{search.strip()}%"
            query += " AND (material_name LIKE ? OR preset_name LIKE ? OR scenario_name LIKE ?)"
            params.extend([like, like, like])
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(query, params).fetchall()
        results: list[dict[str, Any]] = []
        for r in rows:
            results.append(
                {
                    "id": r["id"],
                    "created_at": r["created_at"],
                    "mode": r["mode"],
                    "scenario_name": r["scenario_name"],
                    "preset_id": r["preset_id"],
                    "preset_name": r["preset_name"],
                    "material_name": r["material_name"],
                    "thickness_mm": r["thickness_mm"],
                    "skew_deg": r["skew_deg"],
                    "origin_x_mm": r["origin_x_mm"],
                    "origin_y_mm": r["origin_y_mm"],
                    "status": r["status"],
                    "failure_reasons": json.loads(r["failure_reasons_json"]),
                    "details": json.loads(r["details_json"]),
                    "repeatability_batch_id": r["repeatability_batch_id"],
                }
            )
        return results
    finally:
        conn.close()


def export_measurements_csv(
    *,
    search: str | None = None,
    status: str | None = None,
    mode: str | None = None,
    db_path: Path | None = None,
) -> str:
    rows = list_measurement_runs(search=search, status=status, mode=mode, limit=1000, db_path=db_path)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ID",
            "Timestamp (UTC)",
            "Mode",
            "Scenario",
            "Preset",
            "Material",
            "Thickness (mm)",
            "Skew (deg)",
            "Origin X (mm)",
            "Origin Y (mm)",
            "Status",
            "Failure Reasons",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["created_at"],
                row["mode"],
                row["scenario_name"],
                row["preset_name"],
                row["material_name"],
                f"{row['thickness_mm']:.4f}",
                f"{row['skew_deg']:.4f}",
                f"{row['origin_x_mm']:.4f}",
                f"{row['origin_y_mm']:.4f}",
                row["status"],
                "; ".join(row["failure_reasons"]),
            ]
        )
    return buf.getvalue()


def log_error(
    *,
    mode: str,
    stage: str,
    error_code: str,
    message: str,
    db_path: Path | None = None,
) -> None:
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO error_logs (created_at, mode, stage, error_code, message)
            VALUES (?, ?, ?, ?, ?)
            """,
            (datetime.now(timezone.utc).isoformat(), mode, stage, error_code, message),
        )
        conn.commit()
    finally:
        conn.close()


def list_error_logs(limit: int = 100, db_path: Path | None = None) -> list[dict[str, Any]]:
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM error_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
