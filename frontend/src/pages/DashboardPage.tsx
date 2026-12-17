import React, { useState } from "react";
import { Play, Sliders, CheckCircle2, AlertTriangle, Activity } from "lucide-react";
import { MachineVisualizer } from "../components/MachineVisualizer";
import { ProgressStepper } from "../components/ProgressStepper";
import type {
  CalibrationConfig,
  JobPreset,
  MachineSnapshot,
  PointReadingStats,
  SimulatedSheetParams,
} from "../types/sheetiq";

interface DashboardPageProps {
  snapshot: MachineSnapshot;
  presets: JobPreset[];
  scenarios: SimulatedSheetParams[];
  calibration: CalibrationConfig | null;
  onRunSimulator: (opts: {
    presetId: number;
    scenarioId?: string;
    customParams?: SimulatedSheetParams;
  }) => Promise<void>;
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
  snapshot,
  presets,
  scenarios,
  calibration,
  onRunSimulator,
}) => {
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

  return (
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

          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className={`btn ${!useCustom ? "btn-primary" : ""}`}
              style={{ flex: 1 }}
              onClick={() => setUseCustom(false)}
            >
              Preset Scenarios
            </button>
            <button
              type="button"
              className={`btn ${useCustom ? "btn-primary" : ""}`}
              style={{ flex: 1 }}
              onClick={() => setUseCustom(true)}
            >
              Custom Simulated Sheet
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
  );
};
