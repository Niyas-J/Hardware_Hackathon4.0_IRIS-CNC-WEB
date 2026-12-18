export type MeasurementStage =
  | "IDLE"
  | "HOMING"
  | "PROBE_A"
  | "PROBE_B"
  | "PROBE_L"
  | "THICKNESS"
  | "VERIFICATION"
  | "COMPLETE"
  | "STOPPED"
  | "ERROR";

export interface PointReadingStats {
  readings: number[];
  median: number;
  minimum: number;
  maximum: number;
  spread: number;
  max_allowed_spread: number;
  unstable: boolean;
  unit: string;
}

export interface SheetMeasurementResult {
  yA_stats: PointReadingStats;
  yB_stats: PointReadingStats;
  xL_stats: PointReadingStats;
  thickness_stats: PointReadingStats;
  slope_m: number;
  skew_rad: number;
  skew_deg: number;
  origin_x_mm: number;
  origin_y_mm: number;
  thickness_mm: number;
  XA_mm: number;
  XB_mm: number;
  YL_mm: number;
  has_unstable_readings: boolean;
  unstable_axes: string[];
}

export interface VerificationCheck {
  name: string;
  passed: boolean;
  measured: string;
  expected: string;
  reason: string;
}

export interface VerificationResult {
  passed: boolean;
  status: "PASS" | "FAIL";
  summary: string;
  failure_reasons: string[];
  checks: VerificationCheck[];
  export_allowed: boolean;
}

export interface SimulatedSheetParams {
  scenario_id: string;
  label: string;
  origin_x_mm: number;
  origin_y_mm: number;
  skew_deg: number;
  thickness_mm: number;
  sheet_width_mm: number;
  sheet_height_mm: number;
  noise_mm: number;
}

export interface ProbePositions {
  A_y_mm: number;
  B_y_mm: number;
  L_x_mm: number;
  T_z_mm: number;
  active_axis: string | null;
}

export interface MachineSnapshot {
  mode: "SIMULATED" | "HARDWARE";
  data_source?: "SIMULATION" | "LIVE_HARDWARE";
  is_simulated: boolean;
  stage: MeasurementStage;
  stage_index: number;
  total_stages: number;
  progress_percent: number;
  running: boolean;
  emergency_stop_active: boolean;
  status_message: string;
  error_code: string | null;
  active_scenario: SimulatedSheetParams;
  active_preset_id: number | null;
  active_preset_name: string;
  probes: ProbePositions;
  measurement: SheetMeasurementResult | null;
  verification: VerificationResult | null;
  last_run_id: number | null;
  updated_at: string;
  safety_notice: string;
}

export interface TelemetryEntry {
  timestamp: string;
  direction: "TX" | "RX" | "EVENT";
  raw: string;
  parsed?: Record<string, unknown> | null;
}

export interface FirmwareArtifactsStatus {
  is_cloud_hosted: boolean;
  iris_q_dir: string;
  iris_q_source_available: boolean;
  bin_path: string | null;
  bin_source: string | null;
  bin_exists: boolean;
  bin_size_bytes: number | null;
  elf_exists: boolean;
  elf_size_bytes: number | null;
  flash_address: string;
  programmer_cli_available: boolean;
  programmer_cli_path: string | null;
  cmake_available: boolean;
  ninja_available: boolean;
  arm_gcc_available: boolean;
  // RP2040 / GLYPH-2040 artifacts & toolchain
  rp2040_sketch_available?: boolean;
  rp2040_uf2_path?: string | null;
  rp2040_uf2_exists?: boolean;
  rp2040_uf2_size_bytes?: number | null;
  rp2040_fqbn?: string;
  arduino_cli_available?: boolean;
  arduino_cli_path?: string | null;
}

export interface FirmwareActionResult {
  ok: boolean;
  action: "BUILD" | "FLASH_DFU" | "BUILD_RP2040" | "FLASH_UF2";
  target?: "stm32c5" | "rp2040";
  error_code: string | null;
  message: string;
  bin_path: string | null;
  bin_size_bytes: number | null;
  flash_address: string;
  output: string;
}

export interface HardwareStatus {
  connected: boolean;
  connection_state?: "CONNECTED" | "DISCONNECTED";
  data_source?: "LIVE_HARDWARE";
  simulation_lock?: boolean;
  port: string | null;
  baud: number;
  firmware_stage_ready: boolean;
  is_cloud_hosted?: boolean;
  dfu_detected?: boolean;
  dfu_serial?: string | null;
  rp2040_uf2_detected?: boolean;
  rp2040_uf2_drive?: string | null;
  detected_controller?: "GLYPH-STM32C5" | "GLYPH-RP2040" | null;
  stlink_detected?: boolean;
  programmer_cli_available?: boolean;
  usb_interface_summary?: string;
  firmware_info?: Record<string, unknown> | null;
  firmware_artifacts?: FirmwareArtifactsStatus | null;
  error_code: string | null;
  message: string;
  troubleshooting?: string[];
  available_ports: Array<{
    device: string;
    description: string;
    hwid: string;
    is_stm_device?: boolean;
    is_rp2040_device?: boolean;
    board_family?: "STM32C5" | "RP2040" | null;
  }>;
  recent_telemetry?: TelemetryEntry[];
  last_telemetry?: Record<string, unknown> | null;
  last_checked_at: string;
}

