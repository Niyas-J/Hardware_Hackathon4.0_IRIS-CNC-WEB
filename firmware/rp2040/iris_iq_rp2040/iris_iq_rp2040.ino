/**
 * IRIS-IQ-STUDIO (SHEETIQ) - PCBCupid GLYPH-2040 (RP2040) Firmware
 *
 * Controller : Raspberry Pi RP2040 (Dual-Core Cortex-M0+ @ 133 MHz, 8 MB Flash)
 * Board      : PCBCupid GD007-Glyph-RP2040
 * Pinout     : Verified 1:1 from pcbcupid-hardware-library (GD007-Glyph-RP2040.kicad_sym)
 *
 * Motor Pins (ULN2003 4-phase half-step, strictly 1 axis active at a time):
 *   Axis A (Bottom-Left)  : GPIO 29 (A3), GPIO 28 (A2), GPIO 27 (A1), GPIO 26 (A0)
 *   Axis B (Bottom-Right) : GPIO 25,      GPIO 24,      GPIO 0 (D0),  GPIO 1 (D1)
 *   Axis L (Left-Edge)    : GPIO 2 (D2),  GPIO 3 (D3),  GPIO 8 (D8),  GPIO 5 (D5)
 *   Axis T (Thickness)    : GPIO 6 (SCK), GPIO 7 (MO),  GPIO 4 (MI),  GPIO 21 (SCL)
 *
 * Shared Switches (INPUT_PULLUP, LOW = PRESSED):
 *   HOME  (SDA, shared A/B/L)   : GPIO 20
 *   PROBE (RX, shared A/B/L/T)  : GPIO 13
 */

#include <Arduino.h>
#include <math.h>
#include <string.h>

#define FW_VERSION          "0.4.0-rp2040"
#define DEVICE_NAME         "IRIS-IQ-STUDIO"
#define IRIS_BOARD_NAME     "GLYPH-RP2040"
#define MCU_NAME            "RP2040"

#define PIN_HOME_SWITCH     20  /* SDA */
#define PIN_PROBE_SWITCH    13  /* RX  */

#define SOFT_LIMIT_ABL      2700L
#define SOFT_LIMIT_T        2800L
#define STEP_DELAY_US       1800U
#define RETRACT_MAX_STEPS   220L
#define REPROBE_BACKOFF     180L
#define OUTWARD_CLEAR_STEPS 40L
#define SWITCH_DEBOUNCE_US  1500U
#define MOVE_TIMEOUT_MS     15000UL

static const float NOMINAL_MM_PER_STEP = 0.0153f;
static const float XA_MM = 40.0f;
static const float XB_MM = 180.0f;
static const float YL_MM = 90.0f;

static const uint8_t MOTOR_PINS[4][4] = {
  {29, 28, 27, 26}, /* Axis A: A3, A2, A1, A0 */
  {25, 24,  0,  1}, /* Axis B: D25, D24, D0, D1 */
  { 2,  3,  8,  5}, /* Axis L: D2, D3, D8, D5 */
  { 6,  7,  4, 21}, /* Axis T: SCK, MOSI, MISO, SCL */
};

static const uint8_t HALF_STEP_SEQ[8][4] = {
  {1, 0, 0, 0},
  {1, 1, 0, 0},
  {0, 1, 0, 0},
  {0, 1, 1, 0},
  {0, 0, 1, 0},
  {0, 0, 1, 1},
  {0, 0, 0, 1},
  {1, 0, 0, 1},
};

static long motorSteps[4] = {0, 0, 0, 0};
static uint8_t motorPhase[4] = {0, 0, 0, 0};
static int8_t dirSign[4] = {1, 1, 1, 1};
static long softLimits[4] = {SOFT_LIMIT_ABL, SOFT_LIMIT_ABL, SOFT_LIMIT_ABL, SOFT_LIMIT_T};

static bool axisHomed[3] = {false, false, false};
static long bedStepsT = 1800;
static bool bedZeroed = false;
static bool emergencyStop = false;
static char activeAxis = '\0';
static char triggeredAxis = '\0';
static char currentStage[24] = "IDLE";

static char serialBuf[256];
static size_t serialLen = 0;

/* ---------- Low-Level Safety Helpers ---------- */

