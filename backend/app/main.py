"""FastAPI application entrypoint for SHEETIQ Studio (Stage 1)."""

from __future__ import annotations

import math
import statistics
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .calibration import (
    CalibrationConfig,
    load_calibration,
    reset_calibration,
    save_calibration,
)
from .config import BASE_DIR, DEFAULT_API_HOST, DEFAULT_API_PORT, ensure_directories
from .database import (
    create_preset,
    delete_preset,
    export_measurements_csv,
    get_preset,
    init_db,
    list_error_logs,
    list_measurement_runs,
    list_presets,
    log_error,
)
from .firmware_manager import get_firmware_status
from .gcode import process_gcode
from .jobs import JobPresetBase
from .live_hardware_engine import LiveHardwareEngine
from .safety import ErrorCode, HARDWARE_POWER_CUTOFF_NOTICE, OperatingMode
from .serial_manager import SerialManager
from .simulator import (
    SIMULATOR_SCENARIOS,
    SheetSimulator,
    SimulatedSheetParams,
)
from .websocket import WebSocketManager

ws_manager = WebSocketManager()
simulator = SheetSimulator()
simulation_engine = simulator
serial_manager = SerialManager()
live_hardware_engine = LiveHardwareEngine(serial_manager)
active_operating_mode: str = "SIMULATION"  # "SIMULATION" | "LIVE_HARDWARE"

# Ensure DB & config directory exist even in serverless environments where lifespan may vary
ensure_directories()
init_db()
simulator.set_broadcaster(ws_manager.broadcast)
serial_manager.set_telemetry_callback(live_hardware_engine.handle_telemetry_event)
live_hardware_engine.stop_and_disconnect()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    import asyncio

    ensure_directories()
    init_db()
    simulator.set_broadcaster(ws_manager.broadcast)
    serial_manager.set_broadcaster(ws_manager.broadcast, loop=asyncio.get_running_loop())
    serial_manager.set_telemetry_callback(live_hardware_engine.handle_telemetry_event)
    yield


app = FastAPI(
    title="IRIS-IQ-STUDIO API",
    version="0.2.0-usb-bridge",
    description="Offline backend for IRIS-IQ-STUDIO (SHEETIQ) automatic sheet alignment, skew compensation & STM32C5 USB-CDC bridge.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_private_network_header(request, call_next):
    response = await call_next(request)
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


class SimulatorRunRequest(BaseModel):
    preset_id: int
    scenario_id: str | None = "aligned_mdf_pass"
    custom_params: SimulatedSheetParams | None = None
    step_delay_s: float = Field(default=0.32, ge=0.01, le=2.0)


class RepeatabilityRequest(BaseModel):
    preset_id: int
    runs: int = Field(default=5, ge=2, le=50)
    scenario_id: str | None = "skewed_acrylic_pass"
    custom_params: SimulatedSheetParams | None = None


class GcodeProcessRequest(BaseModel):
    gcode: str = Field(..., min_length=1)
    origin_x_mm: float | None = None
    origin_y_mm: float | None = None
    skew_deg: float | None = None
    use_latest_measurement: bool = True
    verified_export_allowed: bool | None = None
    confirmed_export: bool = False


class CalibrationUpdateRequest(BaseModel):
    config: CalibrationConfig
    mark_calibrated: bool = False


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "app": "IRIS-IQ-STUDIO",
        "stage": 1,
        "mode": active_operating_mode,
        "data_source": active_operating_mode,
        "hardware_connected": serial_manager.get_status().connected,
        "safety_notice": HARDWARE_POWER_CUTOFF_NOTICE,
    }


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    return {
        "active_mode": active_operating_mode,
        "simulation_state": simulation_engine.get_snapshot().model_dump(mode="json"),
        "live_hardware_state": live_hardware_engine.get_state().model_dump(mode="json"),
        "simulator": simulation_engine.get_snapshot().model_dump(mode="json"),
        "hardware": live_hardware_engine.get_status().model_dump(mode="json"),
    }


class OperatingModeRequest(BaseModel):
    mode: str = Field(..., pattern="^(SIMULATION|LIVE_HARDWARE)$")
    port: str | None = None


