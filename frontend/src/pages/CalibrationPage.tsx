import React, { useState, useEffect } from "react";
import { CheckCircle2, Compass, RotateCcw, Save, ShieldAlert } from "lucide-react";
import type { CalibrationConfig, HardwareStatus } from "../types/sheetiq";

const CALIBRATION_STEPS = [
  "1. Check hardware connection",
  "2. Verify motor directions",
  "3. Calibrate axis A",
  "4. Calibrate axis B",
  "5. Calibrate axis L",
  "6. Calibrate axis T",
  "7. Measure probe spacing",
  "8. Set probe offsets",
  "9. Verify squared sheet",
  "10. Verify known thickness",
  "11. Save calibration",
];

interface CalibrationPageProps {
  calibration: CalibrationConfig | null;
  hardware: HardwareStatus | null;
  onSave: (cfg: CalibrationConfig, markCalibrated: boolean) => Promise<void>;
  onReset: () => Promise<void>;
}

export const CalibrationPage: React.FC<CalibrationPageProps> = ({
  calibration,
  hardware,
  onSave,
  onReset,
}) => {
  const [draft, setDraft] = useState<CalibrationConfig | null>(calibration);
  const [activeStep, setActiveStep] = useState(0);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    if (calibration) setDraft(calibration);
  }, [calibration]);

  if (!draft) {
    return <div className="card">Loading calibration configuration...</div>;
  }

  const hwReady = Boolean(hardware?.connected && hardware?.firmware_stage_ready);

  const handleSaveNominal = async () => {
    await onSave(draft, false);
    setStatusMsg("Calibration parameters saved to config/calibration.json (kept NOMINAL_UNCALIBRATED).");
  };

  const handleReset = async () => {
    await onReset();
    setStatusMsg("Calibration reset to nominal 0.0153 mm/half-step estimates.");
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div
        className="card"
        style={{
          borderColor: "rgba(245, 158, 11, 0.45)",
          background: "rgba(245, 158, 11, 0.08)",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <ShieldAlert size={18} color="#fbbf24" />
          <div>
            <strong>
              Calibration Status:{" "}
              <span className="mono">{draft.calibration_status}</span>
            </strong>
            <div style={{ fontSize: 13, color: "var(--text-secondary)", marginTop: 3 }}>
              {hwReady
                ? "STM32 hardware connected. Proceed step-by-step."
                : "Stage 1 Notice: STM32 hardware firmware is deferred to Stage 2/3. You may inspect/adjust nominal simulation geometry here, but physical calibration cannot be marked CALIBRATED until physical squared-sheet & caliper measurements are completed."}
            </div>
          </div>
        </div>
      </div>

      <div className="grid-2">
        {/* 11-step wizard outline */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">
              <Compass size={15} color="#f97316" />
              11-Step Physical Calibration Wizard (Foundation)
            </span>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 7 }}>
            {CALIBRATION_STEPS.map((label, idx) => (
              <button
                key={label}
                type="button"
                className={`btn ${activeStep === idx ? "btn-primary" : ""}`}
                style={{ justifyContent: "space-between", textAlign: "left" }}
                onClick={() => setActiveStep(idx)}
              >
                <span>{label}</span>
                {idx === 0 && !hwReady ? (
                  <span style={{ fontSize: 11, opacity: 0.8 }}>Awaiting Stage 2/3 STM32</span>
                ) : (
                  <CheckCircle2 size={14} opacity={0.45} />
                )}
              </button>
            ))}
          </div>
        </div>

        {/* Editable config parameters */}
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="card-header" style={{ marginBottom: 0 }}>
            <span className="card-title">Persistent Calibration Parameters (config/calibration.json)</span>
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            {(["A", "B", "L", "T"] as const).map((axis) => (
              <div key={axis}>
                <label className="field-label">Axis {axis} steps/mm</label>
                <input
                  className="input mono"
                  type="number"
                  step="0.01"
                  value={draft.steps_per_mm[axis]}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      steps_per_mm: { ...draft.steps_per_mm, [axis]: Number(e.target.value) },
                    })
                  }
                />
              </div>
            ))}

            <div>
              <label className="field-label">Probe A X-coord XA (mm)</label>
              <input
                className="input mono"
                type="number"
                step="0.5"
                value={draft.probe_geometry.XA_mm}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    probe_geometry: { ...draft.probe_geometry, XA_mm: Number(e.target.value) },
                  })
                }
              />
            </div>

            <div>
              <label className="field-label">Probe B X-coord XB (mm)</label>
              <input
                className="input mono"
                type="number"
                step="0.5"
                value={draft.probe_geometry.XB_mm}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    probe_geometry: { ...draft.probe_geometry, XB_mm: Number(e.target.value) },
                  })
                }
              />
            </div>

            <div>
              <label className="field-label">Probe L Y-coord YL (mm)</label>
              <input
                className="input mono"
                type="number"
                step="0.5"
                value={draft.probe_geometry.YL_mm}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    probe_geometry: { ...draft.probe_geometry, YL_mm: Number(e.target.value) },
                  })
                }
              />
            </div>

            <div>
              <label className="field-label">T Bed Reference (steps)</label>
              <input
                className="input mono"
                type="number"
                step="1"
                value={draft.probe_offsets.T_bed_steps}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    probe_offsets: { ...draft.probe_offsets, T_bed_steps: Number(e.target.value) },
                  })
                }
              />
            </div>

            <div>
              <label className="field-label">Thickness Factor</label>
              <input
                className="input mono"
                type="number"
                step="0.001"
                value={draft.thickness_calibration_factor}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    thickness_calibration_factor: Number(e.target.value),
                  })
                }
              />
            </div>

            <div>
              <label className="field-label">Max Allowed Spread (mm)</label>
              <input
                className="input mono"
                type="number"
                step="0.01"
                value={draft.max_spread_mm}
                onChange={(e) =>
                  setDraft({ ...draft, max_spread_mm: Number(e.target.value) })
                }
              />
            </div>
          </div>

          {statusMsg && (
            <div style={{ fontSize: 12, color: "#4ade80" }}>{statusMsg}</div>
          )}

          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-primary" onClick={handleSaveNominal}>
              <Save size={15} />
              Save Parameters
            </button>
            <button
              type="button"
              className="btn"
              disabled={!hwReady}
              title="Requires physical hardware in Stage 4"
              onClick={() => onSave(draft, true)}
            >
              Mark Physical Calibration Complete
            </button>
            <button type="button" className="btn" onClick={handleReset}>
              <RotateCcw size={15} />
              Reset Nominal
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
