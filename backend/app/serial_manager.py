"""Serial communication & port detection manager for SHEETIQ Studio.

Stage 1 note:
- Inspects actual host COM/serial ports using pyserial.
- Never fabricates or fakes an STM32 connection.
- Full STMC5 JSON-over-USB-CDC command protocol activates in Stage 2/3 after firmware verification.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from pydantic import BaseModel

try:
    from serial.tools import list_ports
except ImportError:  # pragma: no cover
    list_ports = None

from .config import DEFAULT_SERIAL_BAUD
from .safety import ErrorCode


class SerialPortInfo(BaseModel):
    device: str
    description: str
    hwid: str
    vid: int | None = None
    pid: int | None = None
    manufacturer: str | None = None


class HardwareConnectionStatus(BaseModel):
    connected: bool
    port: str | None = None
    baud: int = DEFAULT_SERIAL_BAUD
    firmware_stage_ready: bool = False
    error_code: str | None = ErrorCode.HARDWARE_NOT_READY.value
    message: str
    available_ports: list[SerialPortInfo] = []
    last_checked_at: str


class SerialManager:
    """Tracks real host serial ports and STM32 connection state without spoofing."""

    def __init__(self) -> None:
        self._selected_port: str | None = None
        self._connected: bool = False
        self._last_status: HardwareConnectionStatus = self.refresh_status()

    def scan_ports(self) -> list[SerialPortInfo]:
        if list_ports is None:
            return []
        ports: list[SerialPortInfo] = []
        for p in list_ports.comports():
            ports.append(
                SerialPortInfo(
                    device=p.device,
                    description=p.description or "Unknown serial device",
                    hwid=p.hwid or "",
                    vid=p.vid,
                    pid=p.pid,
                    manufacturer=p.manufacturer,
                )
            )
        return ports

    def refresh_status(self) -> HardwareConnectionStatus:
        ports = self.scan_ports()
        now = datetime.now(timezone.utc).isoformat()
        if not ports:
            self._connected = False
            msg = (
                "No USB serial / STM32 device detected on host COM ports. "
                "Stage 1 runs in SIMULATED mode until Stage 2/3 firmware is flashed."
            )
            err = ErrorCode.HARDWARE_NOT_READY.value
        else:
            # Even if COM ports exist (e.g. unrelated peripherals), Stage 1 does not claim STM32 handshake.
            self._connected = False
            port_names = ", ".join(p.device for p in ports)
            msg = (
                f"Detected serial port(s): {port_names}. No SHEETIQ STM32 handshake established "
                "(Stage 1 does not include STM32 firmware; use SIMULATED mode)."
            )
            err = ErrorCode.HARDWARE_NOT_READY.value

        self._last_status = HardwareConnectionStatus(
            connected=self._connected,
            port=self._selected_port,
            baud=DEFAULT_SERIAL_BAUD,
            firmware_stage_ready=False,
            error_code=err,
            message=msg,
            available_ports=ports,
            last_checked_at=now,
        )
        return self._last_status

    def get_status(self) -> HardwareConnectionStatus:
        return self.refresh_status()

    def send_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        status = self.refresh_status()
        return {
            "ok": False,
            "state": "HARDWARE_NOT_READY",
            "error_code": ErrorCode.HARDWARE_NOT_READY.value,
            "message": status.message,
            "requested_cmd": payload.get("cmd"),
        }