@app.post("/api/mode")
async def set_operating_mode(req: OperatingModeRequest) -> dict[str, Any]:
    global active_operating_mode
    if req.mode == "SIMULATION":
        # LIVE -> SIMULATION: send STOP if connected, disconnect USB, activate simulation
        hw, live_state = live_hardware_engine.stop_and_disconnect()
        active_operating_mode = "SIMULATION"
        return {
            "active_mode": active_operating_mode,
            "data_source": "SIMULATION",
            "simulation_state": simulation_engine.get_snapshot().model_dump(mode="json"),
            "live_hardware_state": live_state.model_dump(mode="json"),
            "simulator": simulation_engine.get_snapshot().model_dump(mode="json"),
            "hardware": hw.model_dump(mode="json"),
        }

    # SIMULATION -> LIVE: stop simulation, reset session, scan USB, connect & verify PING/PONG
    snap = await simulation_engine.stop_and_reset_for_live_mode()
    active_operating_mode = "LIVE_HARDWARE"
    hw, live_state = live_hardware_engine.activate_and_verify(port=req.port)
    return {
        "active_mode": active_operating_mode,
        "data_source": "LIVE_HARDWARE",
        "simulation_state": snap.model_dump(mode="json"),
        "live_hardware_state": live_state.model_dump(mode="json"),
        "simulator": snap.model_dump(mode="json"),
        "hardware": hw.model_dump(mode="json"),
    }


@app.get("/api/hardware/status")
def get_hardware_status() -> dict[str, Any]:
    return serial_manager.get_status().model_dump(mode="json")


@app.get("/api/hardware/live")
def get_live_hardware_state() -> dict[str, Any]:
    return live_hardware_engine.get_state().model_dump(mode="json")


@app.post("/api/hardware/scan")
def scan_hardware_ports() -> dict[str, Any]:
    return serial_manager.refresh_status(probe_dfu=True).model_dump(mode="json")


class HardwareConnectRequest(BaseModel):
    port: str | None = None
    auto_flash_dfu: bool = True


class FirmwareBuildRequest(BaseModel):
    preset: str = "Debug"
    target: str = "stm32c5"  # "stm32c5" | "rp2040"


class FirmwareFlashRequest(BaseModel):
    auto_build: bool = False
    target: str = "auto"  # "auto" | "stm32c5" | "rp2040"


@app.post("/api/hardware/connect")
async def connect_hardware(req: HardwareConnectRequest | None = None) -> dict[str, Any]:
    global active_operating_mode
    await simulation_engine.stop_and_reset_for_live_mode()
    active_operating_mode = "LIVE_HARDWARE"
    port = req.port if req else None
    auto_flash_dfu = req.auto_flash_dfu if req else True
    hw, _ = live_hardware_engine.activate_and_verify(
        port=port, auto_flash_dfu=auto_flash_dfu
    )
    return hw.model_dump(mode="json")


@app.get("/api/firmware/status")
def api_firmware_status() -> dict[str, Any]:
    return get_firmware_status().model_dump(mode="json")


@app.post("/api/firmware/build")
def api_firmware_build(req: FirmwareBuildRequest | None = None) -> dict[str, Any]:
    preset = req.preset if req else "Debug"
    target = req.target if req else "stm32c5"
    res = serial_manager.build_project_firmware(preset=preset, target=target)
    if not res.ok:
        log_error(
            mode=OperatingMode.HARDWARE.value,
            stage="FIRMWARE_BUILD",
            error_code=res.error_code or "BUILD_FAILED",
            message=res.message,
        )
    return res.model_dump(mode="json")


@app.post("/api/firmware/flash")
async def api_firmware_flash(req: FirmwareFlashRequest | None = None) -> dict[str, Any]:
    global active_operating_mode
    await simulation_engine.stop_and_reset_for_live_mode()
    active_operating_mode = "LIVE_HARDWARE"
    auto_build = req.auto_build if req else False
    target = req.target if req else "auto"
    flash_res, hw, live_state = live_hardware_engine.flash_and_activate(
        auto_build=auto_build, target=target
    )
    if not flash_res.ok:
        log_error(
            mode=OperatingMode.HARDWARE.value,
            stage="FIRMWARE_FLASH",
            error_code=flash_res.error_code or "DFU_FLASH_FAILED",
            message=flash_res.message,
        )
    return {
        "ok": flash_res.ok,
        "flash_result": flash_res.model_dump(mode="json"),
        "hardware": hw.model_dump(mode="json"),
        "live_hardware_state": live_state.model_dump(mode="json"),
    }


