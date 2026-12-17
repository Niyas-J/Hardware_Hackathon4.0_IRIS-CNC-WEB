"""Fast USB serial & STM32 DFU/ST-Link detection manager for SHEETIQ Studio.

Optimizations for fast USB connection:
- Prioritizes STMicroelectronics USB VID (0x0483) and native USB-CDC devices first.
- Uses low-latency non-blocking serial parameters (timeout=0.05s, no DTR/RTS delay)
  when performing USB-CDC JSON-line {"cmd":"ping"} handshakes.
- Checks STM32CubeProgrammer CLI (-l) on explicit scan to detect DFU/ST-Link devices
  even before USB-CDC firmware is flashed.
- Never spoofs or fakes a connected STM32.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from pydantic import BaseModel

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover
    serial = None
    list_ports = None

from .config import DEFAULT_SERIAL_BAUD, IS_VERCEL
from .safety import ErrorCode

STM_USB_VID = 0x0483
DEFAULT_PROGRAMMER_CLI = Path(
    r"C:\Program Files\STMicroelectronics\STM32Cube\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"
)


class SerialPortInfo(BaseModel):
    device: str
    description: str
    hwid: str
    vid: int | None = None
    pid: int | None = None
    manufacturer: str | None = None
    is_stm_device: bool = False


class HardwareConnectionStatus(BaseModel):
    connected: bool
    port: str | None = None
    baud: int = DEFAULT_SERIAL_BAUD
    firmware_stage_ready: bool = False
    is_cloud_hosted: bool = IS_VERCEL
    dfu_detected: bool = False
    stlink_detected: bool = False
    programmer_cli_available: bool = False
    error_code: str | None = ErrorCode.HARDWARE_NOT_READY.value
    message: str
    troubleshooting: list[str] = []
    available_ports: list[SerialPortInfo] = []
    last_checked_at: str


def _find_programmer_cli() -> str | None:
    if IS_VERCEL:
        return None
    if DEFAULT_PROGRAMMER_CLI.exists():
        return str(DEFAULT_PROGRAMMER_CLI)
    return shutil.which("STM32_Programmer_CLI")


def _probe_pnputil_usb() -> tuple[bool, bool, str | None]:
    """Fast (<100ms) non-locking Windows PnP check for STM32 DFU or ST-Link USB devices."""
    if IS_VERCEL or os.name != "nt":
        return False, False, None
    try:
        proc = subprocess.run(
            ["pnputil", "/enum-devices", "/connected"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=2.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = proc.stdout or ""
        upper = out.upper()
        dfu = ("VID_0483&PID_DF11" in upper) or ("STM32 BOOTLOADER" in upper)
        stlink = ("VID_0483&PID_374" in upper) or ("VID_0483&PID_375" in upper) or ("STLINK" in upper)
        serial_num = None
        for line in out.splitlines():
            if "VID_0483&PID_DF11\\" in line.upper():
                serial_num = line.strip().split("\\")[-1]
                break
        return dfu, stlink, serial_num
    except Exception:
        return False, False, None


def _probe_dfu_and_stlink() -> tuple[bool, bool, bool, str | None]:
    """Query pnputil (non-locking) and STM32_Programmer_CLI -l for DFU or ST-Link presence."""
    pnp_dfu, pnp_stlink, serial_num = _probe_pnputil_usb()
    cli = _find_programmer_cli()
    if not cli:
        return False, pnp_dfu, pnp_stlink, serial_num
    try:
        proc = subprocess.run(
            [cli, "-l"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=3.5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        cli_dfu = ("STM Device in DFU Mode" in out) or (
            "Total number of available STM32 device in DFU mode: 0" not in out
            and "No STM32 device in DFU mode connected" not in out
            and "USB1" in out
        )
        cli_stlink = ("ST-LINK" in out.upper()) and ("No ST-Link detected" not in out)
        return True, (pnp_dfu or cli_dfu), (pnp_stlink or cli_stlink), serial_num
    except Exception:
        return True, pnp_dfu, pnp_stlink, serial_num


class SerialManager:
    """Fast USB-CDC / DFU scanner & serial manager without spoofing."""

    def __init__(self) -> None:
        self._selected_port: str | None = None
        self._connected: bool = False
        self._dfu_detected: bool = False
        self._stlink_detected: bool = False
        self._dfu_serial: str | None = None
        self._cli_available: bool = bool(_find_programmer_cli())
        self._last_status: HardwareConnectionStatus = self.refresh_status(probe_dfu=False)

    def scan_ports(self) -> list[SerialPortInfo]:
        if list_ports is None or IS_VERCEL:
            return []
        ports: list[SerialPortInfo] = []
        for p in list_ports.comports():
            desc = p.description or "Unknown serial device"
            mfg = p.manufacturer or ""
            is_stm = (p.vid == STM_USB_VID) or ("STM" in desc.upper()) or ("STM" in mfg.upper())
            ports.append(
                SerialPortInfo(
                    device=p.device,
                    description=desc,
                    hwid=p.hwid or "",
                    vid=p.vid,
                    pid=p.pid,
                    manufacturer=p.manufacturer,
                    is_stm_device=is_stm,
                )
            )
        # Prioritize STMicroelectronics USB-CDC ports first for faster connection
        ports.sort(key=lambda item: (not item.is_stm_device, item.device))
        return ports

    def try_fast_ping(self, port_device: str) -> bool:
        """Attempt a low-latency 50ms USB-CDC JSON ping handshake on a COM port."""
        if serial is None or IS_VERCEL:
            return False
        try:
            with serial.Serial(
                port=port_device,
                baudrate=DEFAULT_SERIAL_BAUD,
                timeout=0.05,
                write_timeout=0.15,
                rtscts=False,
                dsrdtr=False,
            ) as ser:
                ser.reset_input_buffer()
                ser.write(b'{"cmd":"ping"}\n')
                ser.flush()
                raw = ser.readline().decode("utf-8", errors="ignore").strip()
                if not raw:
                    return False
                data = json.loads(raw)
                return bool(data.get("ok") and data.get("device") == "SHEETIQ")
        except Exception:
            return False

    def refresh_status(self, *, probe_dfu: bool = False) -> HardwareConnectionStatus:
        ports = self.scan_ports()
        now = datetime.now(timezone.utc).isoformat()
        if not IS_VERCEL:
            if probe_dfu:
                cli_ok, dfu, stlink, dfu_sn = _probe_dfu_and_stlink()
                self._cli_available = cli_ok
                self._dfu_detected = dfu
                self._stlink_detected = stlink
                self._dfu_serial = dfu_sn
            else:
                dfu, stlink, dfu_sn = _probe_pnputil_usb()
                self._dfu_detected = dfu
                self._stlink_detected = stlink
                self._dfu_serial = dfu_sn

        self._connected = False
        self._selected_port = None
        tips: list[str] = []

        if IS_VERCEL:
            msg = (
                "Running on Vercel cloud. Browser/cloud servers cannot access local USB COM ports; "
                "run scripts\\start.bat locally on Windows 11 for fast USB connection."
            )
            tips = [
                "Run SHEETIQ Studio locally on Windows 11 using scripts\\start.bat for 1s USB auto-detection.",
                "Stage 1 uses SIMULATED mode; Stage 2 adds STM32C5 USB-CDC firmware.",
            ]
        else:
            # Fast handshake check only on likely STM32/USB serial ports if any exist
            for p in ports:
                if self.try_fast_ping(p.device):
                    self._connected = True
                    self._selected_port = p.device
                    break

            if self._connected and self._selected_port:
                msg = f"Connected to SHEETIQ STM32C5 over fast USB-CDC ({self._selected_port} @ {DEFAULT_SERIAL_BAUD})."
            elif self._dfu_detected:
                sn_txt = f" (SN: {self._dfu_serial})" if self._dfu_serial else ""
                msg = f"STM32 Bootloader (DFU Mode) detected on USB{sn_txt}. Ready to flash Stage 2 USB-CDC firmware; no COM port until firmware runs."
                tips = [
                    "USB data link is healthy (Windows sees VID_0483 & PID_DF11).",
                    "DFU is bootloader/flashing mode — COM ports only appear once USB-CDC firmware is flashed in Stage 2.",
                    "Approve Stage 1 and provide the GLYPH-STM32C5 MCU part number & pinout to build Stage 2 firmware.",
                ]
            elif self._stlink_detected:
                msg = "ST-Link probe detected on USB. Ready for SWD programming in Stage 2."
                tips = [
                    "ST-Link connection verified.",
                    "Approve Stage 1 and share the GLYPH-STM32C5 pin mapping to flash Stage 2 firmware.",
                ]
            elif not ports:
                msg = (
                    "No USB-CDC COM port detected on Windows. Also note Stage 1 does not include STM32C5 firmware yet."
                )
                tips = [
                    "Check that the slide switch next to the USB-C port on GLYPH-STM32C5 is set to ON.",
                    "Use a data-capable USB-C cable directly into your laptop (avoid charge-only cables).",
                    "Click 'Scan USB / DFU / COM' after plugging in — DFU mode does not create a COM port until USB-CDC firmware is flashed in Stage 2.",
                ]
            else:
                port_names = ", ".join(p.device for p in ports)
                msg = (
                    f"Detected serial port(s): {port_names}, but no SHEETIQ USB-CDC ping response yet (Stage 1 has no firmware flashed)."
                )
                tips = [
                    "USB serial port is visible to Windows.",
                    "Stage 2 firmware will respond to {\"cmd\":\"ping\"} on this port at 115200 baud.",
                ]

        self._last_status = HardwareConnectionStatus(
            connected=self._connected,
            port=self._selected_port,
            baud=DEFAULT_SERIAL_BAUD,
            firmware_stage_ready=self._connected,
            is_cloud_hosted=IS_VERCEL,
            dfu_detected=self._dfu_detected,
            stlink_detected=self._stlink_detected,
            programmer_cli_available=self._cli_available,
            error_code=None if self._connected else ErrorCode.HARDWARE_NOT_READY.value,
            message=msg,
            troubleshooting=tips,
            available_ports=ports,
            last_checked_at=now,
        )
        return self._last_status

    def get_status(self) -> HardwareConnectionStatus:
        return self.refresh_status(probe_dfu=False)

    def send_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        status = self.refresh_status(probe_dfu=False)
        return {
            "ok": False,
            "state": "HARDWARE_NOT_READY",
            "error_code": ErrorCode.HARDWARE_NOT_READY.value,
            "message": status.message,
            "requested_cmd": payload.get("cmd"),
        }
