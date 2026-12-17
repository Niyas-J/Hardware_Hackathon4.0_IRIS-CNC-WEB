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

from .config import DEFAULT_SERIAL_BAUD, IS_VERCEL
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
    is_cloud_hosted: bool = IS_VERCEL
    error_code: str | None = ErrorCode.HARDWARE_NOT_READY.value
    message: str
    troubleshooting: list[str] = []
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
        tips: list[str] = []
        if IS_VERCEL:
            self._connected = False
            msg = (
                "Running on Vercel cloud. Browser/cloud servers cannot access local USB COM ports; "
                "run scripts\\start.bat locally on Windows 11 for STM32 USB connection."
            )
            tips = [
                "Run SHEETIQ Studio locally on Windows 11 using scripts\\start.bat to scan local USB COM ports.",
                "Stage 1 uses SIMULATED mode only; STM32C5 firmware is implemented in Stage 2 after Stage 1 approval.",
            ]
        elif not ports:
            self._connected = False
            msg = (
                "No USB serial COM port detected on Windows. Also note Stage 1 does not include STM32C5 firmware yet (Stage 2)."
            )
            tips = [
                "Stage 1 Gate: STM32C5 USB-CDC firmware has not been generated/flashed yet (begins in Stage 2 after board schematic verification).",
                "Physical Check: Use a data-capable USB cable (not charge-only) connected directly to the PCBCupid Glyph STMC5 USB port.",
                "Driver / Boot Mode Check: In Windows Device Manager, check Ports (COM & LPT) or Universal Serial Bus devices (STM32 BOOTLOADER / ST-Link).",
            ]
        else:
            self._connected = False
            port_names = ", ".join(p.device for p in ports)
            msg = (
                f"Detected serial port(s): {port_names}, but no SHEETIQ STM32C5 firmware handshake is active in Stage 1."
            )
            tips = [
                "A host COM port is visible, so USB serial hardware is detected by Windows.",
                "SHEETIQ STM32C5 firmware will be compiled and flashed in Stage 2 after inspecting PCBCupid Glyph STMC5 documentation.",
            ]

        self._last_status = HardwareConnectionStatus(
            connected=self._connected,
            port=self._selected_port,
            baud=DEFAULT_SERIAL_BAUD,
            firmware_stage_ready=False,
            is_cloud_hosted=IS_VERCEL,
            error_code=ErrorCode.HARDWARE_NOT_READY.value,
            message=msg,
            troubleshooting=tips,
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
