"""Unit tests for two-way STM32C5 USB-CDC JSON serial bridge."""

import json
import queue

from app.serial_manager import SerialManager


class _LoopbackSerial:
    """In-memory serial device simulating STM32C5 USB-CDC JSON-line responses."""

    def __init__(self, **_kwargs):
        self.is_open = True
        self._rx_queue: queue.Queue[bytes] = queue.Queue()

    def write(self, data: bytes) -> int:
        line = data.decode("utf-8").strip()
        req = json.loads(line)
        cmd = str(req.get("command") or req.get("cmd") or "").upper()
        if cmd == "PING":
            resp = {
                "device": "IRIS-IQ-STUDIO",
                "board": "STM32C5",
                "firmware_version": "0.2.0-usb",
                "response": "PONG",
                "status": "READY",
            }
        elif cmd == "STATUS":
            resp = {
                "ok": True,
                "status": "READY",
                "motors": {"A": 0, "B": 0, "L": 0, "T": 0},
                "switches": {"HOME": "RELEASED", "PROBE": "RELEASED"},
            }
        elif cmd == "HOME":
            resp = {"ok": True, "status": "HOMED", "homing": "COMPLETE"}
        elif cmd == "JOG":
            resp = {"ok": True, "status": "JOG_DONE", "axis": req.get("axis"), "steps": req.get("steps")}
        elif cmd == "ZERO_BED":
            resp = {"ok": True, "status": "BED_ZEROED", "bed_steps": 1800}
        elif cmd == "MEASURE":
            resp = {"ok": True, "status": "MEASURED", "thickness_mm": 3.01, "skew_deg": 0.12}
        elif cmd == "STOP":
            resp = {"ok": True, "status": "EMERGENCY_STOP", "error_code": "EMERGENCY_STOP"}
        else:
            resp = {"ok": False, "status": "ERROR", "error_code": "INVALID_COMMAND"}
        self._rx_queue.put((json.dumps(resp) + "\n").encode("utf-8"))
        return len(data)

    def flush(self) -> None:
        pass

    def readline(self) -> bytes:
        if not self.is_open:
            return b""
        try:
            return self._rx_queue.get(timeout=0.04)
        except queue.Empty:
            return b""

    def close(self) -> None:
        self.is_open = False


def test_two_way_serial_commands_and_telemetry():
    sm = SerialManager(serial_factory=lambda **kw: _LoopbackSerial(**kw))
    status = sm.connect(port="COM99")
    assert status.connected is True
    assert status.connection_state == "CONNECTED"
    assert status.port == "COM99"
    assert status.firmware_info is not None
    assert status.firmware_info["board"] == "STM32C5"

    # Prevent duplicate open on same port
    again = sm.connect(port="COM99")
    assert again.connected is True

    for cmd_payload, expected_key in [
        ({"command": "PING"}, "response"),
        ({"command": "STATUS"}, "motors"),
        ({"command": "HOME"}, "homing"),
        ({"command": "JOG", "axis": "A", "steps": 25}, "axis"),
        ({"command": "ZERO_BED"}, "bed_steps"),
        ({"command": "MEASURE"}, "thickness_mm"),
        ({"command": "STOP"}, "error_code"),
    ]:
        resp = sm.send_command(cmd_payload)
        assert resp["ok"] is True
        assert expected_key in resp

    invalid = sm.send_command({"command": "UNKNOWN_OP"})
    assert invalid["ok"] is False
    assert invalid["error_code"] == "INVALID_COMMAND"

    after = sm.disconnect()
    assert after.connected is False
    assert after.connection_state == "DISCONNECTED"
    assert after.port is None


