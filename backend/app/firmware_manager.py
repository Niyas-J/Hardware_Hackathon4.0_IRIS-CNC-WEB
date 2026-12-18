"""Inbuilt STM32C5 (DFU) and PCBCupid GLYPH-2040 (RP2040 UF2) firmware build & flash manager."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable
from pydantic import BaseModel

from .config import (
    ARDUINO_CLI_CONFIG_PATH,
    ARDUINO_CLI_DEFAULT_PATH,
    BUNDLED_FIRMWARE_BIN_PATH,
    FIRMWARE_BIN_PATH,
    FIRMWARE_ELF_PATH,
    FIRMWARE_FLASH_ADDR,
    IRIS_Q_DIR,
    IS_VERCEL,
    RP2040_BIN_DIR,
    RP2040_FQBN,
    RP2040_SKETCH_DIR,
    RP2040_UF2_PATH,
    STM32_PROGRAMMER_CLI_PATH,
)


class FirmwareArtifactsStatus(BaseModel):
    is_cloud_hosted: bool = IS_VERCEL
    iris_q_dir: str = str(IRIS_Q_DIR)
    iris_q_source_available: bool = False
    bin_path: str | None = None
    bin_source: str | None = None  # "IRIS_Q_WORKSPACE" | "BUNDLED_FALLBACK" | None
    bin_exists: bool = False
    bin_size_bytes: int | None = None
    elf_exists: bool = False
    elf_size_bytes: int | None = None
    flash_address: str = FIRMWARE_FLASH_ADDR
    programmer_cli_available: bool = False
    programmer_cli_path: str | None = None
    cmake_available: bool = False
    ninja_available: bool = False
    arm_gcc_available: bool = False

    # RP2040 / GLYPH-2040 artifacts & toolchain
    rp2040_sketch_available: bool = False
    rp2040_uf2_path: str | None = None
    rp2040_uf2_exists: bool = False
    rp2040_uf2_size_bytes: int | None = None
    rp2040_fqbn: str = RP2040_FQBN
    arduino_cli_available: bool = False
    arduino_cli_path: str | None = None


class FirmwareActionResult(BaseModel):
    ok: bool
    action: str  # "BUILD" | "FLASH_DFU" | "BUILD_RP2040" | "FLASH_UF2"
    target: str = "stm32c5"  # "stm32c5" | "rp2040"
    error_code: str | None = None
    message: str
    bin_path: str | None = None
    bin_size_bytes: int | None = None
    flash_address: str = FIRMWARE_FLASH_ADDR
    output: str = ""


class Rp2040Uf2Drive(BaseModel):
    drive: str  # e.g. "D:"
    label: str
    info_text: str = ""


def find_programmer_cli() -> str | None:
    if IS_VERCEL:
        return None
    if STM32_PROGRAMMER_CLI_PATH.exists():
        return str(STM32_PROGRAMMER_CLI_PATH)
    return shutil.which("STM32_Programmer_CLI")


def find_arduino_cli() -> str | None:
    if IS_VERCEL:
        return None
    if ARDUINO_CLI_DEFAULT_PATH.exists():
        return str(ARDUINO_CLI_DEFAULT_PATH)
    return shutil.which("arduino-cli")


def resolve_firmware_bin() -> tuple[Path | None, str | None]:
    """Locate the verified STM32C5 USB-CDC firmware binary (workspace Debug build first, then bundled copy)."""
    try:
        if FIRMWARE_BIN_PATH.exists() and FIRMWARE_BIN_PATH.stat().st_size > 0:
            return FIRMWARE_BIN_PATH, "IRIS_Q_WORKSPACE"
    except OSError:
        pass
    try:
        if BUNDLED_FIRMWARE_BIN_PATH.exists() and BUNDLED_FIRMWARE_BIN_PATH.stat().st_size > 0:
            return BUNDLED_FIRMWARE_BIN_PATH, "BUNDLED_FALLBACK"
    except OSError:
        pass
    return None, None


def resolve_rp2040_uf2() -> Path | None:
    """Locate the compiled GLYPH-RP2040 UF2 firmware image."""
    for candidate in (RP2040_UF2_PATH, RP2040_BIN_DIR / "iris_iq_rp2040.uf2"):
        try:
            if candidate.exists() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            continue
    return None


def detect_rp2040_uf2_drives() -> list[Rp2040Uf2Drive]:
    """Fast (<5ms) Windows UF2 bootloader drive check (looks for RPI-RP2 volume / INFO_UF2.TXT)."""
    if IS_VERCEL or os.name != "nt":
        return []

    found: list[Rp2040Uf2Drive] = []
    try:
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_unicode_buffer(256)
        n = kernel32.GetLogicalDriveStringsW(len(buf), buf)
        raw = buf.value if n > 0 else ""
        # ctypes strings terminate at first NUL; split full buffer safely
        drives = [d for d in ctypes.wstring_at(buf, n).split("\x00") if d]
    except Exception:
        return []

    for root in drives:
        try:
            dtype = ctypes.windll.kernel32.GetDriveTypeW(root)
            # 2 = DRIVE_REMOVABLE, 3 = DRIVE_FIXED (skip CDROM/Network)
            if dtype not in (2, 3):
                continue
            vol_name = ctypes.create_unicode_buffer(128)
            ok = ctypes.windll.kernel32.GetVolumeInformationW(
                root, vol_name, len(vol_name), None, None, None, None, 0
            )
            label = vol_name.value.strip() if ok else ""
            info_file = Path(root) / "INFO_UF2.TXT"
            if label.upper() == "RPI-RP2" or (dtype == 2 and info_file.exists()):
                info_txt = ""
                if info_file.exists():
                    try:
                        info_txt = info_file.read_text(encoding="utf-8", errors="ignore").strip()
                    except OSError:
                        pass
                if label.upper() == "RPI-RP2" or "RP2040" in info_txt.upper():
                    found.append(
                        Rp2040Uf2Drive(
                            drive=root.rstrip("\\"),
                            label=label or "RPI-RP2",
                            info_text=info_txt[:240],
                        )
                    )
        except Exception:
            continue
    return found


def get_firmware_status() -> FirmwareArtifactsStatus:
    """Inspect STM32C5 + RP2040 source, compiled artifacts, flash address, and toolchains."""
    cli = find_programmer_cli()
    arduino_cli = find_arduino_cli()
    bin_path, bin_source = resolve_firmware_bin()
    bin_size = None
    if bin_path is not None:
        try:
            bin_size = bin_path.stat().st_size
        except OSError:
            bin_size = None

    elf_exists = False
    elf_size = None
    src_available = False
    if not IS_VERCEL:
        try:
            src_available = (IRIS_Q_DIR / "CMakeLists.txt").exists()
            if FIRMWARE_ELF_PATH.exists():
                elf_exists = True
                elf_size = FIRMWARE_ELF_PATH.stat().st_size
        except OSError:
            pass

    uf2_path = resolve_rp2040_uf2()
    uf2_size = None
    if uf2_path is not None:
        try:
            uf2_size = uf2_path.stat().st_size
        except OSError:
            uf2_size = None

    rp2040_sketch_ok = False
    if not IS_VERCEL:
        try:
            rp2040_sketch_ok = (RP2040_SKETCH_DIR / "iris_iq_rp2040.ino").exists()
        except OSError:
            pass

    return FirmwareArtifactsStatus(
        is_cloud_hosted=IS_VERCEL,
        iris_q_dir=str(IRIS_Q_DIR),
        iris_q_source_available=src_available,
        bin_path=str(bin_path) if bin_path else None,
        bin_source=bin_source,
        bin_exists=bin_path is not None,
        bin_size_bytes=bin_size,
        elf_exists=elf_exists,
        elf_size_bytes=elf_size,
        flash_address=FIRMWARE_FLASH_ADDR,
        programmer_cli_available=bool(cli),
        programmer_cli_path=cli,
        cmake_available=bool(not IS_VERCEL and shutil.which("cmake")),
        ninja_available=bool(not IS_VERCEL and shutil.which("ninja")),
        arm_gcc_available=bool(not IS_VERCEL and shutil.which("arm-none-eabi-gcc")),
        rp2040_sketch_available=rp2040_sketch_ok,
        rp2040_uf2_path=str(uf2_path) if uf2_path else None,
        rp2040_uf2_exists=uf2_path is not None,
        rp2040_uf2_size_bytes=uf2_size,
        rp2040_fqbn=RP2040_FQBN,
        arduino_cli_available=bool(arduino_cli),
        arduino_cli_path=arduino_cli,
    )


def build_firmware(
    preset: str = "Debug",
    log_cb: Callable[[str], None] | None = None,
) -> FirmwareActionResult:
    """Configure and build the STM32C5 USB-CDC firmware using CMake + Ninja + ARM GCC."""
    if IS_VERCEL:
        return FirmwareActionResult(
            ok=False,
            action="BUILD",
            target="stm32c5",
            error_code="HARDWARE_NOT_READY",
            message="Firmware build is disabled on cloud host; run locally on Windows 11.",
        )

    if not (IRIS_Q_DIR / "CMakeLists.txt").exists():
        return FirmwareActionResult(
            ok=False,
            action="BUILD",
            target="stm32c5",
            error_code="FIRMWARE_SOURCE_MISSING",
            message=f"IRIS-Q CMake project not found at '{IRIS_Q_DIR}'.",
        )

    for tool in ("cmake", "ninja", "arm-none-eabi-gcc"):
        if not shutil.which(tool):
            return FirmwareActionResult(
                ok=False,
                action="BUILD",
                target="stm32c5",
                error_code="TOOLCHAIN_MISSING",
                message=f"Required build tool '{tool}' was not found in PATH.",
            )

    logs: list[str] = []
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        if log_cb:
            log_cb(f"Configuring STM32C5 firmware ({preset}) in {IRIS_Q_DIR}...")
        cfg = subprocess.run(
            ["cmake", "--preset", preset],
            cwd=str(IRIS_Q_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=60.0,
            creationflags=creationflags,
        )
        logs.append((cfg.stdout or "") + (cfg.stderr or ""))
        if cfg.returncode != 0:
            return FirmwareActionResult(
                ok=False,
                action="BUILD",
                target="stm32c5",
                error_code="BUILD_FAILED",
                message=f"CMake configure failed with exit code {cfg.returncode}.",
                output="\n".join(logs).strip(),
            )

        if log_cb:
            log_cb(f"Compiling STM32C5 USB-CDC firmware ({preset})...")
        bld = subprocess.run(
            ["cmake", "--build", "--preset", preset],
            cwd=str(IRIS_Q_DIR),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=120.0,
            creationflags=creationflags,
        )
        logs.append((bld.stdout or "") + (bld.stderr or ""))
        if bld.returncode != 0:
            return FirmwareActionResult(
                ok=False,
                action="BUILD",
                target="stm32c5",
                error_code="BUILD_FAILED",
                message=f"Firmware compilation failed with exit code {bld.returncode}.",
                output="\n".join(logs).strip(),
            )

        built_bin = IRIS_Q_DIR / preset / "IRIS-Q.bin"
        if not built_bin.exists():
            return FirmwareActionResult(
                ok=False,
                action="BUILD",
                target="stm32c5",
                error_code="BUILD_FAILED",
                message=f"Build finished but '{built_bin}' was not generated.",
                output="\n".join(logs).strip(),
            )

        BUNDLED_FIRMWARE_BIN_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(built_bin, BUNDLED_FIRMWARE_BIN_PATH)
        size = built_bin.stat().st_size
        if log_cb:
            log_cb(f"STM32C5 firmware build OK: {built_bin.name} ({size} bytes).")
        return FirmwareActionResult(
            ok=True,
            action="BUILD",
            target="stm32c5",
            message=f"Built STM32C5 USB-CDC firmware ({size} bytes) cleanly.",
            bin_path=str(built_bin),
            bin_size_bytes=size,
            output="\n".join(logs).strip(),
        )
    except Exception as exc:
        return FirmwareActionResult(
            ok=False,
            action="BUILD",
            target="stm32c5",
            error_code="BUILD_FAILED",
            message=f"Firmware build exception: {exc}",
            output="\n".join(logs).strip(),
        )


def build_rp2040_firmware(
    log_cb: Callable[[str], None] | None = None,
) -> FirmwareActionResult:
    """Compile PCBCupid GLYPH-2040 (RP2040) firmware into UF2 using arduino-cli."""
    if IS_VERCEL:
        return FirmwareActionResult(
            ok=False,
            action="BUILD_RP2040",
            target="rp2040",
            error_code="HARDWARE_NOT_READY",
            message="RP2040 firmware build is disabled on cloud host.",
        )

    sketch_file = RP2040_SKETCH_DIR / "iris_iq_rp2040.ino"
    if not sketch_file.exists():
        return FirmwareActionResult(
            ok=False,
            action="BUILD_RP2040",
            target="rp2040",
            error_code="FIRMWARE_SOURCE_MISSING",
            message=f"GLYPH-RP2040 sketch not found at '{sketch_file}'.",
        )

    cli = find_arduino_cli()
    if not cli:
        return FirmwareActionResult(
            ok=False,
            action="BUILD_RP2040",
            target="rp2040",
            error_code="TOOLCHAIN_MISSING",
            message="arduino-cli.exe not found on Windows.",
        )

    RP2040_BIN_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [cli]
    if ARDUINO_CLI_CONFIG_PATH.exists():
        cmd += ["--config-file", str(ARDUINO_CLI_CONFIG_PATH)]
    cmd += [
        "compile",
        "--fqbn",
        RP2040_FQBN,
        "--output-dir",
        str(RP2040_BIN_DIR),
        str(RP2040_SKETCH_DIR),
    ]

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        if log_cb:
            log_cb(f"Compiling GLYPH-2040 (RP2040) firmware ({RP2040_FQBN})...")
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=180.0,
            creationflags=creationflags,
        )
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if proc.returncode != 0:
            return FirmwareActionResult(
                ok=False,
                action="BUILD_RP2040",
                target="rp2040",
                error_code="BUILD_FAILED",
                message=f"RP2040 compile failed (exit code {proc.returncode}).",
                flash_address="UF2",
                output=out,
            )

        uf2 = resolve_rp2040_uf2()
        if uf2 is None:
            return FirmwareActionResult(
                ok=False,
                action="BUILD_RP2040",
                target="rp2040",
                error_code="BUILD_FAILED",
                message="RP2040 compile finished but UF2 file was not produced.",
                flash_address="UF2",
                output=out,
            )

        size = uf2.stat().st_size
        if log_cb:
            log_cb(f"GLYPH-2040 UF2 built cleanly: {uf2.name} ({size} bytes).")
        return FirmwareActionResult(
            ok=True,
            action="BUILD_RP2040",
            target="rp2040",
            message=f"Built GLYPH-2040 UF2 firmware ({size} bytes) cleanly.",
            bin_path=str(uf2),
            bin_size_bytes=size,
            flash_address="UF2",
            output=out,
        )
    except Exception as exc:
        return FirmwareActionResult(
            ok=False,
            action="BUILD_RP2040",
            target="rp2040",
            error_code="BUILD_FAILED",
            message=f"RP2040 build exception: {exc}",
            flash_address="UF2",
        )


def flash_rp2040_uf2(
    drive_letter: str | None = None,
    log_cb: Callable[[str], None] | None = None,
    auto_build_if_missing: bool = True,
) -> FirmwareActionResult:
    """Copy verified IRIS-IQ RP2040 UF2 firmware onto the mounted RPI-RP2 bootloader drive."""
    if IS_VERCEL:
        return FirmwareActionResult(
            ok=False,
            action="FLASH_UF2",
            target="rp2040",
            error_code="HARDWARE_NOT_READY",
            message="RP2040 UF2 flashing requires running locally on Windows 11.",
            flash_address="UF2",
        )

    drives = detect_rp2040_uf2_drives()
    if drive_letter:
        norm = drive_letter.rstrip("\\/")
        drives = [d for d in drives if d.drive.upper() == norm.upper()] or drives

    if not drives:
        return FirmwareActionResult(
            ok=False,
            action="FLASH_UF2",
            target="rp2040",
            error_code="UF2_NOT_DETECTED",
            message="No RPI-RP2 UF2 bootloader drive detected. Hold BOOT, press RESET (or replug USB-C), then retry.",
            flash_address="UF2",
        )

    uf2 = resolve_rp2040_uf2()
    if uf2 is None and auto_build_if_missing:
        b = build_rp2040_firmware(log_cb=log_cb)
        if not b.ok:
            return FirmwareActionResult(
                ok=False,
                action="FLASH_UF2",
                target="rp2040",
                error_code=b.error_code or "BUILD_FAILED",
                message=f"RP2040 UF2 missing and compile failed: {b.message}",
                flash_address="UF2",
                output=b.output,
            )
        uf2 = resolve_rp2040_uf2()

    if uf2 is None or not uf2.exists():
        return FirmwareActionResult(
            ok=False,
            action="FLASH_UF2",
            target="rp2040",
            error_code="BINARY_MISSING",
            message=f"RP2040 UF2 firmware not found at '{RP2040_UF2_PATH}'. Click Build RP2040 first.",
            flash_address="UF2",
        )

    target_drive = drives[0].drive
    uf2_size = uf2.stat().st_size
    dest = Path(f"{target_drive}\\{uf2.name}")
    try:
        if log_cb:
            log_cb(f"Flashing {uf2.name} ({uf2_size} bytes) to GLYPH-2040 UF2 drive ({target_drive})...")
        shutil.copy2(uf2, dest)
        if log_cb:
            log_cb(f"UF2 copied to {dest}; GLYPH-2040 is rebooting into USB-CDC mode...")
        return FirmwareActionResult(
            ok=True,
            action="FLASH_UF2",
            target="rp2040",
            message=f"Flashed {uf2.name} ({uf2_size} bytes) to {target_drive}; GLYPH-2040 rebooting into USB-CDC.",
            bin_path=str(uf2),
            bin_size_bytes=uf2_size,
            flash_address="UF2",
        )
    except Exception as exc:
        # Note: Windows may drop the removable drive handle right as the last block finishes & RP2040 reboots!
        if "no longer" in str(exc).lower() or not Path(target_drive + "\\").exists():
            if log_cb:
                log_cb(f"RP2040 accepted UF2 and rebooted ({target_drive} unmounted).")
            return FirmwareActionResult(
                ok=True,
                action="FLASH_UF2",
                target="rp2040",
                message=f"Flashed {uf2.name} ({uf2_size} bytes) to {target_drive}; GLYPH-2040 rebooted into USB-CDC.",
                bin_path=str(uf2),
                bin_size_bytes=uf2_size,
                flash_address="UF2",
            )
        return FirmwareActionResult(
            ok=False,
            action="FLASH_UF2",
            target="rp2040",
            error_code="UF2_FLASH_FAILED",
            message=f"Failed copying UF2 to {target_drive}: {exc}",
            bin_path=str(uf2),
            bin_size_bytes=uf2_size,
            flash_address="UF2",
        )


def flash_dfu_firmware(
    log_cb: Callable[[str], None] | None = None,
    auto_build_if_missing: bool = True,
) -> FirmwareActionResult:
    """Verify binary & DFU presence, flash STM32C5 at 0x08000000 via USB DFU, verify, and start."""
    if IS_VERCEL:
        return FirmwareActionResult(
            ok=False,
            action="FLASH_DFU",
            target="stm32c5",
            error_code="HARDWARE_NOT_READY",
            message="USB DFU flashing requires running locally on Windows 11.",
        )

    cli = find_programmer_cli()
    if not cli:
        return FirmwareActionResult(
            ok=False,
            action="FLASH_DFU",
            target="stm32c5",
            error_code="PROGRAMMER_MISSING",
            message="STM32_Programmer_CLI.exe not found on Windows.",
        )

    bin_path, _ = resolve_firmware_bin()
    if bin_path is None and auto_build_if_missing:
        build_res = build_firmware(preset="Debug", log_cb=log_cb)
        if not build_res.ok:
            return FirmwareActionResult(
                ok=False,
                action="FLASH_DFU",
                target="stm32c5",
                error_code=build_res.error_code or "BUILD_FAILED",
                message=f"Firmware binary missing and build failed: {build_res.message}",
                output=build_res.output,
            )
        bin_path, _ = resolve_firmware_bin()

    if bin_path is None or not bin_path.exists():
        return FirmwareActionResult(
            ok=False,
            action="FLASH_DFU",
            target="stm32c5",
            error_code="BINARY_MISSING",
            message=f"Verified firmware binary not found at '{FIRMWARE_BIN_PATH}' or '{BUNDLED_FIRMWARE_BIN_PATH}'.",
        )

    bin_size = bin_path.stat().st_size
    if bin_size <= 0:
        return FirmwareActionResult(
            ok=False,
            action="FLASH_DFU",
            target="stm32c5",
            error_code="BINARY_INVALID",
            message=f"Firmware binary '{bin_path}' is empty.",
        )

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    logs: list[str] = []
    try:
        if log_cb:
            log_cb("Checking STM32 USB DFU bootloader presence...")
        scan = subprocess.run(
            [cli, "-l"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=5.0,
            creationflags=creationflags,
        )
        scan_out = ((scan.stdout or "") + "\n" + (scan.stderr or "")).strip()
        logs.append(scan_out)
        has_dfu = ("STM Device in DFU Mode" in scan_out) or (
            "No STM32 device in DFU mode connected" not in scan_out
            and "USB1" in scan_out
        )
        if not has_dfu:
            return FirmwareActionResult(
                ok=False,
                action="FLASH_DFU",
                target="stm32c5",
                error_code="DFU_NOT_DETECTED",
                message="No STM32 device detected in USB DFU mode. Put GLYPH-STM32C5 in DFU mode (hold BOOT/USER + press RESET) and retry.",
                bin_path=str(bin_path),
                bin_size_bytes=bin_size,
                output="\n".join(logs).strip(),
            )

        if log_cb:
            log_cb(
                f"Flashing {bin_path.name} ({bin_size} bytes) to {FIRMWARE_FLASH_ADDR} via USB DFU (-v -s)..."
            )
        prog = subprocess.run(
            [
                cli,
                "-c",
                "port=USB1",
                "-w",
                str(bin_path),
                FIRMWARE_FLASH_ADDR,
                "-v",
                "-s",
                FIRMWARE_FLASH_ADDR,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=30.0,
            creationflags=creationflags,
        )
        prog_out = ((prog.stdout or "") + "\n" + (prog.stderr or "")).strip()
        logs.append(prog_out)

        verified_ok = ("Download verified successfully" in prog_out) or (prog.returncode == 0)
        if not verified_ok:
            return FirmwareActionResult(
                ok=False,
                action="FLASH_DFU",
                target="stm32c5",
                error_code="DFU_FLASH_FAILED",
                message=f"DFU programming failed (exit code {prog.returncode}). Check USB cable and BOOT state.",
                bin_path=str(bin_path),
                bin_size_bytes=bin_size,
                output="\n".join(logs).strip(),
            )

        if log_cb:
            log_cb(
                f"DFU flash verified at {FIRMWARE_FLASH_ADDR} and application started at {FIRMWARE_FLASH_ADDR}."
            )
        return FirmwareActionResult(
            ok=True,
            action="FLASH_DFU",
            target="stm32c5",
            message=f"Flashed {bin_path.name} ({bin_size} bytes) at {FIRMWARE_FLASH_ADDR}, verified, and started STM32C5 firmware.",
            bin_path=str(bin_path),
            bin_size_bytes=bin_size,
            output="\n".join(logs).strip(),
        )
    except Exception as exc:
        return FirmwareActionResult(
            ok=False,
            action="FLASH_DFU",
            target="stm32c5",
            error_code="DFU_FLASH_FAILED",
            message=f"DFU flash exception: {exc}",
            bin_path=str(bin_path),
            bin_size_bytes=bin_size,
            output="\n".join(logs).strip(),
        )
