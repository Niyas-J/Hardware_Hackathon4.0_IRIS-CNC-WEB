import React, { useState } from "react";
import { Maximize2 } from "lucide-react";
import type { CalibrationConfig, MachineSnapshot } from "../types/sheetiq";

interface MachineVisualizerProps {
  snapshot: MachineSnapshot;
  calibration: CalibrationConfig | null;
}

const BED_W = 260;
const BED_H = 220;

export const MachineVisualizer: React.FC<MachineVisualizerProps> = ({
  snapshot,
  calibration,
}) => {
  const [exaggerate, setExaggerate] = useState(true);

  const xa = calibration?.probe_geometry.XA_mm ?? 40;
  const xb = calibration?.probe_geometry.XB_mm ?? 180;
  const yl = calibration?.probe_geometry.YL_mm ?? 90;

  const meas = snapshot.measurement;
  const sc = snapshot.active_scenario;

  const originX = meas ? meas.origin_x_mm : sc.origin_x_mm;
  const originY = meas ? meas.origin_y_mm : sc.origin_y_mm;
  const rawSkew = meas ? meas.skew_deg : sc.skew_deg;
  const displaySkew = exaggerate ? rawSkew * 5 : rawSkew;
  const thickness = meas ? meas.thickness_mm : sc.thickness_mm;

  const sheetW = sc.sheet_width_mm || 200;
  const sheetH = sc.sheet_height_mm || 150;

  // Map engineering coords (X right, Y up away from operator) into SVG coords (Y down)
  const toSvgY = (y: number) => BED_H - y;

  // Sheet polygon corners in engineering space rotated anticlockwise by displaySkew around (originX, originY)
  const rad = (displaySkew * Math.PI) / 180;
  const cosA = Math.cos(rad);
  const sinA = Math.sin(rad);
  const rotCorner = (lx: number, ly: number): [number, number] => {
    const wx = originX + lx * cosA - ly * sinA;
    const wy = originY + lx * sinA + ly * cosA;
    return [wx, toSvgY(wy)];
  };

  const p0 = rotCorner(0, 0);
  const p1 = rotCorner(sheetW, 0);
  const p2 = rotCorner(sheetW, sheetH);
  const p3 = rotCorner(0, sheetH);
  const polyPoints = [p0, p1, p2, p3].map((p) => `${p[0].toFixed(2)},${p[1].toFixed(2)}`).join(" ");

  const probeAY = snapshot.running
    ? snapshot.probes.A_y_mm
    : meas
    ? meas.yA_stats.median
    : 0;
  const probeBY = snapshot.running
    ? snapshot.probes.B_y_mm
    : meas
    ? meas.yB_stats.median
    : 0;
  const probeLX = snapshot.running
    ? snapshot.probes.L_x_mm
    : meas
    ? meas.xL_stats.median
    : 0;

  const activeAxis = snapshot.probes.active_axis;
  const sheetPassed = snapshot.verification?.passed;
  const sheetStroke =
    snapshot.verification === null
      ? "#f97316"
      : sheetPassed
      ? "#22c55e"
      : "#ef4444";

  return (
    <div className="card">
      <div className="card-header">
        <span className="card-title">
          <Maximize2 size={15} color="#f97316" />
          Live Top-View Machine Bed &amp; Probe Geometry
        </span>

        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          {snapshot.is_simulated && (
            <span className="badge badge-simulated" style={{ padding: "3px 9px" }}>
              SIMULATED
            </span>
          )}
          <label className="ios-switch">
            <span>5× Skew Preview</span>
            <span
              className={`ios-switch-track ${exaggerate ? "on" : ""}`}
              onClick={() => setExaggerate((v) => !v)}
              role="switch"
              aria-checked={exaggerate}
              tabIndex={0}
            >
              <span className="ios-switch-thumb" />
            </span>
          </label>
        </div>
      </div>

      <div
        style={{
          background: "#070709",
          border: "1px solid var(--border-hairline)",
          borderRadius: 14,
          padding: 12,
        }}
      >
        <svg
          viewBox={`-16 -12 ${BED_W + 32} ${BED_H + 28}`}
          style={{ width: "100%", height: "auto", maxHeight: 370, display: "block" }}
        >
          <defs>
            <pattern id="bedGrid" width="20" height="20" patternUnits="userSpaceOnUse">
              <path
                d="M 20 0 L 0 0 0 20"
                fill="none"
                stroke="#182130"
                strokeWidth="0.6"
              />
            </pattern>
          </defs>

          {/* Bed plate */}
          <rect
            x={0}
            y={0}
            width={BED_W}
            height={BED_H}
            fill="url(#bedGrid)"
            stroke="#334155"
            strokeWidth="1.2"
          />

          {/* Axes labels */}
          <text x={4} y={BED_H + 11} fill="#64748b" fontSize="6.5" fontFamily="monospace">
            (0,0) X → Right | Y ↑ Away from operator
          </text>

          {/* Simulated Sheet */}
          <polygon
            points={polyPoints}
            fill={
              snapshot.verification === null
                ? "rgba(249, 115, 22, 0.12)"
                : sheetPassed
                ? "rgba(34, 197, 94, 0.13)"
                : "rgba(239, 68, 68, 0.14)"
            }
            stroke={sheetStroke}
            strokeWidth="1.4"
          />

          {/* Workpiece Origin Marker */}
          <circle cx={p0[0]} cy={p0[1]} r={3.2} fill="#fb923c" stroke="#0a0d12" strokeWidth="1" />
          <text
            x={p0[0] + 5}
            y={p0[1] - 5}
            fill="#fb923c"
            fontSize="6.5"
            fontWeight="bold"
            fontFamily="monospace"
          >
            Origin ({originX.toFixed(1)}, {originY.toFixed(1)})
          </text>

          {/* Probe A (bottom left, fixed XA, moves in +Y) */}
          <line
            x1={xa}
            y1={BED_H}
            x2={xa}
            y2={toSvgY(probeAY)}
            stroke={activeAxis === "A" ? "#fb923c" : "#38bdf8"}
            strokeWidth={activeAxis === "A" ? "2.4" : "1.5"}
            strokeDasharray="2,1"
          />
          <circle
            cx={xa}
            cy={toSvgY(probeAY)}
            r={3.3}
            fill={activeAxis === "A" ? "#fb923c" : "#38bdf8"}
          />
          <text x={xa - 9} y={BED_H + 10} fill="#38bdf8" fontSize="6.5" fontFamily="monospace">
            Probe A (X={xa})
          </text>

          {/* Probe B (bottom right, fixed XB, moves in +Y) */}
          <line
            x1={xb}
            y1={BED_H}
            x2={xb}
            y2={toSvgY(probeBY)}
            stroke={activeAxis === "B" ? "#fb923c" : "#38bdf8"}
            strokeWidth={activeAxis === "B" ? "2.4" : "1.5"}
            strokeDasharray="2,1"
          />
          <circle
            cx={xb}
            cy={toSvgY(probeBY)}
            r={3.3}
            fill={activeAxis === "B" ? "#fb923c" : "#38bdf8"}
          />
          <text x={xb - 14} y={BED_H + 10} fill="#38bdf8" fontSize="6.5" fontFamily="monospace">
            Probe B (X={xb})
          </text>

          {/* Probe L (left edge, fixed YL, moves in +X) */}
          <line
            x1={0}
            y1={toSvgY(yl)}
            x2={probeLX}
            y2={toSvgY(yl)}
            stroke={activeAxis === "L" ? "#fb923c" : "#a855f7"}
            strokeWidth={activeAxis === "L" ? "2.4" : "1.5"}
            strokeDasharray="2,1"
          />
          <circle
            cx={probeLX}
            cy={toSvgY(yl)}
            r={3.3}
            fill={activeAxis === "L" ? "#fb923c" : "#a855f7"}
          />
          <text x={2} y={toSvgY(yl) - 5} fill="#c084fc" fontSize="6.5" fontFamily="monospace">
            Probe L (Y={yl})
          </text>

          {/* Probe T (overhead Z-axis indicator on sheet) */}
          <g transform={`translate(${originX + 75}, ${toSvgY(originY + 55)})`}>
            <circle
              r={7}
              fill="rgba(15, 23, 42, 0.85)"
              stroke={activeAxis === "T" ? "#fb923c" : "#f59e0b"}
              strokeWidth={activeAxis === "T" ? "2.2" : "1.3"}
            />
            <circle r={2} fill="#f59e0b" />
            <text x={10} y={2} fill="#fcd34d" fontSize="6.5" fontFamily="monospace">
              Probe T ({thickness.toFixed(2)} mm)
            </text>
          </g>

          {/* Watermark */}
          {snapshot.is_simulated && (
            <text
              x={BED_W - 5}
              y={12}
              textAnchor="end"
              fill="rgba(251, 146, 60, 0.5)"
              fontSize="8"
              fontWeight="bold"
              fontFamily="monospace"
            >
              SIMULATED VIEW {exaggerate ? "(5x SKEW)" : "(1x TRUE)"}
            </text>
          )}
        </svg>
      </div>
    </div>
  );
};
