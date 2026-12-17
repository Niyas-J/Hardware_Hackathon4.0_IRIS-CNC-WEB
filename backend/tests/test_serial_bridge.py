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
        cmd = req.get("cmd")
        if cmd == "ping":
            resp = {"ok": True, "device": "SHEETIQ", "status": "ready", "mcu": "STM32C53x/542"}
        elif cmd == "status":
            resp = {"ok": True, "state": "IDLE", "axes": {"A": 0, "B": 0, "L": 0, "T": 0}}
        elif cmd == "home":
            resp = {"ok": True, "state": "HOMED", "message": "A, B, L homed sequentially"}
        elif cmd == "jog":
            resp = {"ok": True, "state": "JOG_DONE", "axis": req.get("axis"), "steps": req.get("steps")}
        elif cmd == "zero_bed":
            resp = {"ok": True, "state": "BED_ZEROED", "bed_steps": 1800}
        elif cmd == "measure":
            resp = {"ok": True, "state": "MEASURED", "thickness_mm": 3.01, "skew_deg": 0.12}
        elif cmd == "stop":
            resp = {"ok": True, "state": "EMERGENCY_STOP", "error_code": "EMERGENCY_STOP"}
        else:
            resp = {"ok": False, "state": "ERROR", "error_code": "INVALID_COMMAND"}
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
    assert status.port == "COM99"

    for cmd_payload, expected_key in [
        ({"cmd": "status"}, "state"),
        ({"cmd": "home"}, "state"),
        ({"cmd": "jog", "axis": "A", "steps": 25}, "axis"),
        ({"cmd": "zero_bed"}, "bed_steps"),
        ({"cmd": "measure"}, "thickness_mm"),
        ({"cmd": "stop"}, "error_code"),
    ]:
        resp = sm.send_command(cmd_payload)
        assert resp["ok"] is True
        assert expected_key in resp

    invalid = sm.send_command({"cmd": "unknown_op"})
    assert invalid["ok"] is False
    assert invalid["error_code"] == "INVALID_COMMAND"

    after = sm.disconnect()
    assert after.connected is False
    assert after.port is None
