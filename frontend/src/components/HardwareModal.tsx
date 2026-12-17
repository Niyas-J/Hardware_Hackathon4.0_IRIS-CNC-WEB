import React, { useState } from "react";
import { Cpu, RefreshCw, Usb, X } from "lucide-react";
import type { HardwareStatus } from "../types/sheetiq";

interface HardwareModalProps {
  hardware: HardwareStatus | null;
  onClose: () => void;
  onScan: () => Promise<void>;
}

export const HardwareModal: React.FC<HardwareModalProps> = ({
  hardware,
  onClose,
  onScan,
}) => {
  const [scanning, setScanning] = useState(false);

  const handleScan = async () => {
    setScanning(true);
    try {
      await onScan();
    } finally {
      setScanning(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-sheet" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div
              style={{
                width: 34,
                height: 34,
                borderRadius: 10,
                background: "rgba(255,122,26,0.14)",
                display: "grid",
                placeItems: "center",
              }}
            >
              <Cpu size={18} color="#ff7a1a" />
            </div>
            <div>
              <div style={{ fontSize: 16, fontWeight: 600 }}>STM32C5 Hardware Connection</div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                PCBCupid Glyph STMC5 • USB Serial Diagnostics (115200 baud)
              </div>
            </div>
          </div>

          <button type="button" className="btn" style={{ padding: 7 }} onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <div
          style={{
            padding: 14,
            borderRadius: 14,
            background: "var(--bg-inset)",
            border: "1px solid var(--border-hairline)",
            fontSize: 13,
            lineHeight: 1.5,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8, marginBottom: 6 }}>
            <div style={{ fontWeight: 600 }}>
              Status:{" "}
              <span className="mono" style={{ color: hardware?.connected ? "#4ade80" : "#ff9f5a" }}>
                {hardware?.connected ? `CONNECTED (${hardware.port})` : "NOT CONNECTED (STAGE 1)"}
              </span>
            </div>
            <div style={{ display: "flex", gap: 6 }}>
              <span className={`badge ${hardware?.dfu_detected ? "badge-pass" : "badge-hw-off"}`} style={{ padding: "3px 9px", fontSize: 11 }}>
                DFU: {hardware?.dfu_detected ? "DETECTED" : "NONE"}
              </span>
              <span className={`badge ${hardware?.stlink_detected ? "badge-pass" : "badge-hw-off"}`} style={{ padding: "3px 9px", fontSize: 11 }}>
                ST-LINK: {hardware?.stlink_detected ? "DETECTED" : "NONE"}
              </span>
            </div>
          </div>
          <div style={{ color: "var(--text-secondary)" }}>
            {hardware?.message || "Checking serial interfaces..."}
          </div>
        </div>

        <div>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              marginBottom: 8,
            }}
          >
            <span className="field-label" style={{ marginBottom: 0 }}>
              Detected USB Serial Ports ({hardware?.available_ports.length ?? 0})
            </span>
            <button type="button" className="btn btn-primary" style={{ padding: "6px 12px", fontSize: 12 }} onClick={handleScan} disabled={scanning}>
              <RefreshCw size={13} />
              {scanning ? "Scanning USB / DFU..." : "Scan USB / DFU / COM"}
            </button>
          </div>

          {hardware && hardware.available_ports.length > 0 ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {hardware.available_ports.map((p) => (
                <div
                  key={p.device}
                  style={{
                    padding: "9px 12px",
                    borderRadius: 10,
                    background: "var(--bg-inset)",
                    border: "1px solid var(--border-hairline)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 10,
                    fontSize: 12.5,
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <Usb size={15} color="#ff7a1a" />
                    <div>
                      <span className="mono" style={{ fontWeight: 600 }}>{p.device}</span>
                      <span style={{ color: "var(--text-secondary)" }}> — {p.description}</span>
                    </div>
                  </div>
                  {p.is_stm_device && (
                    <span className="badge badge-pass" style={{ padding: "2px 8px", fontSize: 10.5 }}>
                      STM32 USB
                    </span>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div
              style={{
                padding: 12,
                borderRadius: 10,
                background: "var(--bg-inset)",
                border: "1px solid var(--border-hairline)",
                color: "var(--text-muted)",
                fontSize: 12.5,
              }}
            >
              No COM/serial ports detected by host.
            </div>
          )}
        </div>

        {hardware?.troubleshooting && hardware.troubleshooting.length > 0 && (
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <span className="field-label" style={{ marginBottom: 2 }}>Why STM32C5 is not connecting yet</span>
            {hardware.troubleshooting.map((tip, i) => (
              <div key={i} style={{ fontSize: 12.5, color: "var(--text-secondary)", lineHeight: 1.45 }}>
                • {tip}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
