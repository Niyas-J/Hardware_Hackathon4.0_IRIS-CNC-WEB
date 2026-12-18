import React from "react";
import { AlertOctagon, Cpu, FlaskConical, RotateCcw } from "lucide-react";
import type { HardwareStatus, MachineSnapshot } from "../types/sheetiq";

interface TopBarProps {
  activeMode: "SIMULATION" | "LIVE_HARDWARE";
  snapshot: MachineSnapshot;
  hardware: HardwareStatus | null;
  onStop: () => void;
  onClearStop: () => void;
  onOpenHardware: () => void;
}

export const TopBar: React.FC<TopBarProps> = ({
  activeMode,
  snapshot,
  hardware,
  onStop,
  onClearStop,
  onOpenHardware,
}) => {
  const hwConnected = Boolean(hardware?.connected);

  return (
    <>
      <header className="topbar no-print">
        <div className="brand">
          <img
            src="/logo.jpg"
            alt="IRIS-IQ-STUDIO Logo"
            style={{
              width: 38,
              height: 38,
              borderRadius: 10,
              objectFit: "cover",
              border: "1px solid rgba(255, 122, 26, 0.45)",
              boxShadow: "0 4px 14px rgba(0, 0, 0, 0.45)",
            }}
          />
          <div>
            <div className="brand-title">IRIS-IQ-STUDIO</div>
            <div className="brand-sub">Sheet Alignment, Skew Compensation &amp; STM32C5 Control</div>
          </div>
        </div>

        <div className="topbar-status">
          {activeMode === "SIMULATION" ? (
            <span
              className="badge badge-simulated"
              title='All telemetry is tagged "data_source": "SIMULATION". Physical serial port is locked.'
            >
              <FlaskConical size={13} />
              SIMULATION MODE
            </span>
          ) : (
            <span
              className={`badge ${hwConnected ? "badge-hw-on" : "badge-fail"}`}
              title='LIVE HARDWARE mode — "data_source": "LIVE_HARDWARE"'
            >
              <Cpu size={13} />
              LIVE HARDWARE
            </span>
          )}

          <button
            type="button"
            className={`badge badge-button ${
              hwConnected
                ? "badge-hw-on"
                : hardware?.dfu_detected || hardware?.rp2040_uf2_detected
                ? "badge-simulated"
                : "badge-hw-off"
            }`}
            onClick={onOpenHardware}
            title="Inspect STM32C5 / GLYPH-RP2040 USB connection & COM/DFU/UF2 ports"
          >
            <Cpu size={13} />
            {hwConnected
              ? `CONNECTED (${hardware?.port}${hardware?.detected_controller ? ` • ${hardware.detected_controller}` : ""})`
              : hardware?.rp2040_uf2_detected
              ? `RP2040 UF2 READY (${hardware.rp2040_uf2_drive ?? "RPI-RP2"})`
              : hardware?.dfu_detected
              ? "STM32 DFU DETECTED"
              : "DISCONNECTED"}
          </button>

          <button
            type="button"
            className="estop-btn"
            onClick={onStop}
            aria-label="Emergency Stop"
          >
            <AlertOctagon size={16} />
            STOP
          </button>
        </div>
      </header>

      {snapshot.emergency_stop_active && (
        <div className="estop-banner no-print">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <AlertOctagon size={20} color="#ff453a" />
            <div>
              <strong style={{ color: "#ffd3d0", fontSize: 13.5 }}>
                Emergency Stop Latched ({snapshot.error_code || "EMERGENCY_STOP"})
              </strong>
              <div style={{ fontSize: 12, color: "#fca5a5", marginTop: 2 }}>
                {snapshot.status_message}
              </div>
            </div>
          </div>
          <button type="button" className="btn btn-danger" onClick={onClearStop}>
            <RotateCcw size={14} />
            Reset Emergency Stop
          </button>
        </div>
      )}
    </>
  );
};
