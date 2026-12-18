import type {
  HardwareStatus,
  LiveHardwareState,
  MeasurementStage,
  TelemetryEntry,
} from "../types/sheetiq";
import { api } from "../api/client";

interface SerialPortInfoWeb {
  usbVendorId?: number;
  usbProductId?: number;
}

interface WebSerialPort {
  getInfo(): SerialPortInfoWeb;
  open(options: { baudRate: number }): Promise<void>;
  close(): Promise<void>;
  setSignals(signals: { dataTerminalReady?: boolean; requestToSend?: boolean }): Promise<void>;
  readonly readable: ReadableStream<Uint8Array> | null;
  readonly writable: WritableStream<Uint8Array> | null;
}

interface NavigatorWithSerial extends Navigator {
  serial?: {
    requestPort(options?: { filters?: Array<{ usbVendorId?: number; usbProductId?: number }> }): Promise<WebSerialPort>;
    getPorts(): Promise<WebSerialPort[]>;
  };
}

interface WindowWithFsPicker extends Window {
  showDirectoryPicker?: (options?: { mode?: "read" | "readwrite" }) => Promise<FileSystemDirectoryHandle>;
}

const STM_USB_VID = 0x0483;
const RP2040_USB_VID = 0x2e8a;

const STAGE_INDEX_MAP: Record<string, [number, number]> = {
  IDLE: [0, 0],
  READY: [0, 0],
  HOMING: [1, 14],
  PROBE_A: [2, 30],
  PROBE_B: [3, 48],
  PROBE_L: [4, 66],
  THICKNESS: [5, 82],
  VERIFICATION: [6, 94],
  COMPLETE: [7, 100],
  STOPPED: [0, 0],
  ERROR: [0, 0],
};

export function isWebSerialSupported(): boolean {
  return typeof navigator !== "undefined" && Boolean((navigator as NavigatorWithSerial).serial);
}

export function isDirectoryPickerSupported(): boolean {
  return typeof window !== "undefined" && typeof (window as WindowWithFsPicker).showDirectoryPicker === "function";
}

function normalizeSwitch(raw: unknown): string {
  if (raw === null || raw === undefined) return "UNKNOWN";
  if (typeof raw === "boolean") return raw ? "PRESSED" : "RELEASED";
  if (typeof raw === "number") return raw === 0 ? "PRESSED" : "RELEASED";
  const val = String(raw).trim().toUpperCase();
  if (["LOW", "0", "PRESSED", "TRIGGERED", "ACTIVE", "CLOSED", "HIT"].includes(val)) {
    return "PRESSED";
  }
  if (["HIGH", "1", "RELEASED", "OPEN", "CLEAR", "IDLE"].includes(val)) {
    return "RELEASED";
  }
  return val || "UNKNOWN";
}

function parseIncomingLine(line: string): Record<string, unknown> | null {
  try {
    const obj = JSON.parse(line);
    if (obj && typeof obj === "object" && !Array.isArray(obj)) {
      return obj as Record<string, unknown>;
    }
  } catch {
    const upper = line.toUpperCase();
    if (upper === "PONG") {
      return { ok: true, response: "PONG", status: "READY", raw_text: line };
    }
    if (upper === "STM32 CONNECTED" || upper === "RP2040 CONNECTED") {
      return {
        ok: true,
        board: upper.includes("RP2040") ? "GLYPH-RP2040" : "GLYPH-STM32C5",
        status: "READY",
        message: line,
        raw_text: line,
      };
    }
    if (upper.includes("IRIS-IQ-STUDIO") || upper.includes("STM32C5") || upper.includes("RP2040")) {
      return {
        ok: true,
        device: "IRIS-IQ-STUDIO",
        board: upper.includes("RP2040") ? "GLYPH-RP2040" : "GLYPH-STM32C5",
        status: "READY",
        message: line,
        raw_text: line,
      };
    }
  }
  return null;
}

function isValidHandshake(reply: Record<string, unknown>): boolean {
  if (reply.ok === true) return true;
  if (String(reply.response ?? "").toUpperCase() === "PONG") return true;
  if (String(reply.status ?? "").toUpperCase() === "READY" && "device" in reply) return true;
  return false;
}

