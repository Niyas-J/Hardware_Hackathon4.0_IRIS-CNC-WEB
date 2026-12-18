import { useCallback, useEffect, useRef, useState } from "react";
import {
  BarChart3,
  Code2,
  Compass,
  FileText,
  Gauge,
  Layers,
  ShieldAlert,
} from "lucide-react";
import { api } from "./api/client";
import { HardwareModal } from "./components/HardwareModal";
import { isWebSerialSupported, webSerialBridge } from "./utils/webSerial";
import { TopBar } from "./components/TopBar";
import { DashboardPage } from "./pages/DashboardPage";
import { JobPresetsPage } from "./pages/JobPresetsPage";
import { GcodePage } from "./pages/GcodePage";
import { CalibrationPage } from "./pages/CalibrationPage";
import { RepeatabilityPage } from "./pages/RepeatabilityPage";
import { HistoryPage } from "./pages/HistoryPage";
import type {
  CalibrationConfig,
  FirmwareActionResult,
  HardwareStatus,
  JobPreset,
  LiveHardwareState,
  MachineSnapshot,
  SimulatedSheetParams,
} from "./types/sheetiq";

type TabId =
  | "dashboard"
  | "presets"
  | "gcode"
  | "calibration"
  | "repeatability"
  | "history";

const INITIAL_SNAPSHOT: MachineSnapshot = {
  mode: "SIMULATED",
  is_simulated: true,
  stage: "IDLE",
  stage_index: 0,
  total_stages: 7,
  progress_percent: 0,
  running: false,
  emergency_stop_active: false,
  status_message: "Connecting to SHEETIQ Studio backend...",
  error_code: null,
  active_scenario: {
    scenario_id: "aligned_mdf_pass",
    label: "Aligned 3mm MDF (PASS)",
    origin_x_mm: 26,
    origin_y_mm: 22,
    skew_deg: 0.06,
    thickness_mm: 3.02,
    sheet_width_mm: 200,
    sheet_height_mm: 150,
    noise_mm: 0.015,
  },
  active_preset_id: null,
  active_preset_name: "MDF 3mm Standard",
  probes: {
    A_y_mm: 0,
    B_y_mm: 0,
    L_x_mm: 0,
    T_z_mm: 25,
    active_axis: null,
  },
  measurement: null,
  verification: null,
  last_run_id: null,
  updated_at: new Date().toISOString(),
  safety_notice:
    "Software STOP halts software/serial motion commands only. It does NOT replace an independent physical emergency power cutoff switch.",
};