static void releaseAllCoils(void) {
  for (int ax = 0; ax < 4; ax++) {
    for (int coil = 0; coil < 4; coil++) {
      digitalWrite(MOTOR_PINS[ax][coil], LOW);
    }
  }
}

static bool readSwitchRaw(uint8_t pin) {
  return digitalRead(pin) == LOW;
}

static bool isHomePressed(void) {
  if (!readSwitchRaw(PIN_HOME_SWITCH)) {
    return false;
  }
  delayMicroseconds(SWITCH_DEBOUNCE_US);
  return readSwitchRaw(PIN_HOME_SWITCH);
}

static bool isProbePressed(void) {
  if (!readSwitchRaw(PIN_PROBE_SWITCH)) {
    return false;
  }
  delayMicroseconds(SWITCH_DEBOUNCE_US);
  return readSwitchRaw(PIN_PROBE_SWITCH);
}

static bool anySwitchPressed(void) {
  return isHomePressed() || isProbePressed();
}

static void checkSerialForAsyncStop(void) {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r' || c == '\n') {
      if (serialLen > 0) {
        serialBuf[serialLen] = '\0';
        /* Check STOP immediately inside active loop */
        if (strstr(serialBuf, "STOP") != NULL || strstr(serialBuf, "stop") != NULL) {
          if (strstr(serialBuf, "CLEAR") == NULL) {
            emergencyStop = true;
            releaseAllCoils();
            activeAxis = '\0';
            strcpy(currentStage, "STOPPED");
          }
        }
        serialLen = 0;
      }
    } else if (serialLen < sizeof(serialBuf) - 1) {
      serialBuf[serialLen++] = c;
    } else {
      serialLen = 0;
    }
  }
}

static int axisIndexFromChar(char c) {
  switch (toupper((unsigned char)c)) {
    case 'A': return 0;
    case 'B': return 1;
    case 'L': return 2;
    case 'T': return 3;
    default:  return -1;
  }
}

static char axisCharFromIndex(int idx) {
  static const char NAMES[4] = {'A', 'B', 'L', 'T'};
  return (idx >= 0 && idx < 4) ? NAMES[idx] : '\0';
}

static const char* homingStateStr(void) {
  return (axisHomed[0] && axisHomed[1] && axisHomed[2]) ? "HOMED" : "UNHOMED";
}

static void emitStatusJson(const char* statusTag, const char* msg, const char* errorCode, bool ok) {
  Serial.print("{\"ok\":");
  Serial.print(ok ? "true" : "false");
  Serial.print(",\"device\":\"" DEVICE_NAME "\"");
  Serial.print(",\"board\":\"" IRIS_BOARD_NAME "\"");
  Serial.print(",\"mcu\":\"" MCU_NAME "\"");
  Serial.print(",\"firmware_version\":\"" FW_VERSION "\"");
  Serial.print(",\"status\":\"");
  Serial.print(statusTag);
  Serial.print("\",\"stage\":\"");
  Serial.print(currentStage);
  Serial.print("\",\"homing\":\"");
  Serial.print(homingStateStr());
  Serial.print("\",\"bed_zeroed\":");
  Serial.print(bedZeroed ? "true" : "false");
  Serial.print(",\"bed_steps\":");
  Serial.print(bedStepsT);
  Serial.print(",\"emergency_stop\":");
  Serial.print(emergencyStop ? "true" : "false");

  Serial.print(",\"active_axis\":");
  if (activeAxis) { Serial.print("\""); Serial.print(activeAxis); Serial.print("\""); }
  else            { Serial.print("null"); }

  Serial.print(",\"triggered_axis\":");
  if (triggeredAxis) { Serial.print("\""); Serial.print(triggeredAxis); Serial.print("\""); }
  else               { Serial.print("null"); }

  Serial.print(",\"motors\":{\"A\":");
  Serial.print(motorSteps[0]);
  Serial.print(",\"B\":");
  Serial.print(motorSteps[1]);
  Serial.print(",\"L\":");
  Serial.print(motorSteps[2]);
  Serial.print(",\"T\":");
  Serial.print(motorSteps[3]);
  Serial.print("}");

  Serial.print(",\"switches\":{\"HOME\":\"");
  Serial.print(isHomePressed() ? "PRESSED" : "RELEASED");
  Serial.print("\",\"PROBE\":\"");
  Serial.print(isProbePressed() ? "PRESSED" : "RELEASED");
  Serial.print("\"}");

  if (errorCode != NULL && errorCode[0] != '\0') {
    Serial.print(",\"error_code\":\"");
    Serial.print(errorCode);
    Serial.print("\"");
  }
  if (msg != NULL) {
    Serial.print(",\"message\":\"");
    Serial.print(msg);
    Serial.print("\"");
  }
  Serial.println("}");
}

