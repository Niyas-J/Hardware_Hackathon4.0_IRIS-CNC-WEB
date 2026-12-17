# SHEETIQ Hardware Wiring & Safety Reference (Stage 1 Draft)

> **IMPORTANT STAGE 1 NOTICE:**
> STM32 firmware has **NOT** been generated yet. Before wiring or flashing the **PCBCupid Glyph STMC5** board in Stage 2, every pin label below (`SCK`, `MO`, `MI`, `SCL`, `SDA`, `RX`, `PA*`, `PB*`) must be verified against the official PCBCupid Glyph STMC5 schematic and MCU datasheet.

## 1. Mandatory Independent Hardware Emergency Power Cutoff
A software/browser **STOP** button only sends a command to software/serial firmware. It does **NOT** guarantee physical safety if firmware hangs or USB disconnects.

Wire a physical **latched Emergency Stop (E-STOP) NC pushbutton or toggle kill switch** in series with:
1. The **+5V motor power supply** feeding all four ULN2003 driver boards.
2. The **laser / spindle enable or main power supply** (if connected).

Pressing the physical kill switch must immediately de-energize all stepper coils regardless of USB or STM32 state.

## 2. Proposed Pin Map (Pending Stage 2 Verification)

| Subsystem | Signal | Proposed Pin Label | Notes |
|---|---|---|---|
| Motor A (Bottom-Left) | IN1..IN4 | PA0, PA1, PA2, PA3 | ULN2003 half-step |
| Motor B (Bottom-Right) | IN1..IN4 | PA4, PA5, PA6, PB0 | ULN2003 half-step |
| Motor L (Left Edge) | IN1..IN4 | PB15, PB5, PB6, PA15 | ULN2003 half-step |
| Motor T (Thickness) | IN1..IN4 | SCK, MO, MI, SCL | Must verify MCU GPIO mapping in Stage 2 |
| Shared HOME Switch | HOME | SDA | 3 switches in parallel, `INPUT_PULLUP`, LOW = pressed |
| Shared PROBE Switch | PROBE | RX | 4 switches in parallel, `INPUT_PULLUP`, LOW = pressed |
| USB Serial | CDC | USB | **Do NOT use RX/TX UART** (`RX` is PROBE input) |

## 3. Shared Switch Rules
- Only **ONE** motor may step at any instant.
- Before every step, firmware checks `HOME`, `PROBE`, and `STOP`.
- After a touch, the active axis must retract until the shared switch reads released (HIGH) before any other axis is permitted to move.
