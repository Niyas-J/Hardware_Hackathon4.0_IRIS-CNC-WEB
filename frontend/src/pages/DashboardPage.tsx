import React, { useState } from "react";
import {
  Play,
  Sliders,
  CheckCircle2,
  AlertTriangle,
  Activity,
  Cpu,
  FlaskConical,
  Link2,
  Link2Off,
  RefreshCw,
  Terminal,
  Send,
  Zap,
} from "lucide-react";
import { MachineVisualizer } from "../components/MachineVisualizer";
import { ProgressStepper } from "../components/ProgressStepper";
import { isDirectoryPickerSupported, isWebSerialSupported } from "../utils/webSerial";
import type {
  CalibrationConfig,
  FirmwareActionResult,
  HardwareStatus,
  JobPreset,
  LiveHardwareState,
  MachineSnapshot,
  PointReadingStats,
  SimulatedSheetParams,
} from "../types/sheetiq";

interface DashboardPageProps {
  activeMode: "SIMULATION" | "LIVE_HARDWARE";
  snapshot: MachineSnapshot;
  liveState: LiveHardwareState | null;
  hardware: HardwareStatus | null;
  presets: JobPreset[];
  scenarios: SimulatedSheetParams[];
  calibration: CalibrationConfig | null;
  onSetMode: (mode: "SIMULATION" | "LIVE_HARDWARE", port?: string) => Promise<void>;
  onRunSimulator: (opts: {
    presetId: number;
    scenarioId?: string;
    customParams?: SimulatedSheetParams;
  }) => Promise<void>;
  onScanHardware: () => Promise<void>;
  onConnectHardware: (port?: string) => Promise<void>;
  onConnectWebSerial?: (showAllPorts?: boolean) => Promise<void>;
  onWebSerialRp2040Reset?: () => Promise<string>;
  onWebSerialFlashUf2?: () => Promise<string>;
  onDisconnectHardware: () => Promise<void>;
  onFlashDfuAndConnect?: (
    autoBuild?: boolean,
    target?: "auto" | "stm32c5" | "rp2040"
  ) => Promise<FirmwareActionResult>;
  onSendHardwareCommand: (payload: Record<string, unknown>) => Promise<Record<string, unknown>>;
}

const ReadingRow: React.FC<{ label: string; stats: PointReadingStats }> = ({
  label,
  stats,
}) => (
  <tr>
    <td style={{ fontWeight: 700 }}>{label}</td>
    <td className="mono">{stats.readings.map((r) => r.toFixed(3)).join("  |  ")}</td>
    <td className="mono" style={{ fontWeight: 700 }}>
      {stats.median.toFixed(3)} {stats.unit}
    </td>
    <td className="mono">{stats.spread.toFixed(3)} mm</td>
    <td>
      <span className={`badge ${stats.unstable ? "badge-fail" : "badge-pass"}`}>
        {stats.unstable ? "UNSTABLE" : "STABLE"}
      </span>
    </td>
  </tr>
);