static void stepOnce(int ax, int dir) {
  int logicalDir = dir * (int)dirSign[ax];
  if (logicalDir >= 0) {
    motorPhase[ax] = (uint8_t)((motorPhase[ax] + 1U) & 0x07U);
    motorSteps[ax] += 1;
  } else {
    motorPhase[ax] = (uint8_t)((motorPhase[ax] + 7U) & 0x07U);
    motorSteps[ax] -= 1;
  }
  for (int coil = 0; coil < 4; coil++) {
    digitalWrite(MOTOR_PINS[ax][coil], HALF_STEP_SEQ[motorPhase[ax]][coil] ? HIGH : LOW);
  }
  delayMicroseconds(STEP_DELAY_US);
}

#define MOVE_OK           0
#define MOVE_ESTOP        1
#define MOVE_HOME_HIT     2
#define MOVE_PROBE_HIT    3
#define MOVE_SOFT_LIMIT   4
#define MOVE_TIMEOUT      5
#define MOVE_SWITCH_STUCK 6

static int moveAxisSafe(
    int ax,
    long maxSteps,
    int dir,
    bool stopOnHome,
    bool stopOnProbe,
    bool ignoreSoftLimitForHome) {

  if (emergencyStop) {
    releaseAllCoils();
    return MOVE_ESTOP;
  }

  activeAxis = axisCharFromIndex(ax);
  unsigned long tStart = millis();

  for (long i = 0; i < maxSteps; i++) {
    checkSerialForAsyncStop();
    if (emergencyStop) {
      releaseAllCoils();
      activeAxis = '\0';
      return MOVE_ESTOP;
    }

    if ((millis() - tStart) > MOVE_TIMEOUT_MS) {
      releaseAllCoils();
      activeAxis = '\0';
      return MOVE_TIMEOUT;
    }

    if (stopOnHome && isHomePressed()) {
      triggeredAxis = activeAxis;
      releaseAllCoils();
      activeAxis = '\0';
      return MOVE_HOME_HIT;
    }

    if (stopOnProbe && isProbePressed()) {
      triggeredAxis = activeAxis;
      releaseAllCoils();
      activeAxis = '\0';
      return MOVE_PROBE_HIT;
    }

    if (!ignoreSoftLimitForHome) {
      long nextPos = motorSteps[ax] + (dir * (long)dirSign[ax]);
      if (nextPos < 0 || nextPos > softLimits[ax]) {
        releaseAllCoils();
        activeAxis = '\0';
        return MOVE_SOFT_LIMIT;
      }
    }

    stepOnce(ax, dir);
  }

  releaseAllCoils();
  activeAxis = '\0';
  return MOVE_OK;
}

static bool retractUntilReleased(int ax, int dir, bool checkHome, bool checkProbe) {
  for (long i = 0; i < RETRACT_MAX_STEPS; i++) {
    checkSerialForAsyncStop();
    if (emergencyStop) {
      releaseAllCoils();
      return false;
    }
    bool pressed = (checkHome && isHomePressed()) || (checkProbe && isProbePressed());
    if (!pressed) {
      releaseAllCoils();
      triggeredAxis = '\0';
      return true;
    }
    stepOnce(ax, dir);
  }
  releaseAllCoils();
  return false;
}

