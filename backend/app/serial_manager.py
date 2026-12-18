"""Two-way USB-CDC serial communication & DFU/ST-Link manager for IRIS-IQ-STUDIO.

Features:
- Detects Windows USB DFU Bootloader (VID_0483&PID_DF11), ST-Link, and USB-CDC COM ports.
- Prioritizes STMicroelectronics USB VID (0x0483) ports first for fast connection.
- Prevents duplicate serial connections with an explicit IO/connection lock.
- Maintains a persistent thread-safe pyserial connection with background JSON-line reader.
- Supports two-way newline-delimited JSON command/telemetry protocol:
  PING, STATUS, HOME, JOG, ZERO_BED, MEASURE, STOP.
- Never spoofs or fakes a connected STM32.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from pydantic import BaseModel, Field

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover
    serial = None
    list_ports = None

from .config import DEFAULT_SERIAL_BAUD, FIRMWARE_FLASH_ADDR, IS_VERCEL
from .firmware_manager import (
    FirmwareActionResult,
    FirmwareArtifactsStatus,
    build_firmware,
    build_rp2040_firmware,
    detect_rp2040_uf2_drives,
    find_programmer_cli,
    flash_dfu_firmware,
    flash_rp2040_uf2,
    get_firmware_status,
)
from .safety import ErrorCode

STM_USB_VID = 0x0483
RP2040_USB_VID = 0x2E8A
SUPPORTED_SERIAL_COMMANDS = {
    "PING",
    "STATUS",
    "INFO",
    "HOME",
    "JOG",
    "ZERO_BED",
    "MEASURE",
    "STOP",
    "CLEAR_STOP",
}


class SerialPortInfo(BaseModel):
    device: str
    description: str
    hwid: str
    vid: int | None = None
    pid: int | None = None
    manufacturer: str | None = None
    is_stm_device: bool = False
    is_rp2040_device: bool = False
    board_family: str | None = None  # "STM32C5" | "RP2040" | None


class TelemetryEntry(BaseModel):
    timestamp: str
    direction: str  # "TX" | "RX" | "EVENT"
    raw: str
    parsed: dict[str, Any] | None = None


class HardwareConnectionStatus(BaseModel):
    connected: bool
    connection_state: str = "DISCONNECTED"  # "CONNECTED" | "DISCONNECTED"
    data_source: str = "LIVE_HARDWARE"
    simulation_lock: bool = False
    port: str | None = None
    baud: int = DEFAULT_SERIAL_BAUD
    firmware_stage_ready: bool = False
    is_cloud_hosted: bool = IS_VERCEL
    dfu_detected: bool = False
    dfu_serial: str | None = None
    rp2040_uf2_detected: bool = False
    rp2040_uf2_drive: str | None = None
    detected_controller: str | None = None  # "GLYPH-STM32C5" | "GLYPH-RP2040" | None
    stlink_detected: bool = False
    programmer_cli_available: bool = False
    usb_interface_summary: str = "Unknown"
    firmware_info: dict[str, Any] | None = None
    firmware_artifacts: FirmwareArtifactsStatus | None = None
    error_code: str | None = ErrorCode.HARDWARE_NOT_READY.value
    message: str
    troubleshooting: list[str] = Field(default_factory=list)
    available_ports: list[SerialPortInfo] = Field(default_factory=list)
    recent_telemetry: list[TelemetryEntry] = Field(default_factory=list)
    last_telemetry: dict[str, Any] | None = None
    last_checked_at: str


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
    cli = find_programmer_cli()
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


def _is_valid_handshake_reply(reply: dict[str, Any]) -> bool:
    if reply.get("ok") is True:
        return True
    if str(reply.get("response", "")).upper() == "PONG":
        return True
    if str(reply.get("status", "")).upper() == "READY" and "device" in reply:
        return True
    return False


class SerialManager:
    """Two-way USB-CDC serial bridge & DFU/ST-Link detector without hardware spoofing."""

    def __init__(self, serial_factory: Callable[..., Any] | None = None) -> None:
        self._serial_factory = serial_factory or (serial.Serial if serial is not None else None)
        self._selected_port: str | None = None
        self._serial_conn: Any = None
        self._connected: bool = False
        self._simulation_lock: bool = False
        self._dfu_detected: bool = False
        self._dfu_serial: str | None = None
        self._rp2040_uf2_detected: bool = False
        self._rp2040_uf2_drive: str | None = None
        self._stlink_detected: bool = False
        self._cli_available: bool = bool(find_programmer_cli())
        self._firmware_info: dict[str, Any] | None = None
        self._last_provision_error: str | None = None

        self._conn_lock = threading.Lock()
        self._io_lock = threading.Lock()
        self._stop_reader = threading.Event()
        self._reader_thread: threading.Thread | None = None
        self._reply_queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=64)
        self._telemetry_log: deque[TelemetryEntry] = deque(maxlen=100)
        self._last_telemetry: dict[str, Any] | None = None
        self._ws_callback: Callable[[dict[str, Any]], Awaitable[None]] | None = None
        self._telemetry_callback: Callable[[dict[str, Any]], None] | None = None
        self._loop: Any = None

        self._last_status: HardwareConnectionStatus = self.refresh_status(probe_dfu=False)

    @property
    def is_connected(self) -> bool:
        return bool(self._connected and self._serial_conn is not None)

    def set_broadcaster(self, cb: Callable[[dict[str, Any]], Awaitable[None]], loop: Any = None) -> None:
        self._ws_callback = cb
        self._loop = loop

    def set_telemetry_callback(self, cb: Callable[[dict[str, Any]], None] | None) -> None:
        """Register synchronous listener invoked whenever STM32C5 JSON telemetry arrives."""
        self._telemetry_callback = cb

    def set_simulation_lock(self, active: bool) -> HardwareConnectionStatus:
        """When SIMULATION mode is active, never open physical serial ports."""
        self._simulation_lock = active
        if active:
            with self._conn_lock:
                self._close_unlocked()
        return self.refresh_status(probe_dfu=False)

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
            if any(k in parsed for k in ("device", "firmware_version", "board", "mcu")):
                info = dict(self._firmware_info or {})
                for key in ("device", "board", "mcu", "firmware_version", "status"):
                    if key in parsed:
                        info[key] = parsed[key]
                self._firmware_info = info
            if self._telemetry_callback is not None:
                try:
                    self._telemetry_callback(parsed)
                except Exception:
                    pass
        if (parsed is not None or direction == "EVENT") and self._ws_callback is not None and self._loop is not None:
            try:
                import asyncio

                asyncio.run_coroutine_threadsafe(
                    self._ws_callback(
                        {"type": "hardware_telemetry", "payload": entry.model_dump(mode="json")}
                    ),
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
            hwid_up = (p.hwid or "").upper()
            combined = f"{desc} {mfg} {hwid_up}".upper()
            is_stm = (p.vid == STM_USB_VID) or ("VID_0483" in hwid_up) or ("STM" in combined)
            is_rp2040 = (
                (p.vid == RP2040_USB_VID)
                or ("VID_2E8A" in hwid_up)
                or ("RP2040" in combined)
                or ("PICO" in combined)
                or ("GLYPH-RP2040" in combined)
            )
            family = "RP2040" if is_rp2040 else ("STM32C5" if is_stm else None)
            ports.append(
                SerialPortInfo(
                    device=p.device,
                    description=desc,
                    hwid=p.hwid or "",
                    vid=p.vid,
                    pid=p.pid,
                    manufacturer=p.manufacturer,
                    is_stm_device=is_stm,
                    is_rp2040_device=is_rp2040,
                    board_family=family,
                )
            )
        ports.sort(key=lambda item: (not (item.is_stm_device or item.is_rp2040_device), item.device))
        return ports

    def _reader_loop(self) -> None:
        """Continuously reads newline-delimited JSON telemetry from STM32C5 or RP2040 USB-CDC."""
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
                    upper = line.upper()
                    if upper == "PONG":
                        parsed = {
                            "ok": True,
                            "response": "PONG",
                            "status": "READY",
                            "raw_text": line,
                        }
                    elif upper in ("STM32 CONNECTED", "RP2040 CONNECTED"):
                        parsed = {
                            "ok": True,
                            "board": "GLYPH-RP2040" if "RP2040" in upper else "GLYPH-STM32C5",
                            "status": "READY",
                            "message": line,
                            "raw_text": line,
                        }
                    elif "IRIS-IQ-STUDIO" in upper or "STM32C5" in upper or "RP2040" in upper:
                        parsed = {
                            "ok": True,
                            "device": "IRIS-IQ-STUDIO",
                            "board": "GLYPH-RP2040" if "RP2040" in upper else "STM32C5",
                            "status": "READY",
                            "message": line,
                            "raw_text": line,
                        }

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
                self._firmware_info = None
                try:
                    conn.close()
                except Exception:
                    pass
                self._serial_conn = None
                break

    def _close_unlocked(self) -> None:
        self._stop_reader.set()
        conn = self._serial_conn
        self._serial_conn = None
        self._connected = False
        self._selected_port = None
        self._firmware_info = None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        if (
            self._reader_thread
            and self._reader_thread.is_alive()
            and threading.current_thread() != self._reader_thread
        ):
            self._reader_thread.join(timeout=0.4)
        self._reader_thread = None

    def _open_port(self, port_device: str) -> bool:
        if self._serial_factory is None:
            return False
        with self._conn_lock:
            # Prevent duplicate serial connection if already open on this port
            if self._connected and self._selected_port == port_device and self._serial_conn is not None:
                return True
            self._close_unlocked()
            try:
                conn = self._serial_factory(
                    port=port_device,
                    baudrate=DEFAULT_SERIAL_BAUD,
                    timeout=0.05,
                    write_timeout=0.2,
                    rtscts=False,
                    dsrdtr=False,
                )
                try:
                    conn.dtr = True
                    conn.rts = True
                except Exception:
                    pass
                self._serial_conn = conn
                self._selected_port = port_device
                self._stop_reader.clear()
                while not self._reply_queue.empty():
                    try:
                        self._reply_queue.get_nowait()
                    except queue.Empty:
                        break
                self._reader_thread = threading.Thread(
                    target=self._reader_loop, name="iris-iq-usb-reader", daemon=True
                )
                self._reader_thread.start()

                ping_resp = self._write_and_wait({"command": "PING"}, timeout_s=0.6)
                if not _is_valid_handshake_reply(ping_resp):
                    time.sleep(0.25)
                    ping_resp = self._write_and_wait({"command": "PING"}, timeout_s=0.7)
                if _is_valid_handshake_reply(ping_resp):
                    self._connected = True
                    self._last_provision_error = None
                    # Populate initial motors/switches telemetry right after handshake
                    self._write_and_wait({"command": "STATUS"}, timeout_s=0.5)
                    return True
                self._close_unlocked()
                return False
            except Exception:
                self._close_unlocked()
                return False

    def build_project_firmware(
        self, preset: str = "Debug", target: str = "stm32c5"
    ) -> FirmwareActionResult:
        """Compile STM32C5 (CMake) or GLYPH-RP2040 (Arduino CLI UF2) firmware from the backend."""
        if target.lower() == "rp2040":
            res = build_rp2040_firmware(log_cb=lambda msg: self._record_entry("EVENT", msg))
        else:
            res = build_firmware(
                preset=preset,
                log_cb=lambda msg: self._record_entry("EVENT", msg),
            )
        self.refresh_status(probe_dfu=False)
        return res

    def _trigger_rp2040_1200_touch(self, port_device: str) -> bool:
        """Send standard RP2040 1200-bps USB CDC touch so board enters RPI-RP2 UF2 bootloader."""
        if self._serial_factory is None:
            return False
        try:
            self._record_entry(
                "EVENT",
                f"Sending 1200-baud UF2 bootloader reset to RP2040 on {port_device}...",
            )
            conn = self._serial_factory(
                port=port_device,
                baudrate=1200,
                timeout=0.1,
                write_timeout=0.1,
                rtscts=False,
                dsrdtr=False,
            )
            try:
                conn.dtr = False
            except Exception:
                pass
            time.sleep(0.15)
            try:
                conn.close()
            except Exception:
                pass
            return True
        except Exception:
            return False

    def flash_rp2040_and_connect(
        self, auto_build: bool = False, wait_timeout_s: float = 8.0
    ) -> tuple[FirmwareActionResult, HardwareConnectionStatus]:
        """Flash IRIS-IQ RP2040 UF2 onto RPI-RP2 drive (triggering 1200-bps reset if on COM), wait for USB-CDC, and PING."""
        if IS_VERCEL or self._simulation_lock:
            msg = (
                "UF2 flashing is disabled in SIMULATION mode."
                if self._simulation_lock
                else "UF2 flashing is disabled on cloud host."
            )
            res = FirmwareActionResult(
                ok=False,
                action="FLASH_UF2",
                target="rp2040",
                error_code=ErrorCode.HARDWARE_NOT_READY.value,
                message=msg,
                flash_address="UF2",
            )
            return res, self.refresh_status(probe_dfu=False)

        with self._conn_lock:
            self._close_unlocked()

        self._last_provision_error = None
        if not detect_rp2040_uf2_drives():
            rp_ports = [p for p in self.scan_ports() if p.is_rp2040_device]
            for rp in rp_ports:
                if self._trigger_rp2040_1200_touch(rp.device):
                    wait_uf2 = time.monotonic() + 5.0
                    while time.monotonic() < wait_uf2:
                        if detect_rp2040_uf2_drives():
                            break
                        time.sleep(0.35)
                    break

        flash_res = flash_rp2040_uf2(
            log_cb=lambda msg: self._record_entry("EVENT", msg),
            auto_build_if_missing=auto_build,
        )
        if not flash_res.ok:
            self._last_provision_error = flash_res.message
            return flash_res, self.refresh_status(probe_dfu=True)

        self._record_entry(
            "EVENT",
            "Waiting for GLYPH-RP2040 USB-CDC virtual COM port enumeration...",
        )
        deadline = time.monotonic() + wait_timeout_s
        connected_port: str | None = None
        while time.monotonic() < deadline:
            candidates = self.scan_ports()
            for candidate in candidates:
                time.sleep(0.25)
                if self._open_port(candidate.device):
                    connected_port = candidate.device
                    break
            if connected_port:
                break
            time.sleep(0.4)

        if connected_port:
            self._record_entry(
                "EVENT",
                f"GLYPH-RP2040 USB-CDC active on {connected_port} after UF2 flash.",
            )
            status = self.refresh_status(probe_dfu=False)
            return (
                FirmwareActionResult(
                    ok=True,
                    action="FLASH_UF2",
                    target="rp2040",
                    message=f"{flash_res.message} Connected USB-CDC on {connected_port}.",
                    bin_path=flash_res.bin_path,
                    bin_size_bytes=flash_res.bin_size_bytes,
                    flash_address="UF2",
                ),
                status,
            )

        err_msg = (
            f"Copied UF2 to RPI-RP2, but no RP2040 USB-CDC COM port appeared within "
            f"{wait_timeout_s:.0f}s. Press RESET once and click Scan USB -> Connect."
        )
        self._last_provision_error = err_msg
        self._record_entry("EVENT", err_msg)
        return (
            FirmwareActionResult(
                ok=False,
                action="FLASH_UF2",
                target="rp2040",
                error_code="CDC_ENUMERATION_TIMEOUT",
                message=err_msg,
                bin_path=flash_res.bin_path,
                bin_size_bytes=flash_res.bin_size_bytes,
                flash_address="UF2",
            ),
            self.refresh_status(probe_dfu=True),
        )

    def flash_and_connect(
        self, auto_build: bool = False, wait_timeout_s: float = 8.0
    ) -> tuple[FirmwareActionResult, HardwareConnectionStatus]:
        """Flash IRIS-Q.bin via USB DFU (0x08000000), reset MCU, wait for USB-CDC COM, and PING."""
        if IS_VERCEL or self._simulation_lock:
            msg = (
                "USB DFU flashing is disabled in SIMULATION mode."
                if self._simulation_lock
                else "USB DFU flashing is disabled on cloud host."
            )
            res = FirmwareActionResult(
                ok=False,
                action="FLASH_DFU",
                error_code=ErrorCode.HARDWARE_NOT_READY.value,
                message=msg,
            )
            return res, self.refresh_status(probe_dfu=False)

        with self._conn_lock:
            self._close_unlocked()

        self._last_provision_error = None
        flash_res = flash_dfu_firmware(
            log_cb=lambda msg: self._record_entry("EVENT", msg),
            auto_build_if_missing=auto_build,
        )
        if not flash_res.ok:
            self._last_provision_error = flash_res.message
            return flash_res, self.refresh_status(probe_dfu=True)

        self._record_entry(
            "EVENT",
            "Waiting for STM32C5 USB CDC-ACM virtual COM port enumeration...",
        )
        deadline = time.monotonic() + wait_timeout_s
        connected_port: str | None = None
        while time.monotonic() < deadline:
            candidates = self.scan_ports()
            for candidate in candidates:
                time.sleep(0.25)
                if self._open_port(candidate.device):
                    connected_port = candidate.device
                    break
            if connected_port:
                break
            time.sleep(0.4)

        if connected_port:
            self._record_entry(
                "EVENT",
                f"STM32C5 USB-CDC active on {connected_port} after DFU flash & reset.",
            )
            status = self.refresh_status(probe_dfu=False)
            return (
                FirmwareActionResult(
                    ok=True,
                    action="FLASH_DFU",
                    message=f"{flash_res.message} Connected USB-CDC on {connected_port}.",
                    bin_path=flash_res.bin_path,
                    bin_size_bytes=flash_res.bin_size_bytes,
                    output=flash_res.output,
                ),
                status,
            )

        _, dfu_still_on, _, _ = _probe_dfu_and_stlink()
        if dfu_still_on:
            err_msg = (
                f"Flashed {flash_res.bin_size_bytes or 0} bytes at {FIRMWARE_FLASH_ADDR}, "
                "but the board re-enumerated in DFU Mode instead of USB-CDC. "
                "Ensure BOOT/USER is released, press RESET once, then click Connect."
            )
        else:
            err_msg = (
                f"Flashed at {FIRMWARE_FLASH_ADDR}, but no USB-CDC COM port enumerated within "
                f"{wait_timeout_s:.0f}s. Press RESET once and click Scan USB -> Connect."
            )
        self._last_provision_error = err_msg
        self._record_entry("EVENT", err_msg)
        return (
            FirmwareActionResult(
                ok=False,
                action="FLASH_DFU",
                error_code="CDC_ENUMERATION_TIMEOUT",
                message=err_msg,
                bin_path=flash_res.bin_path,
                bin_size_bytes=flash_res.bin_size_bytes,
                output=flash_res.output,
            ),
            self.refresh_status(probe_dfu=True),
        )

    def connect(
        self, port: str | None = None, auto_flash_dfu: bool = True
    ) -> HardwareConnectionStatus:
        """Attempt USB-CDC connection + PING; auto-flash UF2 (RP2040) or DFU (STM32C5) if in bootloader."""
        if IS_VERCEL or self._simulation_lock:
            return self.refresh_status(probe_dfu=False)
        self._last_provision_error = None
        if port:
            self._open_port(port)
            return self.refresh_status(probe_dfu=False)
        for candidate in self.scan_ports():
            if self._open_port(candidate.device):
                return self.refresh_status(probe_dfu=False)

        if auto_flash_dfu:
            if detect_rp2040_uf2_drives() or any(p.is_rp2040_device for p in self.scan_ports()):
                _, status = self.flash_rp2040_and_connect(auto_build=False)
                return status
            cli_ok, dfu, _, _ = _probe_dfu_and_stlink()
            if dfu and cli_ok:
                _, status = self.flash_and_connect(auto_build=False)
                return status
        return self.refresh_status(probe_dfu=True)

    def disconnect(self) -> HardwareConnectionStatus:
        """Close active USB-CDC serial connection cleanly."""
        with self._conn_lock:
            self._close_unlocked()
        return self.refresh_status(probe_dfu=False)

    def _write_and_wait(self, payload: dict[str, Any], timeout_s: float = 1.0) -> dict[str, Any]:
        conn = self._serial_conn
        if conn is None or not getattr(conn, "is_open", True):
            return {
                "ok": False,
                "status": "DISCONNECTED",
                "error_code": ErrorCode.HARDWARE_NOT_READY.value,
                "message": "USB-CDC serial connection is not open.",
            }
        line = json.dumps(payload, separators=(",", ":"))
        with self._io_lock:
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
                    "status": "DISCONNECTED",
                    "error_code": ErrorCode.HARDWARE_NOT_READY.value,
                    "message": f"USB write failed: {exc}",
                }

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            remaining = max(0.01, deadline - time.monotonic())
            try:
                reply = self._reply_queue.get(timeout=min(0.1, remaining))
                if any(k in reply for k in ("ok", "error_code", "status", "response", "device")):
                    return reply
            except queue.Empty:
                continue

        return {
            "ok": False,
            "status": "TIMEOUT",
            "error_code": ErrorCode.TIMEOUT.value,
            "message": f"Timed out waiting for STM32C5 JSON confirmation for '{payload.get('command')}'.",
        }

    def send_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and send a JSON command (PING, STATUS, HOME, JOG, ZERO_BED, MEASURE, STOP)."""
        raw_cmd = payload.get("command") or payload.get("cmd") or ""
        cmd = str(raw_cmd).strip().upper()
        if cmd not in SUPPORTED_SERIAL_COMMANDS:
            return {
                "ok": False,
                "status": "INVALID_COMMAND",
                "error_code": ErrorCode.INVALID_COMMAND.value,
                "message": f"Unsupported command '{cmd}'. Allowed: {', '.join(sorted(SUPPORTED_SERIAL_COMMANDS))}.",
                "requested_cmd": cmd,
            }

        normalized = {k: v for k, v in payload.items() if k not in ("cmd", "command")}
        normalized["command"] = cmd

        if self._simulation_lock:
            return {
                "ok": False,
                "status": "SIMULATION_LOCK",
                "error_code": ErrorCode.HARDWARE_NOT_READY.value,
                "message": "Physical serial connection is disabled while SIMULATION MODE is active. Switch to LIVE HARDWARE mode first.",
                "requested_cmd": cmd,
            }

        if not self._connected or self._serial_conn is None:
            if not IS_VERCEL:
                for candidate in self.scan_ports():
                    if self._open_port(candidate.device):
                        break

        if self._simulation_lock:
            return {
                "ok": False,
                "status": "SIMULATION_LOCK",
                "error_code": ErrorCode.HARDWARE_NOT_READY.value,
                "message": "Physical serial connection is disabled while SIMULATION MODE is active. Switch to LIVE HARDWARE mode first.",
                "requested_cmd": cmd,
            }

        if not self._connected or self._serial_conn is None:
            status = self.refresh_status(probe_dfu=False)
            return {
                "ok": False,
                "status": "DISCONNECTED",
                "error_code": ErrorCode.HARDWARE_NOT_READY.value,
                "message": status.message,
                "requested_cmd": cmd,
            }

        timeout_s = 3.0 if cmd in ("HOME", "MEASURE", "ZERO_BED") else 1.0
        resp = self._write_and_wait(normalized, timeout_s=timeout_s)
        resp.setdefault("requested_cmd", cmd)
        resp.setdefault("data_source", "LIVE_HARDWARE")
        if "ok" not in resp:
            resp["ok"] = not bool(resp.get("error_code"))
        return resp

    def refresh_status(self, *, probe_dfu: bool = False) -> HardwareConnectionStatus:
        ports = self.scan_ports()
        now_monotonic = time.monotonic()
        now = datetime.now(timezone.utc).isoformat()
        if not IS_VERCEL:
            uf2_drives = detect_rp2040_uf2_drives()
            self._rp2040_uf2_detected = len(uf2_drives) > 0
            self._rp2040_uf2_drive = uf2_drives[0].drive if uf2_drives else None
            if probe_dfu:
                cli_ok, dfu, stlink, dfu_sn = _probe_dfu_and_stlink()
                self._cli_available = cli_ok
                self._dfu_detected = dfu
                self._stlink_detected = stlink
                self._dfu_serial = dfu_sn
                self._last_usb_probe_at = now_monotonic
            elif not self._connected and (
                now_monotonic - getattr(self, "_last_usb_probe_at", 0.0) >= 2.0
            ):
                dfu, stlink, dfu_sn = _probe_pnputil_usb()
                self._dfu_detected = dfu
                self._stlink_detected = stlink
                self._dfu_serial = dfu_sn
                self._last_usb_probe_at = now_monotonic

        if self._connected and self._serial_conn is not None:
            if not getattr(self._serial_conn, "is_open", True):
                self._connected = False
                self._selected_port = None
                self._firmware_info = None

        detected_controller: str | None = None
        if self._connected:
            board_str = str((self._firmware_info or {}).get("board", "")).upper()
            if "RP2040" in board_str or any(
                p.device == self._selected_port and p.is_rp2040_device for p in ports
            ):
                detected_controller = "GLYPH-RP2040"
            else:
                detected_controller = "GLYPH-STM32C5"
        elif self._rp2040_uf2_detected or any(p.is_rp2040_device for p in ports):
            detected_controller = "GLYPH-RP2040"
        elif self._dfu_detected or any(p.is_stm_device for p in ports):
            detected_controller = "GLYPH-STM32C5"

        tips: list[str] = []
        if IS_VERCEL:
            usb_summary = "Vercel HTTPS • Browser Web Serial / UF2 Ready"
            msg = (
                "Cloud host ready: Click 'Connect USB-CDC (Web Serial)' in Chrome or Edge to link directly "
                "to GLYPH-STM32C5 (VID 0483) or GLYPH-RP2040 (VID 2E8A) over USB at 115200 baud."
            )
            tips = [
                "Use Chrome or Microsoft Edge on Windows 11 and click 'Connect' to grant Web Serial USB access.",
                "For un-flashed GLYPH-RP2040 boards (RPI-RP2), click 'Flash UF2 (Browser)' or use 1200-bps UF2 Reset.",
                "For un-flashed STM32C5 boards in DFU mode, download IRIS-Q.bin or run scripts\\flash_dfu.bat locally first.",
            ]
        elif self._connected and self._selected_port:
            ctrl_label = detected_controller or "Controller"
            usb_summary = f"{ctrl_label} USB-CDC Active ({self._selected_port} @ {DEFAULT_SERIAL_BAUD} baud)"
            msg = f"CONNECTED: Two-way {ctrl_label} USB-CDC link active on {self._selected_port} @ {DEFAULT_SERIAL_BAUD} baud."
        elif self._rp2040_uf2_detected:
            drv = self._rp2040_uf2_drive or "RPI-RP2"
            usb_summary = f"GLYPH-2040 RP2040 UF2 Bootloader ({drv} • RPI-RP2)"
            if self._last_provision_error:
                msg = f"DISCONNECTED: {self._last_provision_error}"
            else:
                msg = (
                    f"DISCONNECTED: PCBCupid GLYPH-2040 detected in UF2 Bootloader mode ({drv}). "
                    "Click Connect (auto-flashes RP2040 UF2 firmware) or Flash & Connect."
                )
            tips = [
                f"Detected RP2040 USB Mass Storage bootloader at {drv} (RPI-RP2).",
                "Click 'Auto-Flash & Connect' to copy IRIS-IQ RP2040 firmware, reboot, and open 115200 baud USB-CDC automatically.",
            ]
        elif self._dfu_detected:
            usb_summary = f"USB DFU Bootloader (VID_0483&PID_DF11, SN: {self._dfu_serial or 'N/A'})"
            sn_txt = f" (SN: {self._dfu_serial})" if self._dfu_serial else ""
            if self._last_provision_error:
                msg = f"DISCONNECTED: {self._last_provision_error}"
            else:
                msg = (
                    f"DISCONNECTED: STM32 Bootloader (DFU Mode) detected on USB{sn_txt}. "
                    f"Click Connect (auto-flashes IRIS-Q.bin to {FIRMWARE_FLASH_ADDR}) or Flash DFU & Connect."
                )
            tips = [
                "USB interface verified: Native STM32 Full-Speed USB DFU (VID_0483 & PID_DF11).",
                f"Inbuilt DFU flash ready: Click 'Connect' or 'Flash & Connect' to flash IRIS-Q.bin at {FIRMWARE_FLASH_ADDR} and connect USB-CDC.",
            ]
        elif self._stlink_detected:
            usb_summary = "ST-Link SWD Debug Probe"
            msg = "DISCONNECTED: ST-Link probe detected on USB, no active USB-CDC serial link."
            tips = ["Connect USB-C for USB-CDC communication once firmware is flashed."]
        elif ports:
            port_names = ", ".join(p.device for p in ports)
            usb_summary = f"{detected_controller or 'Serial'} port(s) detected: {port_names} (not yet handshaked)"
            msg = f"DISCONNECTED: Detected serial port(s): {port_names}. Click Connect USB-CDC to send PING handshake."
            tips = ["Click 'Connect USB-CDC' to open the COM port and send {\"command\":\"PING\"}."]
        else:
            usb_summary = "No STM32C5 DFU, RP2040 UF2, or COM port detected"
            msg = "DISCONNECTED: No STM32C5 or GLYPH-RP2040 USB device detected on Windows."
            tips = [
                "Set the GLYPH power slide switch near USB-C to ON and use a data USB-C cable.",
                "For GLYPH-2040 UF2 mode: hold BOOT and press RESET (or replug USB-C) until RPI-RP2 appears.",
                "For GLYPH-STM32C5 DFU mode: hold USER/BOOT and press RESET.",
            ]

        self._last_status = HardwareConnectionStatus(
            connected=self._connected,
            connection_state="CONNECTED" if self._connected else "DISCONNECTED",
            data_source="LIVE_HARDWARE",
            simulation_lock=self._simulation_lock,
            port=self._selected_port,
            baud=DEFAULT_SERIAL_BAUD,
            firmware_stage_ready=self._connected,
            is_cloud_hosted=IS_VERCEL,
            dfu_detected=self._dfu_detected,
            dfu_serial=self._dfu_serial,
            rp2040_uf2_detected=self._rp2040_uf2_detected,
            rp2040_uf2_drive=self._rp2040_uf2_drive,
            detected_controller=detected_controller,
            stlink_detected=self._stlink_detected,
            programmer_cli_available=self._cli_available,
            usb_interface_summary=usb_summary,
            firmware_info=self._firmware_info,
            firmware_artifacts=get_firmware_status(),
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
