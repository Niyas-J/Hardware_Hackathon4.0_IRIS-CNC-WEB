"""Two-way USB-CDC serial communication & DFU/ST-Link manager for IRIS-IQ-STUDIO.

Features:
- Detects Windows USB DFU Bootloader (VID_0483&PID_DF11), ST-Link, and USB-CDC COM ports.
- Prioritizes STMicroelectronics USB VID (0x0483) ports first for fast connection.
- Maintains a persistent thread-safe pyserial connection with background JSON-line reader.
- Supports two-way JSON command/confirmation protocol:
  PING, STATUS, HOME, JOG, ZERO_BED, MEASURE, STOP.
- Never spoofs or fakes a connected STM32.
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable
from pydantic import BaseModel, Field

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover
    serial = None
    list_ports = None

from .config import DEFAULT_SERIAL_BAUD, IS_VERCEL
from .safety import ErrorCode

STM_USB_VID = 0x0483
SUPPORTED_SERIAL_COMMANDS = {"ping", "status", "home", "jog", "zero_bed", "measure", "stop"}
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


class TelemetryEntry(BaseModel):
    timestamp: str
    direction: str  # "TX" | "RX" | "EVENT"
    raw: str
    parsed: dict[str, Any] | None = None


class HardwareConnectionStatus(BaseModel):
    connected: bool
    port: str | None = None
    baud: int = DEFAULT_SERIAL_BAUD
    firmware_stage_ready: bool = False
    is_cloud_hosted: bool = IS_VERCEL
    dfu_detected: bool = False
    dfu_serial: str | None = None
    stlink_detected: bool = False
    programmer_cli_available: bool = False
    usb_interface_summary: str = "Unknown"
    error_code: str | None = ErrorCode.HARDWARE_NOT_READY.value
    message: str
    troubleshooting: list[str] = Field(default_factory=list)
    available_ports: list[SerialPortInfo] = Field(default_factory=list)
    recent_telemetry: list[TelemetryEntry] = Field(default_factory=list)
    last_telemetry: dict[str, Any] | None = None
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
    """Two-way USB-CDC serial bridge & DFU/ST-Link detector without hardware spoofing."""

    def __init__(self, serial_factory: Callable[..., Any] | None = None) -> None:
        self._serial_factory = serial_factory or (serial.Serial if serial is not None else None)
        self._selected_port: str | None = None
        self._serial_conn: Any = None
        self._connected: bool = False
        self._dfu_detected: bool = False
        self._dfu_serial: str | None = None
        self._stlink_detected: bool = False
        self._cli_available: bool = bool(_find_programmer_cli())

        self._io_lock = threading.Lock()
        self._stop_reader = threading.Event()
        self._reader_thread: threading.Thread | None = None
        self._reply_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=64)
        self._telemetry_log: deque[TelemetryEntry] = deque(maxlen=80)
        self._last_telemetry: dict[str, Any] | None = None
        self._ws_callback: Callable[[dict[str, Any]], Awaitable[None]] | None = None
        self._loop: Any = None

        self._last_status: HardwareConnectionStatus = self.refresh_status(probe_dfu=False)

    def set_broadcaster(self, cb: Callable[[dict[str, Any]], Awaitable[None]], loop: Any = None) -> None:
        self._ws_callback = cb
        self._loop = loop

    def _record_entry(self, direction: str, raw: str, parsed: dict[str, Any] | None = None) -> None:
        entry = TelemetryEntry(
            timestamp=datetime.now(timezone.utc).isoformat(),
            direction=direction,
            raw=raw,
            parsed=parsed,
        )
        self._telemetry_log.append(entry)
        if parsed is not None and direction in ("RX", "EVENT"):
            self._last_telemetry = parsed
            if self._ws_callback is not None and self._loop is not None:
                try:
                    import asyncio

                    asyncio.run_coroutine_threadsafe(
                        self._ws_callback({"type": "hardware_telemetry", "payload": entry.model_dump(mode="json")}),
                        self._loop,
                    )
                except Exception:
                    pass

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
        ports.sort(key=lambda item: (not item.is_stm_device, item.device))
        return ports

    def _reader_loop(self) -> None:
        """Continuously reads newline-delimited JSON telemetry from STM32C5 USB-CDC."""
        while not self._stop_reader.is_set():
            conn = self._serial_conn
            if conn is None or not getattr(conn, "is_open", True):
                break
            try:
                raw_bytes = conn.readline()
                if not raw_bytes:
                    continue
                line = raw_bytes.decode("utf-8", errors="ignore").strip()
                if not line:
                    continue
                parsed: dict[str, Any] | None = None
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        parsed = obj
                except json.JSONDecodeError:
                    parsed = None

                self._record_entry("RX", line, parsed)
                if parsed is not None:
                    try:
                        self._reply_queue.put_nowait(parsed)
                    except queue.Full:
                        try:
                            self._reply_queue.get_nowait()
                        except queue.Empty:
                            pass
                        self._reply_queue.put_nowait(parsed)
            except Exception as exc:
                self._record_entry("EVENT", f"USB serial disconnected: {exc}")
                self._connected = False
                self._selected_port = None
                try:
                    conn.close()
                except Exception:
                    pass
                self._serial_conn = None
                break

    def _open_port(self, port_device: str) -> bool:
        if self._serial_factory is None:
            return False
        self.disconnect()
        try:
            conn = self._serial_factory(
                port=port_device,
                baudrate=DEFAULT_SERIAL_BAUD,
                timeout=0.05,
                write_timeout=0.2,
                rtscts=False,
                dsrdtr=False,
            )
            self._serial_conn = conn
            self._selected_port = port_device
            self._stop_reader.clear()
            # Drain stale queue
            while not self._reply_queue.empty():
                try:
                    self._reply_queue.get_nowait()
                except queue.Empty:
                    break
            self._reader_thread = threading.Thread(
                target=self._reader_loop, name="sheetiq-usb-reader", daemon=True
            )
            self._reader_thread.start()

            # Verify two-way ping handshake
            ping_resp = self._write_and_wait({"cmd": "ping"}, timeout_s=0.6)
            if ping_resp.get("ok"):
                self._connected = True
                return True
            self.disconnect()
            return False
        except Exception:
            self.disconnect()
            return False

    def connect(self, port: str | None = None) -> HardwareConnectionStatus:
        """Attempt real two-way USB-CDC connection and ping handshake."""
        if IS_VERCEL:
            return self.refresh_status(probe_dfu=False)
        if port:
            self._open_port(port)
            return self.refresh_status(probe_dfu=False)
        for candidate in self.scan_ports():
            if self._open_port(candidate.device):
                break
        return self.refresh_status(probe_dfu=True)

    def disconnect(self) -> HardwareConnectionStatus:
        """Close active USB-CDC serial connection cleanly."""
        self._stop_reader.set()
        conn = self._serial_conn
        self._serial_conn = None
        self._connected = False
        self._selected_port = None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if self._reader_thread and self._reader_thread.is_alive() and threading.current_thread() != self._reader_thread:
            self._reader_thread.join(timeout=0.4)
        self._reader_thread = None
        return self.refresh_status(probe_dfu=False)

    def _write_and_wait(self, payload: dict[str, Any], timeout_s: float = 1.0) -> dict[str, Any]:
        conn = self._serial_conn
        if conn is None or not getattr(conn, "is_open", True):
            return {
                "ok": False,
                "state": "HARDWARE_NOT_READY",
                "error_code": ErrorCode.HARDWARE_NOT_READY.value,
                "message": "USB-CDC serial connection is not open.",
            }
        line = json.dumps(payload, separators=(",", ":"))
        with self._io_lock:
            # Clear pending unsolicited queue items before command
            while not self._reply_queue.empty():
                try:
                    self._reply_queue.get_nowait()
                except queue.Empty:
                    break
            try:
                conn.write((line + "\n").encode("utf-8"))
                conn.flush()
                self._record_entry("TX", line, payload)
            except Exception as exc:
                self.disconnect()
                return {
                    "ok": False,
                    "state": "HARDWARE_NOT_READY",
                    "error_code": ErrorCode.HARDWARE_NOT_READY.value,
                    "message": f"USB write failed: {exc}",
                }

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            remaining = max(0.01, deadline - time.monotonic())
            try:
                reply = self._reply_queue.get(timeout=min(0.1, remaining))
                if "ok" in reply or "error_code" in reply or "status" in reply:
                    return reply
            except queue.Empty:
                continue

        return {
            "ok": False,
            "state": "TIMEOUT",
            "error_code": ErrorCode.TIMEOUT.value,
            "message": f"Timed out waiting for STM32C5 JSON confirmation for '{payload.get('cmd')}'.",
        }

    def send_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and send a JSON command to the connected STM32C5 over USB-CDC."""
        cmd = str(payload.get("cmd", "")).strip().lower()
        if cmd not in SUPPORTED_SERIAL_COMMANDS:
            return {
                "ok": False,
                "state": "INVALID_COMMAND",
                "error_code": ErrorCode.INVALID_COMMAND.value,
                "message": f"Unsupported command '{cmd}'. Allowed: {', '.join(sorted(SUPPORTED_SERIAL_COMMANDS))}.",
                "requested_cmd": cmd,
            }

        normalized = dict(payload)
        normalized["cmd"] = cmd

        if not self._connected or self._serial_conn is None:
            # Try quick auto-connect if a COM port is available locally
            if not IS_VERCEL and self.scan_ports():
                for candidate in self.scan_ports():
                    if self._open_port(candidate.device):
                        break

        if not self._connected or self._serial_conn is None:
            status = self.refresh_status(probe_dfu=False)
            return {
                "ok": False,
                "state": "HARDWARE_NOT_READY",
                "error_code": ErrorCode.HARDWARE_NOT_READY.value,
                "message": status.message,
                "requested_cmd": cmd,
            }

        timeout_s = 3.0 if cmd in ("home", "measure", "zero_bed") else 1.0
        resp = self._write_and_wait(normalized, timeout_s=timeout_s)
        resp.setdefault("requested_cmd", cmd)
        return resp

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

        # Detect if previously connected port vanished (USB unplug)
        if self._connected and self._serial_conn is not None:
            if not getattr(self._serial_conn, "is_open", True):
                self._connected = False
                self._selected_port = None

        tips: list[str] = []
        if IS_VERCEL:
            usb_summary = "Cloud host (local USB ports unavailable)"
            msg = (
                "Running on Vercel cloud. Browser/cloud servers cannot access local USB COM ports; "
                "run scripts\\start.bat locally on Windows 11 for STM32C5 USB connection."
            )
            tips = [
                "Run IRIS-IQ-STUDIO locally on Windows 11 via scripts\\start.bat.",
                "Local USB supports both STM32 USB DFU detection and USB-CDC COM ports at 115200 baud.",
            ]
        elif self._connected and self._selected_port:
            usb_summary = f"USB-CDC Active ({self._selected_port} @ {DEFAULT_SERIAL_BAUD} baud)"
            msg = f"Two-way USB-CDC link active on {self._selected_port} @ {DEFAULT_SERIAL_BAUD} baud."
        elif self._dfu_detected:
            usb_summary = f"USB DFU Bootloader (VID_0483&PID_DF11, SN: {self._dfu_serial or 'N/A'})"
            sn_txt = f" (SN: {self._dfu_serial})" if self._dfu_serial else ""
            msg = f"STM32 Bootloader (DFU Mode) detected on USB{sn_txt}. Board supports USB DFU; flash USB-CDC firmware to open a COM port."
            tips = [
                "USB interface confirmed: Native STM32 Full-Speed USB DFU (VID_0483 & PID_DF11).",
                "DFU is bootloader mode — Windows COM port appears only after flashing STM32CubeC5 USB-CDC firmware.",
                "Copy STM32CubeC5 SDK into firmware\\sdk\\ so we can compile & flash USB-CDC test firmware via STM32_Programmer_CLI.",
            ]
        elif self._stlink_detected:
            usb_summary = "ST-Link SWD Debug Probe"
            msg = "ST-Link probe detected on USB. Ready for SWD programming."
            tips = ["Use STM32_Programmer_CLI -c port=SWD or connect USB-C for USB-CDC."]
        elif ports:
            port_names = ", ".join(p.device for p in ports)
            usb_summary = f"Serial port(s) detected: {port_names} (not yet handshaked)"
            msg = f"Detected serial port(s): {port_names}. Click Connect USB-CDC to test PING handshake."
            tips = ["Click 'Connect USB-CDC' to open the COM port and send {\"cmd\":\"ping\"}."]
        else:
            usb_summary = "No STM32 USB DFU, ST-Link, or COM port detected"
            msg = "No STM32C5 USB device detected on Windows."
            tips = [
                "Set the GLYPH-STM32C5 slide switch near USB-C to ON.",
                "Use a data-capable USB-C cable directly into your laptop.",
            ]

        self._last_status = HardwareConnectionStatus(
            connected=self._connected,
            port=self._selected_port,
            baud=DEFAULT_SERIAL_BAUD,
            firmware_stage_ready=self._connected,
            is_cloud_hosted=IS_VERCEL,
            dfu_detected=self._dfu_detected,
            dfu_serial=self._dfu_serial,
            stlink_detected=self._stlink_detected,
            programmer_cli_available=self._cli_available,
            usb_interface_summary=usb_summary,
            error_code=None if self._connected else ErrorCode.HARDWARE_NOT_READY.value,
            message=msg,
            troubleshooting=tips,
            available_ports=ports,
            recent_telemetry=list(self._telemetry_log),
            last_telemetry=self._last_telemetry,
            last_checked_at=now,
        )
        return self._last_status

    def get_status(self) -> HardwareConnectionStatus:
        return self.refresh_status(probe_dfu=False)