export class WebSerialBridge {
  private port: WebSerialPort | null = null;
  private reader: ReadableStreamDefaultReader<Uint8Array> | null = null;
  private reading = false;
  private connected = false;
  private portLabel: string | null = null;
  private controllerName: "GLYPH-STM32C5" | "GLYPH-RP2040" | null = null;
  private firmwareInfo: Record<string, unknown> | null = null;
  private telemetryLog: TelemetryEntry[] = [];
  private lastTelemetry: Record<string, unknown> | null = null;
  private waiters: Array<(msg: Record<string, unknown>) => void> = [];
  private activePresetId: number | null = null;

  private liveState: LiveHardwareState = {
    data_source: "LIVE_HARDWARE",
    connection_state: "DISCONNECTED",
    verified_pong: false,
    device: null,
    board: null,
    firmware_version: null,
    stage: "IDLE",
    stage_index: 0,
    total_stages: 7,
    progress_percent: 0,
    running: false,
    emergency_stop_active: false,
    status_message: "Awaiting browser Web Serial USB-CDC connection.",
    homing_status: "UNHOMED",
    motor_status: "DISCONNECTED",
    active_axis: null,
    motors: { A: 0, B: 0, L: 0, T: 0 },
    motor_signals: { A: "DISCONNECTED", B: "DISCONNECTED", L: "DISCONNECTED", T: "DISCONNECTED" },
    probes: { A_y_mm: 0, B_y_mm: 0, L_x_mm: 0, T_z_mm: 25, active_axis: null },
    switches: { HOME: "UNKNOWN", PROBE: "UNKNOWN" },
    triggered_axis: null,
    origin_x_mm: null,
    origin_y_mm: null,
    skew_deg: null,
    thickness_mm: null,
    measurement: null,
    verification: null,
    active_preset_id: null,
    active_preset_name: "MDF 3mm Standard",
    last_run_id: null,
    last_error: null,
    timestamp: new Date().toISOString(),
  };

  private onStateChange?: (hw: HardwareStatus, ls: LiveHardwareState) => void;

  setListener(cb: (hw: HardwareStatus, ls: LiveHardwareState) => void): void {
    this.onStateChange = cb;
  }

  setPresetId(id: number | null): void {
    this.activePresetId = id;
    this.liveState.active_preset_id = id;
  }

  isConnected(): boolean {
    return this.connected && this.port !== null;
  }

  getHardwareStatus(baseCloudStatus?: HardwareStatus | null): HardwareStatus {
    const base = baseCloudStatus ?? undefined;
    return {
      connected: this.connected,
      connection_state: this.connected ? "CONNECTED" : "DISCONNECTED",
      data_source: "LIVE_HARDWARE",
      simulation_lock: false,
      port: this.portLabel,
      baud: 115200,
      firmware_stage_ready: this.connected,
      is_cloud_hosted: base?.is_cloud_hosted ?? true,
      dfu_detected: false,
      dfu_serial: null,
      rp2040_uf2_detected: false,
      rp2040_uf2_drive: null,
      detected_controller: this.controllerName,
      stlink_detected: false,
      programmer_cli_available: false,
      usb_interface_summary: this.connected
        ? `Web Serial USB-CDC (${this.portLabel} • ${this.controllerName ?? "Controller"} @ 115200 baud)`
        : base?.usb_interface_summary ?? "Vercel HTTPS • Browser Web Serial Ready",
      firmware_info: this.firmwareInfo,
      firmware_artifacts: base?.firmware_artifacts ?? null,
      error_code: this.connected ? null : "HARDWARE_NOT_READY",
      message: this.connected
        ? `CONNECTED (Web Serial): Live ${this.controllerName ?? "Controller"} USB-CDC link active on ${this.portLabel}.`
        : this.liveState.last_error ||
          base?.message ||
          "Click 'Connect Web Serial' in Chrome/Edge to link GLYPH-STM32C5 or GLYPH-RP2040 directly over USB.",
      troubleshooting: this.connected
        ? []
        : [
            "Use Chrome or Microsoft Edge on Windows 11.",
            "Click 'Connect USB-CDC (Web Serial)' and pick your STM32 (0x0483) or RP2040 (0x2E8A) COM port.",
            "For an un-flashed GLYPH-RP2040 in RPI-RP2 bootloader mode, use 'Flash UF2 (Browser)' first.",
          ],
      available_ports: this.connected && this.portLabel
        ? [
            {
              device: this.portLabel,
              description: `${this.controllerName ?? "USB-CDC"} (Browser Web Serial)`,
              hwid: "WEB_SERIAL",
              is_stm_device: this.controllerName === "GLYPH-STM32C5",
              is_rp2040_device: this.controllerName === "GLYPH-RP2040",
              board_family: this.controllerName === "GLYPH-RP2040" ? "RP2040" : "STM32C5",
            },
          ]
        : [],
      recent_telemetry: [...this.telemetryLog],
      last_telemetry: this.lastTelemetry,
      last_checked_at: new Date().toISOString(),
    };
  }