export interface LiveHardwareState {
  data_source: "LIVE_HARDWARE";
  connection_state: "CONNECTED" | "DISCONNECTED";
  verified_pong: boolean;
  device: string | null;
  board: string | null;
  firmware_version: string | null;
  stage: MeasurementStage;
  stage_index: number;
  total_stages: number;
  progress_percent: number;
  running: boolean;
  emergency_stop_active: boolean;
  status_message: string;
  homing_status: string;
  motor_status: string;
  active_axis: string | null;
  motors: { A: number; B: number; L: number; T: number };
  motor_signals: { A: string; B: string; L: string; T: string };
  probes: ProbePositions;
  switches: Record<string, string>;
  triggered_axis: string | null;
  origin_x_mm: number | null;
  origin_y_mm: number | null;
  skew_deg: number | null;
  thickness_mm: number | null;
  measurement: SheetMeasurementResult | null;
  verification: VerificationResult | null;
  active_preset_id: number | null;
  active_preset_name: string;
  last_run_id: number | null;
  last_error: string | null;
  timestamp: string;
}

export interface JobPreset {
  id: number;
  name: string;
  material_name: string;
  expected_thickness_mm: number;
  thickness_tolerance_mm: number;
  max_skew_deg: number;
  workpiece_width_mm: number | null;
  workpiece_height_mm: number | null;
  notes: string;
  is_default: boolean;
}

export interface CalibrationConfig {
  calibration_status: "NOMINAL_UNCALIBRATED" | "CALIBRATED";
  calibration_date: string | null;
  notes: string;
  steps_per_mm: { A: number; B: number; L: number; T: number };
  direction_signs: { A: 1 | -1; B: 1 | -1; L: 1 | -1; T: 1 | -1 };
  probe_geometry: {
    XA_mm: number;
    XB_mm: number;
    YL_mm: number;
    ab_spacing_mm: number;
  };
  probe_offsets: {
    A_y_offset_mm: number;
    B_y_offset_mm: number;
    L_x_offset_mm: number;
    T_bed_steps: number;
  };
  home_references: {
    A_home_steps: number;
    B_home_steps: number;
    L_home_steps: number;
    T_top_reference_steps: number;
  };
  soft_limits_steps: { A: number; B: number; L: number; T: number };
  thickness_calibration_factor: number;
  max_spread_mm: number;
}

export interface PreviewSegment {
  kind: "rapid" | "cut" | "arc";
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface GcodeProcessResult {
  valid: boolean;
  errors: Array<{ line: number; raw: string; reason: string }>;
  warnings: string[];
  line_count: number;
  motion_count: number;
  arc_count: number;
  original_segments: PreviewSegment[];
  corrected_segments: PreviewSegment[];
  original_bounds: { min_x: number; min_y: number; max_x: number; max_y: number } | null;
  corrected_bounds: { min_x: number; min_y: number; max_x: number; max_y: number } | null;
  corrected_gcode: string;
  applied_origin_x_mm: number;
  applied_origin_y_mm: number;
  applied_skew_deg: number;
  disclaimer: string;
  export_allowed: boolean;
  export_block_reason: string | null;
}

export interface HistoryRun {
  id: number;
  created_at: string;
  mode: "SIMULATED" | "HARDWARE";
  scenario_name: string;
  preset_id: number | null;
  preset_name: string;
  material_name: string;
  thickness_mm: number;
  skew_deg: number;
  origin_x_mm: number;
  origin_y_mm: number;
  status: "PASS" | "FAIL";
  failure_reasons: string[];
  details: {
    measurement?: SheetMeasurementResult;
    verification?: VerificationResult;
    scenario?: SimulatedSheetParams;
  };
  repeatability_batch_id: string | null;
}

export interface RepeatabilitySummary {
  mean: number;
  stdev: number;
  min: number;
  max: number;
  range: number;
}

export interface RepeatabilityResponse {
  batch_id: string;
  mode: "SIMULATED" | "HARDWARE";
  is_simulated: boolean;
  scenario_label: string;
  preset_name: string;
  count: number;
  runs: Array<{
    run_index: number;
    run_id: number;
    mode: string;
    skew_deg: number;
    thickness_mm: number;
    origin_x_mm: number;
    origin_y_mm: number;
    status: "PASS" | "FAIL";
  }>;
  stats: {
    skew_deg: RepeatabilitySummary;
    thickness_mm: RepeatabilitySummary;
    origin_x_mm: RepeatabilitySummary;
    origin_y_mm: RepeatabilitySummary;
  };
}
