import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, Code2, Download, Upload } from "lucide-react";
import { api } from "../api/client";
import type { GcodeProcessResult, MachineSnapshot, PreviewSegment } from "../types/sheetiq";

const SAMPLE_GCODE = `; SHEETIQ Sample Test Bracket (200x150mm sheet)
G21 (Millimetres)
G90 (Absolute positioning)
G17 (XY Plane)
G0 X10 Y10
M3 S800 (Laser/spindle enable)
G1 X130 Y10 F900
G1 X130 Y70
G3 X110 Y90 I-20 J0 (Rounded corner arc)
G1 X10 Y90
G1 X10 Y10
G0 X50 Y50
G2 X90 Y50 I20 J0 (Internal semicircular cutout)
G2 X50 Y50 I-20 J0
M5
M30`;

interface GcodePageProps {
  snapshot: MachineSnapshot;
}

export const GcodePage: React.FC<GcodePageProps> = ({ snapshot }) => {
  const [gcodeText, setGcodeText] = useState(SAMPLE_GCODE);
  const [useMeasured, setUseMeasured] = useState(true);
  const [manualOx, setManualOx] = useState(28.0);
  const [manualOy, setManualOy] = useState(24.0);
  const [manualSkew, setManualSkew] = useState(2.5);
  const [result, setResult] = useState<GcodeProcessResult | null>(null);
  const [confirmedExport, setConfirmedExport] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setGcodeText(reader.result);
        setResult(null);
        setConfirmedExport(false);
      }
    };
    reader.readAsText(file);
  };

  const handleProcess = async () => {
    setErrorMsg(null);
    setConfirmedExport(false);
    try {
      const res = await api.processGcode({
        gcode: gcodeText,
        use_latest_measurement: useMeasured,
        origin_x_mm: useMeasured
          ? snapshot.measurement?.origin_x_mm
          : manualOx,
        origin_y_mm: useMeasured
          ? snapshot.measurement?.origin_y_mm
          : manualOy,
        skew_deg: useMeasured
          ? snapshot.measurement?.skew_deg
          : manualSkew,
        verified_export_allowed: useMeasured
          ? Boolean(snapshot.verification?.export_allowed)
          : true,
        confirmed_export: false,
      });
      setResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to process G-code.");
    }
  };

  const handleDownload = async () => {
    if (!result || !result.export_allowed || !confirmedExport) return;
    try {
      await api.processGcode({
        gcode: gcodeText,
        use_latest_measurement: useMeasured,
        origin_x_mm: useMeasured
          ? snapshot.measurement?.origin_x_mm
          : manualOx,
        origin_y_mm: useMeasured
          ? snapshot.measurement?.origin_y_mm
          : manualOy,
        skew_deg: useMeasured
          ? snapshot.measurement?.skew_deg
          : manualSkew,
        verified_export_allowed: useMeasured
          ? Boolean(snapshot.verification?.export_allowed)
          : true,
        confirmed_export: true,
      });
      const blob = new Blob([result.corrected_gcode], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "sheetiq_corrected.gcode";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Export blocked.");
    }
  };

  const renderSegments = (segs: PreviewSegment[], color: string, prefix: string) =>
    segs.map((s, idx) => (
      <line
        key={`${prefix}-${idx}`}
        x1={s.x1}
        y1={220 - s.y1}
        x2={s.x2}
        y2={220 - s.y2}
        stroke={color}
        strokeWidth={s.kind === "rapid" ? 0.9 : 1.7}
        strokeDasharray={s.kind === "rapid" ? "3,2" : undefined}
        strokeOpacity={s.kind === "rapid" ? 0.65 : 0.95}
      />
    ));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="grid-2">
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="card-header" style={{ marginBottom: 0 }}>
            <span className="card-title">
              <Code2 size={15} color="#f97316" />
              G-Code Input &amp; Compensation Parameters
            </span>
            <label className="btn" style={{ padding: "5px 10px", fontSize: 12 }}>
              <Upload size={13} />
              Upload .nc / .gcode
              <input
                type="file"
                accept=".nc,.gcode,.gc,.tap,.txt"
                onChange={handleFileUpload}
                style={{ display: "none" }}
              />
            </label>
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className={`btn ${useMeasured ? "btn-primary" : ""}`}
              style={{ flex: 1 }}
              onClick={() => setUseMeasured(true)}
            >
              Use Latest Measurement
            </button>
            <button
              type="button"
              className={`btn ${!useMeasured ? "btn-primary" : ""}`}
              style={{ flex: 1 }}
              onClick={() => setUseMeasured(false)}
            >
              Manual Preview Offset
            </button>
          </div>

          {useMeasured ? (
            <div
              className="mono"
              style={{
                padding: 10,
                borderRadius: 7,
                background: "var(--bg-inset)",
                border: "1px solid var(--border-subtle)",
                fontSize: 12,
              }}
            >
              {snapshot.measurement ? (
                <>
                  Origin: ({snapshot.measurement.origin_x_mm.toFixed(2)},{" "}
                  {snapshot.measurement.origin_y_mm.toFixed(2)}) mm | Skew:{" "}
                  {snapshot.measurement.skew_deg.toFixed(3)}° | Verification:{" "}
                  <strong>{snapshot.verification?.status ?? "N/A"}</strong>
                </>
              ) : (
                "No active measurement yet — run a simulated probing cycle on the Dashboard first, or switch to Manual Preview Offset."
              )}
            </div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 10 }}>
              <div>
                <label className="field-label">Origin X (mm)</label>
                <input
                  className="input mono"
                  type="number"
                  step="0.5"
                  value={manualOx}
                  onChange={(e) => setManualOx(Number(e.target.value))}
                />
              </div>
              <div>
                <label className="field-label">Origin Y (mm)</label>
                <input
                  className="input mono"
                  type="number"
                  step="0.5"
                  value={manualOy}
                  onChange={(e) => setManualOy(Number(e.target.value))}
                />
              </div>
              <div>
                <label className="field-label">Skew (deg)</label>
                <input
                  className="input mono"
                  type="number"
                  step="0.2"
                  value={manualSkew}
                  onChange={(e) => setManualSkew(Number(e.target.value))}
                />
              </div>
            </div>
          )}

          <textarea
            className="textarea mono"
            rows={12}
            value={gcodeText}
            onChange={(e) => setGcodeText(e.target.value)}
          />

          {errorMsg && <div style={{ color: "#fca5a5", fontSize: 13 }}>{errorMsg}</div>}

          <button type="button" className="btn btn-primary" onClick={handleProcess}>
            Parse &amp; Preview Coordinate Correction
          </button>
        </div>

        {/* Before / After Preview */}
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="card-header" style={{ marginBottom: 0 }}>
            <span className="card-title">Before / After Toolpath Comparison</span>
            <span className="mono" style={{ fontSize: 11, color: "var(--text-secondary)" }}>
              Blue = Original | Orange = Corrected
            </span>
          </div>

          <div
            style={{
              background: "#080b10",
              border: "1px solid var(--border-subtle)",
              borderRadius: 8,
              padding: 10,
            }}
          >
            <svg viewBox="-10 -10 280 240" style={{ width: "100%", maxHeight: 340, display: "block" }}>
              <rect x={0} y={0} width={260} height={220} fill="#0b1017" stroke="#334155" strokeWidth="1" />
              {result && (
                <>
                  {renderSegments(result.original_segments, "#38bdf8", "orig")}
                  {renderSegments(result.corrected_segments, "#f97316", "corr")}
                </>
              )}
            </svg>
          </div>

          {result && !result.valid && (
            <div
              style={{
                padding: 12,
                borderRadius: 8,
                background: "var(--fail-dim)",
                border: "1px solid rgba(239,68,68,0.5)",
              }}
            >
              <div style={{ fontWeight: 700, marginBottom: 6, display: "flex", gap: 8, alignItems: "center" }}>
                <AlertTriangle size={16} color="#f87171" />
                Unsupported or Invalid G-Code Commands Rejected
              </div>
              {result.errors.map((err, i) => (
                <div key={i} className="mono" style={{ fontSize: 12, marginTop: 4 }}>
                  Line {err.line}: {err.reason} ({err.raw})
                </div>
              ))}
            </div>
          )}

          {result && result.valid && (
            <>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                Motions: <strong className="mono">{result.motion_count}</strong> | Arcs (I/J):{" "}
                <strong className="mono">{result.arc_count}</strong> | Applied Transform:{" "}
                <span className="mono">
                  ({result.applied_origin_x_mm}, {result.applied_origin_y_mm}) mm @{" "}
                  {result.applied_skew_deg}°
                </span>
              </div>

              {result.warnings.map((w, i) => (
                <div key={i} style={{ fontSize: 12, color: "#fcd34d" }}>
                  Warning: {w}
                </div>
              ))}

              {!result.export_allowed && (
                <div
                  style={{
                    padding: 10,
                    borderRadius: 7,
                    background: "var(--fail-dim)",
                    border: "1px solid rgba(239,68,68,0.5)",
                    fontSize: 12,
                    color: "#fecaca",
                  }}
                >
                  <strong>G-Code Export Blocked:</strong> {result.export_block_reason}
                </div>
              )}

              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12 }}>
                <input
                  type="checkbox"
                  checked={confirmedExport}
                  disabled={!result.export_allowed}
                  onChange={(e) => setConfirmedExport(e.target.checked)}
                />
                I confirm I inspected the before/after preview and understand SHEETIQ does not execute G-code automatically.
              </label>

              <button
                type="button"
                className="btn btn-primary"
                disabled={!result.export_allowed || !confirmedExport}
                onClick={handleDownload}
              >
                <Download size={15} />
                Download Corrected G-Code (.gcode)
              </button>

              <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                <CheckCircle2 size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
                {result.disclaimer}
              </div>
            </>
          )}
        </div>
      </div>

      {result && result.valid && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">Corrected G-Code Output Preview</span>
          </div>
          <pre
            className="mono"
            style={{
              margin: 0,
              padding: 12,
              background: "var(--bg-inset)",
              borderRadius: 8,
              maxHeight: 220,
              overflow: "auto",
              fontSize: 12,
            }}
          >
            {result.corrected_gcode}
          </pre>
        </div>
      )}
    </div>
  );
};