export const DashboardPage: React.FC<DashboardPageProps> = ({
  activeMode,
  snapshot,
  liveState,
  hardware,
  presets,
  scenarios,
  calibration,
  onSetMode,
  onRunSimulator,
  onScanHardware,
  onConnectHardware,
  onConnectWebSerial,
  onWebSerialRp2040Reset,
  onWebSerialFlashUf2,
  onDisconnectHardware,
  onFlashDfuAndConnect,
  onSendHardwareCommand,
}) => {
  const [selectedPort, setSelectedPort] = useState("");
  const [hwBusy, setHwBusy] = useState(false);
  const [jogAxis, setJogAxis] = useState<"A" | "B" | "L" | "T">("A");
  const [jogSteps, setJogSteps] = useState(50);
  const [jogDirection, setJogDirection] = useState<1 | -1>(1);
  const [hwCmdMsg, setHwCmdMsg] = useState<string | null>(null);
  const [selectedPresetId, setSelectedPresetId] = useState<number>(presets[0]?.id ?? 1);
  const [selectedScenarioId, setSelectedScenarioId] = useState<string>("aligned_mdf_pass");
  const [useCustom, setUseCustom] = useState(false);
  const [custom, setCustom] = useState<SimulatedSheetParams>({
    scenario_id: "custom",
    label: "Custom Simulated Sheet",
    origin_x_mm: 28,
    origin_y_mm: 24,
    skew_deg: 1.2,
    thickness_mm: 3.0,
    sheet_width_mm: 200,
    sheet_height_mm: 150,
    noise_mm: 0.018,
  });
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const effectivePresetId =
    presets.some((p) => p.id === selectedPresetId) ? selectedPresetId : presets[0]?.id ?? 1;

  const meas = snapshot.measurement;
  const ver = snapshot.verification;

  const handleStart = async () => {
    setErrorMsg(null);
    try {
      await onRunSimulator({
        presetId: effectivePresetId,
        scenarioId: useCustom ? undefined : selectedScenarioId,
        customParams: useCustom ? custom : undefined,
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to start simulation.");
    }
  };

  const handleHwAction = async (fn: () => Promise<void>) => {
    setHwBusy(true);
    setHwCmdMsg(null);
    try {
      await fn();
    } catch (err) {
      setHwCmdMsg(err instanceof Error ? err.message : "Hardware operation failed.");
    } finally {
      setHwBusy(false);
    }
  };

  const runHwCmd = async (payload: Record<string, unknown>) => {
    setHwBusy(true);
    try {
      const resp = await onSendHardwareCommand(payload);
      setHwCmdMsg(JSON.stringify(resp));
    } catch (err) {
      setHwCmdMsg(err instanceof Error ? err.message : "Command failed.");
    } finally {
      setHwBusy(false);
    }
  };

  const lastTel = (hardware?.last_telemetry || {}) as Record<string, unknown>;
  const motorData = liveState?.motors ?? ((lastTel.motors || lastTel.axes || { A: 0, B: 0, L: 0, T: 0 }) as Record<string, number>);
  const motorSignals = liveState?.motor_signals ?? { A: "IDLE", B: "IDLE", L: "IDLE", T: "IDLE" };
  const switchData = liveState?.switches ?? ((lastTel.switches || {}) as Record<string, unknown>);
  const selectedPreset = presets.find((p) => p.id === effectivePresetId) ?? presets[0];

  const liveSnapshot: MachineSnapshot = {
    mode: "HARDWARE",
    data_source: "LIVE_HARDWARE",
    is_simulated: false,
    stage: liveState?.stage ?? (hardware?.connected ? "IDLE" : "IDLE"),
    stage_index: liveState?.stage_index ?? 0,
    total_stages: liveState?.total_stages ?? 7,
    progress_percent: liveState?.progress_percent ?? 0,
    running: Boolean(liveState?.running),
    emergency_stop_active: Boolean(liveState?.emergency_stop_active),
    status_message:
      liveState?.status_message ||
      hardware?.message ||
      "Connect STM32C5 USB-CDC port to enable live telemetry.",
    error_code: hardware?.error_code ?? null,
    active_scenario: {
      scenario_id: "live_hardware",
      label: selectedPreset?.name ?? "Physical Sheet",
      origin_x_mm: liveState?.origin_x_mm ?? 26,
      origin_y_mm: liveState?.origin_y_mm ?? 22,
      skew_deg: liveState?.skew_deg ?? 0,
      thickness_mm: liveState?.thickness_mm ?? selectedPreset?.expected_thickness_mm ?? 3.0,
      sheet_width_mm: selectedPreset?.workpiece_width_mm ?? 200,
      sheet_height_mm: selectedPreset?.workpiece_height_mm ?? 150,
      noise_mm: 0,
    },
    active_preset_id: effectivePresetId,
    active_preset_name: selectedPreset?.name ?? liveState?.active_preset_name ?? "MDF 3mm Standard",
    probes: liveState?.probes ?? {
      A_y_mm: 0,
      B_y_mm: 0,
      L_x_mm: 0,
      T_z_mm: 25,
      active_axis: liveState?.active_axis ?? null,
    },
    measurement: liveState?.measurement ?? null,
    verification: liveState?.verification ?? null,
    last_run_id: liveState?.last_run_id ?? null,
    updated_at: liveState?.timestamp ?? new Date().toISOString(),
    safety_notice: snapshot.safety_notice,
  };

  const liveMeas = liveSnapshot.measurement;
  const liveVer = liveSnapshot.verification;
  const homeState = String(switchData.HOME ?? "UNKNOWN").toUpperCase();
  const probeState = String(switchData.PROBE ?? "UNKNOWN").toUpperCase();

  const isRp2040Active =
    hardware?.detected_controller === "GLYPH-RP2040" || Boolean(hardware?.rp2040_uf2_detected);

  const MOTOR_META: Array<{ axis: "A" | "B" | "L" | "T"; role: string; pins: string; stepsPerMm: number }> =
    isRp2040Active
      ? [
          { axis: "A", role: "Bottom-Left", pins: "GP29/28/27/26", stepsPerMm: calibration?.steps_per_mm.A ?? 65.36 },
          { axis: "B", role: "Bottom-Right", pins: "GP25/24/0/1", stepsPerMm: calibration?.steps_per_mm.B ?? 65.36 },
          { axis: "L", role: "Left Edge", pins: "GP2/3/8/5", stepsPerMm: calibration?.steps_per_mm.L ?? 65.36 },
          { axis: "T", role: "Thickness", pins: "GP6/7/4/21", stepsPerMm: calibration?.steps_per_mm.T ?? 65.36 },
        ]
      : [
          { axis: "A", role: "Bottom-Left", pins: "PA0-PA3", stepsPerMm: calibration?.steps_per_mm.A ?? 65.36 },
          { axis: "B", role: "Bottom-Right", pins: "PA4-PB0", stepsPerMm: calibration?.steps_per_mm.B ?? 65.36 },
          { axis: "L", role: "Left Edge", pins: "PB15/5/6/PA15", stepsPerMm: calibration?.steps_per_mm.L ?? 65.36 },
          { axis: "T", role: "Thickness", pins: "SCK/MO/MI/SCL", stepsPerMm: calibration?.steps_per_mm.T ?? 65.36 },
        ];

  return (
    <>
      {/* Clear Separation: SIMULATION vs LIVE HARDWARE Mode */}
      <div
        className="card"
        style={{
          padding: "12px 18px",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          {activeMode === "SIMULATION" ? (
            <span className="badge badge-simulated">
              <FlaskConical size={13} />
              SIMULATION MODE
            </span>
          ) : (
            <span className={`badge ${hardware?.connected ? "badge-pass" : "badge-fail"}`}>
              <Cpu size={13} />
              LIVE HARDWARE • {hardware?.connected ? "CONNECTED" : "DISCONNECTED"}
            </span>
          )}
          <span style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
            {activeMode === "SIMULATION"
              ? 'data_source: "SIMULATION" — Virtual STM32 controller active; physical serial disabled.'
              : hardware?.connected
              ? `data_source: "LIVE_HARDWARE" — ${hardware.port} @ ${hardware.baud} baud.`
              : hardware?.message || "Connect STM32C5 USB-CDC port to enable live telemetry."}
          </span>
        </div>

        <div className="segmented" style={{ width: 290 }}>
          <button
            type="button"
            className={`segmented-item ${activeMode === "SIMULATION" ? "active" : ""}`}
            onClick={() => void handleHwAction(() => onSetMode("SIMULATION"))}
          >
            Simulation
          </button>
          <button
            type="button"
            className={`segmented-item ${activeMode === "LIVE_HARDWARE" ? "active" : ""}`}
            onClick={() => void handleHwAction(() => onSetMode("LIVE_HARDWARE", selectedPort || undefined))}
          >
            Live Hardware
          </button>
        </div>
      </div>

      {activeMode === "LIVE_HARDWARE" ? (
        <>
          {/* 6 Live Measurement & Connection Output Cards */}
          <div className="kpi-grid">
            <div className="kpi-card accent-border">
              <div className="kpi-label">Skew Angle (Live)</div>
              <div className="kpi-value mono">
                {liveState?.skew_deg !== null && liveState?.skew_deg !== undefined
                  ? `${liveState.skew_deg >= 0 ? "+" : ""}${liveState.skew_deg.toFixed(3)}°`
                  : "--"}
              </div>
              <div className="kpi-sub">
                {liveState?.skew_deg !== null && liveState?.skew_deg !== undefined
                  ? liveState.skew_deg >= 0
                    ? "Anticlockwise (+) rotation"
                    : "Clockwise (-) rotation"
                  : "Awaiting physical MEASURE"}
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">Origin X (Live)</div>
              <div className="kpi-value mono">
                {liveState?.origin_x_mm !== null && liveState?.origin_x_mm !== undefined
                  ? `${liveState.origin_x_mm.toFixed(2)} mm`
                  : "--"}
              </div>
              <div className="kpi-sub">Calculated physical corner_x</div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">Origin Y (Live)</div>
              <div className="kpi-value mono">
                {liveState?.origin_y_mm !== null && liveState?.origin_y_mm !== undefined
                  ? `${liveState.origin_y_mm.toFixed(2)} mm`
                  : "--"}
              </div>
              <div className="kpi-sub">Calculated physical corner_y</div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">Thickness (Live)</div>
              <div className="kpi-value mono">
                {liveState?.thickness_mm !== null && liveState?.thickness_mm !== undefined
                  ? `${liveState.thickness_mm.toFixed(3)} mm`
                  : "--"}
              </div>
              <div className="kpi-sub">Axis T calibrated median</div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">Material Verification</div>
              <div style={{ marginTop: 4 }}>
                {liveVer ? (
                  <span
                    className={`badge ${liveVer.passed ? "badge-pass" : "badge-fail"}`}
                    style={{ fontSize: 18, padding: "6px 14px" }}
                  >
                    {liveVer.status}
                  </span>
                ) : (
                  <span className="kpi-value mono" style={{ fontSize: 20, color: "var(--text-muted)" }}>
                    PENDING
                  </span>
                )}
              </div>
              <div className="kpi-sub" style={{ marginTop: 4 }}>
                {liveVer ? liveVer.summary : `Preset: ${selectedPreset?.name ?? "Default"}`}
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">Controller Hardware Link</div>
              <div style={{ marginTop: 4 }}>
                <span
                  className={`badge ${hardware?.connected ? "badge-pass" : "badge-fail"}`}
                  style={{ fontSize: 15, padding: "5px 11px" }}
                >
                  {hardware?.connected ? "CONNECTED" : "DISCONNECTED"}
                </span>
              </div>
              <div className="kpi-sub mono">
                {hardware?.connected
                  ? `${hardware.port} • ${String(hardware?.firmware_info?.board || hardware?.detected_controller || "GLYPH")}`
                  : hardware?.rp2040_uf2_detected
                  ? `RP2040 UF2 (${hardware.rp2040_uf2_drive ?? "RPI-RP2"})`
                  : hardware?.dfu_detected
                  ? `STM32 DFU 0483:DF11 (${hardware.dfu_serial || "Bootloader"})`
                  : "No USB-CDC COM port"}
              </div>
            </div>
          </div>

          {/* Live 7-Stage Progress Bar */}
          <ProgressStepper snapshot={liveSnapshot} />

          {/* Main Split: Live Machine Bed Visualizer + Switch/Motor Signals & Controls */}
          <div className="grid-2">
            <MachineVisualizer
              snapshot={liveSnapshot}
              calibration={calibration}
              liveState={liveState}
            />

            <div className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="card-header" style={{ marginBottom: 0 }}>
                <span className="card-title">
                  <Cpu size={15} color="#ff7a1a" />
                  Live Switch, Motor Signal &amp; USB Control
                </span>
                <span className={`badge ${hardware?.connected ? "badge-hw-on" : "badge-fail"}`}>
                  {hardware?.connected
                    ? `${hardware.detected_controller || "ONLINE"}`
                    : hardware?.rp2040_uf2_detected
                    ? "RP2040 UF2"
                    : hardware?.dfu_detected
                    ? "STM32 DFU"
                    : "OFFLINE"}
                </span>
              </div>

              {/* Switch Detection Panel */}
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                <div
                  style={{
                    padding: "10px 12px",
                    borderRadius: 10,
                    background:
                      homeState === "PRESSED"
                        ? "rgba(255, 69, 58, 0.14)"
                        : homeState === "RELEASED"
                        ? "rgba(48, 209, 88, 0.09)"
                        : "var(--bg-inset)",
                    border: `1px solid ${
                      homeState === "PRESSED"
                        ? "rgba(255, 69, 58, 0.55)"
                        : homeState === "RELEASED"
                        ? "rgba(48, 209, 88, 0.35)"
                        : "var(--border-hairline)"
                    }`,
                  }}
                >
                  <div className="kpi-label" style={{ fontSize: 10.5 }}>
                    HOME SWITCH ({isRp2040Active ? "GP20 / SDA" : "SDA"} • A/B/L)
                  </div>
                  <div
                    className="mono"
                    style={{
                      fontSize: 14,
                      fontWeight: 700,
                      marginTop: 2,
                      color:
                        homeState === "PRESSED"
                          ? "#ff6961"
                          : homeState === "RELEASED"
                          ? "#4ade80"
                          : "var(--text-muted)",
                    }}
                  >
                    {homeState}
                    {liveState?.triggered_axis && homeState === "PRESSED"
                      ? ` (${liveState.triggered_axis})`
                      : ""}
                  </div>
                </div>

                <div
                  style={{
                    padding: "10px 12px",
                    borderRadius: 10,
                    background:
                      probeState === "PRESSED"
                        ? "rgba(255, 122, 26, 0.16)"
                        : probeState === "RELEASED"
                        ? "rgba(48, 209, 88, 0.09)"
                        : "var(--bg-inset)",
                    border: `1px solid ${
                      probeState === "PRESSED"
                        ? "rgba(255, 122, 26, 0.6)"
                        : probeState === "RELEASED"
                        ? "rgba(48, 209, 88, 0.35)"
                        : "var(--border-hairline)"
                    }`,
                  }}
                >
                  <div className="kpi-label" style={{ fontSize: 10.5 }}>
                    PROBE SWITCH ({isRp2040Active ? "GP13 / RX" : "RX"} • A/B/L/T)
                  </div>
                  <div
                    className="mono"
                    style={{
                      fontSize: 14,
                      fontWeight: 700,
                      marginTop: 2,
                      color:
                        probeState === "PRESSED"
                          ? "#ff9f5a"
                          : probeState === "RELEASED"
                          ? "#4ade80"
                          : "var(--text-muted)",
                    }}
                  >
                    {probeState}
                    {liveState?.triggered_axis && probeState === "PRESSED"
                      ? ` (${liveState.triggered_axis})`
                      : ""}
                  </div>
                </div>
              </div>

              {/* 4-Axis Motor Signal Strip */}
              <div style={{ display: "grid", gridTemplateColumns: "repeat(4, minmax(0, 1fr))", gap: 6 }}>
                {MOTOR_META.map(({ axis, role, pins, stepsPerMm }) => {
                  const steps = Number(motorData[axis] ?? 0);
                  const mmVal = steps / (stepsPerMm || 65.36);
                  const sig = String(motorSignals[axis] ?? "IDLE").toUpperCase();
                  const isActive = sig === "ACTIVE" || sig.includes("HIT");
                  return (
                    <div
                      key={axis}
                      style={{
                        padding: "8px 9px",
                        borderRadius: 9,
                        background: isActive ? "rgba(255, 122, 26, 0.14)" : "var(--bg-inset)",
                        border: `1px solid ${
                          isActive ? "rgba(255, 122, 26, 0.55)" : "var(--border-hairline)"
                        }`,
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                        <strong className="mono" style={{ fontSize: 12.5 }}>
                          Motor {axis}
                        </strong>
                        <span
                          className="mono"
                          style={{
                            fontSize: 10,
                            fontWeight: 700,
                            color: isActive ? "#ff9f5a" : sig === "HOMED" ? "#4ade80" : "var(--text-muted)",
                          }}
                        >
                          {sig}
                        </span>
                      </div>
                      <div className="mono" style={{ fontSize: 12, marginTop: 3 }}>
                        {steps} st ({mmVal.toFixed(1)}mm)
                      </div>
                      <div className="mono" style={{ fontSize: 9.5, color: "var(--text-muted)", marginTop: 1 }}>
                        {role} • {pins}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Preset Selection for Physical Verification */}
              <div>
                <label className="field-label">Target Material Preset (for Live Verification)</label>
                <select
                  className="select"
                  value={effectivePresetId}
                  onChange={(e) => setSelectedPresetId(Number(e.target.value))}
                >
                  {presets.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} — {p.expected_thickness_mm.toFixed(2)} ± {p.thickness_tolerance_mm.toFixed(2)} mm | Max Skew ±{p.max_skew_deg}°
                    </option>
                  ))}
                </select>
              </div>

              {/* USB Port Controls */}
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <select
                  className="select mono"
                  style={{ flex: 1, minWidth: 160 }}
                  value={selectedPort}
                  onChange={(e) => setSelectedPort(e.target.value)}
                >
                  <option value="">Auto-detect Controller COM port</option>
                  {(hardware?.available_ports || []).map((p) => (
                    <option key={p.device} value={p.device}>
                      {p.device} — {p.description}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="btn"
                  disabled={hwBusy}
                  onClick={() => void handleHwAction(onScanHardware)}
                >
                  <RefreshCw size={14} />
                  Scan USB
                </button>
                {!hardware?.connected ? (
                  <>
                    {(hardware?.dfu_detected || hardware?.rp2040_uf2_detected) && onFlashDfuAndConnect && (
                      <button
                        type="button"
                        className="btn"
                        style={{ borderColor: "rgba(255,122,26,0.55)", color: "#ff9f5a" }}
                        disabled={hwBusy || hardware?.is_cloud_hosted}
                        onClick={() =>
                          void handleHwAction(async () => {
                            const res = await onFlashDfuAndConnect(false, "auto");
                            setHwCmdMsg(res.message);
                          })
                        }
                      >
                        <Zap size={14} />
                        {hardware?.rp2040_uf2_detected ? "Flash UF2 & Connect" : "Flash DFU & Connect"}
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={hwBusy || (Boolean(hardware?.is_cloud_hosted) && !isWebSerialSupported())}
                      onClick={() =>
                        void handleHwAction(async () => {
                          if (hardware?.is_cloud_hosted && onConnectWebSerial) {
                            setHwCmdMsg("Select STM32C5 (0483) or GLYPH-RP2040 (2E8A) in browser USB prompt...");
                            await onConnectWebSerial(false);
                            return;
                          }
                          if (hardware?.rp2040_uf2_detected) {
                            setHwCmdMsg(
                              "RP2040 UF2 detected — flashing iris_iq_rp2040.ino.uf2 and connecting USB-CDC..."
                            );
                          } else if (hardware?.dfu_detected) {
                            setHwCmdMsg(
                              "DFU detected — flashing IRIS-Q.bin (0x08000000), starting, and connecting USB-CDC..."
                            );
                          }
                          await onConnectHardware(selectedPort || undefined);
                        })
                      }
                    >
                      <Link2 size={14} />
                      {hwBusy
                        ? "Connecting..."
                        : hardware?.is_cloud_hosted
                        ? "Connect Web Serial"
                        : hardware?.rp2040_uf2_detected || hardware?.dfu_detected
                        ? "Auto-Flash & Connect"
                        : "Connect"}
                    </button>
                    {hardware?.is_cloud_hosted && onWebSerialFlashUf2 && isDirectoryPickerSupported() && (
                      <button
                        type="button"
                        className="btn"
                        style={{ borderColor: "rgba(255,122,26,0.55)", color: "#ff9f5a" }}
                        disabled={hwBusy}
                        onClick={() =>
                          void handleHwAction(async () => {
                            setHwCmdMsg(await onWebSerialFlashUf2());
                          })
                        }
                      >
                        <Zap size={14} />
                        Flash UF2 (Browser)
                      </button>
                    )}
                    {hardware?.is_cloud_hosted && onWebSerialRp2040Reset && isWebSerialSupported() && (
                      <button
                        type="button"
                        className="btn"
                        disabled={hwBusy}
                        onClick={() =>
                          void handleHwAction(async () => {
                            setHwCmdMsg(await onWebSerialRp2040Reset());
                          })
                        }
                      >
                        1200bps UF2 Reset
                      </button>
                    )}
                  </>
                ) : (
                  <button
                    type="button"
                    className="btn btn-danger"
                    disabled={hwBusy}
                    onClick={() => void handleHwAction(onDisconnectHardware)}
                  >
                    <Link2Off size={14} />
                    Disconnect
                  </button>
                )}
              </div>

              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {(["PING", "STATUS", "INFO", "HOME", "ZERO_BED", "MEASURE", "STOP", "CLEAR_STOP"] as const).map((cmd) => (
                  <button
                    key={cmd}
                    type="button"
                    className={`btn ${cmd === "STOP" ? "btn-danger" : cmd === "MEASURE" ? "btn-primary" : ""}`}
                    disabled={hwBusy}
                    onClick={() =>
                      void runHwCmd(
                        cmd === "MEASURE"
                          ? { command: cmd, preset_id: effectivePresetId }
                          : { command: cmd }
                      )
                    }
                  >
                    {cmd}
                  </button>
                ))}
              </div>

              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <select
                  className="select mono"
                  style={{ width: 92 }}
                  value={jogAxis}
                  onChange={(e) => setJogAxis(e.target.value as "A" | "B" | "L" | "T")}
                >
                  <option value="A">Axis A</option>
                  <option value="B">Axis B</option>
                  <option value="L">Axis L</option>
                  <option value="T">Axis T</option>
                </select>
                <select
                  className="select mono"
                  style={{ width: 118 }}
                  value={jogDirection}
                  onChange={(e) => setJogDirection(Number(e.target.value) as 1 | -1)}
                >
                  <option value={1}>+1 Forward</option>
                  <option value={-1}>-1 Reverse</option>
                </select>
                <input
                  className="input mono"
                  style={{ width: 85 }}
                  type="number"
                  min={1}
                  value={jogSteps}
                  onChange={(e) => setJogSteps(Math.max(1, Number(e.target.value)))}
                />
                <button
                  type="button"
                  className="btn"
                  disabled={hwBusy}
                  onClick={() =>
                    void runHwCmd({
                      command: "JOG",
                      axis: jogAxis,
                      steps: jogSteps,
                      direction: jogDirection,
                    })
                  }
                >
                  <Send size={13} />
                  JOG
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={hwBusy}
                  onClick={() => void runHwCmd({ command: "HOME", axis: jogAxis })}
                >
                  Home {jogAxis}
                </button>
              </div>

              {hwCmdMsg && (
                <div
                  className="mono"
                  style={{
                    padding: 10,
                    borderRadius: 10,
                    background: "var(--bg-inset)",
                    border: "1px solid var(--border-hairline)",
                    fontSize: 11.5,
                    wordBreak: "break-word",
                  }}
                >
                  {hwCmdMsg}
                </div>
              )}

              {liveVer && (
                <div
                  style={{
                    padding: 10,
                    borderRadius: 8,
                    background: liveVer.passed ? "rgba(34,197,94,0.08)" : "rgba(239,68,68,0.1)",
                    border: `1px solid ${liveVer.passed ? "rgba(34,197,94,0.4)" : "rgba(239,68,68,0.45)"}`,
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 700 }}>
                    {liveVer.passed ? (
                      <CheckCircle2 size={16} color="#4ade80" />
                    ) : (
                      <AlertTriangle size={16} color="#f87171" />
                    )}
                    <span>{liveVer.passed ? "PHYSICAL VERIFICATION PASSED" : "PHYSICAL VERIFICATION FAILED"}</span>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 4 }}>
                    {liveVer.summary}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Live Raw Measurement Output & 3-Reading Diagnostics */}
          {liveMeas && (
            <div className="card">
              <div className="card-header">
                <span className="card-title">
                  <Activity size={15} color="#f97316" />
                  Live Physical Measurement Output &amp; 3-Reading Diagnostics
                </span>
                <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                  XA={liveMeas.XA_mm}mm | XB={liveMeas.XB_mm}mm | YL={liveMeas.YL_mm}mm | m={liveMeas.slope_m.toFixed(6)}
                </span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Axis / Point</th>
                      <th>3 Individual Readings</th>
                      <th>Median Used</th>
                      <th>Spread (Max - Min)</th>
                      <th>Stability</th>
                    </tr>
                  </thead>
                  <tbody>
                    <ReadingRow label="Probe A (yA)" stats={liveMeas.yA_stats} />
                    <ReadingRow label="Probe B (yB)" stats={liveMeas.yB_stats} />
                    <ReadingRow label="Probe L (xL)" stats={liveMeas.xL_stats} />
                    <ReadingRow label="Probe T (Thickness)" stats={liveMeas.thickness_stats} />
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Live Serial Monitor */}
          <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div className="card-header" style={{ marginBottom: 0 }}>
              <span className="card-title">
                <Terminal size={15} color="#ff7a1a" />
                Live STM32C5 Serial Monitor (JSON • Auto-polling STATUS when connected)
              </span>
              <span className="mono" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                {hardware?.firmware_info?.device
                  ? `${String(hardware.firmware_info.device)} v${String(hardware.firmware_info.firmware_version ?? "?")}`
                  : "No live serial frames yet"}
              </span>
            </div>

            <div
              className="mono"
              style={{
                minHeight: 130,
                maxHeight: 220,
                overflowY: "auto",
                padding: 12,
                borderRadius: 12,
                background: "#070709",
                border: "1px solid var(--border-hairline)",
                fontSize: 11.5,
                display: "flex",
                flexDirection: "column",
                gap: 5,
              }}
            >
              {hardware?.recent_telemetry && hardware.recent_telemetry.length > 0 ? (
                hardware.recent_telemetry.map((entry, idx) => (
                  <div
                    key={idx}
                    style={{
                      color:
                        entry.direction === "TX"
                          ? "#ff9f5a"
                          : entry.direction === "EVENT"
                          ? "#ff6961"
                          : "#4ade80",
                    }}
                  >
                    [{entry.direction}] {entry.raw}
                  </div>
                ))
              ) : (
                <div style={{ color: "var(--text-muted)" }}>
                  No live STM32C5 JSON telemetry received yet.
                </div>
              )}
            </div>
          </div>
        </>
      ) : (
        <>
      {/* 6 Large Measurement Cards */}
      <div className="kpi-grid">
        <div className="kpi-card accent-border">
          <div className="kpi-label">Skew Angle</div>
          <div className="kpi-value mono">
            {meas ? `${meas.skew_deg >= 0 ? "+" : ""}${meas.skew_deg.toFixed(3)}°` : "--"}
          </div>
          <div className="kpi-sub">
            {meas
              ? meas.skew_deg >= 0
                ? "Anticlockwise (+) rotation"
                : "Clockwise (-) rotation"
              : "Awaiting probing run"}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Workpiece Origin X</div>
          <div className="kpi-value mono">
            {meas ? `${meas.origin_x_mm.toFixed(2)} mm` : "--"}
          </div>
          <div className="kpi-sub">Calculated corner_x intersection</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Workpiece Origin Y</div>
          <div className="kpi-value mono">
            {meas ? `${meas.origin_y_mm.toFixed(2)} mm` : "--"}
          </div>
          <div className="kpi-sub">Calculated corner_y intersection</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Measured Thickness</div>
          <div className="kpi-value mono">
            {meas ? `${meas.thickness_mm.toFixed(3)} mm` : "--"}
          </div>
          <div className="kpi-sub">Axis T median of 3 touches</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Material Verification</div>
          <div style={{ marginTop: 4 }}>
            {ver ? (
              <span
                className={`badge ${ver.passed ? "badge-pass" : "badge-fail"}`}
                style={{ fontSize: 18, padding: "6px 14px" }}
              >
                {ver.status}
              </span>
            ) : (
              <span className="kpi-value mono" style={{ fontSize: 22, color: "var(--text-muted)" }}>
                PENDING
              </span>
            )}
          </div>
          <div className="kpi-sub" style={{ marginTop: 4 }}>
            {ver
              ? ver.passed
                ? "Safe to generate corrected G-code"
                : "Export blocked — inspect reasons below"
              : `Preset: ${snapshot.active_preset_name}`}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">System Status</div>
          <div className="kpi-value mono" style={{ fontSize: 20 }}>
            {snapshot.stage}
          </div>
          <div className="kpi-sub">
            {snapshot.is_simulated ? "SIMULATED MODE (Offline)" : "HARDWARE"}
          </div>
        </div>
      </div>

      {/* 7-Stage Progress Bar */}
      <ProgressStepper snapshot={snapshot} />

      {/* Main Split: Machine Bed Visualizer + Simulator Controls */}
      <div className="grid-2">
        <MachineVisualizer snapshot={snapshot} calibration={calibration} />

        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="card-header" style={{ marginBottom: 0 }}>
            <span className="card-title">
              <Sliders size={15} color="#f97316" />
              Simulator &amp; Job Verification Runner
            </span>
            <span className="badge badge-simulated">SIMULATED</span>
          </div>

          <div>
            <label className="field-label">Target Material Preset</label>
            <select
              className="select"
              value={effectivePresetId}
              onChange={(e) => setSelectedPresetId(Number(e.target.value))}
            >
              {presets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} — {p.expected_thickness_mm.toFixed(2)} ± {p.thickness_tolerance_mm.toFixed(2)} mm | Max Skew ±{p.max_skew_deg}°
                </option>
              ))}
            </select>
          </div>

          <div className="segmented">
            <button
              type="button"
              className={`segmented-item ${!useCustom ? "active" : ""}`}
              onClick={() => setUseCustom(false)}
            >
              Preset Scenarios
            </button>
            <button
              type="button"
              className={`segmented-item ${useCustom ? "active" : ""}`}
              onClick={() => setUseCustom(true)}
            >
              Custom Sheet
            </button>
          </div>

          {!useCustom ? (
            <div>
              <label className="field-label">Simulated Sheet Scenario</label>
              <select
                className="select"
                value={selectedScenarioId}
                onChange={(e) => setSelectedScenarioId(e.target.value)}
              >
                {scenarios.map((s) => (
                  <option key={s.scenario_id} value={s.scenario_id}>
                    {s.label}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div>
                <label className="field-label">Origin X (mm)</label>
                <input
                  className="input mono"
                  type="number"
                  step="0.5"
                  value={custom.origin_x_mm}
                  onChange={(e) => setCustom({ ...custom, origin_x_mm: Number(e.target.value) })}
                />
              </div>
              <div>
                <label className="field-label">Origin Y (mm)</label>
                <input
                  className="input mono"
                  type="number"
                  step="0.5"
                  value={custom.origin_y_mm}
                  onChange={(e) => setCustom({ ...custom, origin_y_mm: Number(e.target.value) })}
                />
              </div>
              <div>
                <label className="field-label">Skew Angle (deg)</label>
                <input
                  className="input mono"
                  type="number"
                  step="0.1"
                  value={custom.skew_deg}
                  onChange={(e) => setCustom({ ...custom, skew_deg: Number(e.target.value) })}
                />
              </div>
              <div>
                <label className="field-label">Thickness (mm)</label>
                <input
                  className="input mono"
                  type="number"
                  step="0.05"
                  value={custom.thickness_mm}
                  onChange={(e) => setCustom({ ...custom, thickness_mm: Number(e.target.value) })}
                />
              </div>
              <div>
                <label className="field-label">Probe Noise (mm)</label>
                <input
                  className="input mono"
                  type="number"
                  step="0.01"
                  value={custom.noise_mm}
                  onChange={(e) => setCustom({ ...custom, noise_mm: Number(e.target.value) })}
                />
              </div>
              <div>
                <label className="field-label">Sheet Size W×H (mm)</label>
                <div className="mono" style={{ padding: "8px 0", fontSize: 13 }}>
                  {custom.sheet_width_mm} × {custom.sheet_height_mm} mm
                </div>
              </div>
            </div>
          )}

          {errorMsg && (
            <div
              style={{
                padding: 10,
                borderRadius: 7,
                background: "var(--fail-dim)",
                border: "1px solid rgba(239,68,68,0.45)",
                color: "#fecaca",
                fontSize: 13,
              }}
            >
              {errorMsg}
            </div>
          )}

          <button
            type="button"
            className="btn btn-primary"
            disabled={snapshot.running || snapshot.emergency_stop_active}
            onClick={handleStart}
            style={{ padding: "12px 16px", fontSize: 14 }}
          >
            <Play size={16} />
            {snapshot.running ? "Probing Sequence Running..." : "Start Simulated Probing Cycle"}
          </button>

          {ver && (
            <div
              style={{
                padding: 12,
                borderRadius: 8,
                background: ver.passed ? "rgba(34,197,94,0.08)" : "rgba(239,68,68,0.1)",
                border: `1px solid ${ver.passed ? "rgba(34,197,94,0.4)" : "rgba(239,68,68,0.45)"}`,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 8, fontWeight: 700, marginBottom: 6 }}>
                {ver.passed ? (
                  <CheckCircle2 size={17} color="#4ade80" />
                ) : (
                  <AlertTriangle size={17} color="#f87171" />
                )}
                <span>{ver.passed ? "VERIFICATION PASSED" : "VERIFICATION FAILED — EXPORT BLOCKED"}</span>
              </div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.5 }}>
                {ver.summary}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 3-Reading Repeatability & Verification Breakdown */}
      {meas && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">
              <Activity size={15} color="#f97316" />
              Raw 3-Reading Probe Telemetry &amp; Spread Diagnostics (Unfiltered)
            </span>
            <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
              XA={meas.XA_mm}mm | XB={meas.XB_mm}mm | YL={meas.YL_mm}mm | m={meas.slope_m.toFixed(6)}
            </span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Axis / Point</th>
                  <th>3 Individual Readings</th>
                  <th>Median Used</th>
                  <th>Spread (Max - Min)</th>
                  <th>Stability</th>
                </tr>
              </thead>
              <tbody>
                <ReadingRow label="Probe A (yA)" stats={meas.yA_stats} />
                <ReadingRow label="Probe B (yB)" stats={meas.yB_stats} />
                <ReadingRow label="Probe L (xL)" stats={meas.xL_stats} />
                <ReadingRow label="Probe T (Thickness)" stats={meas.thickness_stats} />
              </tbody>
            </table>
          </div>
        </div>
      )}
        </>
      )}
    </>
  );
};
