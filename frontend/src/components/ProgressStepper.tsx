import React from "react";
import { CheckCircle2, Circle, Loader2, XCircle } from "lucide-react";
import type { MachineSnapshot } from "../types/sheetiq";

const STAGES = [
  { idx: 1, label: "1. Homing" },
  { idx: 2, label: "2. Probe A" },
  { idx: 3, label: "3. Probe B" },
  { idx: 4, label: "4. Probe L" },
  { idx: 5, label: "5. Thickness" },
  { idx: 6, label: "6. Verification" },
  { idx: 7, label: "7. Final Result" },
];

export const ProgressStepper: React.FC<{ snapshot: MachineSnapshot }> = ({ snapshot }) => {
  return (
    <div className="card">
      <div className="card-header">
        <span className="card-title">Measurement Sequence Progress</span>
        <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
          {snapshot.stage} ({snapshot.progress_percent}%)
        </span>
      </div>

      <div className="stepper">
        {STAGES.map((st) => {
          const isDone =
            snapshot.stage === "COMPLETE" ||
            (snapshot.stage_index > st.idx && !snapshot.emergency_stop_active);
          const isActive =
            snapshot.running && snapshot.stage_index === st.idx && !snapshot.emergency_stop_active;
          const isStopped = snapshot.emergency_stop_active && snapshot.stage_index === st.idx;

          return (
            <div
              key={st.idx}
              className={`step-pill ${isDone ? "done" : ""} ${isActive ? "active" : ""} ${
                isStopped ? "stopped" : ""
              }`}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 700 }}>
                {isStopped ? (
                  <XCircle size={14} color="#f87171" />
                ) : isDone ? (
                  <CheckCircle2 size={14} color="#4ade80" />
                ) : isActive ? (
                  <Loader2 size={14} color="#fb923c" />
                ) : (
                  <Circle size={14} color="#64748b" />
                )}
                <span>{st.label}</span>
              </div>
            </div>
          );
        })}
      </div>

      <div
        style={{
          marginTop: 12,
          padding: "8px 12px",
          borderRadius: 7,
          background: "var(--bg-inset)",
          border: "1px solid var(--border-subtle)",
          fontSize: 13,
          color: snapshot.emergency_stop_active ? "#fca5a5" : "var(--text-secondary)",
        }}
      >
        {snapshot.status_message}
      </div>
    </div>
  );
};
