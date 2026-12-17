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
} from "lucide-react";
import { MachineVisualizer } from "../components/MachineVisualizer";
import { ProgressStepper } from "../components/ProgressStepper";
import type {
  CalibrationConfig,
  HardwareStatus,
  JobPreset,
  MachineSnapshot,
  PointReadingStats,
  SimulatedSheetParams,
} from "../types/sheetiq";

interface DashboardPageProps {
  activeMode: "SIMULATION" | "LIVE_HARDWARE";
  snapshot: MachineSnapshot;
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
  onDisconnectHardware: () => Promise<void>;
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
  hardware,
  presets,
  scenarios,
  calibration,
  onSetMode,
  onRunSimulator,
  onScanHardware,
  onConnectHardware,
  onDisconnectHardware,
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
  const motorData = (lastTel.motors || lastTel.axes || {}) as Record<string, unknown>;
  const switchData = (lastTel.switches || {}) as Record<string, unknown>;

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
          <div className="kpi-grid">
            <div className="kpi-card accent-border">
              <div className="kpi-label">STM32 Connection</div>
              <div style={{ marginTop: 4 }}>
                <span className={`badge ${hardware?.connected ? "badge-pass" : "badge-fail"}`} style={{ fontSize: 16, padding: "6px 12px" }}>
                  {hardware?.connected ? "CONNECTED" : "DISCONNECTED"}
                </span>
              </div>
              <div className="kpi-sub mono">{hardware?.port || "No USB-CDC COM port"}</div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">USB Interface</div>
              <div className="kpi-value mono" style={{ fontSize: 17 }}>
                {hardware?.connected
                  ? "USB-CDC"
                  : hardware?.dfu_detected
                  ? "USB DFU (0483:DF11)"
                  : "NONE"}
              </div>
              <div className="kpi-sub">
                {hardware?.dfu_serial ? `SN: ${hardware.dfu_serial}` : "115200 baud JSON"}
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">Firmware Info</div>
              <div className="kpi-value mono" style={{ fontSize: 16 }}>
                {String(hardware?.firmware_info?.device || "Unavailable")}
              </div>
              <div className="kpi-sub mono">
                {hardware?.firmware_info?.firmware_version
                  ? `v${String(hardware.firmware_info.firmware_version)} • ${String(hardware.firmware_info.board || "STM32C5")}`
                  : "Flash STM32CubeC5 USB-CDC firmware"}
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">Motor Positions (Steps)</div>
              <div className="kpi-value mono" style={{ fontSize: 15 }}>
                A:{String(motorData.A ?? "--")} B:{String(motorData.B ?? "--")} L:{String(motorData.L ?? "--")} T:{String(motorData.T ?? "--")}
              </div>
              <div className="kpi-sub">Live STM32C5 step counters</div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">Switches (HOME / PROBE)</div>
              <div className="kpi-value mono" style={{ fontSize: 16 }}>
                {String(switchData.HOME ?? "--")} / {String(switchData.PROBE ?? "--")}
              </div>
              <div className="kpi-sub">Shared INPUT_PULLUP switch state</div>
            </div>

            <div className="kpi-card">
              <div className="kpi-label">Live Skew / Thickness</div>
              <div className="kpi-value mono" style={{ fontSize: 18 }}>
                {lastTel.skew_deg !== undefined ? `${Number(lastTel.skew_deg).toFixed(2)}°` : "--"} |{" "}
                {lastTel.thickness_mm !== undefined ? `${Number(lastTel.thickness_mm).toFixed(2)} mm` : "--"}
              </div>
              <div className="kpi-sub">Measured by physical STM32C5</div>
            </div>
          </div>

          <div className="grid-2">
            <div className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="card-header" style={{ marginBottom: 0 }}>
                <span className="card-title">
                  <Cpu size={15} color="#ff7a1a" />
                  USB Device Detection &amp; Connection
                </span>
              </div>

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <select
                  className="select mono"
                  style={{ flex: 1, minWidth: 180 }}
                  value={selectedPort}
                  onChange={(e) => setSelectedPort(e.target.value)}
                >
                  <option value="">Auto-detect STM32 COM port</option>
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
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={hwBusy || hardware?.is_cloud_hosted}
                    onClick={() => void handleHwAction(() => onConnectHardware(selectedPort || undefined))}
                  >
                    <Link2 size={14} />
                    Connect
                  </button>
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
                {(["PING", "STATUS", "HOME", "ZERO_BED", "MEASURE", "STOP"] as const).map((cmd) => (
                  <button
                    key={cmd}
                    type="button"
                    className={`btn ${cmd === "STOP" ? "btn-danger" : ""}`}
                    disabled={hwBusy}
                    onClick={() => void runHwCmd({ command: cmd })}
                  >
                    {cmd}
                  </button>
                ))}
              </div>

              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <select
                  className="select mono"
                  style={{ width: 95 }}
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
                  style={{ width: 120 }}
                  value={jogDirection}
                  onChange={(e) => setJogDirection(Number(e.target.value) as 1 | -1)}
                >
                  <option value={1}>+1 Forward</option>
                  <option value={-1}>-1 Reverse</option>
                </select>
                <input
                  className="input mono"
                  style={{ width: 95 }}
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
                    fontSize: 12,
                    wordBreak: "break-word",
                  }}
                >
                  {hwCmdMsg}
                </div>
              )}
            </div>

            <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div className="card-header" style={{ marginBottom: 0 }}>
                <span className="card-title">
                  <Terminal size={15} color="#ff7a1a" />
                  Live STM32C5 Serial Monitor (JSON)
                </span>
              </div>

              <div
                className="mono"
                style={{
                  minHeight: 190,
                  maxHeight: 260,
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
