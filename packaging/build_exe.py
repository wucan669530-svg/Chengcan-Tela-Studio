"""Build standalone Windows desktop distribution for Chengcan's Tela Studio."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BUILD_DIR = ROOT_DIR / "build"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build standalone desktop distribution")
    parser.add_argument("--distpath", default=str(ROOT_DIR / "dist"))
    args = parser.parse_args()

    dist_root = Path(args.distpath).resolve()
    dist_dir = dist_root / "ChengcanTelaStudio"

    icon_path = ROOT_DIR / "assets" / "icon.ico"
    web_dir = ROOT_DIR / "app" / "web"
    schema_file = ROOT_DIR / "app" / "config_schema.json"
    entry_script = ROOT_DIR / "app" / "desktop.py"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--noconsole",
        "--clean",
        "--noconfirm",
        "--name",
        "ChengcanTelaStudio",
        "--distpath",
        str(dist_root),
        "--workpath",
        str(BUILD_DIR / "desktop_work"),
        "--specpath",
        str(BUILD_DIR),
        "--icon",
        str(icon_path),
        "--paths",
        str(ROOT_DIR / "app"),
        "--add-data",
        f"{web_dir};app\\web",
        "--add-data",
        f"{schema_file};app",
        "--add-data",
        f"{icon_path};app",
        "--collect-all",
        "webview",
        "--collect-all",
        "clr_loader",
        "--collect-all",
        "pythonnet",
        str(entry_script),
    ]
    print("Running:", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=str(ROOT_DIR), check=True)

    # Copy open-source docs and icon, and create clean empty runtime folders for release zip
    for fname in ("LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "README_ZH.md", "使用说明.txt"):
        src = ROOT_DIR / fname
        if src.is_file():
            shutil.copy2(src, dist_dir / fname)

    if icon_path.is_file():
        (dist_dir / "assets").mkdir(parents=True, exist_ok=True)
        shutil.copy2(icon_path, dist_dir / "assets" / "icon.ico")
    for s_name in ("sponsor_wechat.png", "sponsor_wechat.jpg", "sponsor_alipay.png", "sponsor_alipay.jpg"):
        sp_src = ROOT_DIR / "assets" / s_name
        if sp_src.is_file():
            (dist_dir / "assets").mkdir(parents=True, exist_ok=True)
            shutil.copy2(sp_src, dist_dir / "assets" / s_name)

    for rel in (
        "models/diffusion_models",
        "models/text_encoders",
        "models/vae",
        "models/loras",
        "models/dials",
        "models/controlnet",
        "models/upscalers",
        "models/refmods",
        "outputs",
        "tools/ffmpeg/bin",
        "engine",
    ):
        (dist_dir / rel).mkdir(parents=True, exist_ok=True)

    print(f"BUILD_DESKTOP_OK: {dist_dir}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