def test_live_hardware_engine_switches_signals_and_measurements():
    from app.database import init_db
    from app.live_hardware_engine import LiveHardwareEngine

    init_db()
    sm = SerialManager(serial_factory=lambda **kw: _LoopbackSerial(**kw))
    engine = LiveHardwareEngine(sm)
    sm.set_telemetry_callback(engine.handle_telemetry_event)

    status, state = engine.activate_and_verify(port="COM99")
    assert status.connected is True
    assert state.connection_state == "CONNECTED"
    assert state.verified_pong is True

    # Simulate physical STM32 telemetry showing active motor signal and switch hit
    engine.handle_telemetry_event(
        {
            "ok": True,
            "stage": "PROBE_A",
            "active_axis": "A",
            "triggered_axis": "A",
            "motors": {"A": 1307, "B": 0, "L": 0, "T": 0},
            "switches": {"HOME": "HIGH", "PROBE": "LOW"},
        }
    )
    st = engine.get_state()
    assert st.switches["HOME"] == "RELEASED"
    assert st.switches["PROBE"] == "PRESSED"
    assert st.motor_signals["A"] == "ACTIVE"
    assert st.probes.A_y_mm > 15.0

    # When probe hit completes active move on A, signal reports PROBE_HIT
    engine.handle_telemetry_event(
        {
            "ok": True,
            "stage": "PROBE_A",
            "triggered_axis": "A",
            "motors": {"A": 1307, "B": 0, "L": 0, "T": 0},
            "switches": {"HOME": "HIGH", "PROBE": "LOW"},
        }
    )
    assert engine.get_state().motor_signals["A"] == "PROBE_HIT"

    # Simulate physical MEASURE completion returning 3-reading probe telemetry
    engine.handle_telemetry_event(
        {
            "ok": True,
            "status": "COMPLETE",
            "motors": {"A": 1440, "B": 1440, "L": 1700, "T": 196},
            "switches": {"HOME": "HIGH", "PROBE": "HIGH"},
            "yA_readings_mm": [22.01, 22.00, 22.02],
            "yB_readings_mm": [22.02, 22.01, 22.03],
            "xL_readings_mm": [26.00, 26.01, 25.99],
            "thickness_readings_mm": [3.00, 3.01, 3.01],
        }
    )
    done = engine.get_state()
    assert done.data_source == "LIVE_HARDWARE"
    assert done.stage == "COMPLETE"
    assert done.measurement is not None
    assert done.verification is not None
    assert done.verification.status == "PASS"
    assert abs(done.thickness_mm - 3.01) < 0.02

    sm.disconnect()
    disc = engine.get_state()
    assert disc.connection_state == "DISCONNECTED"
    assert disc.verified_pong is False


def test_info_and_auto_flash_dfu_to_cdc_connect(monkeypatch):
    from app import firmware_manager, serial_manager

    flashed_calls: list[dict[str, object]] = []
    ports_state: list[serial_manager.SerialPortInfo] = []

    class _LoopbackWithInfo(_LoopbackSerial):
        def write(self, data: bytes) -> int:
            line = data.decode("utf-8").strip()
            req = json.loads(line)
            cmd = str(req.get("command") or req.get("cmd") or "").upper()
            if cmd == "INFO":
                resp = {
                    "ok": True,
                    "device": "IRIS-IQ-STUDIO",
                    "board": "GLYPH-STM32C5",
                    "mcu": "STM32C542KCTx",
                    "firmware_version": "0.3.0-cdc",
                    "status": "READY",
                }
                self._rx_queue.put((json.dumps(resp) + "\n").encode("utf-8"))
                return len(data)
            return super().write(data)

    monkeypatch.setattr(
        serial_manager,
        "_probe_dfu_and_stlink",
        lambda: (True, True, False, "39D934A03135"),
    )

    def _fake_flash_dfu(log_cb=None, auto_build_if_missing=True):
        flashed_calls.append({"auto_build": auto_build_if_missing})
        if log_cb:
            log_cb("Fake DFU flash OK at 0x08000000")
        ports_state.append(
            serial_manager.SerialPortInfo(
                device="COM42",
                description="GLYPH-STM32C5 CDC-ACM",
                hwid="USB VID:PID=0483:5740",
                vid=0x0483,
                pid=0x5740,
                manufacturer="IRIS-IQ-STUDIO",
                is_stm_device=True,
            )
        )
        return firmware_manager.FirmwareActionResult(
            ok=True,
            action="FLASH_DFU",
            message="Flashed IRIS-Q.bin (52864 bytes) at 0x08000000.",
            bin_size_bytes=52864,
        )

    monkeypatch.setattr(serial_manager, "flash_dfu_firmware", _fake_flash_dfu)

    sm = SerialManager(serial_factory=lambda **kw: _LoopbackWithInfo(**kw))
    monkeypatch.setattr(sm, "scan_ports", lambda: list(ports_state))

    status = sm.connect(auto_flash_dfu=True)
    assert len(flashed_calls) == 1
    assert status.connected is True
    assert status.port == "COM42"

    info = sm.send_command({"command": "INFO"})
    assert info["ok"] is True
    assert info["mcu"] == "STM32C542KCTx"
    sm.disconnect()


