import type {
  CalibrationConfig,
  FirmwareActionResult,
  FirmwareArtifactsStatus,
  GcodeProcessResult,
  HardwareStatus,
  HistoryRun,
  JobPreset,
  LiveHardwareState,
  MachineSnapshot,
  RepeatabilityResponse,
  SheetMeasurementResult,
  SimulatedSheetParams,
  VerificationResult,
} from "../types/sheetiq";

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || data.message || msg;
    } catch {
      // ignore parse failure
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getState: () =>
    apiFetch<{
      active_mode?: "SIMULATION" | "LIVE_HARDWARE";
      live_hardware_state?: LiveHardwareState;
      simulator: MachineSnapshot;
      hardware: HardwareStatus;
    }>("/api/state"),
  setMode: (mode: "SIMULATION" | "LIVE_HARDWARE", port?: string) =>
    apiFetch<{
      active_mode: "SIMULATION" | "LIVE_HARDWARE";
      data_source: string;
      live_hardware_state?: LiveHardwareState;
      simulator: MachineSnapshot;
      hardware: HardwareStatus;
    }>("/api/mode", {
      method: "POST",
      body: JSON.stringify(port ? { mode, port } : { mode }),
    }),
  getHardwareStatus: () => apiFetch<HardwareStatus>("/api/hardware/status"),
  getLiveHardwareState: () => apiFetch<LiveHardwareState>("/api/hardware/live"),
  scanHardware: () => apiFetch<HardwareStatus>("/api/hardware/scan", { method: "POST" }),
  connectHardware: (port?: string, autoFlashDfu = true) =>
    apiFetch<HardwareStatus>("/api/hardware/connect", {
      method: "POST",
      body: JSON.stringify(
        port ? { port, auto_flash_dfu: autoFlashDfu } : { auto_flash_dfu: autoFlashDfu }
      ),
    }),
  disconnectHardware: () =>
    apiFetch<HardwareStatus>("/api/hardware/disconnect", { method: "POST" }),
  getFirmwareStatus: () => apiFetch<FirmwareArtifactsStatus>("/api/firmware/status"),
  buildFirmware: (target: "stm32c5" | "rp2040" = "stm32c5", preset = "Debug") =>
    apiFetch<FirmwareActionResult>("/api/firmware/build", {
      method: "POST",
      body: JSON.stringify({ target, preset }),
    }),
  flashDfuAndConnect: (autoBuild = false, target: "auto" | "stm32c5" | "rp2040" = "auto") =>
    apiFetch<{
      ok: boolean;
      flash_result: FirmwareActionResult;
      hardware: HardwareStatus;
      live_hardware_state: LiveHardwareState;
    }>("/api/firmware/flash", {
      method: "POST",
      body: JSON.stringify({ auto_build: autoBuild, target }),
    }),
  sendHardwareCommand: (payload: Record<string, unknown>) =>
    apiFetch<Record<string, unknown>>("/api/hardware/command", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  evaluateLiveMeasurement: (payload: Record<string, unknown>) =>
    apiFetch<{
      ok: boolean;
      data_source: string;
      measurement: SheetMeasurementResult | null;
      verification: VerificationResult | null;
      live_hardware_state: LiveHardwareState;
    }>("/api/measurements/evaluate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getScenarios: () => apiFetch<SimulatedSheetParams[]>("/api/simulator/scenarios"),
  runSimulator: (body: {
    preset_id: number;
    scenario_id?: string;
    custom_params?: SimulatedSheetParams;
    step_delay_s?: number;
  }) =>
    apiFetch<MachineSnapshot>("/api/simulator/run", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  emergencyStop: () =>
    apiFetch<{ ok: boolean; simulator: MachineSnapshot; hardware_message: string }>(
      "/api/stop",
      { method: "POST" }
    ),
  clearEmergencyStop: () =>
    apiFetch<MachineSnapshot>("/api/stop/clear", { method: "POST" }),
  listPresets: () => apiFetch<JobPreset[]>("/api/presets"),
  createPreset: (body: Omit<JobPreset, "id" | "is_default">) =>
    apiFetch<JobPreset>("/api/presets", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deletePreset: (id: number) =>
    apiFetch<{ ok: boolean }>(`/api/presets/${id}`, { method: "DELETE" }),
  getCalibration: () => apiFetch<CalibrationConfig>("/api/calibration"),
  saveCalibration: (config: CalibrationConfig, markCalibrated: boolean) =>
    apiFetch<CalibrationConfig>("/api/calibration", {
      method: "PUT",
      body: JSON.stringify({ config, mark_calibrated: markCalibrated }),
    }),
  resetCalibration: () =>
    apiFetch<CalibrationConfig>("/api/calibration/reset", { method: "POST" }),
  runRepeatability: (body: {
    preset_id: number;
    runs: number;
    scenario_id?: string;
    custom_params?: SimulatedSheetParams;
  }) =>
    apiFetch<RepeatabilityResponse>("/api/repeatability/run", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  processGcode: (body: {
    gcode: string;
    origin_x_mm?: number;
    origin_y_mm?: number;
    skew_deg?: number;
    use_latest_measurement: boolean;
    verified_export_allowed?: boolean;
    confirmed_export?: boolean;
  }) =>
    apiFetch<GcodeProcessResult>("/api/gcode/process", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listHistory: (params?: { search?: string; status?: string; mode?: string }) => {
    const q = new URLSearchParams();
    if (params?.search) q.set("search", params.search);
    if (params?.status && params.status !== "ALL") q.set("status", params.status);
    if (params?.mode && params.mode !== "ALL") q.set("mode", params.mode);
    const qs = q.toString();
    return apiFetch<HistoryRun[]>(`/api/history${qs ? `?${qs}` : ""}`);
  },
  listErrors: () =>
    apiFetch<
      Array<{
        id: number;
        created_at: string;
        mode: string;
        stage: string;
        error_code: string;
        message: string;
      }>
    >("/api/errors"),
};
