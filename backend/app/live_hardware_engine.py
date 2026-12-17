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

from .safety import ErrorCode
from .serial_manager import HardwareConnectionStatus, SerialManager


class LiveHardwareState(BaseModel):
    data_source: str = "LIVE_HARDWARE"
    connection_state: str = "DISCONNECTED"  # "CONNECTED" | "DISCONNECTED"
    verified_pong: bool = False
    device: str | None = None
    board: str | None = None
    firmware_version: str | None = None
    homing_status: str = "UNHOMED"
    motor_status: str = "IDLE"
    motors: dict[str, int | str] = Field(
        default_factory=lambda: {"A": 0, "B": 0, "L": 0, "T": 0}
    )
    switches: dict[str, str] = Field(
        default_factory=lambda: {"HOME": "UNKNOWN", "PROBE": "UNKNOWN"}
    )
    triggered_axis: str | None = None
    origin_x_mm: float | None = None
    origin_y_mm: float | None = None
    skew_deg: float | None = None
    thickness_mm: float | None = None
    last_error: str | None = None
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class LiveHardwareEngine:
    """Manages physical STM32C5 state and commands independently of the simulator."""

    def __init__(self, serial_manager: SerialManager) -> None:
        self.serial = serial_manager
        self.state = LiveHardwareState()

    def get_state(self) -> LiveHardwareState:
        status = self.serial.get_status()
        if not status.connected:
            self.state.connection_state = "DISCONNECTED"
            self.state.verified_pong = False
        return self.state

    def get_status(self) -> HardwareConnectionStatus:
        return self.serial.get_status()

    def _sync_from_telemetry(self, payload: dict[str, Any]) -> None:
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
        if isinstance(payload.get("motors"), dict):
            self.state.motors = dict(payload["motors"])
        elif isinstance(payload.get("axes"), dict):
            self.state.motors = dict(payload["axes"])
        if isinstance(payload.get("switches"), dict):
            self.state.switches = {str(k): str(v) for k, v in payload["switches"].items()}
        if "triggered_axis" in payload:
            self.state.triggered_axis = payload["triggered_axis"]
        if payload.get("origin_x_mm") is not None:
            self.state.origin_x_mm = float(payload["origin_x_mm"])
        if payload.get("origin_y_mm") is not None:
            self.state.origin_y_mm = float(payload["origin_y_mm"])
        if payload.get("skew_deg") is not None:
            self.state.skew_deg = float(payload["skew_deg"])
        if payload.get("thickness_mm") is not None:
            self.state.thickness_mm = float(payload["thickness_mm"])
        if payload.get("ok") is False or payload.get("error_code"):
            self.state.last_error = str(payload.get("message") or payload.get("error_code"))
        else:
            self.state.last_error = None

    def activate_and_verify(self, port: str | None = None) -> tuple[HardwareConnectionStatus, LiveHardwareState]:
        """SIMULATION -> LIVE transition: unlock serial, scan USB, connect, verify PING/PONG."""
        self.serial.set_simulation_lock(False)
        status = self.serial.connect(port=port)
        self.state.timestamp = datetime.now(timezone.utc).isoformat()
        if status.connected:
            self.state.connection_state = "CONNECTED"
            self.state.verified_pong = True
            if status.last_telemetry:
                self._sync_from_telemetry(status.last_telemetry)
        else:
            self.state.connection_state = "DISCONNECTED"
            self.state.verified_pong = False
            self.state.last_error = status.message
        return status, self.state

    def stop_and_disconnect(self) -> tuple[HardwareConnectionStatus, LiveHardwareState]:
        """LIVE -> SIMULATION transition: send STOP if connected, disconnect USB, lock serial."""
        current = self.serial.get_status()
        if current.connected:
            self.serial.send_command({"command": "STOP"})
        status = self.serial.set_simulation_lock(True)
        self.state.connection_state = "DISCONNECTED"
        self.state.verified_pong = False
        self.state.motor_status = "DISCONNECTED"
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

        resp = self.serial.send_command(payload)
        resp.setdefault("data_source", "LIVE_HARDWARE")
        resp.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
        self._sync_from_telemetry(resp)
        if not self.serial.get_status().connected:
            self.state.connection_state = "DISCONNECTED"
            self.state.verified_pong = False
        return resp
