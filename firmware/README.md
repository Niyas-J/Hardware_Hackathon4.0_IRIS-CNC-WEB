# IRIS-IQ-STUDIO Multi-Controller Firmware (STM32C5 & GLYPH-RP2040)

IRIS-IQ-STUDIO supports two PCBCupid Glyph controllers with automatic detection, bootloader flashing, and two-way 115200 baud USB-CDC JSON telemetry:

## 1. PCBCupid GLYPH-2040 (`RP2040`) — Complete 4-Axis & USB-CDC Firmware

- **Sketch Source:** `firmware\rp2040\iris_iq_rp2040\iris_iq_rp2040.ino`
- **Target MCU / Board:** Raspberry Pi RP2040 (`GD007-Glyph-RP2040`, dual-core Cortex-M0+, 8 MB SPI Flash)
- **Toolchain / FQBN:** Arduino CLI (`rp2040:rp2040:pcbcupid_glyph_2040`)
- **Compiled UF2 Artifact:** `firmware\rp2040\bin\iris_iq_rp2040.ino.uf2`
- **Bootloader Interface:** Native USB Mass Storage `RPI-RP2` (hold `BOOT`, press `RESET`, or replug USB-C while holding `BOOT`)
- **Verified GPIO Pinout (`GD007-Glyph-RP2040.kicad_sym` 1:1 with carrier PCB):**
  - **Axis A (Bottom-Left):** `GPIO 29` (`A3`), `GPIO 28` (`A2`), `GPIO 27` (`A1`), `GPIO 26` (`A0`)
  - **Axis B (Bottom-Right):** `GPIO 25`, `GPIO 24`, `GPIO 0` (`D0`), `GPIO 1` (`D1`)
  - **Axis L (Left-Edge):** `GPIO 2` (`D2`), `GPIO 3` (`D3`), `GPIO 8` (`D8`), `GPIO 5` (`D5`)
  - **Axis T (Thickness):** `GPIO 6` (`SCK`), `GPIO 7` (`MOSI`), `GPIO 4` (`MISO`), `GPIO 21` (`SCL`)
  - **HOME Switch (`SDA`, `INPUT_PULLUP`, `LOW = PRESSED`):** `GPIO 20` (shared by A, B, L)
  - **PROBE Switch (`RX`, `INPUT_PULLUP`, `LOW = PRESSED`):** `GPIO 13` (shared by A, B, L, T)
- **Features Implemented:** Half-step single-axis-at-a-time motion, coil de-energizing after moves, `STOP` / `CLEAR_STOP` latch, soft limits (`2700` A/B/L, `2800` T), stuck-switch detection, `NO_CONTACT`, sequential `HOME`, `JOG`, `ZERO_BED`, 3-reading `MEASURE`, `PING`, `STATUS`, `INFO`.

## 2. PCBCupid GLYPH-STM32C5 (`STM32C542KCTx`) — USB-CDC Firmware

- **Firmware Project:** `C:\Users\anees\STM32CubeIDE\workspace_2.3.0\IRIS-Q`
- **Prebuilt Binary:** `C:\Users\anees\STM32CubeIDE\workspace_2.3.0\IRIS-Q\Debug\IRIS-Q.bin` (fallback: `firmware\bin\IRIS-Q.bin`)
- **Target MCU / SDK:** `STM32C542KCTx` (`STM32C5_DEVICE_ID 0x44F`, Cortex-M33) + `STM32CubeC5` USBX CDC-ACM + FreeRTOS
- **Flash Address & Interface:** `0x08000000` via USB DFU (`VID 0x0483`, `PID 0xDF11`) using `-w ... 0x08000000 -v -s 0x08000000`
- **Clocking:** Internal HSI 8 MHz → PSIS 144 MHz CPU clock, HSIDIV3/4 48 MHz + CRS USB SOF sync (resets bootloader RCC/USB state cleanly on `-s 0x08000000` jump).

## Windows Commands

```bat
scripts\build_rp2040.bat
scripts\flash_rp2040.bat
scripts\build_firmware.bat
scripts\flash_dfu.bat
scripts\verify_firmware.bat
```