@app.post("/api/hardware/disconnect")
def disconnect_hardware() -> dict[str, Any]:
    hw, _ = live_hardware_engine.stop_and_disconnect()
    return hw.model_dump(mode="json")


@app.post("/api/hardware/command")
def send_hardware_command(payload: dict[str, Any]) -> dict[str, Any]:
    if active_operating_mode != "LIVE_HARDWARE":
        raise HTTPException(
            status_code=409,
            detail="Live commands are blocked in SIMULATION MODE. Switch to LIVE HARDWARE MODE first.",
        )
    resp = live_hardware_engine.execute_command(payload)
    if not resp.get("ok"):
        log_error(
            mode=OperatingMode.HARDWARE.value,
            stage="SERIAL",
            error_code=resp.get("error_code", ErrorCode.HARDWARE_NOT_READY.value),
            message=resp.get("message", "Hardware command failed."),
        )
    return resp


@app.post("/api/measurements/evaluate")
def evaluate_live_browser_measurement(payload: dict[str, Any]) -> dict[str, Any]:
    """Evaluate real hardware probe telemetry (from Browser Web Serial or local USB) using calibrated math & preset."""
    preset_id = payload.get("preset_id")
    telemetry = {k: v for k, v in payload.items() if k != "preset_id"}
    telemetry.setdefault("data_source", "LIVE_HARDWARE")
    live_hardware_engine.state.connection_state = "CONNECTED"
    live_hardware_engine.state.verified_pong = True
    live_hardware_engine.handle_telemetry_event(
        telemetry, preset_id=int(preset_id) if preset_id is not None else None
    )
    st = live_hardware_engine.state
    return {
        "ok": True,
        "data_source": "LIVE_HARDWARE",
        "measurement": st.measurement.model_dump(mode="json") if st.measurement else None,
        "verification": st.verification.model_dump(mode="json") if st.verification else None,
        "live_hardware_state": st.model_dump(mode="json"),
    }


@app.get("/api/simulator/scenarios")
def get_simulator_scenarios() -> list[dict[str, Any]]:
    return [s.model_dump(mode="json") for s in SIMULATOR_SCENARIOS.values()]


@app.post("/api/simulator/run")
async def run_simulator(req: SimulatorRunRequest) -> dict[str, Any]:
    if active_operating_mode != "SIMULATION":
        raise HTTPException(
            status_code=409,
            detail="Simulation commands are blocked in LIVE HARDWARE MODE. Switch to SIMULATION MODE first.",
        )
    preset = get_preset(req.preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail=f"Job preset {req.preset_id} not found.")

    if req.custom_params is not None:
        params = req.custom_params
    elif req.scenario_id and req.scenario_id in SIMULATOR_SCENARIOS:
        params = SIMULATOR_SCENARIOS[req.scenario_id]
    else:
        raise HTTPException(status_code=400, detail=f"Unknown simulator scenario '{req.scenario_id}'.")

    try:
        snap = await simulator.start_run(params=params, preset=preset, step_delay_s=req.step_delay_s)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return snap.model_dump(mode="json")


@app.post("/api/stop")
async def trigger_emergency_stop() -> dict[str, Any]:
    snap = await simulator.emergency_stop()
    hw_status = serial_manager.get_status()
    hw_stop_resp = None
    if hw_status.connected:
        hw_stop_resp = live_hardware_engine.execute_command({"command": "STOP"})
    live_hardware_engine.state.emergency_stop_active = True
    live_hardware_engine.state.running = False
    live_hardware_engine.state.stage = "STOPPED"
    live_hardware_engine.state.motor_status = "STOPPED"
    live_hardware_engine.state.motor_signals = {ax: "STOPPED" for ax in ("A", "B", "L", "T")}
    return {
        "ok": True,
        "simulator": snap.model_dump(mode="json"),
        "live_hardware_state": live_hardware_engine.get_state().model_dump(mode="json"),
        "hardware_stop_sent": hw_status.connected,
        "hardware_response": hw_stop_resp,
        "hardware_message": (
            "STOP sent over USB-CDC serial."
            if hw_status.connected
            else "No STM32 USB-CDC port connected; simulated motion halted. Cut physical power if hardware is energized."
        ),
    }