static bool homeSingleAxis(int ax, const char** errCodeOut, const char** errMsgOut) {
  if (ax < 0 || ax > 2) {
    *errCodeOut = "INVALID_COMMAND";
    *errMsgOut = "Only axes A, B, L have HOME switches.";
    return false;
  }

  if (anySwitchPressed()) {
    if (!retractUntilReleased(ax, +1, true, true)) {
      *errCodeOut = emergencyStop ? "EMERGENCY_STOP" : "SWITCH_STUCK";
      *errMsgOut = emergencyStop ? "Emergency STOP active." : "Shared switch failed to release before homing.";
      return false;
    }
  }

  /* Move slightly outward (+1) before approaching HOME (-1) */
  moveAxisSafe(ax, OUTWARD_CLEAR_STEPS, +1, false, true, true);
  if (emergencyStop) {
    *errCodeOut = "EMERGENCY_STOP";
    *errMsgOut = "Emergency STOP during outward home clear.";
    return false;
  }

  int r = moveAxisSafe(ax, softLimits[ax] + 200L, -1, true, false, true);
  if (r == MOVE_ESTOP) {
    *errCodeOut = "EMERGENCY_STOP";
    *errMsgOut = "Emergency STOP during homing.";
    return false;
  }
  if (r == MOVE_TIMEOUT) {
    *errCodeOut = "TIMEOUT";
    *errMsgOut = "Homing movement timed out.";
    return false;
  }
  if (r != MOVE_HOME_HIT) {
    *errCodeOut = "NO_CONTACT";
    *errMsgOut = "HOME switch did not trigger within travel range.";
    return false;
  }

  if (!retractUntilReleased(ax, +1, true, false)) {
    *errCodeOut = emergencyStop ? "EMERGENCY_STOP" : "SWITCH_STUCK";
    *errMsgOut = emergencyStop ? "Emergency STOP during home retract." : "HOME switch stuck pressed after retract.";
    return false;
  }

  motorSteps[ax] = 0;
  axisHomed[ax] = true;
  return true;
}

static bool probeSingleReading(int ax, long* outSteps, const char** errCodeOut, const char** errMsgOut) {
  if (anySwitchPressed()) {
    *errCodeOut = "SWITCH_STUCK";
    *errMsgOut = "Cannot start probe while shared switch is still pressed.";
    return false;
  }

  int r = moveAxisSafe(ax, softLimits[ax], +1, false, true, false);
  if (r == MOVE_ESTOP) {
    *errCodeOut = "EMERGENCY_STOP";
    *errMsgOut = "Emergency STOP during probe.";
    return false;
  }
  if (r == MOVE_TIMEOUT) {
    *errCodeOut = "TIMEOUT";
    *errMsgOut = "Probe movement timed out.";
    return false;
  }
  if (r == MOVE_SOFT_LIMIT) {
    *errCodeOut = "NO_CONTACT";
    *errMsgOut = "Probe reached soft limit without contacting sheet.";
    return false;
  }
  if (r != MOVE_PROBE_HIT) {
    *errCodeOut = "NO_CONTACT";
    *errMsgOut = "No probe contact detected.";
    return false;
  }

  *outSteps = motorSteps[ax];
  if (!retractUntilReleased(ax, -1, false, true)) {
    *errCodeOut = emergencyStop ? "EMERGENCY_STOP" : "SWITCH_STUCK";
    *errMsgOut = emergencyStop ? "Emergency STOP during probe retract." : "PROBE switch stuck pressed after touch.";
    return false;
  }
  return true;
}

/* ---------- Minimal Safe JSON Field Helpers ---------- */

static bool jsonExtractString(const char* json, const char* key, char* out, size_t outSz) {
  char pattern[40];
  snprintf(pattern, sizeof(pattern), "\"%s\"", key);
  const char* p = strstr(json, pattern);
  if (!p) return false;
  p += strlen(pattern);
  while (*p == ' ' || *p == ':' || *p == '\t') p++;
  if (*p != '"') return false;
  p++;
  size_t i = 0;
  while (*p && *p != '"' && i < outSz - 1) {
    out[i++] = *p++;
  }
  out[i] = '\0';
  return true;
}

static bool jsonExtractLong(const char* json, const char* key, long* outVal) {
  char pattern[40];
  snprintf(pattern, sizeof(pattern), "\"%s\"", key);
  const char* p = strstr(json, pattern);
  if (!p) return false;
  p += strlen(pattern);
  while (*p == ' ' || *p == ':' || *p == '\t') p++;
  if (!isdigit((unsigned char)*p) && *p != '-') return false;
  *outVal = strtol(p, NULL, 10);
  return true;
}

