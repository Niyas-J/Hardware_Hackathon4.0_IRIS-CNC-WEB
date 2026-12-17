import React from "react";
import { CheckCircle2, Circle, Loader2, XCircle } from "lucide-react";
import type { MachineSnapshot } from "../types/sheetiq";

const STAGES = [
  { idx: 1, label: "1. Homing" },
  { idx: 2, label: "2. Probe A" },
  { idx: 3, label: "3. Probe B" },
  { idx: 4, label: "4. Probe L" },
  { idx: 5, label: "5. Thickness" },
  { idx: 6, label: "6. Verify" },
  { idx: 7, label: "7. Result" },
];

export const ProgressStepper: React.FC<{ snapshot: MachineSnapshot }> = ({ snapshot }) => {
  return (
    <div className="card" style={{ padding: "16px 20px" }}>
      <div className="card-header" style={{ marginBottom: 10 }}>
        <span className="card-title">Probing Sequence</span>
        <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
          {snapshot.stage} • {snapshot.progress_percent}%
        </span>
      </div>

      <div className="progress-track">
        <div
          className="progress-fill"
          style={{
            width: `${snapshot.progress_percent}%`,
            background: snapshot.emergency_stop_active
              ? "var(--fail)"
              : snapshot.verification?.passed === false
              ? "var(--fail)"
              : undefined,
          }}
        />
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
              <div style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 600 }}>
                {isStopped ? (
                  <XCircle size={13} color="#ff453a" />
                ) : isDone ? (
                  <CheckCircle2 size={13} color="#30d158" />
                ) : isActive ? (
                  <Loader2 size={13} color="#ff7a1a" />
                ) : (
                  <Circle size={13} color="#52525b" />
                )}
                <span>{st.label}</span>
              </div>
            </div>
          );
        })}
      </div>

      <div
        style={{
          marginTop: 10,
          fontSize: 12.5,
          color: snapshot.emergency_stop_active ? "#ff8a80" : "var(--text-secondary)",
        }}
      >
        {snapshot.status_message}
      </div>
    </div>
  );
};