@app.post("/api/stop/clear")
async def clear_emergency_stop() -> dict[str, Any]:
    snap = await simulator.clear_emergency_stop()
    live_hardware_engine.state.emergency_stop_active = False
    if live_hardware_engine.state.stage == "STOPPED":
        live_hardware_engine.state.stage = "IDLE"
        live_hardware_engine.state.motor_status = (
            "READY" if serial_manager.get_status().connected else "DISCONNECTED"
        )
    return snap.model_dump(mode="json")


@app.get("/api/presets")
def api_list_presets() -> list[dict[str, Any]]:
    return [p.model_dump(mode="json") for p in list_presets()]


@app.post("/api/presets", status_code=201)
def api_create_preset(data: JobPresetBase) -> dict[str, Any]:
    return create_preset(data).model_dump(mode="json")


@app.delete("/api/presets/{preset_id}")
def api_delete_preset(preset_id: int) -> dict[str, Any]:
    deleted = delete_preset(preset_id)
    if not deleted:
        raise HTTPException(
            status_code=400,
            detail="Preset not found or is a protected default preset.",
        )
    return {"ok": True, "deleted_id": preset_id}


@app.get("/api/calibration")
def api_get_calibration() -> dict[str, Any]:
    return load_calibration().model_dump(mode="json")


@app.put("/api/calibration")
def api_save_calibration(req: CalibrationUpdateRequest) -> dict[str, Any]:
    saved = save_calibration(req.config, mark_calibrated=req.mark_calibrated)
    return saved.model_dump(mode="json")


@app.post("/api/calibration/reset")
def api_reset_calibration() -> dict[str, Any]:
    return reset_calibration().model_dump(mode="json")


@app.post("/api/repeatability/run")
def api_run_repeatability(req: RepeatabilityRequest) -> dict[str, Any]:
    if simulator.get_snapshot().emergency_stop_active:
        raise HTTPException(
            status_code=409,
            detail="Emergency STOP is active. Clear Emergency STOP before running repeatability tests.",
        )
    preset = get_preset(req.preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail=f"Job preset {req.preset_id} not found.")

    if req.custom_params is not None:
        params = req.custom_params
    elif req.scenario_id and req.scenario_id in SIMULATOR_SCENARIOS:
        params = SIMULATOR_SCENARIOS[req.scenario_id]
    else:
        raise HTTPException(status_code=400, detail=f"Unknown simulator scenario '{req.scenario_id}'.")

    calib = load_calibration()
    batch_id = f"SIM-{uuid.uuid4().hex[:8].upper()}"
    runs_out: list[dict[str, Any]] = []

    for i in range(1, req.runs + 1):
        meas, ver, run_id = simulator.evaluate_instant(
            params=params,
            preset=preset,
            calib=calib,
            persist=True,
            repeatability_batch_id=batch_id,
        )
        runs_out.append(
            {
                "run_index": i,
                "run_id": run_id,
                "mode": OperatingMode.SIMULATED.value,
                "skew_deg": meas.skew_deg,
                "thickness_mm": meas.thickness_mm,
                "origin_x_mm": meas.origin_x_mm,
                "origin_y_mm": meas.origin_y_mm,
                "status": ver.status,
            }
        )

    def summarize(vals: list[float]) -> dict[str, float]:
        mean_v = statistics.mean(vals)
        stdev_v = statistics.stdev(vals) if len(vals) > 1 else 0.0
        min_v = min(vals)
        max_v = max(vals)
        return {
            "mean": round(mean_v, 4),
            "stdev": round(stdev_v, 4),
            "min": round(min_v, 4),
            "max": round(max_v, 4),
            "range": round(max_v - min_v, 4),
        }

    return {
        "batch_id": batch_id,
        "mode": OperatingMode.SIMULATED.value,
        "is_simulated": True,
        "scenario_label": params.label,
        "preset_name": preset.name,
        "count": len(runs_out),
        "runs": runs_out,
        "stats": {
            "skew_deg": summarize([r["skew_deg"] for r in runs_out]),
            "thickness_mm": summarize([r["thickness_mm"] for r in runs_out]),
            "origin_x_mm": summarize([r["origin_x_mm"] for r in runs_out]),
            "origin_y_mm": summarize([r["origin_y_mm"] for r in runs_out]),
        },
    }