  getLiveState(): LiveHardwareState {
    return { ...this.liveState };
  }

  private pushLog(direction: "TX" | "RX" | "EVENT", raw: string, parsed?: Record<string, unknown> | null): void {
    this.telemetryLog = [
      ...this.telemetryLog.slice(-99),
      { timestamp: new Date().toISOString(), direction, raw, parsed: parsed ?? null },
    ];
  }

  private emitChange(): void {
    this.onStateChange?.(this.getHardwareStatus(), this.getLiveState());
  }

  private syncFromTelemetry(payload: Record<string, unknown>): void {
    this.liveState.timestamp = new Date().toISOString();
    this.liveState.data_source = "LIVE_HARDWARE";
    if (typeof payload.device === "string") this.liveState.device = payload.device;
    if (typeof payload.board === "string") {
      this.liveState.board = payload.board;
      const b = payload.board.toUpperCase();
      if (b.includes("RP2040")) this.controllerName = "GLYPH-RP2040";
      else if (b.includes("STM32")) this.controllerName = "GLYPH-STM32C5";
    }
    if (typeof payload.firmware_version === "string") {
      this.liveState.firmware_version = payload.firmware_version;
    }
    if (typeof payload.status === "string") {
      this.liveState.motor_status = payload.status;
    }
    if (typeof payload.homing === "string") {
      this.liveState.homing_status = payload.homing;
    }

    const activeAx = payload.active_axis ? String(payload.active_axis).toUpperCase() : null;
    this.liveState.active_axis = activeAx;

    const motorsRaw = (payload.motors || payload.axes) as Record<string, number> | undefined;
    if (motorsRaw && typeof motorsRaw === "object") {
      const next = { ...this.liveState.motors };
      (["A", "B", "L", "T"] as const).forEach((ax) => {
        if (typeof motorsRaw[ax] === "number") next[ax] = motorsRaw[ax];
      });
      this.liveState.motors = next;
    }

    const swRaw = payload.switches as Record<string, unknown> | undefined;
    if (swRaw && typeof swRaw === "object") {
      const nextSw = { ...this.liveState.switches };
      for (const [k, v] of Object.entries(swRaw)) {
        nextSw[k.toUpperCase()] = normalizeSwitch(v);
      }
      this.liveState.switches = nextSw;
    }

    if ("triggered_axis" in payload) {
      this.liveState.triggered_axis = payload.triggered_axis
        ? String(payload.triggered_axis).toUpperCase()
        : null;
    }

    const rawStage = String(payload.stage || payload.status || this.liveState.stage).toUpperCase();
    if (rawStage in STAGE_INDEX_MAP) {
      const [idx, pct] = STAGE_INDEX_MAP[rawStage];
      this.liveState.stage = (rawStage === "READY" ? "IDLE" : rawStage) as MeasurementStage;
      this.liveState.stage_index = Number(payload.stage_index ?? idx);
      this.liveState.progress_percent = Number(payload.progress_percent ?? pct);
    }

    if (rawStage === "STOPPED" || payload.error_code === "EMERGENCY_STOP") {
      this.liveState.emergency_stop_active = true;
      this.liveState.running = false;
    } else if (["HOMING", "PROBE_A", "PROBE_B", "PROBE_L", "THICKNESS", "VERIFICATION"].includes(rawStage)) {
      this.liveState.running = true;
      this.liveState.emergency_stop_active = false;
    } else if (["COMPLETE", "IDLE", "READY", "ERROR"].includes(rawStage)) {
      this.liveState.running = false;
      if (rawStage !== "ERROR") this.liveState.emergency_stop_active = false;
    }

    const signals = { ...this.liveState.motor_signals };
    (["A", "B", "L", "T"] as const).forEach((ax) => {
      if (this.liveState.emergency_stop_active || this.liveState.motor_status === "STOPPED") {
        signals[ax] = "STOPPED";
      } else if (this.liveState.active_axis === ax) {
        signals[ax] = "ACTIVE";
      } else if (this.liveState.switches.HOME === "PRESSED" && this.liveState.triggered_axis === ax) {
        signals[ax] = "HOME_HIT";
      } else if (this.liveState.switches.PROBE === "PRESSED" && this.liveState.triggered_axis === ax) {
        signals[ax] = "PROBE_HIT";
      } else if (this.liveState.homing_status === "HOMED" && ax !== "T") {
        signals[ax] = "HOMED";
      } else {
        signals[ax] = "IDLE";
      }
    });
    this.liveState.motor_signals = signals;

    if (typeof payload.message === "string") {
      this.liveState.status_message = payload.message;
    } else if (this.connected) {
      this.liveState.status_message = `Live ${this.controllerName ?? "USB"} connected (${this.liveState.motor_status}).`;
    }

    if (typeof payload.origin_x_mm === "number") this.liveState.origin_x_mm = payload.origin_x_mm;
    if (typeof payload.origin_y_mm === "number") this.liveState.origin_y_mm = payload.origin_y_mm;
    if (typeof payload.skew_deg === "number") this.liveState.skew_deg = payload.skew_deg;
    if (typeof payload.thickness_mm === "number") this.liveState.thickness_mm = payload.thickness_mm;

    // Update nominal probe visualization coordinates from motor steps (0.0153 mm/step fallback)
    const nomMmPerStep = 0.0153;
    this.liveState.probes = {
      A_y_mm: Number((this.liveState.motors.A * nomMmPerStep).toFixed(3)),
      B_y_mm: Number((this.liveState.motors.B * nomMmPerStep).toFixed(3)),
      L_x_mm: Number((this.liveState.motors.L * nomMmPerStep).toFixed(3)),
      T_z_mm: Number(Math.max(0, 25 - Math.abs(this.liveState.motors.T) * nomMmPerStep).toFixed(3)),
      active_axis: this.liveState.active_axis,
    };

    if (payload.ok === false || payload.error_code) {
      this.liveState.last_error = String(payload.message || payload.error_code);
    } else {
      this.liveState.last_error = null;
    }

    // If physical 3-reading arrays arrived from MEASURE, evaluate calibrated math & verification via backend API
    if (
      Array.isArray(payload.yA_readings_mm) &&
      Array.isArray(payload.yB_readings_mm) &&
      Array.isArray(payload.xL_readings_mm)
    ) {
      void api
        .evaluateLiveMeasurement({
          ...payload,
          preset_id: this.activePresetId ?? undefined,
        })
        .then((res) => {
          if (res.measurement) {
            this.liveState.measurement = res.measurement;
            this.liveState.origin_x_mm = res.measurement.origin_x_mm;
            this.liveState.origin_y_mm = res.measurement.origin_y_mm;
            this.liveState.skew_deg = res.measurement.skew_deg;
            this.liveState.thickness_mm = res.measurement.thickness_mm;
          }
          if (res.verification) {
            this.liveState.verification = res.verification;
            this.liveState.stage = "COMPLETE";
            this.liveState.stage_index = 7;
            this.liveState.progress_percent = 100;
            this.liveState.running = false;
          }
          this.emitChange();
        })
        .catch(() => {});
    }
  }