def test_rp2040_uf2_auto_flash_to_cdc_connect_and_clear_stop(monkeypatch):
    from app import firmware_manager, serial_manager

    uf2_calls: list[dict[str, object]] = []
    ports_state: list[serial_manager.SerialPortInfo] = []

    class _LoopbackRp2040(_LoopbackSerial):
        def write(self, data: bytes) -> int:
            line = data.decode("utf-8").strip()
            req = json.loads(line)
            cmd = str(req.get("command") or req.get("cmd") or "").upper()
            if cmd == "PING":
                resp = {
                    "ok": True,
                    "device": "IRIS-IQ-STUDIO",
                    "board": "GLYPH-RP2040",
                    "mcu": "RP2040",
                    "firmware_version": "0.4.0-rp2040",
                    "response": "PONG",
                    "status": "READY",
                }
            elif cmd == "CLEAR_STOP":
                resp = {"ok": True, "board": "GLYPH-RP2040", "status": "READY"}
            else:
                return super().write(data)
            self._rx_queue.put((json.dumps(resp) + "\n").encode("utf-8"))
            return len(data)

    monkeypatch.setattr(
        serial_manager,
        "detect_rp2040_uf2_drives",
        lambda: [firmware_manager.Rp2040Uf2Drive(drive="E:", label="RPI-RP2")],
    )

    def _fake_flash_uf2(drive_letter=None, log_cb=None, auto_build_if_missing=True):
        uf2_calls.append({"drive": drive_letter, "auto_build": auto_build_if_missing})
        ports_state.append(
            serial_manager.SerialPortInfo(
                device="COM55",
                description="Raspberry Pi Pico USB Serial",
                hwid="USB VID:PID=2E8A:000A",
                vid=0x2E8A,
                pid=0x000A,
                manufacturer="IRIS-IQ-STUDIO",
                is_stm_device=False,
                is_rp2040_device=True,
                board_family="RP2040",
            )
        )
        return firmware_manager.FirmwareActionResult(
            ok=True,
            action="FLASH_UF2",
            target="rp2040",
            message="Flashed iris_iq_rp2040.ino.uf2 to E:",
            flash_address="UF2",
        )

    monkeypatch.setattr(serial_manager, "flash_rp2040_uf2", _fake_flash_uf2)
    monkeypatch.setattr(
        serial_manager,
        "_probe_dfu_and_stlink",
        lambda: (True, False, False, None),
    )

    sm = SerialManager(serial_factory=lambda **kw: _LoopbackRp2040(**kw))
    monkeypatch.setattr(sm, "scan_ports", lambda: list(ports_state))

    status = sm.connect(auto_flash_dfu=True)
    assert len(uf2_calls) == 1
    assert status.connected is True
    assert status.port == "COM55"
    assert status.detected_controller == "GLYPH-RP2040"

    cleared = sm.send_command({"command": "CLEAR_STOP"})
    assert cleared["ok"] is True
    assert cleared["status"] == "READY"
    sm.disconnect()
