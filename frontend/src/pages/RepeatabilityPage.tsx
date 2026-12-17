import React, { useState } from "react";
import { BarChart3, Play } from "lucide-react";
import { api } from "../api/client";
import type {
  JobPreset,
  RepeatabilityResponse,
  SimulatedSheetParams,
} from "../types/sheetiq";

interface RepeatabilityPageProps {
  presets: JobPreset[];
  scenarios: SimulatedSheetParams[];
  onCompleted?: () => void;
}

const MiniTrendChart: React.FC<{
  title: string;
  unit: string;
  values: number[];
  color: string;
}> = ({ title, unit, values, color }) => {
  const minV = Math.min(...values);
  const maxV = Math.max(...values);
  const span = Math.max(maxV - minV, 0.001);
  const W = 280;
  const H = 90;

  const pts = values
    .map((v, idx) => {
      const x = values.length === 1 ? W / 2 : 14 + (idx / (values.length - 1)) * (W - 28);
      const y = H - 14 - ((v - minV) / span) * (H - 28);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <div className="kpi-card">
      <div className="kpi-label">{title}</div>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: 95 }}>
        <rect x={0} y={0} width={W} height={H} rx={6} fill="#0a0e14" />
        <polyline fill="none" stroke={color} strokeWidth="2" points={pts} />
        {values.map((v, idx) => {
          const x = values.length === 1 ? W / 2 : 14 + (idx / (values.length - 1)) * (W - 28);
          const y = H - 14 - ((v - minV) / span) * (H - 28);
          return <circle key={idx} cx={x} cy={y} r={3} fill={color} />;
        })}
      </svg>
      <div className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
        Min: {minV.toFixed(4)} {unit} | Max: {maxV.toFixed(4)} {unit}
      </div>
    </div>
  );
};

export const RepeatabilityPage: React.FC<RepeatabilityPageProps> = ({
  presets,
  scenarios,
  onCompleted,
}) => {
  const [presetId, setPresetId] = useState(presets[0]?.id ?? 1);
  const [scenarioId, setScenarioId] = useState("skewed_acrylic_pass");
  const [runs, setRuns] = useState(10);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<RepeatabilityResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleRun = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await api.runRepeatability({
        preset_id: presets.some((p) => p.id === presetId) ? presetId : presets[0]?.id ?? 1,
        runs,
        scenario_id: scenarioId,
      });
      setResult(res);
      onCompleted?.();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to run repeatability test.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="card">
        <div className="card-header">
          <span className="card-title">
            <BarChart3 size={15} color="#f97316" />
            Repeatability Test Runner (Stored in SQLite)
          </span>
          <span className="badge badge-simulated">SIMULATED RUNS ONLY</span>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 12, alignItems: "end" }}>
          <div>
            <label className="field-label">Material Preset</label>
            <select
              className="select"
              value={presetId}
              onChange={(e) => setPresetId(Number(e.target.value))}
            >
              {presets.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="field-label">Simulated Sheet Scenario</label>
            <select
              className="select"
              value={scenarioId}
              onChange={(e) => setScenarioId(e.target.value)}
            >
              {scenarios.map((s) => (
                <option key={s.scenario_id} value={s.scenario_id}>
                  {s.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="field-label">Number of Runs (N)</label>
            <input
              className="input mono"
              type="number"
              min={2}
              max={50}
              value={runs}
              onChange={(e) => setRuns(Number(e.target.value))}
            />
          </div>
          <button type="button" className="btn btn-primary" disabled={loading} onClick={handleRun}>
            <Play size={15} />
            {loading ? "Running Batch..." : `Execute ${runs} Simulated Runs`}
          </button>
        </div>
        {errorMsg && <div style={{ color: "#fca5a5", marginTop: 10, fontSize: 13 }}>{errorMsg}</div>}
      </div>

      {result && (
        <>
          <div className="kpi-grid">
            {(
              [
                ["Skew Angle (deg)", result.stats.skew_deg],
                ["Thickness (mm)", result.stats.thickness_mm],
                ["Origin X (mm)", result.stats.origin_x_mm],
                ["Origin Y (mm)", result.stats.origin_y_mm],
              ] as const
            ).map(([title, st]) => (
              <div className="kpi-card" key={title}>
                <div className="kpi-label">{title}</div>
                <div className="kpi-value mono" style={{ fontSize: 22 }}>
                  μ = {st.mean.toFixed(4)}
                </div>
                <div className="kpi-sub mono">
                  σ={st.stdev.toFixed(4)} | Range={st.range.toFixed(4)}
                </div>
              </div>
            ))}
          </div>

          <div className="kpi-grid">
            <MiniTrendChart
              title="Skew Variation (SIMULATED)"
              unit="deg"
              values={result.runs.map((r) => r.skew_deg)}
              color="#f97316"
            />
            <MiniTrendChart
              title="Thickness Variation (SIMULATED)"
              unit="mm"
              values={result.runs.map((r) => r.thickness_mm)}
              color="#22c55e"
            />
            <MiniTrendChart
              title="Origin X Variation (SIMULATED)"
              unit="mm"
              values={result.runs.map((r) => r.origin_x_mm)}
              color="#38bdf8"
            />
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">
                Batch {result.batch_id} — Individual Runs ({result.mode})
              </span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Run #</th>
                    <th>Mode</th>
                    <th>Skew (deg)</th>
                    <th>Thickness (mm)</th>
                    <th>Origin X (mm)</th>
                    <th>Origin Y (mm)</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {result.runs.map((r) => (
                    <tr key={r.run_index}>
                      <td className="mono">{r.run_index}</td>
                      <td>
                        <span className="badge badge-simulated">{r.mode}</span>
                      </td>
                      <td className="mono">{r.skew_deg.toFixed(4)}</td>
                      <td className="mono">{r.thickness_mm.toFixed(4)}</td>
                      <td className="mono">{r.origin_x_mm.toFixed(4)}</td>
                      <td className="mono">{r.origin_y_mm.toFixed(4)}</td>
                      <td>
                        <span className={`badge ${r.status === "PASS" ? "badge-pass" : "badge-fail"}`}>
                          {r.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
};