@app.post("/api/gcode/process")
def api_process_gcode(req: GcodeProcessRequest) -> dict[str, Any]:
    snap = simulator.get_snapshot()
    live_state = live_hardware_engine.get_state()
    if active_operating_mode == "LIVE_HARDWARE":
        active_meas = live_state.measurement
        active_ver = live_state.verification
        estop_active = live_state.emergency_stop_active
    else:
        active_meas = snap.measurement
        active_ver = snap.verification
        estop_active = snap.emergency_stop_active

    if req.use_latest_measurement:
        if active_meas is not None:
            origin_x = active_meas.origin_x_mm
            origin_y = active_meas.origin_y_mm
            skew_deg = active_meas.skew_deg
            export_allowed = bool(active_ver and active_ver.export_allowed and not estop_active)
            block_reason = (
                None
                if export_allowed
                else (
                    "Emergency STOP active."
                    if estop_active
                    else (active_ver.summary if active_ver else "Verification incomplete.")
                )
            )
        elif req.origin_x_mm is not None and req.origin_y_mm is not None and req.skew_deg is not None:
            # Stateless serverless fallback using client's active session measurement
            origin_x = req.origin_x_mm
            origin_y = req.origin_y_mm
            skew_deg = req.skew_deg
            export_allowed = bool(req.verified_export_allowed and not estop_active)
            block_reason = (
                None
                if export_allowed
                else "Active measurement failed verification or Emergency STOP is active."
            )
        else:
            raise HTTPException(
                status_code=400,
                detail="No active measurement available. Run a measurement first or provide manual coordinates.",
            )
    else:
        if req.origin_x_mm is None or req.origin_y_mm is None or req.skew_deg is None:
            raise HTTPException(
                status_code=400,
                detail="origin_x_mm, origin_y_mm, and skew_deg are required when use_latest_measurement is false.",
            )
        origin_x = req.origin_x_mm
        origin_y = req.origin_y_mm
        skew_deg = req.skew_deg
        export_allowed = not estop_active
        block_reason = "Emergency STOP active." if estop_active else None

    result = process_gcode(
        req.gcode,
        origin_x_mm=origin_x,
        origin_y_mm=origin_y,
        skew_deg=skew_deg,
    )
    payload = result.model_dump(mode="json")
    payload["export_allowed"] = bool(result.valid and export_allowed)
    payload["export_block_reason"] = (
        "G-code contains unsupported or invalid lines."
        if not result.valid
        else block_reason
    )
    if req.confirmed_export and not payload["export_allowed"]:
        raise HTTPException(status_code=403, detail=payload["export_block_reason"] or "G-code export blocked.")
    return payload


@app.get("/api/history")
def api_history(
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    mode: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[dict[str, Any]]:
    return list_measurement_runs(search=search, status=status, mode=mode, limit=limit)


@app.get("/api/history/export.csv")
def api_export_csv(
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    mode: str | None = Query(default=None),
) -> PlainTextResponse:
    csv_text = export_measurements_csv(search=search, status=status, mode=mode)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sheetiq_measurements.csv"'},
    )


@app.get("/api/errors")
def api_error_logs(limit: int = Query(default=100, ge=1, le=500)) -> list[dict[str, Any]]:
    return list_error_logs(limit=limit)


@app.websocket("/ws/telemetry")
async def telemetry_ws(websocket: WebSocket) -> None:
    await ws_manager.connect(websocket)
    try:
        await websocket.send_json(
            {"type": "state", "payload": simulator.get_snapshot().model_dump(mode="json")}
        )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception:
        await ws_manager.disconnect(websocket)


FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"
if FRONTEND_DIST_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST_DIR), html=True), name="frontend")


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("app.main:app", host=DEFAULT_API_HOST, port=DEFAULT_API_PORT, reload=False)
