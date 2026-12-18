import React, { useState } from "react";
import { Cpu, Download, Hammer, Link2, Link2Off, RefreshCw, Send, Terminal, Usb, X, Zap } from "lucide-react";
import type { FirmwareActionResult, HardwareStatus } from "../types/sheetiq";
import { isDirectoryPickerSupported, isWebSerialSupported } from "../utils/webSerial";

interface HardwareModalProps {
  hardware: HardwareStatus | null;
  onClose: () => void;
  onScan: () => Promise<void>;
  onConnect: (port?: string) => Promise<void>;
  onConnectWebSerial?: (showAllPorts?: boolean) => Promise<void>;
  onWebSerialRp2040Reset?: () => Promise<string>;
  onWebSerialFlashUf2?: () => Promise<string>;
  onDisconnect: () => Promise<void>;
  onBuildFirmware: (target?: "stm32c5" | "rp2040") => Promise<FirmwareActionResult>;
  onFlashDfuAndConnect: (
    autoBuild?: boolean,
    target?: "auto" | "stm32c5" | "rp2040"
  ) => Promise<FirmwareActionResult>;
  onSendCommand: (payload: Record<string, unknown>) => Promise<Record<string, unknown>>;
}

const QUICK_COMMANDS = ["PING", "STATUS", "INFO", "HOME", "ZERO_BED", "MEASURE", "STOP", "CLEAR_STOP"] as const;

