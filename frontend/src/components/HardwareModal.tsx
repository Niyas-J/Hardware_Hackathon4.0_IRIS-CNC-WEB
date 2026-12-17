import React, { useState } from "react";
import { Cpu, Link2, Link2Off, RefreshCw, Send, Terminal, Usb, X } from "lucide-react";
import type { HardwareStatus } from "../types/sheetiq";

interface HardwareModalProps {
  hardware: HardwareStatus | null;
  onClose: () => void;
  onScan: () => Promise<void>;
  onConnect: (port?: string) => Promise<void>;
  onDisconnect: () => Promise<void>;
  onSendCommand: (payload: Record<string, unknown>) => Promise<Record<string, unknown>>;
}

const QUICK_COMMANDS = ["ping", "status", "home", "zero_bed", "measure", "stop"] as const;

export const HardwareModal: React.FC<HardwareModalProps> = ({
  hardware,
  onClose,
  onScan,
  onConnect,
  onDisconnect,
  onSendCommand,
}) => {
  const [scanning, setScanning] = useState(false);
  const [busyCmd, setBusyCmd] = useState(false);
  const [selectedPort, setSelectedPort] = useState<string>("");
  const [jogAxis, setJogAxis] = useState<"A" | "B" | "L" | "T">("A");
  const [jogSteps, setJogSteps] = useState<number>(50);
  const [lastCmdResp, setLastCmdResp] = useState<string | null>(null);

  const handleScan = async () => {
    setScanning(true);
    try {
      await onScan();
    } finally {
      setScanning(false);
    }
  };

  const handleConnect = async () => {
    setBusyCmd(true);
    try {
      await onConnect(selectedPort || undefined);
    } finally {
      setBusyCmd(false);
    }
  };

  const handleDisconnect = async () => {
    setBusyCmd(true);
    try {
      await onDisconnect();
    } finally {
      setBusyCmd(false);
    }
  };

  const runCmd = async (payload: Record<string, unknown>) => {
    setBusyCmd(true);
    try {
      const resp = await onSendCommand(payload);
      setLastCmdResp(JSON.stringify(resp));
    } catch (err) {
      setLastCmdResp(err instanceof Error ? err.message : "Command failed");
    } finally {
      setBusyCmd(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-sheet"
        style={{ maxWidth: 680, maxHeight: "90vh", overflowY: "auto" }}
        onClick={(e) => e.stopPropagation()}
      >
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div
              style={{
                width: 36,
                height: 36,
                borderRadius: 10,
                background: "rgba(255,122,26,0.14)",
                display: "grid",
                placeItems: "center",
              }}
            >
              <Cpu size={18} color="#ff7a1a" />
            </div>
            <div>
              <div style={{ fontSize: 16, fontWeight: 600 }}>
                PCBCupid GLYPH-STM32C5 • USB Bridge &amp; Two-Way Console
              </div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                STM32C53x/542 (Cortex-M33) • Native USB DFU + USB-CDC @ 115200 baud
              </div>
            </div>
          </div>

          <button type="button" className="btn" style={{ padding: 7 }} onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        {/* Status Summary */}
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
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: 8,
              marginBottom: 6,
            }}
          >
            <div style={{ fontWeight: 600 }}>
              Link:{" "}
              <span className="mono" style={{ color: hardware?.connected ? "#4ade80" : "#ff9f5a" }}>
                {hardware?.connected ? `CONNECTED (${hardware.port})` : "NOT CONNECTED"}
              </span>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <span
                className={`badge ${hardware?.dfu_detected ? "badge-pass" : "badge-hw-off"}`}
                style={{ padding: "3px 9px", fontSize: 11 }}
              >
                DFU: {hardware?.dfu_detected ? `DETECTED (${hardware.dfu_serial ?? "USB1"})` : "NONE"}
              </span>
              <span
                className={`badge ${hardware?.stlink_detected ? "badge-pass" : "badge-hw-off"}`}
                style={{ padding: "3px 9px", fontSize: 11 }}
              >
                ST-LINK: {hardware?.stlink_detected ? "DETECTED" : "NONE"}
              </span>
            </div>
          </div>
          {hardware?.usb_interface_summary && (
            <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)", marginBottom: 4 }}>
              Interface: {hardware.usb_interface_summary}
            </div>
          )}
          <div style={{ color: "var(--text-secondary)" }}>
            {hardware?.message || "Checking serial interfaces..."}
          </div>
        </div>

        {/* USB Scan + Connect Controls */}
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 8,
              flexWrap: "wrap",
            }}
          >
            <span className="field-label" style={{ marginBottom: 0 }}>
              USB Serial Ports ({hardware?.available_ports.length ?? 0})
            </span>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn"
                style={{ padding: "6px 12px", fontSize: 12 }}
                onClick={handleScan}
                disabled={scanning}
              >
                <RefreshCw size={13} />
                {scanning ? "Scanning..." : "Scan USB / DFU / COM"}
              </button>
              {!hardware?.connected ? (
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ padding: "6px 12px", fontSize: 12 }}
                  onClick={handleConnect}
                  disabled={busyCmd || hardware?.is_cloud_hosted}
                >
                  <Link2 size={13} />
                  Connect USB-CDC
                </button>
              ) : (
                <button
                  type="button"
                  className="btn btn-danger"
                  style={{ padding: "6px 12px", fontSize: 12 }}
                  onClick={handleDisconnect}
                  disabled={busyCmd}
                >
                  <Link2Off size={13} />
                  Disconnect
                </button>
              )}
            </div>
          </div>

          {hardware && hardware.available_ports.length > 0 ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {hardware.available_ports.map((p) => (
                <label
                  key={p.device}
                  style={{
                    padding: "9px 12px",
                    borderRadius: 10,
                    background: "var(--bg-inset)",
                    border:
                      selectedPort === p.device
                        ? "1px solid var(--accent)"
                        : "1px solid var(--border-hairline)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 10,
                    fontSize: 12.5,
                    cursor: "pointer",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <input
                      type="radio"
                      name="comPort"
                      checked={selectedPort === p.device}
                      onChange={() => setSelectedPort(p.device)}
                    />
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
                </label>
              ))}
            </div>
          ) : (
            <div
              style={{
                padding: 11,
                borderRadius: 10,
                background: "var(--bg-inset)",
                border: "1px solid var(--border-hairline)",
                color: "var(--text-muted)",
                fontSize: 12.5,
              }}
            >
              No COM ports visible yet (USB-CDC COM port appears once firmware is flashed onto the STM32C5).
            </div>
          )}
        </div>

        {/* Two-Way Command Sender */}
        <div
          style={{
            padding: 14,
            borderRadius: 14,
            background: "var(--bg-inset)",
            border: "1px solid var(--border-hairline)",
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 7, fontSize: 12.5, fontWeight: 600 }}>
            <Terminal size={14} color="#ff7a1a" />
            Two-Way STM32C5 JSON Commands (115200 baud)
          </div>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {QUICK_COMMANDS.map((cmd) => (
              <button
                key={cmd}
                type="button"
                className={`btn ${cmd === "stop" ? "btn-danger" : ""}`}
                style={{ padding: "6px 11px", fontSize: 11.5, textTransform: "uppercase" }}
                disabled={busyCmd}
                onClick={() => void runCmd({ cmd })}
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
            <input
              className="input mono"
              style={{ width: 100 }}
              type="number"
              value={jogSteps}
              onChange={(e) => setJogSteps(Number(e.target.value))}
            />
            <button
              type="button"
              className="btn"
              style={{ padding: "7px 12px", fontSize: 12 }}
              disabled={busyCmd}
              onClick={() => void runCmd({ cmd: "jog", axis: jogAxis, steps: jogSteps })}
            >
              <Send size={13} />
              Send JOG
            </button>
          </div>

          {lastCmdResp && (
            <div
              className="mono"
              style={{
                padding: 9,
                borderRadius: 9,
                background: "#060608",
                border: "1px solid var(--border-hairline)",
                fontSize: 11.5,
                color: "#e4e4e7",
                wordBreak: "break-word",
              }}
            >
              {lastCmdResp}
            </div>
          )}

          {hardware?.recent_telemetry && hardware.recent_telemetry.length > 0 && (
            <div
              className="mono"
              style={{
                maxHeight: 130,
                overflowY: "auto",
                padding: 9,
                borderRadius: 9,
                background: "#060608",
                border: "1px solid var(--border-hairline)",
                fontSize: 11,
                display: "flex",
                flexDirection: "column",
                gap: 4,
              }}
            >
              {hardware.recent_telemetry.slice(-12).map((entry, idx) => (
                <div key={idx} style={{ color: entry.direction === "TX" ? "#ff9f5a" : "#4ade80" }}>
                  [{entry.direction}] {entry.raw}
                </div>
              ))}
            </div>
          )}
        </div>

        {hardware?.troubleshooting && hardware.troubleshooting.length > 0 && (
          <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
            <span className="field-label" style={{ marginBottom: 2 }}>USB Investigation &amp; Next Steps</span>
            {hardware.troubleshooting.map((tip, i) => (
              <div key={i} style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.45 }}>
                • {tip}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
