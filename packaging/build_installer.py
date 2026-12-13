"""Build standalone Windows GUI installer and clean portable ZIP for distribution."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import os

ROOT_DIR = Path(__file__).resolve().parent.parent
DIST_APP_DIR = ROOT_DIR / "dist" / "ChengcanTelaStudio"
BUILD_PAYLOAD_DIR = ROOT_DIR / "build" / "installer_payload"
RELEASE_DIR = ROOT_DIR / "release"
APP_VERSION = "2.0.0"

FORBIDDEN_DIR_PREFIXES = ("user_data/", "engine/tela/", "models/diffusion_models/", "outputs/")
FORBIDDEN_EXTS = {".safetensors", ".gguf", ".pt", ".pth", ".onnx", ".mp4", ".png"}


def audit_clean_dist(dist_dir: Path) -> None:
    """Fail build if personal data, models, or outputs leaked into dist/ChengcanTelaStudio."""
    if not (dist_dir / "ChengcanTelaStudio.exe").is_file():
        raise FileNotFoundError(f"Missing {dist_dir / 'ChengcanTelaStudio.exe'}")
    if not (dist_dir / "assets" / "icon.ico").is_file():
        raise FileNotFoundError(f"Missing {dist_dir / 'assets' / 'icon.ico'}")

    home_win = str(Path.home()).lower()
    home_posix = Path.home().as_posix().lower()
    cur_user = os.environ.get("USERNAME", "").strip().lower()

    for p in dist_dir.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(dist_dir).as_posix()
        ext = p.suffix.lower()
        if ext in FORBIDDEN_EXTS and rel != "assets/icon.ico" and not rel.startswith("assets/sponsor_"):
            raise RuntimeError(f"Privacy/size guard blocked unexpected binary file in dist: {rel}")
        if any(rel.lower().startswith(pref) for pref in FORBIDDEN_DIR_PREFIXES):
            raise RuntimeError(f"Privacy/size guard blocked file inside {rel}")
        if p.name.lower() == "tela.exe" or p.name.lower() == "ffmpeg.exe":
            raise RuntimeError(f"Third-party binary {rel} must not be bundled in clean release dist!")
        if ext in {".txt", ".md", ".json", ".js", ".html", ".css", ".bat"}:
            txt_low = p.read_text(encoding="utf-8", errors="ignore").lower()
            if "comfy-desktop" in txt_low:
                raise RuntimeError(f"Found local ComfyUI desktop path leak in dist/{rel}")
            if home_win in txt_low or home_posix in txt_low:
                raise RuntimeError(f"Found local Windows home path leak in dist/{rel}")
            if cur_user and f"users\\{cur_user}" in txt_low:
                raise RuntimeError(f"Found local Windows user leak in dist/{rel}")

    print("CLEAN_DIST_AUDIT_OK", flush=True)


def pack_archives(dist_dir: Path) -> tuple[Path, Path]:
    """Create LZMA payload.zip for installer + Portable Win64 ZIP in release/."""
    BUILD_PAYLOAD_DIR.mkdir(parents=True, exist_ok=True)
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)

    payload_zip = BUILD_PAYLOAD_DIR / "payload.zip"
    portable_zip = RELEASE_DIR / f"ChengcanTelaStudio-v{APP_VERSION}-Portable-Win64.zip"

    # Note: Include empty skeleton dirs cleanly too
    all_items = sorted(dist_dir.rglob("*"))

    with zipfile.ZipFile(payload_zip, "w", compression=zipfile.ZIP_LZMA) as pz:
        for item in all_items:
            rel = item.relative_to(dist_dir).as_posix()
            if item.is_dir():
                pz.writestr(f"{rel}/", b"")
            else:
                pz.write(item, rel)

    with zipfile.ZipFile(portable_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as rz:
        for item in all_items:
            rel = f"ChengcanTelaStudio/{item.relative_to(dist_dir).as_posix()}"
            if item.is_dir():
                rz.writestr(f"{rel}/", b"")
            else:
                rz.write(item, rel)

    print(f"PAYLOAD_ZIP_OK: {payload_zip} ({payload_zip.stat().st_size / (1024*1024):.2f} MB)", flush=True)
    print(f"PORTABLE_ZIP_OK: {portable_zip} ({portable_zip.stat().st_size / (1024*1024):.2f} MB)", flush=True)
    return payload_zip, portable_zip


def build_setup_exe(payload_zip: Path) -> Path:
    """Package packaging/installer_gui.py + payload.zip into a single standalone Setup.exe."""
    icon_path = ROOT_DIR / "assets" / "icon.ico"
    installer_script = ROOT_DIR / "packaging" / "installer_gui.py"
    setup_name = f"ChengcanTelaStudio-Setup-v{APP_VERSION}"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--noconsole",
        "--clean",
        "--noconfirm",
        "--name",
        setup_name,
        "--icon",
        str(icon_path),
        "--distpath",
        str(RELEASE_DIR),
        "--workpath",
        str(ROOT_DIR / "build" / "installer_work"),
        "--specpath",
        str(ROOT_DIR / "build"),
        "--add-data",
        f"{payload_zip};.",
        "--add-data",
        f"{icon_path};.",
        str(installer_script),
    ]
    print("Running Setup Build:", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=str(ROOT_DIR), check=True)
    setup_exe = RELEASE_DIR / f"{setup_name}.exe"
    if not setup_exe.is_file():
        raise FileNotFoundError(f"Expected setup exe missing: {setup_exe}")
    print(f"SETUP_EXE_OK: {setup_exe} ({setup_exe.stat().st_size / (1024*1024):.2f} MB)", flush=True)
    return setup_exe


def write_checksums(files: list[Path]) -> Path:
    lines: list[str] = []
    for f in files:
        h = hashlib.sha256()
        with f.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1048576), b""):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {f.name}")
    out = RELEASE_DIR / "SHA256SUMS.txt"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"CHECKSUMS_OK: {out}", flush=True)
    return out


def _is_dist_locked(dist_app_dir: Path) -> bool:
    exe = dist_app_dir / "ChengcanTelaStudio.exe"
    if not exe.is_file():
        return False
    try:
        with exe.open("r+b"):
            return False
    except PermissionError:
        return True
    except Exception:
        return True


def main() -> int:
    # Build cleanly into dist/ unless dist/ChengcanTelaStudio.exe is currently open by user
    if _is_dist_locked(DIST_APP_DIR):
        stage_root = ROOT_DIR / "build" / "installer_dist"
        print("NOTE: dist/ChengcanTelaStudio.exe is currently running; staging clean installer payload in", stage_root, flush=True)
    else:
        stage_root = ROOT_DIR / "dist"
    staged_app_dir = stage_root / "ChengcanTelaStudio"

    # Step 1: Build fresh onedir desktop app
    build_exe_script = ROOT_DIR / "packaging" / "build_exe.py"
    subprocess.run([sys.executable, str(build_exe_script), "--distpath", str(stage_root)], cwd=str(ROOT_DIR), check=True)

    # Step 2: Strict leak & hygiene audit
    audit_clean_dist(staged_app_dir)

    # Step 3: Pack payload & portable zip
    payload_zip, portable_zip = pack_archives(staged_app_dir)

    # Step 4: Compile Setup.exe
    setup_exe = build_setup_exe(payload_zip)

    # Step 5: SHA256SUMS
    write_checksums([setup_exe, portable_zip])
    return 0


if __name__ == "__main__":
    sys.exit(main())
