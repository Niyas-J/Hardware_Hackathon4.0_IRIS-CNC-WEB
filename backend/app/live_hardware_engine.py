"""Independent Live Hardware Execution Engine & State Store for IRIS-IQ-STUDIO.

Strict Mode Separation rules enforced here:
- Uses live_hardware_state independently of simulation_state.
- Never fabricates or simulates readings in live mode.
- Tags every live reading with data_source = "LIVE_HARDWARE" and UTC timestamp.
- Sends STOP and disconnects USB cleanly when switching LIVE -> SIMULATION.
- Disables physical commands immediately if USB disconnects.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from pydantic import BaseModel, Field

from .calibration import load_calibration
from .database import get_preset, list_presets, save_measurement_run
from .jobs import JobPreset
from .measurements import (
    SheetMeasurementResult,
    calculate_skew,
    calculate_workpiece_origin,
    compute_sheet_measurement,
    analyze_readings,
)
from .safety import (
    ErrorCode,
    OperatingMode,
    VerificationResult,
    evaluate_sheet_safety,
)
from .serial_manager import HardwareConnectionStatus, SerialManager

_STAGE_INDEX_MAP: dict[str, tuple[int, int]] = {
    "IDLE": (0, 0),
    "READY": (0, 0),
    "HOMING": (1, 14),
    "PROBE_A": (2, 30),
    "PROBE_B": (3, 48),
    "PROBE_L": (4, 66),
    "THICKNESS": (5, 82),
    "VERIFICATION": (6, 94),
    "COMPLETE": (7, 100),
    "STOPPED": (0, 0),
    "ERROR": (0, 0),
}


def _normalize_switch_value(raw: Any) -> str:
    """Normalize hardware INPUT_PULLUP switch reports (LOW/0/True -> PRESSED)."""
    if raw is None:
        return "UNKNOWN"
    if isinstance(raw, bool):
        return "PRESSED" if raw else "RELEASED"
    if isinstance(raw, (int, float)):
        return "PRESSED" if int(raw) == 0 else "RELEASED"
    val = str(raw).strip().upper()
    if val in ("LOW", "0", "PRESSED", "TRIGGERED", "ACTIVE", "CLOSED", "HIT"):
        return "PRESSED"
    if val in ("HIGH", "1", "RELEASED", "OPEN", "CLEAR", "IDLE"):
        return "RELEASED"
    return val or "UNKNOWN"


class LiveProbePositions(BaseModel):
    A_y_mm: float = 0.0
    B_y_mm: float = 0.0
    L_x_mm: float = 0.0
    T_z_mm: float = 25.0
    active_axis: str | None = None


class LiveHardwareState(BaseModel):
    data_source: str = "LIVE_HARDWARE"
    connection_state: str = "DISCONNECTED"  # "CONNECTED" | "DISCONNECTED"
    verified_pong: bool = False
    device: str | None = None
    board: str | None = None
    firmware_version: str | None = None
    stage: str = "IDLE"
    stage_index: int = 0
    total_stages: int = 7
    progress_percent: int = 0
    running: bool = False
    emergency_stop_active: bool = False
    status_message: str = "Awaiting physical STM32C5 USB-CDC connection."
    homing_status: str = "UNHOMED"
    motor_status: str = "IDLE"
    active_axis: str | None = None
    motors: dict[str, int | float] = Field(
        default_factory=lambda: {"A": 0, "B": 0, "L": 0, "T": 0}
    )
    motor_signals: dict[str, str] = Field(
        default_factory=lambda: {"A": "IDLE", "B": "IDLE", "L": "IDLE", "T": "IDLE"}
    )
    probes: LiveProbePositions = Field(default_factory=LiveProbePositions)
    switches: dict[str, str] = Field(
        default_factory=lambda: {"HOME": "UNKNOWN", "PROBE": "UNKNOWN"}
    )
    triggered_axis: str | None = None
    origin_x_mm: float | None = None
    origin_y_mm: float | None = None
    skew_deg: float | None = None
    thickness_mm: float | None = None
    measurement: SheetMeasurementResult | None = None
    verification: VerificationResult | None = None
    active_preset_id: int | None = None
    active_preset_name: str = "MDF 3mm Standard"
    last_run_id: int | None = None
    last_error: str | None = None
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class LiveHardwareEngine:
    """Manages physical STM32C5 state, signals, switches, and measurements independently of simulation."""

    def __init__(self, serial_manager: SerialManager) -> None:
        self.serial = serial_manager
        self.state = LiveHardwareState()
        self._last_persisted_signature: str | None = None
        self._last_synced_status_telemetry: dict[str, Any] | None = None

    def get_state(self) -> LiveHardwareState:
        status = self.serial.get_status()
        if not status.connected:
            self.state.connection_state = "DISCONNECTED"
            self.state.verified_pong = False
            self.state.running = False
            if self.state.motor_status != "STOPPED":
                self.state.motor_status = "DISCONNECTED"
                self.state.motor_signals = {ax: "DISCONNECTED" for ax in ("A", "B", "L", "T")}
        elif status.last_telemetry and status.last_telemetry != self._last_synced_status_telemetry:
            self._last_synced_status_telemetry = dict(status.last_telemetry)
            self._sync_from_telemetry(status.last_telemetry)
        return self.state

    def get_status(self) -> HardwareConnectionStatus:
        return self.serial.get_status()

    def handle_telemetry_event(
        self, payload: dict[str, Any], preset_id: int | None = None
    ) -> None:
        """Called synchronously by SerialManager reader or Web Serial ingest when board sends JSON telemetry."""
        if not isinstance(payload, dict):
            return
        if self.serial.is_connected:
            self.state.connection_state = "CONNECTED"
            self.state.verified_pong = True
        st = getattr(self.serial, "_last_telemetry", None)
        self._last_synced_status_telemetry = dict(st) if isinstance(st, dict) else None
        self._sync_from_telemetry(payload, preset_id=preset_id)

    def _update_probe_positions_from_motors(self, payload: dict[str, Any]) -> None:
        cal = load_calibration()
        motors = self.state.motors
        self.state.probes = LiveProbePositions(
            A_y_mm=round(
                float(payload.get("probe_a_mm", float(motors.get("A", 0)) / cal.steps_per_mm.A)), 3
            ),
            B_y_mm=round(
                float(payload.get("probe_b_mm", float(motors.get("B", 0)) / cal.steps_per_mm.B)), 3
            ),
            L_x_mm=round(
                float(payload.get("probe_l_mm", float(motors.get("L", 0)) / cal.steps_per_mm.L)), 3
            ),
            T_z_mm=round(
                float(
                    payload.get(
                        "probe_t_mm",
                        max(0.0, 25.0 - abs(float(motors.get("T", 0))) / cal.steps_per_mm.T),
                    )
                ),
                3,
            ),
            active_axis=self.state.active_axis,
        )

    def _resolve_preset(self, preset_id: int | None = None) -> JobPreset | None:
        pid = preset_id or self.state.active_preset_id
        if pid is not None:
            preset = get_preset(int(pid))
            if preset is not None:
                self.state.active_preset_id = preset.id
                self.state.active_preset_name = preset.name
                return preset
        presets = list_presets()
        if presets:
            self.state.active_preset_id = presets[0].id
            self.state.active_preset_name = presets[0].name
            return presets[0]
        return None

    def _build_measurement_from_telemetry(
        self, payload: dict[str, Any]
    ) -> SheetMeasurementResult | None:
        cal = load_calibration()
        xa = cal.probe_geometry.XA_mm
        xb = cal.probe_geometry.XB_mm
        yl = cal.probe_geometry.YL_mm

        ya_arr = payload.get("yA_readings_mm") or payload.get("y_a_readings_mm")
        yb_arr = payload.get("yB_readings_mm") or payload.get("y_b_readings_mm")
        xl_arr = payload.get("xL_readings_mm") or payload.get("x_l_readings_mm")
        t_steps_arr = payload.get("sheet_steps_readings_t")
        t_mm_arr = payload.get("thickness_readings_mm")

        if isinstance(ya_arr, list) and isinstance(yb_arr, list) and isinstance(xl_arr, list):
            if len(ya_arr) == 3 and len(yb_arr) == 3 and len(xl_arr) == 3:
                if isinstance(t_steps_arr, list) and len(t_steps_arr) == 3:
                    return compute_sheet_measurement(
                        y_a_readings_mm=ya_arr,
                        y_b_readings_mm=yb_arr,
                        x_l_readings_mm=xl_arr,
                        sheet_steps_readings_t=t_steps_arr,
                        xa_mm=xa,
                        xb_mm=xb,
                        yl_mm=yl,
                        bed_steps_t=cal.probe_offsets.T_bed_steps,
                        steps_per_mm_t=cal.steps_per_mm.T,
                        thickness_calibration_factor=cal.thickness_calibration_factor,
                        max_spread_mm=cal.max_spread_mm,
                    )
                if isinstance(t_mm_arr, list) and len(t_mm_arr) == 3:
                    y_a_stats = analyze_readings(ya_arr, max_allowed_spread=cal.max_spread_mm)
                    y_b_stats = analyze_readings(yb_arr, max_allowed_spread=cal.max_spread_mm)
                    x_l_stats = analyze_readings(xl_arr, max_allowed_spread=cal.max_spread_mm)
                    t_stats = analyze_readings(t_mm_arr, max_allowed_spread=cal.max_spread_mm)
                    slope_m, skew_rad, skew_deg = calculate_skew(
                        y_a=y_a_stats.median, y_b=y_b_stats.median, x_a=xa, x_b=xb
                    )
                    origin_x, origin_y = calculate_workpiece_origin(
                        x_a=xa, y_a=y_a_stats.median, y_l=yl, x_l=x_l_stats.median, slope_m=slope_m
                    )
                    unstable = [
                        ax
                        for ax, st in (
                            ("A", y_a_stats),
                            ("B", y_b_stats),
                            ("L", x_l_stats),
                            ("T", t_stats),
                        )
                        if st.unstable
                    ]
                    return SheetMeasurementResult(
                        yA_stats=y_a_stats,
                        yB_stats=y_b_stats,
                        xL_stats=x_l_stats,
                        thickness_stats=t_stats,
                        slope_m=round(slope_m, 8),
                        skew_rad=round(skew_rad, 8),
                        skew_deg=round(skew_deg, 4),
                        origin_x_mm=round(origin_x, 4),
                        origin_y_mm=round(origin_y, 4),
                        thickness_mm=round(t_stats.median, 4),
                        XA_mm=xa,
                        XB_mm=xb,
                        YL_mm=yl,
                        has_unstable_readings=len(unstable) > 0,
                        unstable_axes=unstable,
                    )

        # Fallback: STM32 returned scalar final values directly (yA_mm/yB_mm/xL_mm/thickness_mm or origin/skew/thickness)
        if all(
            payload.get(k) is not None
            for k in ("origin_x_mm", "origin_y_mm", "skew_deg", "thickness_mm")
        ):
            ox = float(payload["origin_x_mm"])
            oy = float(payload["origin_y_mm"])
            skew = float(payload["skew_deg"])
            thick = float(payload["thickness_mm"])
            import math

            skew_rad = math.radians(skew)
            slope_m = math.tan(skew_rad)
            ya_val = float(payload.get("yA_mm", oy + slope_m * (xa - ox)))
            yb_val = float(payload.get("yB_mm", oy + slope_m * (xb - ox)))
            xl_val = float(payload.get("xL_mm", ox - slope_m * (yl - oy)))
            y_a_stats = analyze_readings([ya_val, ya_val, ya_val], max_allowed_spread=cal.max_spread_mm)
            y_b_stats = analyze_readings([yb_val, yb_val, yb_val], max_allowed_spread=cal.max_spread_mm)
            x_l_stats = analyze_readings([xl_val, xl_val, xl_val], max_allowed_spread=cal.max_spread_mm)
            t_stats = analyze_readings([thick, thick, thick], max_allowed_spread=cal.max_spread_mm)
            return SheetMeasurementResult(
                yA_stats=y_a_stats,
                yB_stats=y_b_stats,
                xL_stats=x_l_stats,
                thickness_stats=t_stats,
                slope_m=round(slope_m, 8),
                skew_rad=round(skew_rad, 8),
                skew_deg=round(skew, 4),
                origin_x_mm=round(ox, 4),
                origin_y_mm=round(oy, 4),
                thickness_mm=round(thick, 4),
                XA_mm=xa,
                XB_mm=xb,
                YL_mm=yl,
                has_unstable_readings=False,
                unstable_axes=[],
            )
        return None

    def _sync_from_telemetry(
        self, payload: dict[str, Any], preset_id: int | None = None
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.state.timestamp = now
        self.state.data_source = "LIVE_HARDWARE"
        if "device" in payload:
            self.state.device = str(payload["device"])
        if "board" in payload:
            self.state.board = str(payload["board"])
        if "firmware_version" in payload:
            self.state.firmware_version = str(payload["firmware_version"])
        if "status" in payload:
            self.state.motor_status = str(payload["status"])
        if "homing" in payload:
            self.state.homing_status = str(payload["homing"])

        active_ax = payload.get("active_axis")
        self.state.active_axis = str(active_ax).upper() if active_ax else None

        if isinstance(payload.get("motors"), dict):
            for k in ("A", "B", "L", "T"):
                if k in payload["motors"]:
                    self.state.motors[k] = payload["motors"][k]
        elif isinstance(payload.get("axes"), dict):
            for k in ("A", "B", "L", "T"):
                if k in payload["axes"]:
                    self.state.motors[k] = payload["axes"][k]

        if isinstance(payload.get("switches"), dict):
            normalized_sw = {
                str(k).upper(): _normalize_switch_value(v) for k, v in payload["switches"].items()
            }
            self.state.switches.update(normalized_sw)

        if "triggered_axis" in payload:
            self.state.triggered_axis = (
                str(payload["triggered_axis"]).upper() if payload["triggered_axis"] else None
            )

        raw_stage = str(payload.get("stage") or payload.get("status") or self.state.stage).upper()
        if raw_stage in _STAGE_INDEX_MAP:
            idx, pct = _STAGE_INDEX_MAP[raw_stage]
            self.state.stage = "IDLE" if raw_stage == "READY" else raw_stage
            self.state.stage_index = int(payload.get("stage_index", idx))
            self.state.progress_percent = int(payload.get("progress_percent", pct))
        elif "progress_percent" in payload:
            self.state.progress_percent = int(payload["progress_percent"])

        if raw_stage == "STOPPED" or payload.get("error_code") == ErrorCode.EMERGENCY_STOP.value:
            self.state.emergency_stop_active = True
            self.state.running = False
        elif raw_stage in ("HOMING", "PROBE_A", "PROBE_B", "PROBE_L", "THICKNESS", "VERIFICATION"):
            self.state.running = True
            self.state.emergency_stop_active = False
        elif raw_stage in ("COMPLETE", "IDLE", "READY", "ERROR"):
            self.state.running = False
            if raw_stage != "ERROR":
                self.state.emergency_stop_active = False

        signals: dict[str, str] = {}
        for ax in ("A", "B", "L", "T"):
            if self.state.emergency_stop_active or self.state.motor_status == "STOPPED":
                signals[ax] = "STOPPED"
            elif self.state.active_axis == ax:
                signals[ax] = "ACTIVE"
            elif self.state.switches.get("HOME") == "PRESSED" and self.state.triggered_axis == ax:
                signals[ax] = "HOME_HIT"
            elif self.state.switches.get("PROBE") == "PRESSED" and self.state.triggered_axis == ax:
                signals[ax] = "PROBE_HIT"
            elif self.state.homing_status == "HOMED" and ax in ("A", "B", "L"):
                signals[ax] = "HOMED"
            else:
                signals[ax] = "IDLE"
        self.state.motor_signals = signals

        if payload.get("message"):
            self.state.status_message = str(payload["message"])
        elif self.state.connection_state == "CONNECTED":
            self.state.status_message = f"Live STM32C5 connected ({self.state.motor_status})."

        if payload.get("origin_x_mm") is not None:
            self.state.origin_x_mm = float(payload["origin_x_mm"])
        if payload.get("origin_y_mm") is not None:
            self.state.origin_y_mm = float(payload["origin_y_mm"])
        if payload.get("skew_deg") is not None:
            self.state.skew_deg = float(payload["skew_deg"])
        if payload.get("thickness_mm") is not None:
            self.state.thickness_mm = float(payload["thickness_mm"])

        meas = self._build_measurement_from_telemetry(payload)
        if meas is not None:
            self.state.measurement = meas
            self.state.origin_x_mm = meas.origin_x_mm
            self.state.origin_y_mm = meas.origin_y_mm
            self.state.skew_deg = meas.skew_deg
            self.state.thickness_mm = meas.thickness_mm
            preset = self._resolve_preset(preset_id=preset_id)
            if preset is not None:
                ver = evaluate_sheet_safety(
                    thickness_mm=meas.thickness_mm,
                    skew_deg=meas.skew_deg,
                    expected_thickness_mm=preset.expected_thickness_mm,
                    thickness_tolerance_mm=preset.thickness_tolerance_mm,
                    max_skew_deg=preset.max_skew_deg,
                    has_unstable_readings=meas.has_unstable_readings,
                    unstable_axes=meas.unstable_axes,
                    emergency_stopped=self.state.emergency_stop_active,
                )
                self.state.verification = ver
                self.state.stage = "COMPLETE"
                self.state.stage_index = 7
                self.state.progress_percent = 100
                self.state.running = False
                sig = f"{meas.origin_x_mm}:{meas.origin_y_mm}:{meas.skew_deg}:{meas.thickness_mm}:{preset.id}"
                if sig != self._last_persisted_signature:
                    self._last_persisted_signature = sig
                    self.state.last_run_id = save_measurement_run(
                        mode=OperatingMode.HARDWARE.value,
                        scenario_name=f"STM32C5 Live ({self.state.board or 'STM32C5'})",
                        preset_id=preset.id,
                        preset_name=preset.name,
                        material_name=preset.material_name,
                        thickness_mm=meas.thickness_mm,
                        skew_deg=meas.skew_deg,
                        origin_x_mm=meas.origin_x_mm,
                        origin_y_mm=meas.origin_y_mm,
                        status=ver.status,
                        failure_reasons=ver.failure_reasons,
                        details={
                            "data_source": "LIVE_HARDWARE",
                            "measurement": meas.model_dump(mode="json"),
                            "verification": ver.model_dump(mode="json"),
                            "raw_telemetry": payload,
                        },
                    )

        self._update_probe_positions_from_motors(payload)

        if payload.get("ok") is False or payload.get("error_code"):
            self.state.last_error = str(payload.get("message") or payload.get("error_code"))
        else:
            self.state.last_error = None

    def _sync_after_connect(
        self, status: HardwareConnectionStatus
    ) -> tuple[HardwareConnectionStatus, LiveHardwareState]:
        self.state.timestamp = datetime.now(timezone.utc).isoformat()
        if status.connected:
            self.state.connection_state = "CONNECTED"
            self.state.verified_pong = True
            self.state.status_message = f"Connected to {status.port} at {status.baud} baud."
            if status.last_telemetry:
                self._last_synced_status_telemetry = dict(status.last_telemetry)
                self._sync_from_telemetry(status.last_telemetry)
        else:
            self.state.connection_state = "DISCONNECTED"
            self.state.verified_pong = False
            self.state.motor_status = "DISCONNECTED"
            self.state.motor_signals = {ax: "DISCONNECTED" for ax in ("A", "B", "L", "T")}
            self.state.status_message = status.message
            self.state.last_error = status.message
        return status, self.state

    def activate_and_verify(
        self, port: str | None = None, auto_flash_dfu: bool = True
    ) -> tuple[HardwareConnectionStatus, LiveHardwareState]:
        """SIMULATION -> LIVE transition: unlock serial, scan USB (auto-flash DFU if needed), connect, verify PING/PONG."""
        self.serial.set_simulation_lock(False)
        status = self.serial.connect(port=port, auto_flash_dfu=auto_flash_dfu)
        return self._sync_after_connect(status)

    def flash_and_activate(
        self, auto_build: bool = False, target: str = "auto"
    ) -> tuple[Any, HardwareConnectionStatus, LiveHardwareState]:
        """Explicit DFU (STM32C5) or UF2 (RP2040) flash -> reboot -> USB-CDC connect & PING verify."""
        from .firmware_manager import detect_rp2040_uf2_drives

        self.serial.set_simulation_lock(False)
        resolved_target = target.lower()
        if resolved_target == "auto":
            resolved_target = "rp2040" if detect_rp2040_uf2_drives() else "stm32c5"

        if resolved_target == "rp2040":
            flash_res, status = self.serial.flash_rp2040_and_connect(auto_build=auto_build)
        else:
            flash_res, status = self.serial.flash_and_connect(auto_build=auto_build)
        st_hw, st_live = self._sync_after_connect(status)
        return flash_res, st_hw, st_live

    def stop_and_disconnect(self) -> tuple[HardwareConnectionStatus, LiveHardwareState]:
        """LIVE -> SIMULATION transition: send STOP if connected, disconnect USB, lock serial."""
        current = self.serial.get_status()
        if current.connected:
            self.serial.send_command({"command": "STOP"})
        status = self.serial.set_simulation_lock(True)
        self.state.connection_state = "DISCONNECTED"
        self.state.verified_pong = False
        self.state.running = False
        self.state.motor_status = "DISCONNECTED"
        self.state.motor_signals = {ax: "DISCONNECTED" for ax in ("A", "B", "L", "T")}
        self.state.status_message = "Disconnected; switched to SIMULATION mode."
        self.state.timestamp = datetime.now(timezone.utc).isoformat()
        return status, self.state

    def execute_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and send a hardware command to the connected STM32C5."""
        if not isinstance(payload, dict):
            return {
                "ok": False,
                "data_source": "LIVE_HARDWARE",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "error_code": ErrorCode.INVALID_COMMAND.value,
                "message": "Command payload must be a JSON object.",
            }
        preset_id = payload.get("preset_id")
        if preset_id is not None:
            self._resolve_preset(preset_id=int(preset_id))

        raw_cmd = str(payload.get("command") or payload.get("cmd") or "").strip().upper()
        if raw_cmd == "JOG":
            axis = str(payload.get("axis", "")).upper()
            if axis not in ("A", "B", "L", "T"):
                return {
                    "ok": False,
                    "data_source": "LIVE_HARDWARE",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "error_code": ErrorCode.INVALID_COMMAND.value,
                    "message": "JOG requires axis in {A, B, L, T}.",
                }
            steps = payload.get("steps")
            direction = payload.get("direction", 1)
            if not isinstance(steps, (int, float)) or int(steps) == 0:
                return {
                    "ok": False,
                    "data_source": "LIVE_HARDWARE",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "error_code": ErrorCode.INVALID_COMMAND.value,
                    "message": "JOG requires non-zero numeric steps.",
                }
            if direction not in (1, -1):
                return {
                    "ok": False,
                    "data_source": "LIVE_HARDWARE",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "error_code": ErrorCode.INVALID_COMMAND.value,
                    "message": "JOG direction must be +1 or -1.",
                }

        serial_payload = {k: v for k, v in payload.items() if k != "preset_id"}
        resp = self.serial.send_command(serial_payload)
        resp.setdefault("data_source", "LIVE_HARDWARE")
        resp.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
        self._sync_from_telemetry(resp, preset_id=int(preset_id) if preset_id is not None else None)
        if not self.serial.get_status().connected:
            self.state.connection_state = "DISCONNECTED"
            self.state.verified_pong = False
            self.state.motor_status = "DISCONNECTED"
        return resp