export const HardwareModal: React.FC<HardwareModalProps> = ({
  hardware,
  onClose,
  onScan,
  onConnect,
  onConnectWebSerial,
  onWebSerialRp2040Reset,
  onWebSerialFlashUf2,
  onDisconnect,
  onBuildFirmware,
  onFlashDfuAndConnect,
  onSendCommand,
}) => {
  const [scanning, setScanning] = useState(false);
  const [busyCmd, setBusyCmd] = useState(false);
  const [fwActionMsg, setFwActionMsg] = useState<string | null>(null);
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
    setFwActionMsg(
      hardware?.rp2040_uf2_detected && !hardware?.connected
        ? "GLYPH-2040 UF2 detected — flashing iris_iq_rp2040.ino.uf2 and connecting USB-CDC..."
        : hardware?.dfu_detected && !hardware?.connected
        ? "STM32 DFU detected — flashing IRIS-Q.bin (0x08000000) and connecting USB-CDC..."
        : null
    );
    try {
      await onConnect(selectedPort || undefined);
    } finally {
      setBusyCmd(false);
    }
  };

  const handleBuildFirmware = async (target: "stm32c5" | "rp2040") => {
    setBusyCmd(true);
    setFwActionMsg(
      target === "rp2040"
        ? "Building GLYPH-2040 RP2040 UF2 firmware (Arduino CLI)..."
        : "Building STM32C5 USB-CDC firmware (CMake + Ninja + ARM GCC)..."
    );
    try {
      const res = await onBuildFirmware(target);
      setFwActionMsg(res.message);
    } catch (err) {
      setFwActionMsg(err instanceof Error ? err.message : "Firmware build failed");
    } finally {
      setBusyCmd(false);
    }
  };

  const handleFlashBootloader = async (target: "auto" | "stm32c5" | "rp2040") => {
    setBusyCmd(true);
    setFwActionMsg(
      target === "rp2040" || (target === "auto" && hardware?.rp2040_uf2_detected)
        ? "Copying GLYPH-2040 UF2 to RPI-RP2 drive and waiting for USB-CDC..."
        : "Flashing IRIS-Q.bin via USB DFU (0x08000000), starting MCU, and waiting for USB-CDC..."
    );
    try {
      const res = await onFlashDfuAndConnect(false, target);
      setFwActionMsg(res.message);
    } catch (err) {
      setFwActionMsg(err instanceof Error ? err.message : "Bootloader flash failed");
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
                {hardware?.detected_controller || "GLYPH-STM32C5 / GLYPH-RP2040"} • USB Bridge &amp; Two-Way Console
              </div>
              <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                STM32C542 (USB DFU) + Raspberry Pi RP2040 (UF2 RPI-RP2) • USB-CDC @ 115200 baud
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
              <span className="mono" style={{ color: hardware?.connected ? "#4ade80" : "#ff6961" }}>
                {hardware?.connected ? `CONNECTED (${hardware.port})` : "DISCONNECTED"}
              </span>
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <span
                className={`badge ${hardware?.rp2040_uf2_detected ? "badge-pass" : "badge-hw-off"}`}
                style={{ padding: "3px 9px", fontSize: 11 }}
              >
                UF2: {hardware?.rp2040_uf2_detected ? `DETECTED (${hardware.rp2040_uf2_drive ?? "RPI-RP2"})` : "NONE"}
              </span>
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
                <>
                  {(hardware?.dfu_detected || hardware?.rp2040_uf2_detected) && (
                    <button
                      type="button"
                      className="btn"
                      style={{
                        padding: "6px 12px",
                        fontSize: 12,
                        borderColor: "rgba(255,122,26,0.55)",
                        color: "#ff9f5a",
                      }}
                      onClick={() => void handleFlashBootloader("auto")}
                      disabled={busyCmd || hardware?.is_cloud_hosted}
                    >
                      <Zap size={13} />
                      {hardware?.rp2040_uf2_detected ? "Flash UF2 & Connect" : "Flash DFU & Connect"}
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-primary"
                    style={{ padding: "6px 12px", fontSize: 12 }}
                    onClick={() =>
                      void (hardware?.is_cloud_hosted && onConnectWebSerial
                        ? (async () => {
                            setBusyCmd(true);
                            setFwActionMsg("Select your STM32C5 or GLYPH-RP2040 COM port in the browser prompt...");
                            try {
                              await onConnectWebSerial(false);
                              setFwActionMsg(null);
                            } catch (err) {
                              setFwActionMsg(err instanceof Error ? err.message : "Web Serial connect cancelled.");
                            } finally {
                              setBusyCmd(false);
                            }
                          })()
                        : handleConnect())
                    }
                    disabled={busyCmd || (Boolean(hardware?.is_cloud_hosted) && !isWebSerialSupported())}
                  >
                    <Link2 size={13} />
                    {busyCmd
                      ? "Connecting..."
                      : hardware?.is_cloud_hosted
                      ? "Connect USB-CDC (Web Serial)"
                      : hardware?.rp2040_uf2_detected || hardware?.dfu_detected
                      ? "Auto-Flash & Connect"
                      : "Connect USB-CDC"}
                  </button>
                  {onConnectWebSerial && isWebSerialSupported() && (
                    <button
                      type="button"
                      className="btn"
                      style={{ padding: "6px 10px", fontSize: 11.5 }}
                      onClick={() =>
                        void (async () => {
                          setBusyCmd(true);
                          try {
                            await onConnectWebSerial(true);
                          } catch (err) {
                            setFwActionMsg(err instanceof Error ? err.message : "Web Serial cancelled.");
                          } finally {
                            setBusyCmd(false);
                          }
                        })()
                      }
                      disabled={busyCmd}
                      title="Show all Windows COM ports in browser Web Serial picker"
                    >
                      <Usb size={12} />
                      All COM Ports
                    </button>
                  )}
                </>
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
                  {(p.is_stm_device || p.is_rp2040_device) && (
                    <span className="badge badge-pass" style={{ padding: "2px 8px", fontSize: 10.5 }}>
                      {p.is_rp2040_device ? "RP2040 USB" : "STM32 USB"}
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
              {hardware?.rp2040_uf2_detected
                ? `GLYPH-2040 UF2 drive (${hardware.rp2040_uf2_drive ?? "RPI-RP2"}) is ready. Click 'Auto-Flash & Connect' or 'Flash UF2 & Connect' to flash RP2040 firmware.`
                : hardware?.dfu_detected
                ? "STM32 Bootloader (DFU Mode) is ready. Click 'Auto-Flash & Connect' or 'Flash DFU & Connect' to program IRIS-Q.bin (0x08000000) and start USB-CDC."
                : "No COM ports visible yet (USB-CDC COM port appears after flashing or connecting STM32C5 or GLYPH-2040)."}
            </div>
          )}

          {/* Inbuilt Firmware Build & Provisioning Bar (STM32C5 + RP2040) */}
          {hardware?.firmware_artifacts && (
            <div
              style={{
                padding: 11,
                borderRadius: 10,
                background: "var(--bg-inset)",
                border: "1px solid var(--border-hairline)",
                display: "flex",
                flexDirection: "column",
                gap: 8,
                fontSize: 12,
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                <div>
                  <span style={{ fontWeight: 600 }}>STM32C5 Binary: </span>
                  <span className="mono" style={{ color: hardware.firmware_artifacts.bin_exists ? "#4ade80" : "#ff6961" }}>
                    {hardware.firmware_artifacts.bin_exists
                      ? `IRIS-Q.bin (${hardware.firmware_artifacts.bin_size_bytes} B)`
                      : "Missing"}
                  </span>
                </div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn"
                    style={{ padding: "5px 10px", fontSize: 11.5 }}
                    onClick={() => void handleBuildFirmware("stm32c5")}
                    disabled={busyCmd || hardware.is_cloud_hosted || !hardware.firmware_artifacts.iris_q_source_available}
                  >
                    <Hammer size={12} />
                    Build STM32C5
                  </button>
                  <button
                    type="button"
                    className="btn"
                    style={{ padding: "5px 10px", fontSize: 11.5 }}
                    onClick={() => void handleFlashBootloader("stm32c5")}
                    disabled={busyCmd || hardware.is_cloud_hosted || !hardware.firmware_artifacts.programmer_cli_available}
                  >
                    <Zap size={12} />
                    Flash DFU
                  </button>
                </div>
              </div>

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                <div>
                  <span style={{ fontWeight: 600 }}>GLYPH-2040 RP2040 UF2: </span>
                  <span className="mono" style={{ color: hardware.firmware_artifacts.rp2040_uf2_exists ? "#4ade80" : "#ff6961" }}>
                    {hardware.firmware_artifacts.rp2040_uf2_exists
                      ? `UF2 (${hardware.firmware_artifacts.rp2040_uf2_size_bytes} B)`
                      : "Needs build"}
                  </span>
                </div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <button
                    type="button"
                    className="btn"
                    style={{ padding: "5px 10px", fontSize: 11.5 }}
                    onClick={() => void handleBuildFirmware("rp2040")}
                    disabled={busyCmd || hardware.is_cloud_hosted || !hardware.firmware_artifacts.arduino_cli_available}
                  >
                    <Hammer size={12} />
                    Build RP2040
                  </button>
                  <button
                    type="button"
                    className="btn"
                    style={{ padding: "5px 10px", fontSize: 11.5 }}
                    onClick={() => void handleFlashBootloader("rp2040")}
                    disabled={
                      busyCmd ||
                      hardware.is_cloud_hosted ||
                      (!hardware.rp2040_uf2_detected && hardware.detected_controller !== "GLYPH-RP2040")
                    }
                  >
                    <Zap size={12} />
                    Flash UF2
                  </button>
                </div>
              </div>

              {/* Browser Direct Flash & Download Controls (works on Vercel HTTPS!) */}
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 6, paddingTop: 4, borderTop: "1px solid var(--border-hairline)" }}>
                <span style={{ color: "var(--text-secondary)", fontSize: 11.5 }}>
                  Browser / Vercel USB Tools:
                </span>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {onWebSerialRp2040Reset && isWebSerialSupported() && (
                    <button
                      type="button"
                      className="btn"
                      style={{ padding: "4px 9px", fontSize: 11 }}
                      onClick={() =>
                        void (async () => {
                          setBusyCmd(true);
                          try {
                            setFwActionMsg(await onWebSerialRp2040Reset());
                          } catch (err) {
                            setFwActionMsg(err instanceof Error ? err.message : "1200bps reset failed");
                          } finally {
                            setBusyCmd(false);
                          }
                        })()
                      }
                      disabled={busyCmd}
                    >
                      <RefreshCw size={11} />
                      1200bps UF2 Reset
                    </button>
                  )}
                  {onWebSerialFlashUf2 && isDirectoryPickerSupported() && (
                    <button
                      type="button"
                      className="btn"
                      style={{ padding: "4px 9px", fontSize: 11, borderColor: "rgba(255,122,26,0.5)", color: "#ff9f5a" }}
                      onClick={() =>
                        void (async () => {
                          setBusyCmd(true);
                          try {
                            setFwActionMsg(await onWebSerialFlashUf2());
                          } catch (err) {
                            setFwActionMsg(err instanceof Error ? err.message : "Browser UF2 flash failed");
                          } finally {
                            setBusyCmd(false);
                          }
                        })()
                      }
                      disabled={busyCmd}
                    >
                      <Zap size={11} />
                      Flash UF2 (Browser)
                    </button>
                  )}
                  <a
                    href="/firmware/iris_iq_rp2040.ino.uf2"
                    download="iris_iq_rp2040.ino.uf2"
                    className="btn"
                    style={{ padding: "4px 9px", fontSize: 11, textDecoration: "none" }}
                  >
                    <Download size={11} />
                    .UF2
                  </a>
                  <a
                    href="/firmware/IRIS-Q.bin"
                    download="IRIS-Q.bin"
                    className="btn"
                    style={{ padding: "4px 9px", fontSize: 11, textDecoration: "none" }}
                  >
                    <Download size={11} />
                    STM32 .BIN
                  </a>
                </div>
              </div>

              {fwActionMsg && (
                <div className="mono" style={{ fontSize: 11.5, color: "#ff9f5a" }}>
                  {fwActionMsg}
                </div>
              )}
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
            Two-Way Controller JSON Commands (115200 baud)
          </div>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {QUICK_COMMANDS.map((cmd) => (
              <button
                key={cmd}
                type="button"
                className={`btn ${cmd === "STOP" ? "btn-danger" : ""}`}
                style={{ padding: "6px 11px", fontSize: 11.5 }}
                disabled={busyCmd}
                onClick={() => void runCmd({ command: cmd })}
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
              onClick={() => void runCmd({ command: "JOG", axis: jogAxis, steps: jogSteps })}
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
