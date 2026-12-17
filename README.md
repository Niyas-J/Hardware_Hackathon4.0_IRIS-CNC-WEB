# SHEETIQ Studio
### AI-Powered Automatic Sheet Alignment, Skew Compensation & Thickness Measurement System

**Current Status:** Stage 1 Complete (Offline Simulator, Metrology Engine, SQLite Storage, G-Code Compensation Foundation & Dashboard).
STM32 firmware is intentionally withheld until Stage 1 approval and official PCBCupid Glyph STMC5 documentation inspection (Stage 2/3).

---

## Project Structure

```text
IRIS-CNC-WEB/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI REST & WebSocket server
│   │   ├── config.py          # Paths & nominal hardware defaults
│   │   ├── database.py        # SQLite persistence & CSV export
│   │   ├── measurements.py    # Pure metrology math (skew, origin, thickness, median, spread)
│   │   ├── calibration.py     # Persistent calibration.json model
│   │   ├── gcode.py           # G0/G1/G2/G3 (I/J), G20/G21, G90/G91 parser & compensator
│   │   ├── jobs.py            # Material presets (MDF, Acrylic, Plywood, Aluminium)
│   │   ├── safety.py          # Error codes, safety checks, pass/fail gating
│   │   ├── serial_manager.py  # Honest pyserial port scanner (no fake STM32)
│   │   ├── simulator.py       # 7-stage sequential probing & E-STOP simulator
│   │   └── websocket.py       # Live WebSocket state broadcaster
│   ├── tests/                 # Pytest unit & API integration tests
│   └── requirements.txt
├── frontend/                  # React + TypeScript + Vite dark industrial UI
├── config/
│   └── calibration.json       # Persistent calibration configuration
├── docs/
│   ├── wiring.md
│   ├── calibration.md
│   └── demo.md
├── firmware/
│   └── README.md              # Deferred to Stage 2/3
└── scripts/
    ├── start.bat              # Windows 11 one-click launcher
    └── stop.bat               # Stops backend & frontend windows
```

---

## Windows 11 Setup Commands (PowerShell)

1. **Create Python 3.10 virtual environment and install backend packages:**
   ```powershell
   & "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe" -m venv backend\.venv
   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   ```
2. **Install frontend packages:**
   ```powershell
   cd frontend
   npm install
   cd ..
   ```

---

## Execution Commands

### Option A: One-Click Windows Launch
Double-click `scripts\start.bat` (or run `.\scripts\start.bat` in PowerShell).
Use `.\scripts\stop.bat` to stop both servers.

### Option B: Manual Terminals
- **Backend (Terminal 1):**
  ```powershell
  cd backend
  .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  ```
- **Frontend (Terminal 2):**
  ```powershell
  cd frontend
  npm run dev
  ```
Then open `http://127.0.0.1:5173`.

---

## Running Tests

```powershell
$env:PYTHONPATH="backend"
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
```

Frontend build check:
```powershell
cd frontend
npm run build
```

---

## Known Limitations (Stage 1)
- No STM32 firmware is generated or flashed yet (deferred to Stage 2/3 after inspecting official PCBCupid Glyph STMC5 docs).
- All measurement values in Stage 1 are **SIMULATED** and clearly tagged `SIMULATED`.
- Calibration values in `config/calibration.json` are nominal unverified estimates (`0.0153 mm/half-step`).
- G-code processor supports 2D XY `G0`, `G1`, `G2`, `G3` with `I`/`J` offsets, `G17`, `G20`/`G21`, `G90`/`G91`; unsupported commands (such as `R` arcs, `G54` WCS, `G18`/`G19`) are explicitly rejected.

---

## Next-Stage (Stage 2) Requirements
Before proceeding to Stage 2 (Single-Axis Firmware), provide or confirm the official **PCBCupid Glyph STMC5** board documentation, schematic/pinout, exact STM32 MCU part number, and preferred SDK/framework (e.g., STM32Cube HAL / LL / FirmGen configuration).