static void handleMeasureSequence(void) {
  const char* errCode = NULL;
  const char* errMsg = NULL;

  strcpy(currentStage, "HOMING");
  emitStatusJson("HOMING", "Homing A -> B -> L before probing...", NULL, true);
  for (int ax = 0; ax < 3; ax++) {
    if (!homeSingleAxis(ax, &errCode, &errMsg)) {
      strcpy(currentStage, emergencyStop ? "STOPPED" : "ERROR");
      emitStatusJson(currentStage, errMsg, errCode, false);
      return;
    }
  }

  float ya[3] = {0}, yb[3] = {0}, xl[3] = {0}, thickMm[3] = {0};
  long tSheetSteps[3] = {0};
  const char* stages[4] = {"PROBE_A", "PROBE_B", "PROBE_L", "THICKNESS"};

  for (int ax = 0; ax < 4; ax++) {
    strcpy(currentStage, stages[ax]);
    emitStatusJson(stages[ax], "Probing 3 readings...", NULL, true);

    for (int sample = 0; sample < 3; sample++) {
      long hitSteps = 0;
      if (!probeSingleReading(ax, &hitSteps, &errCode, &errMsg)) {
        strcpy(currentStage, emergencyStop ? "STOPPED" : "ERROR");
        emitStatusJson(currentStage, errMsg, errCode, false);
        return;
      }

      if (ax == 0)      ya[sample] = (float)hitSteps * NOMINAL_MM_PER_STEP;
      else if (ax == 1) yb[sample] = (float)hitSteps * NOMINAL_MM_PER_STEP;
      else if (ax == 2) xl[sample] = (float)hitSteps * NOMINAL_MM_PER_STEP;
      else {
        tSheetSteps[sample] = hitSteps;
        long diff = bedStepsT - hitSteps;
        thickMm[sample] = (float)diff * NOMINAL_MM_PER_STEP;
      }

      long backSteps = (hitSteps > REPROBE_BACKOFF) ? REPROBE_BACKOFF : hitSteps;
      moveAxisSafe(ax, backSteps, -1, false, false, false);
    }

    /* Return axis cleanly to 0 reference after sampling */
    if (motorSteps[ax] > 0) {
      moveAxisSafe(ax, motorSteps[ax], -1, false, false, true);
      motorSteps[ax] = 0;
    }
  }

  strcpy(currentStage, "COMPLETE");
  Serial.print("{\"ok\":true,\"device\":\"" DEVICE_NAME "\",\"board\":\"" IRIS_BOARD_NAME "\",\"mcu\":\"" MCU_NAME "\",\"firmware_version\":\"" FW_VERSION "\"");
  Serial.print(",\"status\":\"COMPLETE\",\"stage\":\"COMPLETE\",\"homing\":\"HOMED\",\"stage_index\":7,\"progress_percent\":100");
  Serial.print(",\"yA_readings_mm\":[");
  Serial.print(ya[0], 4); Serial.print(","); Serial.print(ya[1], 4); Serial.print(","); Serial.print(ya[2], 4);
  Serial.print("],\"yB_readings_mm\":[");
  Serial.print(yb[0], 4); Serial.print(","); Serial.print(yb[1], 4); Serial.print(","); Serial.print(yb[2], 4);
  Serial.print("],\"xL_readings_mm\":[");
  Serial.print(xl[0], 4); Serial.print(","); Serial.print(xl[1], 4); Serial.print(","); Serial.print(xl[2], 4);
  Serial.print("],\"sheet_steps_readings_t\":[");
  Serial.print(tSheetSteps[0]); Serial.print(","); Serial.print(tSheetSteps[1]); Serial.print(","); Serial.print(tSheetSteps[2]);
  Serial.print("],\"thickness_readings_mm\":[");
  Serial.print(thickMm[0], 4); Serial.print(","); Serial.print(thickMm[1], 4); Serial.print(","); Serial.print(thickMm[2], 4);
  Serial.print("],\"motors\":{\"A\":0,\"B\":0,\"L\":0,\"T\":0},\"switches\":{\"HOME\":\"");
  Serial.print(isHomePressed() ? "PRESSED" : "RELEASED");
  Serial.print("\",\"PROBE\":\"");
  Serial.print(isProbePressed() ? "PRESSED" : "RELEASED");
  Serial.println("\"},\"message\":\"Physical 3-reading sheet measurement complete.\"}");
}

