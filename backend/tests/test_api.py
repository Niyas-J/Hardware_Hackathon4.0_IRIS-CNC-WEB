"""FastAPI endpoint integration tests for SHEETIQ Studio Stage 1."""

import time
from fastapi.testclient import TestClient

from app.main import app


def test_health_and_honest_hardware_status():
    with TestClient(app) as client:
        res = client.get("/api/health")
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["mode"] == "SIMULATION"
        assert body["data_source"] == "SIMULATION"
        assert body["hardware_connected"] is False

        live = client.post("/api/mode", json={"mode": "LIVE_HARDWARE"}).json()
        assert live["active_mode"] == "LIVE_HARDWARE"
        assert live["data_source"] == "LIVE_HARDWARE"
        assert live["hardware"]["connected"] is False

        # Simulator run blocked in LIVE_HARDWARE mode
        blocked_sim = client.post(
            "/api/simulator/run",
            json={"preset_id": 1, "scenario_id": "aligned_mdf_pass"},
        )
        assert blocked_sim.status_code == 409

        back = client.post("/api/mode", json={"mode": "SIMULATION"}).json()
        assert back["active_mode"] == "SIMULATION"
        assert back["hardware"]["simulation_lock"] is True

        # Live hardware command blocked in SIMULATION mode
        blocked_hw = client.post("/api/hardware/command", json={"command": "PING"})
        assert blocked_hw.status_code == 409

        hw = client.get("/api/hardware/status").json()
        assert hw["connected"] is False
        assert hw["firmware_stage_ready"] is False

        scan = client.post("/api/hardware/scan").json()
        assert scan["connected"] is False
        assert "dfu_detected" in scan
        assert "stlink_detected" in scan

        fw = client.get("/api/firmware/status").json()
        assert fw["flash_address"] == "0x08000000"
        assert fw["bin_exists"] is True


def test_presets_repeatability_history_and_csv_export():
    with TestClient(app) as client:
        presets = client.get("/api/presets").json()
        assert len(presets) >= 4
        preset_id = presets[0]["id"]

        rep = client.post(
            "/api/repeatability/run",
            json={"preset_id": preset_id, "runs": 3, "scenario_id": "aligned_mdf_pass"},
        )
        assert rep.status_code == 200
        rep_body = rep.json()
        assert rep_body["is_simulated"] is True
        assert rep_body["count"] == 3
        assert "stdev" in rep_body["stats"]["skew_deg"]

        hist = client.get("/api/history").json()
        assert len(hist) >= 3

        csv_res = client.get("/api/history/export.csv")
        assert csv_res.status_code == 200
        assert "Timestamp (UTC)" in csv_res.text


def test_simulator_run_and_gcode_export_gate():
    with TestClient(app) as client:
        presets = client.get("/api/presets").json()
        preset_id = presets[0]["id"]

        # Run a FAIL scenario and verify G-code export is blocked
        run_res = client.post(
            "/api/simulator/run",
            json={
                "preset_id": preset_id,
                "scenario_id": "wrong_thickness_fail",
                "step_delay_s": 0.02,
            },
        )
        assert run_res.status_code == 200

        # Wait briefly for fast simulated run to finish
        for _ in range(30):
            state = client.get("/api/state").json()["simulator"]
            if not state["running"]:
                break
            time.sleep(0.05)

        assert state["verification"]["status"] == "FAIL"
        gcode_res = client.post(
            "/api/gcode/process",
            json={
                "gcode": "G21 G90\nG0 X0 Y0\nG1 X50 Y0 F400",
                "use_latest_measurement": True,
                "confirmed_export": True,
            },
        )
        assert gcode_res.status_code == 403


def test_live_browser_measurement_evaluate():
    with TestClient(app) as client:
        presets = client.get("/api/presets").json()
        assert len(presets) >= 1
        preset_id = presets[0]["id"]

        res = client.post(
            "/api/measurements/evaluate",
            json={
                "preset_id": preset_id,
                "device": "IRIS-IQ-STUDIO",
                "board": "GLYPH-RP2040",
                "firmware_version": "2.0.0-rp2040-hal",
                "status": "IDLE",
                "origin_x_mm": 12.5,
                "origin_y_mm": 15.0,
                "skew_deg": 0.4,
                "thickness_mm": 3.0,
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["data_source"] == "LIVE_HARDWARE"
        assert body["measurement"] is not None
        assert body["measurement"]["origin_x_mm"] == 12.5
        assert body["measurement"]["thickness_mm"] == 3.0
        assert body["verification"] is not None
        assert body["live_hardware_state"]["data_source"] == "LIVE_HARDWARE"
        assert body["live_hardware_state"]["board"] == "GLYPH-RP2040"