  private async startReadLoop(): Promise<void> {
    if (!this.port?.readable) return;
    this.reading = true;
    const decoder = new TextDecoder();
    let buffer = "";
    try {
      this.reader = this.port.readable.getReader();
      while (this.reading) {
        const { value, done } = await this.reader.read();
        if (done) break;
        if (!value) continue;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split(/\r?\n/);
        buffer = lines.pop() ?? "";
        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (!line) continue;
          const parsed = parseIncomingLine(line);
          this.pushLog("RX", line, parsed);
          if (parsed) {
            this.lastTelemetry = parsed;
            if ("device" in parsed || "board" in parsed || "firmware_version" in parsed || "mcu" in parsed) {
              this.firmwareInfo = {
                ...(this.firmwareInfo || {}),
                ...(parsed.device ? { device: parsed.device } : {}),
                ...(parsed.board ? { board: parsed.board } : {}),
                ...(parsed.mcu ? { mcu: parsed.mcu } : {}),
                ...(parsed.firmware_version ? { firmware_version: parsed.firmware_version } : {}),
                ...(parsed.status ? { status: parsed.status } : {}),
              };
            }
            this.syncFromTelemetry(parsed);
            const currentWaiters = [...this.waiters];
            this.waiters = [];
            currentWaiters.forEach((resolve) => resolve(parsed));
          }
          this.emitChange();
        }
      }
    } catch (err) {
      if (this.reading) {
        this.pushLog("EVENT", `Web Serial disconnected: ${err instanceof Error ? err.message : String(err)}`);
        await this.disconnect();
      }
    }
  }

  private async writeAndWait(payload: Record<string, unknown>, timeoutMs = 1500): Promise<Record<string, unknown>> {
    if (!this.port?.writable) {
      return { ok: false, error_code: "HARDWARE_NOT_READY", message: "Web Serial port is not open." };
    }
    const line = JSON.stringify(payload);
    const writer = this.port.writable.getWriter();
    try {
      await writer.write(new TextEncoder().encode(line + "\n"));
      this.pushLog("TX", line, payload);
      this.emitChange();
    } finally {
      writer.releaseLock();
    }

    return new Promise((resolve) => {
      let settled = false;
      const timer = window.setTimeout(() => {
        if (!settled) {
          settled = true;
          this.waiters = this.waiters.filter((w) => w !== handler);
          resolve({
            ok: false,
            status: "TIMEOUT",
            error_code: "TIMEOUT",
            message: `Timed out waiting for USB-CDC reply for '${String(payload.command)}'.`,
          });
        }
      }, timeoutMs);

      const handler = (msg: Record<string, unknown>) => {
        if (!settled) {
          settled = true;
          window.clearTimeout(timer);
          resolve(msg);
        }
      };
      this.waiters.push(handler);
    });
  }

  async connect(showAllPorts = false): Promise<HardwareStatus> {
    const nav = navigator as NavigatorWithSerial;
    if (!nav.serial) {
      throw new Error("Web Serial is not supported in this browser. Use Chrome or Edge.");
    }
    await this.disconnect();

    const selected = await nav.serial.requestPort(
      showAllPorts ? undefined : { filters: [{ usbVendorId: STM_USB_VID }, { usbVendorId: RP2040_USB_VID }] }
    );
    const info = selected.getInfo();
    const vid = info.usbVendorId;
    const pid = info.usbProductId;
    const vidHex = vid ? `0x${vid.toString(16).toUpperCase().padStart(4, "0")}` : "USB";
    const pidHex = pid ? `0x${pid.toString(16).toUpperCase().padStart(4, "0")}` : "";

    this.controllerName = vid === RP2040_USB_VID ? "GLYPH-RP2040" : vid === STM_USB_VID ? "GLYPH-STM32C5" : null;
    this.portLabel = pidHex ? `WebSerial (${vidHex}:${pidHex})` : `WebSerial (${vidHex})`;

    await selected.open({ baudRate: 115200 });
    try {
      await selected.setSignals({ dataTerminalReady: true, requestToSend: true });
    } catch {
      // ignore if driver doesn't implement flow control lines
    }

    this.port = selected;
    this.pushLog("EVENT", `Opened ${this.portLabel} at 115200 baud via Web Serial.`);
    void this.startReadLoop();

    let ping = await this.writeAndWait({ command: "PING" }, 1000);
    if (!isValidHandshake(ping)) {
      await new Promise((r) => setTimeout(r, 250));
      ping = await this.writeAndWait({ command: "PING" }, 1000);
    }

    if (!isValidHandshake(ping)) {
      const hint =
        this.controllerName === "GLYPH-RP2040"
          ? "RP2040 COM port opened, but no IRIS-IQ PONG reply. Click '1200bps UF2 Reset' then 'Flash UF2 (Browser)' to upload IRIS-IQ firmware."
          : "USB port opened, but device did not respond to PING. Ensure IRIS-IQ USB-CDC firmware is flashed.";
      this.liveState.last_error = hint;
      this.pushLog("EVENT", hint);
      await this.disconnect(false);
      return this.getHardwareStatus();
    }

    this.connected = true;
    this.liveState.connection_state = "CONNECTED";
    this.liveState.verified_pong = true;
    this.liveState.last_error = null;
    await this.writeAndWait({ command: "STATUS" }, 1000);
    this.emitChange();
    return this.getHardwareStatus();
  }

  async triggerRp20401200BaudReset(): Promise<string> {
    const nav = navigator as NavigatorWithSerial;
    if (!nav.serial) throw new Error("Web Serial is not supported in this browser.");
    const targetPort =
      this.port ??
      (await nav.serial.requestPort({ filters: [{ usbVendorId: RP2040_USB_VID }] }));
    if (this.port) {
      await this.disconnect();
    }
    this.pushLog("EVENT", "Sending 1200-bps UF2 bootloader touch to GLYPH-RP2040...");
    await targetPort.open({ baudRate: 1200 });
    try {
      await targetPort.setSignals({ dataTerminalReady: false });
    } catch {
      // ignore
    }
    await new Promise((r) => setTimeout(r, 150));
    try {
      await targetPort.close();
    } catch {
      // RP2040 disconnects automatically when entering RPI-RP2!
    }
    this.pushLog("EVENT", "GLYPH-RP2040 reset into RPI-RP2 UF2 drive. Now click 'Flash UF2 (Browser)'.");
    this.emitChange();
    return "GLYPH-RP2040 reset into RPI-RP2 UF2 bootloader. Now click 'Flash UF2 (Browser)' and select RPI-RP2.";
  }

  async flashRp2040Uf2InBrowser(): Promise<string> {
    const win = window as WindowWithFsPicker;
    if (!win.showDirectoryPicker) {
      throw new Error("Browser Directory Picker unavailable. Download iris_iq_rp2040.ino.uf2 and drag it onto RPI-RP2.");
    }
    this.pushLog("EVENT", "Select the mounted RPI-RP2 USB drive to flash GLYPH-2040 firmware...");
    const dirHandle = await win.showDirectoryPicker({ mode: "readwrite" });
    const resp = await fetch("/firmware/iris_iq_rp2040.ino.uf2");
    if (!resp.ok) {
      throw new Error("Bundled /firmware/iris_iq_rp2040.ino.uf2 not found.");
    }
    const uf2Bytes = await resp.arrayBuffer();
    const fileHandle = await dirHandle.getFileHandle("iris_iq_rp2040.ino.uf2", { create: true });
    const writable = await fileHandle.createWritable();
    await writable.write(uf2Bytes);
    await writable.close();
    const msg = `Flashed iris_iq_rp2040.ino.uf2 (${uf2Bytes.byteLength} bytes) to RPI-RP2. Click 'Connect Web Serial' now!`;
    this.pushLog("EVENT", msg);
    this.emitChange();
    return msg;
  }

  async sendCommand(payload: Record<string, unknown>): Promise<Record<string, unknown>> {
    const rawCmd = String(payload.command || payload.cmd || "").trim().toUpperCase();
    const clean = { ...payload };
    delete clean.preset_id;
    clean.command = rawCmd;
    const timeoutMs = ["HOME", "MEASURE", "ZERO_BED"].includes(rawCmd) ? 20000 : 1800;
    const resp = await this.writeAndWait(clean, timeoutMs);
    resp.data_source = "LIVE_HARDWARE";
    resp.requested_cmd = rawCmd;
    if (!("ok" in resp)) resp.ok = !resp.error_code;
    this.emitChange();
    return resp;
  }

  async disconnect(clearLastError = true): Promise<HardwareStatus> {
    this.reading = false;
    this.connected = false;
    this.liveState.connection_state = "DISCONNECTED";
    this.liveState.verified_pong = false;
    this.liveState.running = false;
    this.liveState.motor_status = "DISCONNECTED";
    this.liveState.motor_signals = { A: "DISCONNECTED", B: "DISCONNECTED", L: "DISCONNECTED", T: "DISCONNECTED" };
    if (clearLastError) this.liveState.last_error = null;
    try {
      await this.reader?.cancel();
    } catch {
      // ignore
    }
    this.reader = null;
    try {
      await this.port?.close();
    } catch {
      // ignore
    }
    this.port = null;
    this.portLabel = null;
    this.emitChange();
    return this.getHardwareStatus();
  }
}

export const webSerialBridge = new WebSerialBridge();
