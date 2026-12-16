"""Engine adapter for Tela Studio.

Encapsulates configuration management, environment setup, dynamic `tela.exe`
capability discovery, model/preset scanning, GPU monitoring, CLI command
generation, real-time log/progress parsing, and safe engine upgrades/rollbacks.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

def _resolve_bundle_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        cand = Path(getattr(sys, "_MEIPASS")) / "app"
        if cand.is_dir():
            return cand
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent


def _resolve_root_dir() -> Path:
    override = os.environ.get("TELA_STUDIO_ROOT", "").strip()
    if override:
        return Path(override).resolve()
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if not (exe_dir / "engine" / "tela" / "bin" / "tela.exe").is_file():
            dev_root = exe_dir.parent.parent
            if (dev_root / "engine" / "tela" / "bin" / "tela.exe").is_file():
                return dev_root
        return exe_dir
    return Path(__file__).resolve().parent.parent


def _is_dir_writable(path: Path) -> bool:
    """Return True if files can be created inside `path`."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".write_probe_{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def _resolve_data_dir(root_dir: Path) -> Path:
    """Use `root_dir` when writable (portable/per-user), else %LOCALAPPDATA%\\ChengcanTelaStudio."""
    if _is_dir_writable(root_dir):
        return root_dir
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    fallback = Path(local_app) / "ChengcanTelaStudio"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


BUNDLE_DIR = _resolve_bundle_dir()
ROOT_DIR = _resolve_root_dir()
DATA_DIR = _resolve_data_dir(ROOT_DIR)
APP_DIR = ROOT_DIR / "app"
ENGINE_ROOT = (
    ROOT_DIR / "engine"
    if (DATA_DIR == ROOT_DIR or (ROOT_DIR / "engine" / "tela" / "bin" / "tela.exe").is_file())
    else DATA_DIR / "engine"
)
ENGINE_DIR = ENGINE_ROOT / "tela"
USER_DATA_DIR = DATA_DIR / "user_data"
CONFIG_PATH = USER_DATA_DIR / "config.json"
CUSTOM_PRESETS_PATH = USER_DATA_DIR / "custom_presets.json"
PROMPT_TEMPLATES_PATH = USER_DATA_DIR / "prompt_templates.json"
CHARACTERS_PATH = USER_DATA_DIR / "characters.json"
FAVORITES_PATH = USER_DATA_DIR / "favorites.json"
UPLOADS_DIR = USER_DATA_DIR / "uploads"
CACHE_DIR = USER_DATA_DIR / "cache"
PROMPTS_DIR = USER_DATA_DIR / "prompts"
TOOLS_FFMPEG_BIN = (
    ROOT_DIR / "tools" / "ffmpeg" / "bin"
    if (DATA_DIR == ROOT_DIR or (ROOT_DIR / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe").is_file())
    else DATA_DIR / "tools" / "ffmpeg" / "bin"
)
SCHEMA_PATH = BUNDLE_DIR / "config_schema.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "models_dir": "models",
    "comfyui_models_dir": "",
    "outputs_dir": "outputs",
    "portable_cache": True,
    "vram_budget": "auto",
    "ram_budget": "auto",
    "preload_codecs": "auto",
    "hardware_profile": "auto",
    "theme": "dark",
    "language": "zh",
    "hf_mirror": "hf-mirror",
    "github_proxy": "",
    "github_repo": "wucan669530-svg/Chengcan-Tela-Studio",
    "sound_on_complete": True,
    "daemon_mode": False,
    "ui_mode": "simple",
    "extra_args_default": "",
}

MODEL_SUBDIRS = (
    "diffusion_models",
    "text_encoders",
    "vae",
    "loras",
    "dials",
    "controlnet",
    "upscalers",
    "latent_upscale_models",
    "upscale_models",
    "refmods",
)

WEIGHT_EXTENSIONS = {".safetensors", ".gguf", ".pt", ".pth", ".bin", ".onnx"}

_GPU_CACHE_LOCK = threading.Lock()
_GPU_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}


def ensure_directories() -> None:
    """Ensure required studio directories exist."""
    for base, rel in (
        (DATA_DIR, "models"),
        (DATA_DIR, "outputs"),
        (DATA_DIR, "user_data"),
        (DATA_DIR, "user_data/uploads"),
        (DATA_DIR, "user_data/cache"),
        (DATA_DIR, "user_data/prompts"),
    ):
        (base / rel).mkdir(parents=True, exist_ok=True)
    ENGINE_ROOT.mkdir(parents=True, exist_ok=True)
    for sub in MODEL_SUBDIRS:
        (DATA_DIR / "models" / sub).mkdir(parents=True, exist_ok=True)


def resolve_path(raw: str | Path, fallback: Path) -> Path:
    """Resolve relative paths against DATA_DIR while preserving absolute paths."""
    if not raw:
        return fallback
    p = Path(str(raw).strip().strip('"'))
    return p if p.is_absolute() else (DATA_DIR / p).resolve()


def get_tela_exe(engine_base: Path = ENGINE_DIR) -> Path:
    """Return path to tela.exe inside the given engine directory."""
    return engine_base / "bin" / "tela.exe"


def load_schema() -> dict[str, Any]:
    """Load declarative UI/mode schema."""
    with SCHEMA_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def auto_detect_comfyui_models() -> str:
    """Auto-detect an existing ComfyUI models directory containing weights."""
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    candidates = [
        Path(local_app) / "Comfy-Desktop" / "ComfyUI-Installs" / "ComfyUI" / "ComfyUI" / "models",
        Path(local_app) / "Comfy-Desktop" / "ComfyUI-Shared" / "models",
        Path.home() / "Documents" / "ComfyUI" / "models",
        Path.home() / "ComfyUI" / "models",
    ]
    for cand in candidates:
        dm = cand / "diffusion_models"
        if dm.is_dir() and any(dm.rglob("*.safetensors")):
            return str(cand)
    for cand in candidates:
        if cand.is_dir() and any(
            (cand / sub).is_dir() and any((cand / sub).rglob("*.safetensors"))
            for sub in ("diffusion_models", "text_encoders", "vae", "checkpoints")
        ):
            return str(cand)
    return ""


def load_config() -> dict[str, Any]:
    """Load persistent studio config merged with defaults."""
    ensure_directories()
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            with CONFIG_PATH.open("r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                cfg.update({k: v for k, v in loaded.items() if k in DEFAULT_CONFIG})
                if "comfyui_models_dir" not in loaded:
                    cfg["comfyui_models_dir"] = auto_detect_comfyui_models()
        except Exception:
            pass
    else:
        cfg["comfyui_models_dir"] = auto_detect_comfyui_models()
    return cfg


def save_config(updates: dict[str, Any]) -> dict[str, Any]:
    """Validate, merge, and save studio config."""
    cfg = load_config()
    for key in DEFAULT_CONFIG:
        if key not in updates:
            continue
        val = updates[key]
        if key in ("models_dir", "comfyui_models_dir", "outputs_dir", "extra_args_default", "github_proxy", "github_repo"):
            cfg[key] = str(val).strip()
        elif key in ("portable_cache", "sound_on_complete", "daemon_mode"):
            cfg[key] = bool(val)
        elif key == "ui_mode":
            cfg[key] = "pro" if str(val).strip().lower() == "pro" else "simple"
        elif key == "vram_budget":
            cfg[key] = str(val).strip() or "auto"
        elif key == "ram_budget":
            cfg[key] = str(val).strip() or "auto"
        elif key == "preload_codecs":
            p_val = str(val).strip().lower()
            cfg[key] = p_val if p_val in ("on", "off") else "auto"
        elif key == "hardware_profile":
            cfg[key] = str(val).strip() or "auto"
        elif key == "theme":
            cfg[key] = "light" if val == "light" else "dark"
        elif key == "language":
            cfg[key] = "en" if val == "en" else "zh"
        elif key == "hf_mirror":
            cfg[key] = "huggingface" if val == "huggingface" else "hf-mirror"
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CONFIG_PATH.open("w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    return cfg


def get_models_dir(config: dict[str, Any]) -> Path:
    return resolve_path(config.get("models_dir", "models"), DATA_DIR / "models")


def get_outputs_dir(config: dict[str, Any]) -> Path:
    return resolve_path(config.get("outputs_dir", "outputs"), DATA_DIR / "outputs")


def build_env(config: dict[str, Any]) -> dict[str, str]:
    """Build subprocess environment variables for running tela.exe cleanly."""
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"

    models_dir = get_models_dir(config)
    models_dir.mkdir(parents=True, exist_ok=True)
    env["TELA_MODELS"] = str(models_dir)

    comfy_raw = str(config.get("comfyui_models_dir", "")).strip()
    if comfy_raw:
        if comfy_raw.lower() == "off":
            env["COMFYUI_MODELS"] = "off"
        else:
            env["COMFYUI_MODELS"] = str(resolve_path(comfy_raw, ROOT_DIR))
    else:
        env.pop("COMFYUI_MODELS", None)

    outputs_dir = get_outputs_dir(config)
    outputs_dir.mkdir(parents=True, exist_ok=True)
    env["TELA_OUTPUT_DIR"] = str(outputs_dir)

    if config.get("portable_cache", True):
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        spill_dir = CACHE_DIR / "spill"
        spill_dir.mkdir(parents=True, exist_ok=True)
        env["TELA_CACHE"] = str(CACHE_DIR)
        env["TELA_SPILL_DIR"] = str(spill_dir)

    path_parts: list[str] = []
    tela_bin = ENGINE_DIR / "bin"
    if tela_bin.is_dir():
        path_parts.append(str(tela_bin))
    if TOOLS_FFMPEG_BIN.is_dir():
        path_parts.append(str(TOOLS_FFMPEG_BIN))
        ff_exe = TOOLS_FFMPEG_BIN / "ffmpeg.exe"
        fp_exe = TOOLS_FFMPEG_BIN / "ffprobe.exe"
        if ff_exe.is_file():
            env["TELA_FFMPEG"] = str(ff_exe)
        if fp_exe.is_file():
            env["TELA_FFPROBE"] = str(fp_exe)
    if path_parts:
        existing_path = env.get("PATH", "")
        env["PATH"] = os.pathsep.join(path_parts + ([existing_path] if existing_path else []))

    return env


def _run_subprocess(
    argv: list[str],
    env: dict[str, str] | None = None,
    timeout: int = 15,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a subprocess capturing UTF-8 output safely on Windows."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        argv,
        env=env,
        cwd=str(cwd or ROOT_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=creationflags,
    )


def get_engine_info(config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Inspect tela.exe --help and tela.exe doctor --json dynamically."""
    cfg = config or load_config()
    tela_exe = get_tela_exe()
    info: dict[str, Any] = {
        "installed": tela_exe.is_file(),
        "exe_path": str(tela_exe),
        "version": "unknown",
        "abi": "",
        "supported_flags": [],
        "doctor": None,
        "doctor_error": "",
    }
    if not tela_exe.is_file():
        info["doctor_error"] = "未找到 engine\\tela\\bin\\tela.exe"
        return info

    env = build_env(cfg)

    try:
        help_res = _run_subprocess([str(tela_exe), "--help"], env=env, timeout=10)
        help_text = f"{help_res.stdout}\n{help_res.stderr}"
        m = re.search(r"sfumato\s+tela\s+([0-9]+\.[0-9]+\.[0-9]+[^\s]*)\s*(?:\(([^)]+)\))?", help_text)
        if m:
            info["version"] = m.group(1)
            info["abi"] = m.group(2) or ""
        flags = sorted(set(re.findall(r"--[a-z0-9][a-z0-9-]*", help_text)))
        info["supported_flags"] = flags
    except Exception as exc:
        info["doctor_error"] = f"读取 tela --help 失败: {exc}"

    try:
        # Note: tela doctor --json exits with code 1 when ok=false (e.g. no models/ffmpeg),
        # while still printing valid JSON on stdout. Always parse stdout even if returncode != 0.
        doc_res = _run_subprocess([str(tela_exe), "doctor", "--json"], env=env, timeout=15)
        raw_json = (doc_res.stdout or "").strip()
        if raw_json:
            doctor_data = json.loads(raw_json)
            info["doctor"] = doctor_data
            if doctor_data.get("version"):
                info["version"] = str(doctor_data["version"])
        else:
            info["doctor_error"] = (doc_res.stderr or "").strip() or "tela doctor 未返回内容"
    except Exception as exc:
        info["doctor_error"] = f"执行 tela doctor 失败: {exc}"

    return info


def _parse_preset_file(path: Path) -> dict[str, Any]:
    """Parse a tela preset .txt key=value file."""
    data: dict[str, str] = {}
    try:
        for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip()
    except Exception:
        pass
    return {
        "id": path.stem,
        "name": path.stem,
        "source": "engine",
        "path": str(path),
        "settings": data,
    }


def load_custom_presets() -> list[dict[str, Any]]:
    """Load user-saved custom presets."""
    if not CUSTOM_PRESETS_PATH.exists():
        return []
    try:
        data = json.loads(CUSTOM_PRESETS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_custom_preset(preset: dict[str, Any]) -> list[dict[str, Any]]:
    """Save or update a user custom preset."""
    presets = load_custom_presets()
    pid = str(preset.get("id") or "").strip() or f"custom_{int(time.time())}"
    entry = {
        "id": pid,
        "name": str(preset.get("name") or pid).strip(),
        "source": "custom",
        "mode": str(preset.get("mode") or "ref2va"),
        "params": preset.get("params") or {},
        "updated_at": int(time.time()),
    }
    presets = [p for p in presets if p.get("id") != pid]
    presets.insert(0, entry)
    CUSTOM_PRESETS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_PRESETS_PATH.write_text(json.dumps(presets, ensure_ascii=False, indent=2), encoding="utf-8")
    return presets


def delete_custom_preset(preset_id: str) -> list[dict[str, Any]]:
    """Delete a user custom preset by ID."""
    presets = [p for p in load_custom_presets() if p.get("id") != preset_id]
    CUSTOM_PRESETS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_PRESETS_PATH.write_text(json.dumps(presets, ensure_ascii=False, indent=2), encoding="utf-8")
    return presets


def load_prompt_templates() -> list[dict[str, Any]]:
    """Load merged built-in schema prompt templates and user-saved templates."""
    builtin = list(load_schema().get("prompt_templates") or [])
    for item in builtin:
        item.setdefault("source", "builtin")
    user_list: list[dict[str, Any]] = []
    if PROMPT_TEMPLATES_PATH.exists():
        try:
            loaded = json.loads(PROMPT_TEMPLATES_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                user_list = loaded
        except Exception:
            pass
    return user_list + builtin


def save_prompt_template(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Save or update a user prompt template."""
    user_list: list[dict[str, Any]] = []
    if PROMPT_TEMPLATES_PATH.exists():
        try:
            loaded = json.loads(PROMPT_TEMPLATES_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                user_list = loaded
        except Exception:
            pass
    tid = str(entry.get("id") or "").strip() or f"tpl_{int(time.time())}_{uuid.uuid4().hex[:4]}"
    item = {
        "id": tid,
        "name": str(entry.get("name") or tid).strip(),
        "mode": str(entry.get("mode") or "ref2va").strip(),
        "desc": str(entry.get("desc") or "自定义提示词模板").strip(),
        "prompt": str(entry.get("prompt") or "").strip(),
        "source": "custom",
    }
    user_list = [t for t in user_list if t.get("id") != tid]
    user_list.insert(0, item)
    PROMPT_TEMPLATES_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROMPT_TEMPLATES_PATH.write_text(json.dumps(user_list, ensure_ascii=False, indent=2), encoding="utf-8")
    return load_prompt_templates()


def delete_prompt_template(template_id: str) -> list[dict[str, Any]]:
    """Delete a user-saved prompt template by ID."""
    user_list: list[dict[str, Any]] = []
    if PROMPT_TEMPLATES_PATH.exists():
        try:
            loaded = json.loads(PROMPT_TEMPLATES_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                user_list = [t for t in loaded if t.get("id") != template_id]
        except Exception:
            pass
    PROMPT_TEMPLATES_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROMPT_TEMPLATES_PATH.write_text(json.dumps(user_list, ensure_ascii=False, indent=2), encoding="utf-8")
    return load_prompt_templates()


def load_favorites() -> set[str]:
    """Load favorited output filenames."""
    if not FAVORITES_PATH.exists():
        return set()
    try:
        data = json.loads(FAVORITES_PATH.read_text(encoding="utf-8"))
        return set(str(x) for x in data) if isinstance(data, list) else set()
    except Exception:
        return set()


def toggle_favorite(filename: str) -> list[str]:
    """Toggle favorite state for a rendered output filename."""
    favs = load_favorites()
    if filename in favs:
        favs.remove(filename)
    else:
        favs.add(filename)
    ordered = sorted(favs)
    FAVORITES_PATH.parent.mkdir(parents=True, exist_ok=True)
    FAVORITES_PATH.write_text(json.dumps(ordered, ensure_ascii=False, indent=2), encoding="utf-8")
    return ordered


def _scan_dir_weights(root: Path) -> dict[str, list[dict[str, Any]]]:
    """Scan a model root directory across standard tela subdirectories."""
    found: dict[str, list[dict[str, Any]]] = {sub: [] for sub in MODEL_SUBDIRS}
    if not root.is_dir():
        return found
    for sub in MODEL_SUBDIRS:
        sub_dir = root / sub
        if not sub_dir.is_dir():
            continue
        for item in sorted(sub_dir.rglob("*")):
            if item.is_file() and (item.suffix.lower() in WEIGHT_EXTENSIONS or sub == "refmods"):
                rel = item.relative_to(sub_dir).as_posix()
                found[sub].append(
                    {
                        "name": rel,
                        "filename": item.name,
                        "path": str(item),
                        "size_mb": round(item.stat().st_size / (1024 * 1024), 1),
                        "root": str(root),
                    }
                )
            elif sub == "text_encoders" and item.is_dir():
                # Sharded text encoder directories (e.g. Qwen3-VL shards)
                has_shards = any(
                    f.is_file() and f.suffix.lower() in WEIGHT_EXTENSIONS
                    for f in item.iterdir()
                )
                if has_shards:
                    rel = item.relative_to(sub_dir).as_posix()
                    total_bytes = sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
                    found[sub].append(
                        {
                            "name": rel,
                            "filename": item.name,
                            "path": str(item),
                            "size_mb": round(total_bytes / (1024 * 1024), 1),
                            "root": str(root),
                        }
                    )
    return found


def inspect_safetensors_compat(path: Path) -> tuple[bool, str]:
    """Inspect a .safetensors header (<2ms) to check if it is a tela-compatible pruned checkpoint."""
    try:
        with path.open("rb") as fh:
            raw_len = fh.read(8)
            if len(raw_len) < 8:
                return True, ""
            hdr_len = struct.unpack("<Q", raw_len)[0]
            if hdr_len == 0 or hdr_len > 64 * 1024 * 1024:
                return True, ""
            hdr = json.loads(fh.read(hdr_len).decode("utf-8", errors="replace"))
    except Exception:
        # Fail-open only when unreadable (e.g. restricted sandbox)
        return True, ""

    if not isinstance(hdr, dict):
        return True, ""

    if any(
        k in hdr
        for k in ("adaln_t_table", "model.diffusion_model.adaln_t_table", "diffusion_model.adaln_t_table")
    ):
        return True, "Pruned 裁剪版（tela 兼容）"

    for k in ("blocks.0.adaln_proj.linear.weight", "model.diffusion_model.blocks.0.adaln_proj.linear.weight"):
        meta = hdr.get(k)
        if isinstance(meta, dict):
            shape = meta.get("shape") or []
            if len(shape) >= 2 and isinstance(shape[1], int) and shape[1] > 64:
                return False, "未裁剪版（缺 adaln_t_table），仅 ComfyUI 可用；tela 需要 *_pruned_* 版本"

    for k in ("time_embedder.proj_in.weight", "model.diffusion_model.time_embedder.proj_in.weight"):
        if k in hdr:
            return False, "未裁剪版（缺 adaln_t_table），仅 ComfyUI 可用；tela 需要 *_pruned_* 版本"

    return True, ""


def classify_lora_compat(entry: dict[str, Any]) -> tuple[bool, str, str]:
    """Classify a LoRA file as compatible MiniMax-H3 style/turbo or non-H3 architecture."""
    name = str(entry.get("name") or entry.get("filename") or "").lower()
    non_h3_tokens = (
        "krea", "flux", "sdxl", "sd15", "sd_1", "pony", "wan2", "wan_",
        "ltx", "qwen_image", "hunyuan", "cogvideo", "mochi", "illustrious", "noobai",
    )
    if any(tok in name for tok in non_h3_tokens) and "minimax" not in name and "h3" not in name:
        return False, "other", "非 MiniMax-H3 架构（仅 ComfyUI）"
    if any(tok in name for tok in ("turbo", "anyflow", "4step", "8step", "distill", "pika_h3_flex")):
        return True, "turbo", "加速 LoRA"
    return True, "style", "H3 风格/角色 LoRA"


def _resolve_checkpoint_disk_path(entry: dict[str, Any], roots: list[Path], disk_map: dict[str, str]) -> Path | None:
    """Resolve a checkpoint entry to an actual file path on disk."""
    raw = str(entry.get("path") or "").strip()
    if raw:
        p = Path(raw)
        if p.is_file():
            return p
    name = str(entry.get("name") or entry.get("filename") or "").strip()
    if name in disk_map:
        p = Path(disk_map[name])
        if p.is_file():
            return p
    for root in roots:
        cand = root / "diffusion_models" / name
        if cand.is_file():
            return cand
    return None


def scan_models(config: dict[str, Any], engine_info: dict[str, Any]) -> dict[str, Any]:
    """Scan local and ComfyUI model directories, presets, and readiness status."""
    doctor = engine_info.get("doctor") or {}
    doc_models = doctor.get("models") or {}
    media_info = doctor.get("media") or {}

    roots_to_scan: list[Path] = [get_models_dir(config)]
    comfy_raw = str(config.get("comfyui_models_dir", "")).strip()
    if comfy_raw and comfy_raw.lower() != "off":
        comfy_path = resolve_path(comfy_raw, ROOT_DIR)
        if comfy_path.is_dir() and comfy_path not in roots_to_scan:
            roots_to_scan.append(comfy_path)
    for r in doc_models.get("roots") or []:
        raw_root = r.get("path") if isinstance(r, dict) else r
        if not raw_root:
            continue
        rp = Path(str(raw_root))
        if rp.is_dir() and rp not in roots_to_scan:
            roots_to_scan.append(rp)

    merged: dict[str, list[dict[str, Any]]] = {sub: [] for sub in MODEL_SUBDIRS}
    seen_names: dict[str, set[str]] = {sub: set() for sub in MODEL_SUBDIRS}

    for root in roots_to_scan:
        scanned = _scan_dir_weights(root)
        for sub, entries in scanned.items():
            for entry in entries:
                if entry["name"] not in seen_names[sub]:
                    seen_names[sub].add(entry["name"])
                    merged[sub].append(entry)

    # Merge latent_upscale_models and upscale_models into upscalers view
    upscaler_entries: list[dict[str, Any]] = []
    seen_upscalers: set[str] = set()
    for sub in ("upscalers", "latent_upscale_models", "upscale_models"):
        for entry in merged.get(sub) or []:
            if entry["name"] not in seen_upscalers:
                seen_upscalers.add(entry["name"])
                upscaler_entries.append(entry)
    merged["upscalers"] = upscaler_entries

    # Prioritize doctor's verified checkpoints (which carry capabilities + format metadata)
    verified_ckpts: list[dict[str, Any]] = []
    seen_verified: set[str] = set()
    for entry in doc_models.get("checkpoints") or []:
        if isinstance(entry, dict):
            name = str(entry.get("name") or Path(str(entry.get("path") or "")).name).strip()
            if not name or name in seen_verified:
                continue
            seen_verified.add(name)
            size_mb = round(float(entry.get("bytes") or 0) / (1024 * 1024), 1)
            verified_ckpts.append(
                {
                    "name": name,
                    "filename": name,
                    "path": str(entry.get("path") or name),
                    "size_mb": size_mb,
                    "root": str(entry.get("source") or "doctor"),
                    "capabilities": entry.get("capabilities") or {},
                    "format": entry.get("format") or "",
                    "family": entry.get("family") or "",
                }
            )
        elif entry:
            name = Path(str(entry)).name
            if name and name not in seen_verified:
                seen_verified.add(name)
                verified_ckpts.append(
                    {"name": name, "filename": name, "path": str(entry), "size_mb": 0, "root": "doctor"}
                )

    # Merge remaining doctor components into merged lists
    doctor_map = {
        "text_encoders": doc_models.get("text_encoders") or [],
        "vae": doc_models.get("vaes") or [],
        "loras": doc_models.get("loras") or [],
    }
    for sub, items in doctor_map.items():
        for entry in items:
            raw_path = entry.get("path") or entry.get("name") if isinstance(entry, dict) else entry
            if not raw_path:
                continue
            name = Path(str(raw_path)).name
            if name and name not in seen_names[sub]:
                seen_names[sub].add(name)
                merged[sub].append(
                    {"name": name, "filename": name, "path": str(raw_path), "size_mb": 0, "root": "doctor"}
                )

    all_ckpts = verified_ckpts if verified_ckpts else merged["diffusion_models"]
    disk_ckpt_map = {e["name"]: e["path"] for e in merged["diffusion_models"]}
    for c in all_ckpts:
        real_path = _resolve_checkpoint_disk_path(c, roots_to_scan, disk_ckpt_map)
        if real_path is not None:
            c["path"] = str(real_path)
            compat_ok, compat_note = inspect_safetensors_compat(real_path)
        else:
            compat_ok, compat_note = True, ""
        c["tela_compatible"] = compat_ok
        c["compat_note"] = compat_note

    if verified_ckpts:
        video_ckpts = [
            c for c in all_ckpts if (c.get("capabilities") or {}).get("video") is True
        ] or [c for c in all_ckpts if "image" not in c["name"].lower()]
        image_ckpts = sorted(
            [c for c in all_ckpts if (c.get("capabilities") or {}).get("image") is True],
            key=lambda c: (1 if (c.get("capabilities") or {}).get("video") else 0, c["name"].lower()),
        ) or [c for c in all_ckpts if "image" in c["name"].lower()]
    else:
        video_ckpts = [c for c in all_ckpts if "image" not in c["name"].lower()]
        image_ckpts = [c for c in all_ckpts if "image" in c["name"].lower()]

    compatible_video_ckpts = [c for c in video_ckpts if c.get("tela_compatible", True)]
    compatible_image_ckpts = [c for c in image_ckpts if c.get("tela_compatible", True)]
    incompatible_ckpts = [c for c in all_ckpts if not c.get("tela_compatible", True)]

    default_video_ckpt = compatible_video_ckpts[0]["name"] if compatible_video_ckpts else ""
    default_ref2va = next(
        (c["name"] for c in compatible_video_ckpts if "ref2va" in c["name"].lower()),
        default_video_ckpt,
    )
    default_fl2va = next(
        (c["name"] for c in compatible_video_ckpts if "fl2va" in c["name"].lower()),
        default_ref2va,
    )
    default_t2va = next(
        (c["name"] for c in compatible_video_ckpts if "t2va" in c["name"].lower() or "ref2va" in c["name"].lower()),
        default_ref2va,
    )
    default_image_ckpt = compatible_image_ckpts[0]["name"] if compatible_image_ckpts else ""

    for l_entry in merged["loras"]:
        compat_ok, lora_kind, compat_note = classify_lora_compat(l_entry)
        l_entry["tela_compatible"] = compat_ok
        l_entry["lora_kind"] = lora_kind
        l_entry["compat_note"] = compat_note

    ckpt_names = {c["name"] for c in all_ckpts if c.get("tela_compatible", True)}
    lora_names = {l["name"] for l in merged["loras"] if l.get("tela_compatible", True)}

    engine_presets: list[dict[str, Any]] = []
    presets_dir = ENGINE_DIR / "presets"
    if presets_dir.is_dir():
        for p in sorted(presets_dir.glob("*.txt")):
            parsed = _parse_preset_file(p)
            settings = parsed.get("settings") or {}
            req_ckpt = settings.get("checkpoint", "").strip()
            req_lora = settings.get("lora", "").split(":", 1)[0].strip()
            ckpt_ok = (not req_ckpt) or (req_ckpt in ckpt_names)
            lora_ok = (not req_lora) or (req_lora.lower() == "none") or (req_lora in lora_names)
            parsed["available"] = ckpt_ok and lora_ok
            engine_presets.append(parsed)

    local_ff_ok = (TOOLS_FFMPEG_BIN / "ffmpeg.exe").is_file() and (TOOLS_FFMPEG_BIN / "ffprobe.exe").is_file()
    sys_ff_ok = bool(shutil.which("ffmpeg")) and bool(shutil.which("ffprobe"))
    ffmpeg_ok = (bool(media_info.get("ffmpeg")) and bool(media_info.get("ffprobe"))) or local_ff_ok or sys_ff_ok
    has_video_ckpt = len(compatible_video_ckpts) > 0
    has_image_ckpt = len(compatible_image_ckpts) > 0
    has_ckpt = has_video_ckpt or has_image_ckpt
    has_te = len(merged["text_encoders"]) > 0
    has_vae = len(merged["vae"]) > 0
    has_video_vae_dec = any("video_vae_int8" in v["name"].lower() for v in merged["vae"])

    missing_hints: list[str] = []
    if not has_ckpt and not incompatible_ckpts:
        missing_hints.append("缺少主模型：请将 MiniMax-H3 *_pruned_*.safetensors 放入 models\\diffusion_models（或挂载 ComfyUI models 目录）")
    elif not has_video_ckpt and incompatible_ckpts:
        missing_hints.append(
            f"视频模式缺少 Pruned 版主模型：检测到未裁剪模型（如 {incompatible_ckpts[0]['name']}），缺少 adaln_t_table，仅 ComfyUI 可用；tela 需放入 *_pruned_* 视频主模型"
            + ("（当前文生图 / 图像编辑已可用）" if has_image_ckpt else "")
        )
    elif not has_video_ckpt and has_image_ckpt:
        missing_hints.append("当前仅有图像主模型（文生图 / 图像编辑已可用），视频模式需补充 MiniMax-H3 *_pruned_* 视频主模型")
    if not has_te:
        missing_hints.append("缺少文本编码器：请将 Qwen3-VL 权重放入 models\\text_encoders")
    if not has_vae:
        missing_hints.append("缺少 VAE：请将视频/图像 VAE 放入 models\\vae")
    elif not has_video_vae_dec:
        missing_hints.append(
            "视频模式缺少 INT8 解码 VAE：tela 视频解码必需 minimax_h3_video_vae_int8_convrot.safetensors（约 2.6 GB，放入 models\\vae 或在模型下载器一键补齐）"
        )
    if not ffmpeg_ok:
        missing_hints.append("未检测到 FFmpeg/FFprobe：生成 MP4 视频需要 ffmpeg.exe 与 ffprobe.exe（可放入 tools\\ffmpeg\\bin\\）")

    return {
        "roots": [str(r) for r in roots_to_scan],
        "models_dir": str(get_models_dir(config)),
        "diffusion_models": all_ckpts,
        "video_checkpoints": video_ckpts,
        "image_checkpoints": image_ckpts,
        "incompatible_checkpoints": incompatible_ckpts,
        "default_checkpoints": {
            "video": default_ref2va,
            "ref2va": default_ref2va,
            "t2va": default_t2va,
            "fl2va": default_fl2va,
            "extend": default_ref2va,
            "dub": default_ref2va,
            "image": default_image_ckpt,
            "edit": default_image_ckpt,
        },
        "text_encoders": merged["text_encoders"],
        "vae": merged["vae"],
        "loras": merged["loras"],
        "dials": merged["dials"],
        "controlnet": merged["controlnet"],
        "upscalers": merged["upscalers"],
        "refmods": merged["refmods"],
        "engine_presets": engine_presets,
        "custom_presets": load_custom_presets(),
        "readiness": {
            "has_checkpoint": has_ckpt,
            "has_video_checkpoint": has_video_ckpt,
            "has_image_checkpoint": has_image_ckpt,
            "has_text_encoder": has_te,
            "has_vae": has_vae,
            "has_video_vae_dec": has_video_vae_dec,
            "has_ffmpeg": ffmpeg_ok,
            "ready_for_video": has_video_ckpt and has_te and has_video_vae_dec and ffmpeg_ok,
            "ready_for_image": has_image_ckpt and has_te and has_vae,
            "missing_hints": missing_hints,
        },
    }


def get_system_memory() -> dict[str, Any]:
    """Query host physical & virtual memory via Windows GlobalMemoryStatusEx."""
    mem: dict[str, Any] = {
        "ram_total_mb": 0,
        "ram_avail_mb": 0,
        "ram_total_gb": 0.0,
        "ram_avail_gb": 0.0,
        "pagefile_avail_mb": 0,
    }
    if os.name != "nt":
        return mem
    try:
        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = _MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            total_mb = int(stat.ullTotalPhys // (1024 * 1024))
            avail_mb = int(stat.ullAvailPhys // (1024 * 1024))
            page_avail_mb = int(stat.ullAvailPageFile // (1024 * 1024))
            mem = {
                "ram_total_mb": total_mb,
                "ram_avail_mb": avail_mb,
                "ram_total_gb": round(total_mb / 1024, 1),
                "ram_avail_gb": round(avail_mb / 1024, 1),
                "pagefile_avail_mb": page_avail_mb,
            }
    except Exception:
        pass
    return mem


def _arch_label_from_cc(cc: int) -> str:
    if cc >= 120:
        return "Blackwell"
    if cc >= 89:
        return "Ada"
    if cc >= 80:
        return "Ampere"
    if cc >= 75:
        return "Turing"
    return ""


def get_gpu_status(force: bool = False) -> dict[str, Any]:
    """Query live GPU stats via nvidia-smi with a 2-second cache."""
    now = time.time()
    with _GPU_CACHE_LOCK:
        if not force and _GPU_CACHE["data"] is not None and (now - _GPU_CACHE["ts"]) < 2.0:
            return _GPU_CACHE["data"]

    status: dict[str, Any] = {
        "available": False,
        "name": "未检测到 NVIDIA GPU",
        "vram_used_mb": 0,
        "vram_total_mb": 0,
        "vram_free_mb": 0,
        "util_pct": 0,
        "temp_c": 0,
        "cc": 0,
        "arch_label": "",
    }
    try:
        res = _run_subprocess(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu,compute_cap",
                "--format=csv,noheader,nounits",
            ],
            timeout=3,
        )
        if res.returncode != 0 or not res.stdout.strip():
            res = _run_subprocess(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
                    "--format=csv,noheader,nounits",
                ],
                timeout=3,
            )
        if res.returncode == 0 and res.stdout.strip():
            first_line = res.stdout.strip().splitlines()[0]
            parts = [p.strip() for p in first_line.split(",")]
            if len(parts) >= 5:
                used = int(float(parts[1]))
                total = int(float(parts[2]))
                cc = 0
                if len(parts) >= 6 and parts[5]:
                    try:
                        cc_parts = parts[5].split(".")
                        cc = int(cc_parts[0]) * 10 + (int(cc_parts[1]) if len(cc_parts) > 1 else 0)
                    except (ValueError, IndexError):
                        cc = 0
                status = {
                    "available": True,
                    "name": parts[0],
                    "vram_used_mb": used,
                    "vram_total_mb": total,
                    "vram_free_mb": max(0, total - used),
                    "util_pct": int(float(parts[3])),
                    "temp_c": int(float(parts[4])),
                    "cc": cc,
                    "arch_label": _arch_label_from_cc(cc),
                }
    except Exception:
        pass

    with _GPU_CACHE_LOCK:
        _GPU_CACHE["ts"] = now
        _GPU_CACHE["data"] = status
    return status


def classify_hardware_profile(vram_total_mb: int, ram_total_mb: int) -> str:
    """Classify host VRAM + system RAM capacity into one of the 9 adaptation profiles."""
    if vram_total_mb <= 0:
        return "vram8_ram16"
    if vram_total_mb < 7000:
        return "vram6_low"
    if vram_total_mb < 10000:
        return "vram8_ram16" if ram_total_mb < 22000 else "vram8_ram32"
    if vram_total_mb < 14000:
        return "vram12_ram16" if ram_total_mb < 22000 else "vram12_ram32"
    if vram_total_mb < 20000:
        if ram_total_mb < 22000:
            return "vram16_ram16"
        if ram_total_mb < 48000:
            return "vram16_ram32"
        return "vram16_ram64"
    return "vram24_plus"


def detect_hardware_profile(
    config: dict[str, Any] | None = None,
    engine_info: dict[str, Any] | None = None,
    gpu: dict[str, Any] | None = None,
    models_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Detect GPU/RAM/disk capacity, select the matching profile, and emit hardware warnings."""
    cfg = config or load_config()
    doc = (engine_info or {}).get("doctor") or {}
    doc_gpu = doc.get("gpu") or {}
    doc_host = doc.get("host") or {}

    live_gpu = dict(gpu or get_gpu_status())
    if not live_gpu.get("cc") and doc_gpu.get("cc"):
        live_gpu["cc"] = int(doc_gpu["cc"])
        live_gpu["arch_label"] = _arch_label_from_cc(live_gpu["cc"])
    if not live_gpu.get("vram_total_mb") and doc_gpu.get("vram_total_mb"):
        live_gpu["vram_total_mb"] = int(doc_gpu["vram_total_mb"])
        live_gpu["vram_free_mb"] = int(doc_gpu.get("vram_free_mb") or 0)
        if doc_gpu.get("name"):
            live_gpu["name"] = str(doc_gpu["name"])
            live_gpu["available"] = bool(doc_gpu.get("ok", True))

    mem = get_system_memory()
    if not mem.get("ram_total_mb") and doc_host.get("ram_total_mb"):
        total_mb = int(doc_host["ram_total_mb"])
        avail_mb = int(doc_host.get("ram_avail_mb") or 0)
        mem["ram_total_mb"] = total_mb
        mem["ram_avail_mb"] = avail_mb
        mem["ram_total_gb"] = round(total_mb / 1024, 1)
        mem["ram_avail_gb"] = round(avail_mb / 1024, 1)

    spill_probe = CACHE_DIR if CACHE_DIR.exists() else ROOT_DIR
    try:
        disk_free_gb = round(shutil.disk_usage(spill_probe).free / (1024 ** 3), 1)
    except Exception:
        disk_free_gb = 0.0

    schema = load_schema()
    profiles: list[dict[str, Any]] = list(schema.get("hardware_profiles") or [])
    profile_map = {p["id"]: p for p in profiles if "id" in p}

    vram_mb = int(live_gpu.get("vram_total_mb") or 0)
    ram_mb = int(mem.get("ram_total_mb") or 0)
    detected_id = classify_hardware_profile(vram_mb, ram_mb)

    cfg_profile = str(cfg.get("hardware_profile") or "auto").strip()
    is_auto = cfg_profile == "auto" or cfg_profile not in profile_map
    active_id = detected_id if is_auto else cfg_profile
    active_profile = dict(profile_map.get(active_id) or (profiles[0] if profiles else {}))

    warnings_zh: list[str] = []
    warnings_en: list[str] = []

    if not live_gpu.get("available"):
        warnings_zh.append("未检测到 NVIDIA GPU 或驱动不可用，已按保守低配置（8G+16G 安全参数）预设。")
        warnings_en.append("No NVIDIA GPU detected; fell back to conservative safe parameters.")

    min_spill = float((active_profile.get("safe_limits") or {}).get("min_spill_gb") or 20)
    if disk_free_gb > 0 and disk_free_gb < min_spill:
        warnings_zh.append(
            f"缓存/溢出目录所在磁盘仅剩 {disk_free_gb} GB（建议 ≥ {int(min_spill)} GB），长视频可能触发磁盘空间不足。"
        )
        warnings_en.append(
            f"Spill/cache drive has only {disk_free_gb} GB free (recommended >= {int(min_spill)} GB)."
        )

    if ram_mb > 0 and ram_mb < 22000 and vram_mb >= 20000:
        warnings_zh.append(
            "显存充裕（≥20GB）但系统内存偏小（≤16GB）：建议限制 --ram-budget 10gb 并关闭编解码预加载。"
        )
        warnings_en.append(
            "High VRAM (>=20GB) paired with <=16GB RAM: set --ram-budget 10gb and preload-codecs=off."
        )

    if ram_mb > 0 and ram_mb < 22000 and models_info:
        te_names = [str(t.get("name") or "").lower() for t in (models_info.get("text_encoders") or [])]
        has_int8_te = any("int8" in n for n in te_names)
        has_int4_te = any("int4" in n for n in te_names)
        if has_int8_te and not has_int4_te:
            warnings_zh.append(
                "检测到 16G 内存环境下安装了 25.8G INT8 文本编码器，建议在模型下载器补充 14.7G 的 qwen3vl_32b_minimax_h3_int4.safetensors 以防爆内存。"
            )
            warnings_en.append(
                "16GB RAM detected with 25.8GB INT8 text encoder; consider downloading the 14.7GB INT4 text encoder."
            )

    cc = int(live_gpu.get("cc") or 0)
    if cc == 75:
        warnings_zh.append("检测到 Turing 架构显卡 (sm_75)，tela 0.5.20 已原生支持，但建议优先使用 INT4 模型与 480P。")
        warnings_en.append("Turing GPU (sm_75) detected; supported in tela 0.5.20+, INT4 + 480P recommended.")
    elif cc >= 120:
        warnings_zh.append("检测到 Blackwell 架构显卡 (sm_120+)，支持原生 NVFP4 超高速量化推理。")
        warnings_en.append("Blackwell GPU (sm_120+) detected; supports native NVFP4 inference.")

    return {
        "gpu": live_gpu,
        "memory": mem,
        "disk": {"path": str(spill_probe), "free_gb": disk_free_gb},
        "mode": "auto" if is_auto else "manual",
        "detected_profile_id": detected_id,
        "active_profile_id": active_id,
        "active_profile": active_profile,
        "profiles": profiles,
        "warnings_zh": warnings_zh,
        "warnings_en": warnings_en,
    }


def detect_recommended_cuda_tag() -> str:
    """Detect whether the host NVIDIA driver supports CUDA 13.0+ (cu134) or fallback (cu128)."""
    try:
        res = _run_subprocess(["nvidia-smi"], timeout=3)
        text = f"{res.stdout}\n{res.stderr}"
        m = re.search(r"CUDA(?:\s+UMD)?\s+Version:\s*([0-9]+)\.([0-9]+)", text)
        if m:
            major = int(m.group(1))
            if major >= 13:
                return "cu134"
            return "cu128"
    except Exception:
        pass
    return "cu128"


def _ps_quote(arg: str) -> str:
    """Format a single CLI argument cleanly for copyable PowerShell commands."""
    if not arg:
        return '""'
    if re.fullmatch(r"[A-Za-z0-9_./:\\=-]+", arg):
        return arg
    escaped = arg.replace('"', '`"')
    return f'"{escaped}"'


def _resolve_media_path(raw: str) -> str:
    """Resolve an uploaded filename or path to an existing absolute path."""
    p = Path(raw)
    if p.is_absolute():
        return str(p)
    candidate = UPLOADS_DIR / p.name
    if candidate.exists():
        return str(candidate)
    return str(resolve_path(raw, UPLOADS_DIR))


def _compute_video_frames(params: dict[str, Any]) -> int:
    """Compute 4k+1 aligned video frame count at 24fps, honoring explicit frame overrides."""
    if params.get("frames") not in (None, ""):
        try:
            f = int(params["frames"])
            if f > 0:
                return f
        except (TypeError, ValueError):
            pass
    try:
        seconds = float(params.get("duration_seconds") if params.get("duration_seconds") not in (None, "") else 5)
    except (TypeError, ValueError):
        seconds = 5.0
    seconds = max(0.25, seconds)
    approx = round(seconds * 24)
    # Snap to nearest 4k + 1 (e.g. 37, 73, 121, 145, 193, 241)
    k = max(1, round((approx - 1) / 4))
    return k * 4 + 1


def _resolve_edit_prompt(prompt_text: str, mode_id: str, has_canvas: bool) -> str:
    """Ensure image edit prompts explicitly reference `<Picture 1>` when a source canvas is provided."""
    text = str(prompt_text or "").strip()
    if mode_id == "edit" and has_canvas and text and "<picture 1>" not in text.lower():
        if any("\u4e00" <= ch <= "\u9fff" for ch in text):
            return f"基于 <Picture 1> 进行图像编辑，保持未提及区域与主体不变：{text}"
        return f"Based on <Picture 1>, edit the image while keeping unmentioned parts unchanged: {text}"
    return text


def _format_mask_spec(raw_mask: str) -> str:
    """Resolve mask path and apply smooth edge feathering unless caller supplied explicit mask flags."""
    resolved = _resolve_media_path(raw_mask)
    tail = resolved.replace("\\", "/").rsplit("/", 1)[-1]
    if ":" not in tail:
        return f"{resolved}:feather=12"
    return resolved


def _resolve_ref_specs(params: dict[str, Any], mode_meta: dict[str, Any]) -> list[str]:
    """Resolve normalized `--ref` specs for CLI and `tela serve` payloads."""
    specs: list[str] = []
    seen_paths: set[str] = set()
    if mode_meta.get("supports_canvas"):
        canvas_raw = str(params.get("canvas") or "").strip()
        if canvas_raw:
            canvas_resolved = _resolve_media_path(canvas_raw)
            specs.append(f"{canvas_resolved}:match")
            seen_paths.add(canvas_resolved.lower())
    for ref in params.get("refs") or []:
        raw_path = str(ref.get("path") or "").strip()
        if not raw_path:
            continue
        media_kind = str(ref.get("kind") or "image").lower()
        if not mode_meta["supports_refs"] and not (mode_meta["is_video"] and media_kind == "audio"):
            continue
        resolved = _resolve_media_path(raw_path)
        if resolved.lower() in seen_paths:
            continue
        seen_paths.add(resolved.lower())
        ref_mode = str(ref.get("mode") or "match").lower()
        spec = resolved
        if media_kind == "audio":
            spec = resolved
        elif media_kind == "video":
            if ref_mode == "prompt":
                spec = f"{resolved}:prompt"
        else:
            if ref_mode in ("match", "max", "prompt"):
                spec = f"{resolved}:{ref_mode}"
        specs.append(spec)
    return specs


def _snap32(raw_val: Any, fallback: int) -> int:
    try:
        v = int(float(raw_val))
        snapped = ((v + 16) // 32) * 32
        return max(256, min(4096, snapped))
    except (TypeError, ValueError):
        return fallback


def _resolve_dimensions(params: dict[str, Any], schema: dict[str, Any]) -> tuple[int, int]:
    res_tier = str(params.get("resolution") or "720p").lower()
    if res_tier == "1.5k":
        res_tier = "2k"
    ratio = str(params.get("aspect_ratio") or "16:9")
    all_presets: dict[str, Any] = {}
    all_presets.update(schema.get("resolution_presets") or {})
    all_presets.update(schema.get("image_resolution_presets") or {})
    if res_tier in ("custom", "match_source"):
        fallback_obj = all_presets.get("1k") or all_presets.get("720p") or {}
        dims = fallback_obj.get("ratios", {}).get(ratio, {"width": 1280, "height": 704})
        return (
            _snap32(params.get("width"), _snap32(dims["width"], 1280)),
            _snap32(params.get("height"), _snap32(dims["height"], 704)),
        )
    res_obj = all_presets.get(res_tier) or all_presets.get("720p") or {}
    dims = res_obj.get("ratios", {}).get(ratio, {"width": 1280, "height": 704})
    if params.get("width") not in (None, "") and params.get("height") not in (None, ""):
        return (
            _snap32(params.get("width"), _snap32(dims["width"], 1280)),
            _snap32(params.get("height"), _snap32(dims["height"], 704)),
        )
    return _snap32(dims["width"], 1280), _snap32(dims["height"], 704)


def _resolve_sampling_params(
    params: dict[str, Any],
    mode_meta: dict[str, Any],
    tier: dict[str, Any],
    schema: dict[str, Any],
) -> tuple[str | None, str | None, int | None, Any, str | None]:
    """Return `(sampler, knots, steps, cfg, shift)` honoring mode defaults and explicit user overrides."""
    user_sampler = str(params.get("sampler") or "").strip()
    user_knots = str(params.get("knots") or "").strip()
    user_steps_raw = str(params.get("steps") if params.get("steps") is not None else "").strip()
    user_steps: int | None = None
    if user_steps_raw:
        try:
            user_steps = max(1, min(100, int(float(user_steps_raw))))
        except (TypeError, ValueError):
            user_steps = None
    user_cfg = params.get("cfg") if params.get("cfg") not in (None, "") else None
    user_shift = str(params.get("shift") or "").strip()

    if mode_meta["is_video"]:
        tp = tier["params"]
        sampler = user_sampler or str(tp["sampler"])
        cfg_val = user_cfg if user_cfg is not None else tp["cfg"]
        shift = user_shift or str(tp["shift"])
        if user_knots:
            return sampler, user_knots, None, cfg_val, shift
        if user_steps is not None:
            return sampler, None, user_steps, cfg_val, shift
        tier_knots = str(tp.get("knots") or "").strip()
        if tier_knots:
            return sampler, tier_knots, None, cfg_val, shift
        return sampler, None, int(tp["steps"]), cfg_val, shift

    quality_id = str(params.get("quality_tier") or "balanced")
    img_tiers = {t["id"]: t for t in (schema.get("image_quality_tiers") or [])}
    ip = (img_tiers.get(quality_id) or {}).get("params") or {"native_pdd": True}
    if ip.get("native_pdd"):
        return (
            user_sampler or None,
            user_knots or None,
            None if user_knots else user_steps,
            user_cfg,
            user_shift or None,
        )

    sampler = user_sampler or str(ip.get("sampler") or "euler")
    cfg_val = user_cfg if user_cfg is not None else ip.get("cfg", 1.0)
    shift = user_shift or str(ip.get("shift") or "12/3")
    if user_knots:
        return sampler, user_knots, None, cfg_val, shift
    if user_steps is not None:
        return sampler, None, user_steps, cfg_val, shift
    return sampler, None, int(ip.get("steps") or 8), cfg_val, shift


def _resolve_checkpoint_and_preset(
    params: dict[str, Any],
    mode_id: str,
    mode_meta: dict[str, Any],
    tier: dict[str, Any],
    models_info: dict[str, Any] | None,
) -> tuple[str, str]:
    preset_val = str(params.get("preset") or "").strip()
    available_presets = {
        p["id"]: bool(p.get("available", True))
        for p in (models_info or {}).get("engine_presets", [])
    }
    if not preset_val and params.get("use_tier_preset", True):
        preferred = tier.get("preferred_presets", {}).get(mode_id)
        if preferred and available_presets.get(preferred, False):
            preset_val = preferred

    ckpt_val = str(params.get("checkpoint") or "").strip()
    if not ckpt_val and not preset_val and models_info:
        defaults = models_info.get("default_checkpoints") or {}
        ckpt_val = str(
            defaults.get(mode_id) or defaults.get("video" if mode_meta["is_video"] else "image") or ""
        ).strip()
    return ckpt_val, preset_val


def build_serve_render_payload(
    params: dict[str, Any],
    config: dict[str, Any],
    output_path: Path,
    models_info: dict[str, Any] | None = None,
    resolved_seed: int | None = None,
) -> dict[str, Any]:
    """Build a JSON payload for warm `tela serve` POST /render with fallback signaling."""
    schema = load_schema()
    modes = {m["id"]: m for m in schema["modes"]}
    mode_id = str(params.get("mode") or "ref2va")
    if mode_id not in modes:
        mode_id = "ref2va"
    mode_meta = modes[mode_id]

    quality_id = str(params.get("quality_tier") or "balanced")
    tiers = {t["id"]: t for t in schema["quality_tiers"]}
    tier = tiers.get(quality_id, tiers["balanced"])

    ckpt_val, preset_val = _resolve_checkpoint_and_preset(params, mode_id, mode_meta, tier, models_info)
    width, height = _resolve_dimensions(params, schema)
    frames = _compute_video_frames(params) if mode_meta["is_video"] else 1

    extra_raw = " ".join(
        x for x in (str(config.get("extra_args_default") or "").strip(), str(params.get("extra_args") or "").strip()) if x
    )
    has_canvas = bool(mode_meta["supports_canvas"] and str(params.get("canvas") or "").strip())
    has_mask = bool(mode_meta["supports_canvas"] and str(params.get("mask") or "").strip())
    has_cli_only = any(
        (
            bool(extra_raw),
            bool(preset_val),
            bool(str(params.get("controlnet") or "").strip()),
            bool(str(params.get("upscaler") or "").strip() and str(params.get("upscaler")).strip() != "off"),
            bool(str(params.get("dial") or "").strip()),
            bool(str(params.get("refmod") or "").strip()),
            bool(mode_meta["supports_first_last"]),
            bool(mode_meta.get("supports_extend")),
            bool(mode_meta.get("supports_dub")),
            bool(str(params.get("extend_video") or "").strip()),
            bool(str(params.get("dub_video") or "").strip()),
            bool(params.get("facefix")),
            bool(str(params.get("diff_diffusion") or "").strip()),
            bool(str(params.get("guidance") or "").strip()),
            bool(str(params.get("slg") or "").strip()),
            has_mask,
            bool(str(params.get("first_frame") or "").strip()),
            bool(str(params.get("last_frame") or "").strip()),
        )
    )

    tier_params = tier["params"]
    sampler, knots_val, steps_val, cfg_val, shift_val = _resolve_sampling_params(params, mode_meta, tier, schema)
    seed = resolved_seed if resolved_seed is not None else params.get("seed")
    seed_int = -1 if seed in (None, "", -1, "-1") else int(seed)

    options: list[str] = []
    if sampler:
        options.append(f"sampler={sampler}")
    if knots_val:
        options.append(f"knots={knots_val}")
    elif steps_val is not None:
        options.append(f"steps={int(steps_val)}")
    if shift_val:
        options.append(f"shift={shift_val}")

    spark = str(params.get("spark") or tier_params.get("spark") or "on").strip()
    if spark in ("on", "off"):
        options.append(f"spark={spark}")
    reblock_reuse = str(params.get("spark_reblock_reuse") or "").strip()
    if reblock_reuse in ("on", "off"):
        options.append(f"spark-reblock-reuse={reblock_reuse}")
    refiner_residency = str(params.get("refiner_residency") or "").strip().lower()
    if refiner_residency in ("auto", "host"):
        options.append(f"refiner-residency={refiner_residency}")

    if mode_meta["supports_audio"]:
        audio_mode = str(params.get("audio_mode") or "generate").strip()
        audio_file = str(params.get("audio_file") or "").strip()
        audio_start = str(params.get("audio_start") if params.get("audio_start") is not None else "").strip()
        audio_end = str(params.get("audio_end") if params.get("audio_end") is not None else "").strip()
        win = ""
        if audio_start and audio_end:
            try:
                if float(audio_start) >= 0 and float(audio_end) > float(audio_start):
                    win = f":{audio_start}-{audio_end}"
            except (TypeError, ValueError):
                win = ""
        if audio_mode == "custom" and audio_file:
            options.append(f"audio={_resolve_media_path(audio_file)}{win}")
        elif audio_mode == "forced":
            options.append(f"audio=forced{win}")
        elif audio_mode in ("generate", "none"):
            options.append(f"audio={audio_mode}")

    lora_file = str(params.get("lora") or "").strip()
    if lora_file:
        if lora_file.lower() == "none":
            options.append("lora=none")
        else:
            l_str = str(params.get("lora_strength") or "1.0").strip()
            l_mode = str(params.get("lora_mode") or "").strip()
            options.append(f"lora={lora_file}:{l_str}" + (f":{l_mode}" if l_mode else ""))

    style_lora = str(params.get("style_lora") or "").strip()
    if style_lora and style_lora.lower() != "none" and style_lora != lora_file:
        s_str = str(params.get("style_lora_strength") or "0.75").strip()
        s_mode = str(params.get("style_lora_mode") if params.get("style_lora_mode") is not None else "branch").strip()
        options.append(f"lora={style_lora}:{s_str}" + (f":{s_mode}" if s_mode else ""))

    text_enc = str(params.get("text_encoder") or "").strip()
    if text_enc:
        options.append(f"text-encoder={text_enc}")

    quant_cfg = params.get("quant") or {}
    for part_key, opt_key in (("dit", "dit"), ("text", "text"), ("vae_video_dec", "vae-video-dec"), ("attn", "attn")):
        if part_key == "vae_video_dec" and not mode_meta["is_video"]:
            continue
        qval = str(quant_cfg.get(part_key) or "auto").strip()
        if qval and qval != "auto":
            options.append(f"{opt_key}={qval}")

    payload: dict[str, Any] = {
        "prompt": _resolve_edit_prompt(params.get("prompt") or "", mode_id, has_canvas),
        "out": str(output_path),
        "width": width,
        "height": height,
        "frames": frames,
        "seed": seed_int,
    }
    if cfg_val is not None:
        payload["cfg"] = float(cfg_val)
    neg_text = str(params.get("prompt_neg") or "").strip()
    if neg_text:
        payload["prompt_neg"] = neg_text
    if mode_meta["is_video"] and params.get("crf") not in (None, ""):
        payload["crf"] = int(params["crf"])
    refs = _resolve_ref_specs(params, mode_meta)
    if refs:
        payload["refs"] = refs
    if options:
        payload["options"] = options

    return {
        "can_use_serve": (not has_cli_only) and bool(ckpt_val),
        "checkpoint": ckpt_val,
        "payload": payload,
    }


def build_render_command(
    params: dict[str, Any],
    config: dict[str, Any],
    output_path: Path,
    prompt_files_dir: Path,
    supported_flags: set[str] | None = None,
    job_id: str = "preview",
    models_info: dict[str, Any] | None = None,
    resolved_seed: int | None = None,
) -> dict[str, Any]:
    """Build exact argv and copyable PowerShell command for `tela render`."""
    schema = load_schema()
    modes = {m["id"]: m for m in schema["modes"]}
    mode_id = str(params.get("mode") or "ref2va")
    if mode_id not in modes:
        mode_id = "ref2va"
    mode_meta = modes[mode_id]

    tela_exe = get_tela_exe()
    argv: list[str] = [str(tela_exe), "render"]
    flags = supported_flags or set()

    # Prompt & negative prompt written to UTF-8 files to prevent Windows cmd/encoding quoting issues
    prompt_files_dir.mkdir(parents=True, exist_ok=True)
    has_canvas = bool(mode_meta["supports_canvas"] and str(params.get("canvas") or "").strip())
    prompt_text = _resolve_edit_prompt(params.get("prompt") or "", mode_id, has_canvas)
    prompt_file = prompt_files_dir / f"{job_id}_prompt.txt"
    prompt_file.write_text(prompt_text, encoding="utf-8")

    # Preset & Checkpoint (with availability guard so missing default presets/LoRAs don't crash)
    preset_val = str(params.get("preset") or "").strip()
    quality_id = str(params.get("quality_tier") or "balanced")
    tiers = {t["id"]: t for t in schema["quality_tiers"]}
    tier = tiers.get(quality_id, tiers["balanced"])

    ckpt_val, preset_val = _resolve_checkpoint_and_preset(params, mode_id, mode_meta, tier, models_info)
    if preset_val:
        argv.extend(["--preset", preset_val])
    if ckpt_val:
        argv.extend(["--checkpoint", ckpt_val])

    # References (--ref): support image/video/audio refs in ref-capable modes, plus audio refs in all video modes
    for spec in _resolve_ref_specs(params, mode_meta):
        argv.extend(["--ref", spec])

    # First/Last frames (FL2VA)
    if mode_meta["supports_first_last"]:
        first_frame = str(params.get("first_frame") or "").strip()
        if first_frame:
            argv.extend(["--first-frame", _resolve_media_path(first_frame)])
        last_frame = str(params.get("last_frame") or "").strip()
        if last_frame:
            argv.extend(["--last-frame", _resolve_media_path(last_frame)])

    # Canvas & Mask (Image Edit: masked inpaint uses --canvas + feathered --mask + --ref; maskless uses pure --ref)
    if mode_meta["supports_canvas"]:
        canvas = str(params.get("canvas") or "").strip()
        mask = str(params.get("mask") or "").strip()
        if canvas and mask:
            argv.extend(["--canvas", _resolve_media_path(canvas)])
            argv.extend(["--mask", _format_mask_spec(mask)])
            denoise = str(params.get("denoise") if params.get("denoise") not in (None, "") else "1.0").strip()
            argv.extend(["--denoise", denoise])
            diff_diff = str(params.get("diff_diffusion") or "").strip().lower()
            if diff_diff in ("auto", "on", "off") and (not flags or "--diff-diffusion" in flags):
                argv.extend(["--diff-diffusion", diff_diff])

    # Native Video Continuation (--extend) & Lossless Video Dubbing (--dub)
    is_dub = bool(mode_meta.get("supports_dub"))
    if mode_meta.get("supports_extend"):
        ext_vid = str(params.get("extend_video") or "").strip()
        if ext_vid and (not flags or "--extend" in flags):
            ext_spec = _resolve_media_path(ext_vid)
            ext_frames_raw = str(params.get("extend_frames") or "").strip()
            if ext_frames_raw:
                try:
                    ef = int(ext_frames_raw)
                    if ef > 0:
                        ext_spec += f":{ef}"
                except (TypeError, ValueError):
                    pass
            if params.get("extend_no_audio"):
                ext_spec += ":no-audio"
            if params.get("extend_soft"):
                ext_spec += ":soft"
            argv.extend(["--extend", ext_spec])

    if is_dub:
        dub_vid = str(params.get("dub_video") or "").strip()
        if dub_vid and (not flags or "--dub" in flags):
            argv.extend(["--dub", _resolve_media_path(dub_vid)])

    # Prompts
    argv.extend(["--prompt", f"@{prompt_file}"])
    neg_text = str(params.get("prompt_neg") or "").strip()
    if neg_text:
        neg_file = prompt_files_dir / f"{job_id}_neg.txt"
        neg_file.write_text(neg_text, encoding="utf-8")
        argv.extend(["--prompt-neg", f"@{neg_file}"])

    if is_dub:
        # `--dub` natively inherits source clip size & duration while preserving original video frames
        width, height, frames = 0, 0, 0
    else:
        width, height = _resolve_dimensions(params, schema)
        argv.extend(["--size", f"{width}x{height}"])
        if mode_meta["is_video"]:
            frames = _compute_video_frames(params)
            argv.extend(["--frames", str(frames)])
        else:
            frames = 1
            argv.extend(["--frames", "1"])

    # Audio (video modes excluding `--dub`, which manages target soundtrack generation natively)
    if mode_meta["supports_audio"] and not is_dub:
        audio_mode = str(params.get("audio_mode") or "generate").strip()
        audio_file = str(params.get("audio_file") or "").strip()
        audio_start = str(params.get("audio_start") if params.get("audio_start") is not None else "").strip()
        audio_end = str(params.get("audio_end") if params.get("audio_end") is not None else "").strip()
        win = ""
        if audio_start and audio_end:
            try:
                s_val = float(audio_start)
                e_val = float(audio_end)
                if s_val >= 0 and e_val > s_val:
                    win = f":{audio_start}-{audio_end}"
            except (TypeError, ValueError):
                win = ""
        if audio_mode == "custom" and audio_file:
            argv.extend(["--audio", f"{_resolve_media_path(audio_file)}{win}"])
        elif audio_mode == "forced":
            argv.extend(["--audio", f"forced{win}"])
        elif audio_mode in ("generate", "none"):
            argv.extend(["--audio", audio_mode])

    # Sampling parameters (video tier curves vs native/stepped image tiers, with explicit overrides)
    tier_params = tier["params"]
    sampler, knots_val, steps_val, cfg_val, shift_val = _resolve_sampling_params(params, mode_meta, tier, schema)
    seed = resolved_seed if resolved_seed is not None else params.get("seed")
    seed_val = "-1" if seed in (None, "", -1, "-1") else str(int(seed))

    if sampler:
        argv.extend(["--sampler", sampler])
    if knots_val:
        argv.extend(["--knots", knots_val])
    elif steps_val is not None:
        argv.extend(["--steps", str(int(steps_val))])
    if cfg_val is not None:
        argv.extend(["--cfg", str(cfg_val)])
    if shift_val:
        argv.extend(["--shift", shift_val])
    guidance_val = str(params.get("guidance") or "").strip()
    if guidance_val and (not flags or "--guidance" in flags):
        argv.extend(["--guidance", guidance_val])
    slg_val = str(params.get("slg") or "").strip()
    if slg_val and (not flags or "--slg" in flags):
        argv.extend(["--slg", slg_val])
    argv.extend(["--seed", seed_val])

    # LoRA (Base/Turbo from Advanced + dedicated Style LoRA)
    lora_file = str(params.get("lora") or "").strip()
    if lora_file:
        if lora_file.lower() == "none":
            argv.extend(["--lora", "none"])
        else:
            lora_str = str(params.get("lora_strength") or "1.0").strip()
            lora_mode = str(params.get("lora_mode") or "").strip()
            spec = f"{lora_file}:{lora_str}" + (f":{lora_mode}" if lora_mode else "")
            argv.extend(["--lora", spec])

    style_lora = str(params.get("style_lora") or "").strip()
    if style_lora and style_lora.lower() != "none" and style_lora != lora_file:
        style_str = str(params.get("style_lora_strength") or "0.75").strip()
        style_mode = str(params.get("style_lora_mode") if params.get("style_lora_mode") is not None else "branch").strip()
        style_spec = f"{style_lora}:{style_str}" + (f":{style_mode}" if style_mode else "")
        argv.extend(["--lora", style_spec])

    # Quantization (only pass vae-video-dec when rendering video modes)
    quant_cfg = params.get("quant") or {}
    for part_key, cli_key in (
        ("dit", "dit"),
        ("text", "text"),
        ("vae_video_dec", "vae-video-dec"),
        ("attn", "attn"),
    ):
        if part_key == "vae_video_dec" and not mode_meta["is_video"]:
            continue
        qval = str(quant_cfg.get(part_key) or "auto").strip()
        if qval and qval != "auto":
            argv.extend(["--quant", f"{cli_key}={qval}"])

    # Text encoder override
    text_enc = str(params.get("text_encoder") or "").strip()
    if text_enc:
        argv.extend(["--text-encoder", text_enc])

    # VRAM, RAM, codec preload & streaming window budgets
    raw_vram = params.get("vram_budget")
    vram_budget = str(raw_vram if raw_vram not in (None, "") else config.get("vram_budget") or "auto").strip()
    if vram_budget and vram_budget != "auto":
        argv.extend(["--vram-budget", vram_budget])

    raw_ram = params.get("ram_budget")
    ram_budget = str(raw_ram if raw_ram not in (None, "") else config.get("ram_budget") or "auto").strip()
    if ram_budget and ram_budget != "auto" and (not flags or "--ram-budget" in flags):
        argv.extend(["--ram-budget", ram_budget])

    raw_preload = params.get("preload_codecs")
    preload_codecs = str(raw_preload if raw_preload not in (None, "") else config.get("preload_codecs") or "auto").strip().lower()
    if preload_codecs in ("on", "off") and (not flags or "--preload-codecs" in flags):
        argv.extend(["--preload-codecs", preload_codecs])

    if mode_meta["is_video"] and params.get("window_frames") not in (None, ""):
        try:
            wf_int = int(params["window_frames"])
            if wf_int > 0 and (not flags or "--window-frames" in flags):
                argv.extend(["--window-frames", str(wf_int)])
        except (TypeError, ValueError):
            pass

    # Spark & Spark Reblock Reuse
    spark = str(params.get("spark") or tier_params.get("spark") or "on").strip()
    if spark in ("on", "off"):
        argv.extend(["--spark", spark])
    reblock_reuse = str(params.get("spark_reblock_reuse") or "").strip()
    if reblock_reuse in ("on", "off") and (not flags or "--spark-reblock-reuse" in flags):
        argv.extend(["--spark-reblock-reuse", reblock_reuse])

    refiner_residency = str(params.get("refiner_residency") or "").strip().lower()
    if refiner_residency in ("auto", "host") and (not flags or "--refiner-residency" in flags):
        argv.extend(["--refiner-residency", refiner_residency])

    if params.get("facefix") and (not flags or "--facefix" in flags):
        argv.append("--facefix")

    metadata_mode = str(params.get("metadata") or "").strip().lower()
    if metadata_mode in ("embed", "sidecar", "none") and (not flags or "--metadata" in flags):
        argv.extend(["--metadata", metadata_mode])

    # Steering Vectors (--dial) & Character Lock (--refmod)
    dial_val = str(params.get("dial") or "").strip()
    if dial_val and (not flags or "--dial" in flags):
        dial_strength = str(params.get("dial_strength") or "1.0").strip()
        dial_spec = dial_val if ":" in dial_val or dial_val == "none" else f"{dial_val}:{dial_strength}"
        argv.extend(["--dial", dial_spec])

    refmod_raw = str(params.get("refmod") or "").strip()
    if refmod_raw and (not flags or "--refmod" in flags):
        for rm in re.split(r"[\r\n,]+", refmod_raw):
            rm_spec = rm.strip()
            if rm_spec:
                argv.extend(["--refmod", rm_spec])

    # ControlNet
    cn_file = str(params.get("controlnet") or "").strip()
    ctrl_media = str(params.get("control_media") or "").strip()
    if cn_file and (not flags or "--controlnet" in flags):
        cn_str = str(params.get("controlnet_strength") or "1.0").strip()
        argv.extend(["--controlnet", f"{cn_file}:{cn_str}"])
        if ctrl_media:
            argv.extend(["--control", _resolve_media_path(ctrl_media)])

    # Upscaler
    upscaler = str(params.get("upscaler") or "").strip()
    if upscaler and upscaler != "off" and (not flags or "--upscaler" in flags):
        argv.extend(["--upscaler", upscaler])

    # Video CRF & Preview suppression
    if mode_meta["is_video"]:
        crf = params.get("crf")
        if crf not in (None, ""):
            argv.extend(["--crf", str(int(crf))])

    if not flags or "--preview" in flags:
        argv.extend(["--preview", "off"])

    # Output path
    argv.extend(["-o", str(output_path)])

    # Future-proof pass-through extra CLI flags
    extra_raw = " ".join(
        x for x in (str(config.get("extra_args_default") or "").strip(), str(params.get("extra_args") or "").strip()) if x
    )
    if extra_raw:
        try:
            argv.extend(shlex.split(extra_raw, posix=False))
        except ValueError:
            argv.extend(extra_raw.split())

    display_cmd = " ".join(_ps_quote(a) for a in argv)
    return {
        "argv": argv,
        "display_command": display_cmd,
        "resolved_checkpoint": ckpt_val,
        "resolved_preset": preset_val,
        "seed": seed_val,
        "width": width,
        "height": height,
        "frames": frames,
        "output_ext": mode_meta["output_ext"],
    }


_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences from terminal output."""
    return _ANSI_RE.sub("", text)


def parse_progress_line(line: str, state: dict[str, Any]) -> str:
    """Clean ANSI escapes and update job progress & telemetry state from a tela log line."""
    clean = strip_ansi(line).strip()
    if not clean:
        return ""
    low = clean.lower()

    # Telemetry fields from tela 0.5.20 (e.g. "step 3/6 ... 8.4 s/step ... 142 TOPS ... ~25 s")
    spd_m = re.search(r"(\d+(?:\.\d+)?)\s*s/step", low)
    if spd_m:
        state["speed_str"] = f"{spd_m.group(1)} s/step"
    tops_m = re.search(r"(\d+(?:\.\d+)?)\s*tops\b", low)
    if tops_m:
        state["tops_str"] = f"{tops_m.group(1)} TOPS"
    eta_m = re.search(r"~\s*(\d+)\s*s\b", low)
    if eta_m:
        state["eta_str"] = f"约 {eta_m.group(1)}s"

    timings_m = re.search(
        r"enc=([0-9.]+s).*?dit=([0-9.]+s).*?vae=([0-9.]+s).*?total=([0-9.]+s)",
        low,
    )
    if timings_m:
        timings_obj = {
            "encode": timings_m.group(1),
            "dit": timings_m.group(2),
            "vae": timings_m.group(3),
            "total": timings_m.group(4),
        }
        vram_m = re.search(r"peak_vram=([0-9.]+\s*[a-z]+)", low)
        if vram_m:
            timings_obj["peak_vram"] = vram_m.group(1).upper()
        state["timings"] = timings_obj

    # Step pattern: e.g., "step 3/6" or "[3/6]"
    step_match = re.search(r"(?:step\s*|\[)(\d+)\s*/\s*(\d+)(?:\]|\b)", low)
    if step_match:
        cur = int(step_match.group(1))
        total = max(1, int(step_match.group(2)))
        state["step"] = cur
        state["steps"] = total
        state["stage"] = "sampling"
        state["percent"] = min(85, 25 + int((cur / total) * 60))
        return clean

    pct_match = re.search(r"(\d{1,3})\s*%", clean)
    if pct_match:
        pct = max(0, min(100, int(pct_match.group(1))))
        if state.get("stage") == "sampling":
            state["percent"] = max(state.get("percent", 25), min(85, 25 + int(pct * 0.6)))
        else:
            state["percent"] = max(state.get("percent", 0), pct)

    # Check exact completion/telemetry summaries BEFORE generic keyword matches (`prompt`, `dit`, etc.)
    if "[tela:perf:warn]" in low:
        return clean
    if "[tela:perf]" in low or "stages prompt_ms=" in low or any(k in low for k in ("ffmpeg", "mux", "writing", "saved", "upscal")):
        state["stage"] = "muxing"
        state["percent"] = max(state.get("percent", 0), 95)
    elif "dit_load" in low or "pdd loaded" in low or any(k in low for k in ("loading", "checkpoint", "weight", "mmap", "preset=")):
        state["stage"] = "loading"
        state["percent"] = max(state.get("percent", 0), 12)
    elif "text_weights" in low or "text_encoder" in low or any(k in low for k in ("encode", "prompt", "tokenizer", "qwen")):
        state["stage"] = "encoding"
        state["percent"] = max(state.get("percent", 0), 22)
    elif "dit_stream" in low or any(k in low for k in ("sample", "dit", "denoise")):
        state["stage"] = "sampling"
        state["percent"] = max(state.get("percent", 0), 30)
    elif "decode image_vae" in low or "decode video_vae" in low or any(k in low for k in ("decode", "vae")):
        state["stage"] = "decoding"
        state["percent"] = max(state.get("percent", 0), 88)

    return clean


def _find_ffmpeg_exe() -> str:
    local_ff = TOOLS_FFMPEG_BIN / "ffmpeg.exe"
    if local_ff.is_file():
        return str(local_ff)
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff
    raise FileNotFoundError("未检测到 ffmpeg.exe，请将便携版 ffmpeg.exe 放入 tools\\ffmpeg\\bin\\")


def extract_last_frame(video_path: Path, dest_dir: Path) -> dict[str, Any]:
    """Extract the final frame of a video as a PNG into dest_dir for seamless video continuation."""
    if not video_path.is_file():
        raise FileNotFoundError(f"找不到视频文件: {video_path}")
    ffmpeg_bin = _find_ffmpeg_exe()
    dest_dir.mkdir(parents=True, exist_ok=True)
    out_name = f"lastframe_{int(time.time())}_{uuid.uuid4().hex[:6]}.png"
    out_path = dest_dir / out_name

    # Try near-end seek first; fallback to decoding first/last available frame on ultra-short clips
    attempts = [
        [ffmpeg_bin, "-y", "-sseof", "-0.15", "-i", str(video_path), "-update", "1", "-frames:v", "1", str(out_path)],
        [ffmpeg_bin, "-y", "-i", str(video_path), "-frames:v", "1", str(out_path)],
    ]
    last_err = ""
    for cmd in attempts:
        res = _run_subprocess(cmd, timeout=20)
        if res.returncode == 0 and out_path.is_file() and out_path.stat().st_size > 0:
            return {
                "filename": out_name,
                "original_name": f"{video_path.stem}_lastframe.png",
                "path": str(out_path),
                "url": f"/api/uploads/{out_name}",
                "kind": "image",
            }
        last_err = (res.stderr or res.stdout or "").strip()

    raise RuntimeError(f"提取视频尾帧失败: {last_err or 'FFmpeg 未能输出图像'}")


def list_engine_backups() -> list[dict[str, Any]]:
    """List available engine backup folders sorted newest-first."""
    backups: list[dict[str, Any]] = []
    if not ENGINE_ROOT.is_dir():
        return backups
    for p in sorted(ENGINE_ROOT.glob("_backup_*"), reverse=True):
        if p.is_dir() and get_tela_exe(p).is_file():
            backups.append(
                {
                    "name": p.name,
                    "path": str(p),
                    "mtime": int(p.stat().st_mtime),
                }
            )
    return backups


def _detect_exe_version(tela_exe: Path) -> str:
    res = _run_subprocess([str(tela_exe), "--version"], timeout=10)
    out = f"{res.stdout}\n{res.stderr}".strip()
    if res.returncode != 0:
        raise RuntimeError(f"新版本 tela.exe --version 校验失败: {out}")
    m = re.search(r"([0-9]+\.[0-9]+\.[0-9]+[^\s]*)", out)
    return m.group(1) if m else "unknown"


def upgrade_engine(source_path: str | Path) -> dict[str, Any]:
    """Safely upgrade engine/tela from a local .zip archive or unzipped release folder."""
    src = Path(str(source_path).strip().strip('"'))
    if not src.exists():
        raise FileNotFoundError(f"找不到升级包路径: {src}")

    ts = time.strftime("%Y%m%d_%H%M%S")
    staging = ENGINE_ROOT / f"_staging_{ts}"
    ENGINE_ROOT.mkdir(parents=True, exist_ok=True)

    old_version = "unknown"
    if get_tela_exe().is_file():
        try:
            old_version = _detect_exe_version(get_tela_exe())
        except Exception:
            old_version = "unknown"

    try:
        staging.mkdir(parents=True, exist_ok=True)
        if src.is_file() and src.suffix.lower() == ".zip":
            with zipfile.ZipFile(src, "r") as zf:
                zf.extractall(staging)
            # Unwrap single top-level directory if present in archive
            children = [c for c in staging.iterdir() if c.name != "__MACOSX"]
            if len(children) == 1 and children[0].is_dir() and get_tela_exe(children[0]).is_file():
                inner = children[0]
                for item in list(inner.iterdir()):
                    shutil.move(str(item), str(staging / item.name))
                inner.rmdir()
        elif src.is_dir():
            shutil.copytree(src, staging, dirs_exist_ok=True)
        else:
            raise ValueError("仅支持 .zip 压缩包或已解压的 tela 目录")

        staging_exe = get_tela_exe(staging)
        if not staging_exe.is_file():
            raise FileNotFoundError("升级包内缺少 bin\\tela.exe，请确认选择的是官方 Windows 发布包")

        new_version = _detect_exe_version(staging_exe)

        backup_dir: Path | None = None
        if ENGINE_DIR.exists():
            safe_ver = re.sub(r"[^A-Za-z0-9._-]", "_", old_version)
            backup_dir = ENGINE_ROOT / f"_backup_{safe_ver}_{ts}"
            ENGINE_DIR.rename(backup_dir)

        try:
            staging.rename(ENGINE_DIR)
        except Exception as swap_exc:
            if backup_dir and backup_dir.exists() and not ENGINE_DIR.exists():
                backup_dir.rename(ENGINE_DIR)
            raise RuntimeError(f"切换引擎目录失败，已自动回滚: {swap_exc}") from swap_exc

        info = get_engine_info()
        return {
            "ok": True,
            "old_version": old_version,
            "new_version": new_version,
            "backup_name": backup_dir.name if backup_dir else "",
            "engine": info,
        }
    except Exception:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise


def rollback_engine(backup_name: str) -> dict[str, Any]:
    """Roll back engine/tela to a named _backup_* directory."""
    if not backup_name.startswith("_backup_"):
        raise ValueError("无效的备份名称")
    backup_dir = ENGINE_ROOT / backup_name
    if not backup_dir.is_dir() or not get_tela_exe(backup_dir).is_file():
        raise FileNotFoundError(f"备份目录不可用: {backup_name}")

    ts = time.strftime("%Y%m%d_%H%M%S")
    old_ver = "unknown"
    if get_tela_exe().is_file():
        try:
            old_ver = _detect_exe_version(get_tela_exe())
        except Exception:
            pass

    temp_prev = ENGINE_ROOT / f"_backup_before_rollback_{ts}"
    if ENGINE_DIR.exists():
        ENGINE_DIR.rename(temp_prev)
    try:
        backup_dir.rename(ENGINE_DIR)
    except Exception as exc:
        if temp_prev.exists() and not ENGINE_DIR.exists():
            temp_prev.rename(ENGINE_DIR)
        raise RuntimeError(f"回滚失败: {exc}") from exc

    new_ver = _detect_exe_version(get_tela_exe())
    return {
        "ok": True,
        "old_version": old_ver,
        "new_version": new_ver,
        "engine": get_engine_info(),
    }


def _main() -> int:
    parser = argparse.ArgumentParser(description="Tela Studio Engine Adapter CLI")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("doctor", help="Run tela doctor and print JSON summary")
    up = sub.add_parser("upgrade", help="Upgrade engine/tela from a zip or directory")
    up.add_argument("source", nargs="?", help="Path to tela-*.zip or extracted folder")
    rb = sub.add_parser("rollback", help="Rollback to a backup engine folder")
    rb.add_argument("backup_name", help="Backup folder name under engine/")

    args = parser.parse_args()
    if args.cmd == "doctor":
        print(json.dumps(get_engine_info(), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "upgrade":
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        src = args.source
        if not src:
            src = input("请将新版 tela-*.zip（或解压后的文件夹）拖入此窗口后回车：\n> ").strip()
        if not src:
            print("未输入路径，已取消。")
            return 1
        result = upgrade_engine(src)
        print(f"升级成功: {result['old_version']} -> {result['new_version']}")
        if result.get("backup_name"):
            print(f"旧版本已备份至: engine\\{result['backup_name']}")
        return 0
    if args.cmd == "rollback":
        result = rollback_engine(args.backup_name)
        print(f"已回滚至版本: {result['new_version']}")
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(_main())