export function App() {
  const [tab, setTab] = useState<TabId>("dashboard");
  const [activeMode, setActiveMode] = useState<"SIMULATION" | "LIVE_HARDWARE">("SIMULATION");
  const [snapshot, setSnapshot] = useState<MachineSnapshot>(INITIAL_SNAPSHOT);
  const [liveState, setLiveState] = useState<LiveHardwareState | null>(null);
  const [hardware, setHardware] = useState<HardwareStatus | null>(null);
  const [presets, setPresets] = useState<JobPreset[]>([]);
  const [scenarios, setScenarios] = useState<SimulatedSheetParams[]>([]);
  const [calibration, setCalibration] = useState<CalibrationConfig | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [showHwModal, setShowHwModal] = useState(false);
  const stopAnimRef = useRef(false);

  const loadInitial = useCallback(async () => {
    try {
      const [stateRes, presetList, scenarioList, calCfg] = await Promise.all([
        api.getState(),
        api.listPresets(),
        api.getScenarios(),
        api.getCalibration(),
      ]);
      if (stateRes.active_mode) setActiveMode(stateRes.active_mode);
      if (stateRes.live_hardware_state) setLiveState(stateRes.live_hardware_state);
      setSnapshot(stateRes.simulator);
      setHardware(stateRes.hardware);
      setPresets(presetList);
      setScenarios(scenarioList);
      setCalibration(calCfg);
      setBackendError(null);
    } catch (err) {
      setBackendError(
        err instanceof Error ? err.message : "Unable to reach local SHEETIQ backend."
      );
    }
  }, []);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    webSerialBridge.setListener((hw, ls) => {
      setHardware(hw);
      setLiveState(ls);
    });
  }, []);

  // Live WebSocket telemetry with reconnect (local backend; gracefully skipped on serverless hosts)
  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: number | undefined;
    let closedByCleanup = false;
    let failures = 0;
    const isLocal =
      window.location.hostname === "127.0.0.1" ||
      window.location.hostname === "localhost";

    const connect = () => {
      if (!isLocal && failures >= 1) return;
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${window.location.host}/ws/telemetry`);
      ws.onopen = () => {
        failures = 0;
      };
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "state" && msg.payload) {
            setSnapshot(msg.payload);
            setBackendError(null);
          } else if (msg.type === "hardware_telemetry") {
            void Promise.all([api.getHardwareStatus(), api.getLiveHardwareState()])
              .then(([hw, ls]) => {
                setHardware(hw);
                setLiveState(ls);
              })
              .catch(() => {});
          }
        } catch {
          // ignore malformed frames
        }
      };
      ws.onclose = () => {
        failures += 1;
        if (!closedByCleanup && (isLocal || failures < 1)) {
          timer = window.setTimeout(connect, 2000);
        }
      };
    };

    connect();
    const hwTimer = isLocal
      ? window.setInterval(async () => {
          try {
            const [hw, ls] = await Promise.all([
              api.getHardwareStatus(),
              api.getLiveHardwareState(),
            ]);
            setHardware(hw);
            setLiveState(ls);
          } catch {
            // ignore transient poll failure
          }
        }, 1000)
      : undefined;

    return () => {
      closedByCleanup = true;
      if (timer) window.clearTimeout(timer);
      if (hwTimer) window.clearInterval(hwTimer);
      ws?.close();
    };
  }, []);

  // Auto-poll STM32C5 / GLYPH-RP2040 STATUS in LIVE_HARDWARE mode when connected (Local USB bridge OR Browser Web Serial on Vercel)
  useEffect(() => {
    const isLocal =
      window.location.hostname === "127.0.0.1" ||
      window.location.hostname === "localhost";
    const useWebSerial = webSerialBridge.isConnected();
    if ((!isLocal && !useWebSerial) || activeMode !== "LIVE_HARDWARE" || !hardware?.connected) {
      return;
    }
    let inFlight = false;
    const pollTimer = window.setInterval(async () => {
      if (inFlight) return;
      inFlight = true;
      try {
        if (webSerialBridge.isConnected()) {
          await webSerialBridge.sendCommand({ command: "STATUS" });
        } else {
          await api.sendHardwareCommand({ command: "STATUS" });
          const [hw, ls] = await Promise.all([
            api.getHardwareStatus(),
            api.getLiveHardwareState(),
          ]);
          setHardware(hw);
          setLiveState(ls);
        }
      } catch {
        // ignore transient timeout; serial manager tracks disconnection
      } finally {
        inFlight = false;
      }
    }, 1200);
    return () => window.clearInterval(pollTimer);
  }, [activeMode, hardware?.connected]);

  const handleStop = async () => {
    stopAnimRef.current = true;
    if (webSerialBridge.isConnected()) {
      try {
        await webSerialBridge.sendCommand({ command: "STOP" });
      } catch {
        // continue to backend stop
      }
    }
    const res = await api.emergencyStop();
    setSnapshot(res.simulator);
    if (webSerialBridge.isConnected()) {
      setHardware(webSerialBridge.getHardwareStatus(hardware));
      setLiveState(webSerialBridge.getLiveState());
    } else {
      setLiveState(await api.getLiveHardwareState().catch(() => null));
    }
  };

  const handleClearStop = async () => {
    stopAnimRef.current = false;
    if (webSerialBridge.isConnected()) {
      try {
        await webSerialBridge.sendCommand({ command: "CLEAR_STOP" });
      } catch {
        // continue
      }
    }
    const res = await api.clearEmergencyStop();
    setSnapshot(res);
    if (webSerialBridge.isConnected()) {
      setHardware(webSerialBridge.getHardwareStatus(hardware));
      setLiveState(webSerialBridge.getLiveState());
    } else {
      setLiveState(await api.getLiveHardwareState().catch(() => null));
    }
  };

  const handleRunSimulator = async (opts: {
    presetId: number;
    scenarioId?: string;
    customParams?: SimulatedSheetParams;
  }) => {
    stopAnimRef.current = false;
    const snap = await api.runSimulator({
      preset_id: opts.presetId,
      scenario_id: opts.scenarioId,
      custom_params: opts.customParams,
      step_delay_s: 0.35,
    });
    if (snap.stage === "COMPLETE" && snap.measurement) {
      // Serverless response returned synchronously; animate the 7 stages cleanly in UI
      const meas = snap.measurement;
      const stages: Array<{
        stage: MachineSnapshot["stage"];
        idx: number;
        pct: number;
        axis: string | null;
        msg: string;
        axA: number;
        axB: number;
        axL: number;
        axT: number;
      }> = [
        { stage: "HOMING", idx: 1, pct: 14, axis: "A", msg: "SIMULATED: Homing axes A -> B -> L...", axA: 0, axB: 0, axL: 0, axT: 25 },
        { stage: "PROBE_A", idx: 2, pct: 30, axis: "A", msg: "SIMULATED: Probing bottom-left edge (Axis A)...", axA: meas.yA_stats.median, axB: 0, axL: 0, axT: 25 },
        { stage: "PROBE_B", idx: 3, pct: 48, axis: "B", msg: "SIMULATED: Probing bottom-right edge (Axis B)...", axA: meas.yA_stats.median, axB: meas.yB_stats.median, axL: 0, axT: 25 },
        { stage: "PROBE_L", idx: 4, pct: 66, axis: "L", msg: "SIMULATED: Probing left edge (Axis L)...", axA: meas.yA_stats.median, axB: meas.yB_stats.median, axL: meas.xL_stats.median, axT: 25 },
        { stage: "THICKNESS", idx: 5, pct: 82, axis: "T", msg: "SIMULATED: Measuring material thickness (Axis T)...", axA: meas.yA_stats.median, axB: meas.yB_stats.median, axL: meas.xL_stats.median, axT: meas.thickness_mm },
        { stage: "VERIFICATION", idx: 6, pct: 94, axis: null, msg: "SIMULATED: Verifying geometry against preset...", axA: meas.yA_stats.median, axB: meas.yB_stats.median, axL: meas.xL_stats.median, axT: 25 },
      ];
      for (const st of stages) {
        if (stopAnimRef.current) return;
        setSnapshot((prev) => ({
          ...prev,
          running: true,
          stage: st.stage,
          stage_index: st.idx,
          progress_percent: st.pct,
          status_message: st.msg,
          probes: { A_y_mm: st.axA, B_y_mm: st.axB, L_x_mm: st.axL, T_z_mm: st.axT, active_axis: st.axis },
        }));
        await new Promise((r) => setTimeout(r, 220));
      }
      if (stopAnimRef.current) return;
    }
    setSnapshot(snap);
  };

  const handleCreatePreset = async (data: Omit<JobPreset, "id" | "is_default">) => {
    await api.createPreset(data);
    setPresets(await api.listPresets());
  };

  const handleDeletePreset = async (id: number) => {
    await api.deletePreset(id);
    setPresets(await api.listPresets());
  };

  const handleSaveCalibration = async (
    cfg: CalibrationConfig,
    markCalibrated: boolean
  ) => {
    const saved = await api.saveCalibration(cfg, markCalibrated);
    setCalibration(saved);
  };

  const handleResetCalibration = async () => {
    const reset = await api.resetCalibration();
    setCalibration(reset);
  };

  const navItems: Array<{ id: TabId; label: string; icon: JSX.Element }> = [
    { id: "dashboard", label: "Dashboard", icon: <Gauge size={15} /> },
    { id: "presets", label: "Job Presets", icon: <Layers size={15} /> },
    { id: "gcode", label: "G-Code Workbench", icon: <Code2 size={15} /> },
    { id: "calibration", label: "Calibration Wizard", icon: <Compass size={15} /> },
    { id: "repeatability", label: "Repeatability", icon: <BarChart3 size={15} /> },
    { id: "history", label: "History & Reports", icon: <FileText size={15} /> },
  ];

  const handleSetMode = async (mode: "SIMULATION" | "LIVE_HARDWARE", port?: string) => {
    if (mode === "SIMULATION" && webSerialBridge.isConnected()) {
      try {
        await webSerialBridge.sendCommand({ command: "STOP" });
      } catch {
        // ignore
      }
      await webSerialBridge.disconnect();
    }
    const res = await api.setMode(mode, port);
    setActiveMode(res.active_mode);
    setSnapshot(res.simulator);
    if (webSerialBridge.isConnected() && mode === "LIVE_HARDWARE") {
      setHardware(webSerialBridge.getHardwareStatus(res.hardware));
      setLiveState(webSerialBridge.getLiveState());
    } else {
      setHardware(res.hardware);
      if (res.live_hardware_state) setLiveState(res.live_hardware_state);
    }
  };

  const handleScanHardware = async () => {
    if (webSerialBridge.isConnected()) {
      setHardware(webSerialBridge.getHardwareStatus(hardware));
      setLiveState(webSerialBridge.getLiveState());
      return;
    }
    const [hw, ls] = await Promise.all([api.scanHardware(), api.getLiveHardwareState()]);
    setHardware(hw);
    setLiveState(ls);
  };

  const handleWebSerialConnect = async (showAllPorts = false) => {
    if (!isWebSerialSupported()) {
      throw new Error("Web Serial is unavailable in this browser. Open IRIS-IQ-STUDIO in Chrome or Edge.");
    }
    await api.setMode("LIVE_HARDWARE").catch(() => {});
    setActiveMode("LIVE_HARDWARE");
    const hw = await webSerialBridge.connect(showAllPorts);
    setHardware(hw);
    setLiveState(webSerialBridge.getLiveState());
  };

  const handleConnectHardware = async (port?: string) => {
    if (hardware?.is_cloud_hosted && !port) {
      await handleWebSerialConnect(false);
      return;
    }
    const hw = await api.connectHardware(port);
    setActiveMode("LIVE_HARDWARE");
    setHardware(hw);
    setLiveState(await api.getLiveHardwareState());
  };

  const handleDisconnectHardware = async () => {
    if (webSerialBridge.isConnected()) {
      const hw = await webSerialBridge.disconnect();
      setHardware(hw);
      setLiveState(webSerialBridge.getLiveState());
      return;
    }
    const hw = await api.disconnectHardware();
    setHardware(hw);
    setLiveState(await api.getLiveHardwareState());
  };

  const handleWebSerialRp2040Reset = async (): Promise<string> => {
    return webSerialBridge.triggerRp20401200BaudReset();
  };

  const handleWebSerialFlashUf2 = async (): Promise<string> => {
    return webSerialBridge.flashRp2040Uf2InBrowser();
  };

  const handleBuildFirmware = async (
    target: "stm32c5" | "rp2040" = "stm32c5"
  ): Promise<FirmwareActionResult> => {
    const res = await api.buildFirmware(target, "Debug");
    setHardware(await api.getHardwareStatus());
    return res;
  };

  const handleFlashDfuAndConnect = async (
    autoBuild = false,
    target: "auto" | "stm32c5" | "rp2040" = "auto"
  ): Promise<FirmwareActionResult> => {
    const res = await api.flashDfuAndConnect(autoBuild, target);
    setActiveMode("LIVE_HARDWARE");
    setHardware(res.hardware);
    setLiveState(res.live_hardware_state);
    return res.flash_result;
  };

  const handleSendHardwareCommand = async (payload: Record<string, unknown>) => {
    if (webSerialBridge.isConnected()) {
      if (typeof payload.preset_id === "number") {
        webSerialBridge.setPresetId(payload.preset_id);
      }
      const resp = await webSerialBridge.sendCommand(payload);
      setHardware(webSerialBridge.getHardwareStatus(hardware));
      setLiveState(webSerialBridge.getLiveState());
      return resp;
    }
    const resp = await api.sendHardwareCommand(payload);
    const [hw, ls] = await Promise.all([api.getHardwareStatus(), api.getLiveHardwareState()]);
    setHardware(hw);
    setLiveState(ls);
    return resp;
  };

  return (
    <div className="app-shell">
      <TopBar
        activeMode={activeMode}
        snapshot={snapshot}
        hardware={hardware}
        onStop={handleStop}
        onClearStop={handleClearStop}
        onOpenHardware={() => setShowHwModal(true)}
      />

      {showHwModal && (
        <HardwareModal
          hardware={hardware}
          onClose={() => setShowHwModal(false)}
          onScan={handleScanHardware}
          onConnect={handleConnectHardware}
          onConnectWebSerial={handleWebSerialConnect}
          onWebSerialRp2040Reset={handleWebSerialRp2040Reset}
          onWebSerialFlashUf2={handleWebSerialFlashUf2}
          onDisconnect={handleDisconnectHardware}
          onBuildFirmware={handleBuildFirmware}
          onFlashDfuAndConnect={handleFlashDfuAndConnect}
          onSendCommand={handleSendHardwareCommand}
        />
      )}

      <div className="nav-rail-wrap no-print">
        <nav className="nav-rail" aria-label="Primary Navigation">
          {navItems.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-tab ${tab === item.id ? "active" : ""}`}
              onClick={() => setTab(item.id)}
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </nav>

        <span className="safety-pill-note" title={snapshot.safety_notice}>
          <ShieldAlert size={13} color="#ffd60a" />
          Hardware cutoff switch required for physical 5V motor rail
        </span>
      </div>

      <main className="main-content">
        {backendError && (
          <div
            className="card"
            style={{
              borderColor: "rgba(239, 68, 68, 0.55)",
              background: "var(--fail-dim)",
              color: "#fecaca",
            }}
          >
            <strong>Backend Connection Notice:</strong> {backendError}
          </div>
        )}

        {tab === "dashboard" && (
          <DashboardPage
            activeMode={activeMode}
            snapshot={snapshot}
            liveState={liveState}
            hardware={hardware}
            presets={presets}
            scenarios={scenarios}
            calibration={calibration}
            onSetMode={handleSetMode}
            onRunSimulator={handleRunSimulator}
            onScanHardware={handleScanHardware}
            onConnectHardware={handleConnectHardware}
            onConnectWebSerial={handleWebSerialConnect}
            onWebSerialRp2040Reset={handleWebSerialRp2040Reset}
            onWebSerialFlashUf2={handleWebSerialFlashUf2}
            onDisconnectHardware={handleDisconnectHardware}
            onFlashDfuAndConnect={handleFlashDfuAndConnect}
            onSendHardwareCommand={handleSendHardwareCommand}
          />
        )}

        {tab === "presets" && (
          <JobPresetsPage
            presets={presets}
            onCreate={handleCreatePreset}
            onDelete={handleDeletePreset}
          />
        )}

        {tab === "gcode" && (
          <GcodePage
            snapshot={
              activeMode === "LIVE_HARDWARE" && liveState
                ? {
                    ...snapshot,
                    mode: "HARDWARE",
                    data_source: "LIVE_HARDWARE",
                    is_simulated: false,
                    measurement: liveState.measurement,
                    verification: liveState.verification,
                    emergency_stop_active: liveState.emergency_stop_active,
                  }
                : snapshot
            }
          />
        )}

        {tab === "calibration" && (
          <CalibrationPage
            calibration={calibration}
            hardware={hardware}
            onSave={handleSaveCalibration}
            onReset={handleResetCalibration}
          />
        )}

        {tab === "repeatability" && (
          <RepeatabilityPage presets={presets} scenarios={scenarios} />
        )}

        {tab === "history" && <HistoryPage />}
      </main>
    </div>
  );
}

export default App;