static void handleCommandLine(const char* raw) {
  while (*raw == ' ' || *raw == '\t') raw++;
  if (*raw == '\0') return;

  if (raw[0] != '{') {
    if (strcasecmp(raw, "PING") == 0) {
      Serial.println("PONG");
    } else if (strcasecmp(raw, "STATUS") == 0) {
      Serial.println("RP2040 CONNECTED");
    } else if (strcasecmp(raw, "INFO") == 0) {
      Serial.println(DEVICE_NAME " " IRIS_BOARD_NAME);
    } else if (strcasecmp(raw, "STOP") == 0) {
      emergencyStop = true;
      releaseAllCoils();
      strcpy(currentStage, "STOPPED");
      Serial.println("STOPPED");
    } else {
      Serial.println("ERR: UNKNOWN COMMAND");
    }
    return;
  }

  char cmd[32] = "";
  if (!jsonExtractString(raw, "command", cmd, sizeof(cmd)) &&
      !jsonExtractString(raw, "cmd", cmd, sizeof(cmd))) {
    emitStatusJson("ERROR", "Missing 'command' field.", "INVALID_COMMAND", false);
    return;
  }
  for (size_t i = 0; cmd[i]; i++) {
    cmd[i] = (char)toupper((unsigned char)cmd[i]);
  }

  if (strcmp(cmd, "STOP") == 0) {
    emergencyStop = true;
    releaseAllCoils();
    activeAxis = '\0';
    strcpy(currentStage, "STOPPED");
    emitStatusJson("STOPPED", "Emergency STOP executed; all RP2040 motor coils de-energized.", "EMERGENCY_STOP", true);
    return;
  }

  if (strcmp(cmd, "CLEAR_STOP") == 0) {
    emergencyStop = false;
    strcpy(currentStage, "IDLE");
    emitStatusJson("READY", "Emergency STOP cleared cleanly.", NULL, true);
    return;
  }

  if (strcmp(cmd, "PING") == 0) {
    Serial.print("{\"ok\":true,\"device\":\"" DEVICE_NAME "\",\"board\":\"" IRIS_BOARD_NAME "\",\"mcu\":\"" MCU_NAME "\",\"firmware_version\":\"" FW_VERSION "\",\"response\":\"PONG\",\"status\":\"");
    Serial.print(emergencyStop ? "STOPPED" : "READY");
    Serial.println("\"}");
    return;
  }

  if (strcmp(cmd, "INFO") == 0) {
    Serial.print("{\"ok\":true,\"device\":\"" DEVICE_NAME "\",\"board\":\"" IRIS_BOARD_NAME "\",\"mcu\":\"" MCU_NAME "\",\"firmware_version\":\"" FW_VERSION "\"");
    Serial.print(",\"pins\":{\"A\":[29,28,27,26],\"B\":[25,24,0,1],\"L\":[2,3,8,5],\"T\":[6,7,4,21],\"HOME\":20,\"PROBE\":13}");
    Serial.print(",\"status\":\"");
    Serial.print(emergencyStop ? "STOPPED" : "READY");
    Serial.println("\"}");
    return;
  }

  if (strcmp(cmd, "STATUS") == 0) {
    emitStatusJson(emergencyStop ? "STOPPED" : "READY", "GLYPH-RP2040 status telemetry.", emergencyStop ? "EMERGENCY_STOP" : NULL, true);
    return;
  }

  if (emergencyStop) {
    emitStatusJson("STOPPED", "Emergency STOP is latched. Send CLEAR_STOP before resuming motion.", "EMERGENCY_STOP", false);
    return;
  }

  if (strcmp(cmd, "HOME") == 0) {
    char axStr[8] = "";
    const char* errCode = NULL;
    const char* errMsg = NULL;
    strcpy(currentStage, "HOMING");
    if (jsonExtractString(raw, "axis", axStr, sizeof(axStr))) {
      int ax = axisIndexFromChar(axStr[0]);
      if (!homeSingleAxis(ax, &errCode, &errMsg)) {
        strcpy(currentStage, emergencyStop ? "STOPPED" : "ERROR");
        emitStatusJson(currentStage, errMsg, errCode, false);
        return;
      }
    } else {
      for (int ax = 0; ax < 3; ax++) {
        if (!homeSingleAxis(ax, &errCode, &errMsg)) {
          strcpy(currentStage, emergencyStop ? "STOPPED" : "ERROR");
          emitStatusJson(currentStage, errMsg, errCode, false);
          return;
        }
      }
    }
    strcpy(currentStage, "IDLE");
    emitStatusJson("HOMED", "Homing sequence completed cleanly.", NULL, true);
    return;
  }

  if (strcmp(cmd, "JOG") == 0) {
    char axStr[8] = "";
    long steps = 0;
    long dir = 1;
    if (!jsonExtractString(raw, "axis", axStr, sizeof(axStr))) {
      emitStatusJson("ERROR", "JOG requires 'axis' in {A,B,L,T}.", "INVALID_COMMAND", false);
      return;
    }
    int ax = axisIndexFromChar(axStr[0]);
    if (ax < 0 || !jsonExtractLong(raw, "steps", &steps) || steps == 0) {
      emitStatusJson("ERROR", "JOG requires valid axis and non-zero steps.", "INVALID_COMMAND", false);
      return;
    }
    (void)jsonExtractLong(raw, "direction", &dir);
    if (steps < 0) {
      dir = -dir;
      steps = -steps;
    }
    if (dir != 1 && dir != -1) {
      emitStatusJson("ERROR", "JOG direction must be +1 or -1.", "INVALID_COMMAND", false);
      return;
    }

    if (anySwitchPressed()) {
      emitStatusJson("ERROR", "Shared switch pressed; retract or clear switch before starting another axis.", "SWITCH_STUCK", false);
      return;
    }

    int r = moveAxisSafe(ax, steps, (int)dir, true, true, false);
    if (r == MOVE_ESTOP) {
      emitStatusJson("STOPPED", "Emergency STOP halted JOG.", "EMERGENCY_STOP", false);
    } else if (r == MOVE_SOFT_LIMIT) {
      emitStatusJson("ERROR", "JOG halted by soft limit.", "SOFT_LIMIT", false);
    } else if (r == MOVE_HOME_HIT || r == MOVE_PROBE_HIT) {
      emitStatusJson("READY", "JOG halted safely upon switch contact.", NULL, true);
    } else if (r == MOVE_TIMEOUT) {
      emitStatusJson("ERROR", "JOG timed out.", "TIMEOUT", false);
    } else {
      emitStatusJson("READY", "JOG completed.", NULL, true);
    }
    return;
  }

  if (strcmp(cmd, "ZERO_BED") == 0) {
    const char* errCode = NULL;
    const char* errMsg = NULL;
    long contactSteps = 0;
    strcpy(currentStage, "THICKNESS");
    if (!probeSingleReading(3, &contactSteps, &errCode, &errMsg)) {
      strcpy(currentStage, emergencyStop ? "STOPPED" : "ERROR");
      emitStatusJson(currentStage, errMsg, errCode, false);
      return;
    }
    bedStepsT = contactSteps;
    bedZeroed = true;
    if (motorSteps[3] > 0) {
      moveAxisSafe(3, motorSteps[3], -1, false, false, true);
      motorSteps[3] = 0;
    }
    strcpy(currentStage, "IDLE");
    emitStatusJson("BED_ZEROED", "Thickness axis T bed zero reference calibrated.", NULL, true);
    return;
  }

  if (strcmp(cmd, "MEASURE") == 0) {
    handleMeasureSequence();
    return;
  }

  emitStatusJson("ERROR", "Unsupported command.", "INVALID_COMMAND", false);
}

void setup(void) {
  for (int ax = 0; ax < 4; ax++) {
    for (int coil = 0; coil < 4; coil++) {
      pinMode(MOTOR_PINS[ax][coil], OUTPUT);
      digitalWrite(MOTOR_PINS[ax][coil], LOW);
    }
  }
  pinMode(PIN_HOME_SWITCH, INPUT_PULLUP);
  pinMode(PIN_PROBE_SWITCH, INPUT_PULLUP);
  releaseAllCoils();

  Serial.begin(115200);
}

void loop(void) {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\r' || c == '\n') {
      if (serialLen > 0) {
        serialBuf[serialLen] = '\0';
        handleCommandLine(serialBuf);
        serialLen = 0;
      }
    } else if (c == '\b' || c == 0x7F) {
      if (serialLen > 0) serialLen--;
    } else if (serialLen < sizeof(serialBuf) - 1) {
      serialBuf[serialLen++] = c;
    } else {
      serialLen = 0;
    }
  }
  delay(2);
}
