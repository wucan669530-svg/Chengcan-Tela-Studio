"""Modular Studio 2.0 backend helpers: diagnostics, characters, FFmpeg media, & maintenance."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import engine_adapter as ea

_PROFILE_LADDER = [
    "vram24_plus",
    "vram16_ram64",
    "vram16_ram32",
    "vram16_ram16",
    "vram12_ram32",
    "vram12_ram16",
    "vram8_ram32",
    "vram8_ram16",
    "vram6_low",
]


def _next_lower_profile(current_id: str) -> str:
    if current_id in _PROFILE_LADDER:
        idx = _PROFILE_LADDER.index(current_id)
        if idx + 1 < len(_PROFILE_LADDER):
            return _PROFILE_LADDER[idx + 1]
    return "vram8_ram16"


def diagnose_render_error(
    error_text: str,
    logs: list[str] | None = None,
    hardware_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify common tela/CUDA/FFmpeg failures into actionable bilingual advice."""
    tail = "\n".join((logs or [])[-80:])
    blob = f"{error_text or ''}\n{tail}".lower()
    active_id = str((hardware_info or {}).get("active_profile_id") or "vram16_ram32")
    vram_mb = int(((hardware_info or {}).get("gpu") or {}).get("vram_total_mb") or 0)

    if any(k in blob for k in ("out of memory", "cudaerrormemoryallocation", "alloc failed", "cuda error 2", "oom")):
        target = _next_lower_profile(active_id)
        return {
            "code": "vram_oom",
            "title_zh": "显存不足 (VRAM OOM)",
            "title_en": "GPU Out of Memory (VRAM OOM)",
            "advice_zh": "当前画质或时长超出了可用显存。建议降一档硬件适配、改用 480P、或切到 INT4 模型后重试。",
            "advice_en": "Requested resolution/duration exceeded available VRAM. Switch to a lower hardware profile or use 480P/INT4.",
            "action": "downgrade_profile",
            "target_profile_id": target,
        }

    if any(k in blob for k in ("std::bad_alloc", "cannot allocate memory", "ram budget", "paging file", "commit")):
        target = "vram12_ram16" if vram_mb >= 12000 else "vram8_ram16"
        return {
            "code": "ram_oom",
            "title_zh": "系统内存或虚拟内存不足",
            "title_en": "Host System RAM / Pagefile Exhausted",
            "advice_zh": "主机物理内存不足。建议限制 --ram-budget 为 10gb、关闭预加载，并优先使用 14.7G INT4 文本编码器。",
            "advice_en": "Host RAM exhausted. Apply a 16GB-RAM-safe profile (--ram-budget 10gb, preload=off) or use INT4 text encoder.",
            "action": "downgrade_profile",
            "target_profile_id": target,
        }

    if "adaln_t_table" in blob or "qkv_proj.weight" in blob:
        return {
            "code": "unpruned_model",
            "title_zh": "主模型未裁剪 (仅 ComfyUI 可用)",
            "title_en": "Unpruned Checkpoint Incompatible with tela",
            "advice_zh": "检测到模型缺少 adaln_t_table。请在模型下载器中下载或改选带 pruned / int4 标记的 MiniMax-H3 主模型。",
            "advice_en": "Checkpoint lacks adaln_t_table required by tela. Download a *_pruned_* or *-int4 checkpoint instead.",
            "action": "open_models",
            "target_profile_id": "",
        }

    if "ffmpeg" in blob or "ffprobe" in blob:
        return {
            "code": "missing_ffmpeg",
            "title_zh": "缺少 FFmpeg / FFprobe 组件",
            "title_en": "FFmpeg / FFprobe Missing",
            "advice_zh": "封装 MP4 视频需要 ffmpeg.exe 与 ffprobe.exe，请在引擎弹窗点击「一键安装便携 FFmpeg」。",
            "advice_en": "FFmpeg/FFprobe is required for MP4 muxing. Click 'Install Portable FFmpeg' in Engine Doctor.",
            "action": "open_engine",
            "target_profile_id": "",
        }

    if any(k in blob for k in ("driver version is insufficient", "no kernel image", "cuda 13", "cuda driver")):
        return {
            "code": "cuda_driver",
            "title_zh": "NVIDIA 驱动或 CUDA 版本不匹配",
            "title_en": "CUDA / NVIDIA Driver Mismatch",
            "advice_zh": "请升级 NVIDIA 显卡驱动至 R580+，或在引擎弹窗切换安装兼容旧驱动的 CUDA 12.8 (cu128) 版 tela。",
            "advice_en": "Update your NVIDIA driver to R580+ or install the cu128 fallback build from Engine Doctor.",
            "action": "open_engine",
            "target_profile_id": "",
        }

    if "video vae decoder" in blob or "video_vae_int8" in blob:
        return {
            "code": "missing_video_vae_dec",
            "title_zh": "缺少 INT8 视频解码 VAE",
            "title_en": "Missing INT8 Video VAE Decoder",
            "advice_zh": "tela 视频解码强制需要 minimax_h3_video_vae_int8_convrot.safetensors（约 2.6 GB），请打开模型配置一键下载并放入 models\\vae。",
            "advice_en": "Video decoding in tela requires minimax_h3_video_vae_int8_convrot.safetensors (~2.6 GB). Download it from Models Setup.",
            "action": "open_models",
            "target_profile_id": "",
        }

    if any(k in blob for k in ("no such file", "cannot open", "not found", "missing")):
        return {
            "code": "missing_file",
            "title_zh": "模型或参考素材文件缺失",
            "title_en": "Missing Model or Media File",
            "advice_zh": "指定的权重文件、文本编码器、VAE 或上传素材找不到，请打开模型目录检查或重新扫描模型。",
            "advice_en": "A required weight or uploaded asset path could not be opened. Check Models Setup and rescan.",
            "action": "open_models",
            "target_profile_id": "",
        }

    return {
        "code": "unknown",
        "title_zh": "渲染执行异常",
        "title_en": "Render Failed",
        "advice_zh": "请展开实时日志查看具体报错行，或尝试切换硬件配置档位 / 降低分辨率后重试。",
        "advice_en": "Inspect the engine log below or try a lighter hardware profile / lower resolution.",
        "action": "",
        "target_profile_id": "",
    }


def load_characters() -> list[dict[str, Any]]:
    """Load saved character & voice cards from user_data/characters.json."""
    if not ea.CHARACTERS_PATH.is_file():
        return []
    try:
        data = json.loads(ea.CHARACTERS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_characters(items: list[dict[str, Any]]) -> None:
    ea.CHARACTERS_PATH.parent.mkdir(parents=True, exist_ok=True)
    ea.CHARACTERS_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def save_character(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Create or update a reusable character & voice preset card."""
    items = load_characters()
    cid = str(entry.get("id") or "").strip() or f"char_{int(time.time())}_{uuid.uuid4().hex[:4]}"
    existing = next((c for c in items if c.get("id") == cid), {})
    item = {
        "id": cid,
        "name": str(entry.get("name") or cid).strip(),
        "ref_image_path": str(entry.get("ref_image_path") if entry.get("ref_image_path") is not None else existing.get("ref_image_path", "")).strip(),
        "ref_image_url": str(entry.get("ref_image_url") if entry.get("ref_image_url") is not None else existing.get("ref_image_url", "")).strip(),
        "ref_audio_path": str(entry.get("ref_audio_path") if entry.get("ref_audio_path") is not None else existing.get("ref_audio_path", "")).strip(),
        "ref_audio_url": str(entry.get("ref_audio_url") if entry.get("ref_audio_url") is not None else existing.get("ref_audio_url", "")).strip(),
        "ref_audio_name": str(entry.get("ref_audio_name") if entry.get("ref_audio_name") is not None else existing.get("ref_audio_name", "")).strip(),
        "appearance": str(entry.get("appearance") if entry.get("appearance") is not None else existing.get("appearance", "")).strip(),
        "voice_desc": str(entry.get("voice_desc") if entry.get("voice_desc") is not None else existing.get("voice_desc", "")).strip(),
        "refmod_name": str(entry.get("refmod_name") if entry.get("refmod_name") is not None else existing.get("refmod_name", "")).strip(),
        "updated_at": int(time.time()),
    }
    items = [c for c in items if c.get("id") != cid]
    items.insert(0, item)
    _write_characters(items)
    return items


def delete_character(char_id: str) -> list[dict[str, Any]]:
    """Delete a saved character card by ID."""
    items = [c for c in load_characters() if c.get("id") != char_id]
    _write_characters(items)
    return items


def build_character_refmod(char_id: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run `tela refmod` on a character's portrait image to produce a reusable identity module."""
    cfg = config or ea.load_config()
    tela_exe = ea.get_tela_exe()
    if not tela_exe.is_file():
        raise FileNotFoundError("未找到 engine\\tela\\bin\\tela.exe，请先初始化引擎")

    chars = load_characters()
    char = next((c for c in chars if c.get("id") == char_id), None)
    if not char:
        raise ValueError(f"未找到角色卡片: {char_id}")

    ref_raw = str(char.get("ref_image_path") or "").strip()
    if not ref_raw:
        raise ValueError("该角色卡片尚未绑定参考人像图片")
    ref_path = ea.resolve_path(ref_raw, ea.UPLOADS_DIR)
    if not ref_path.is_file():
        raise FileNotFoundError(f"参考图片不存在: {ref_path}")

    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", str(char.get("name") or char_id)).strip("_") or char_id
    out_name = f"{safe_stem}.safetensors"
    argv = [str(tela_exe), "refmod", "--ref", str(ref_path), "-o", out_name, "--name", str(char.get("name") or safe_stem)]
    if char.get("appearance"):
        argv.extend(["--description", str(char["appearance"])[:240]])

    res = ea._run_subprocess(argv, env=ea.build_env(cfg), timeout=180)
    if res.returncode != 0:
        msg = (res.stderr or res.stdout or "").strip().splitlines()[-1:]
        raise RuntimeError(f"生成 RefMod 失败: {msg[0] if msg else res.returncode}")

    char["refmod_name"] = out_name
    updated = save_character(char)
    return {"ok": True, "refmod_name": out_name, "characters": updated}


def find_ffmpeg_bin() -> str | None:
    """Locate bundled or system ffmpeg.exe."""
    local_ff = ea.TOOLS_FFMPEG_BIN / "ffmpeg.exe"
    if local_ff.is_file():
        return str(local_ff)
    return shutil.which("ffmpeg")


def generate_video_thumbnail(video_path: Path) -> Path | None:
    """Extract a lightweight JPEG cover thumbnail next to the rendered MP4."""
    if not video_path.is_file():
        return None
    ffmpeg = find_ffmpeg_bin()
    if not ffmpeg:
        return None
    thumb_path = video_path.with_name(f"{video_path.name}.thumb.jpg")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    for seek in ("00:00:00.2", "0"):
        res = subprocess.run(
            [ffmpeg, "-y", "-ss", seek, "-i", str(video_path), "-vframes", "1", "-vf", "scale=480:-2", "-q:v", "5", str(thumb_path)],
            capture_output=True,
            timeout=15,
            creationflags=creationflags,
        )
        if res.returncode == 0 and thumb_path.is_file() and thumb_path.stat().st_size > 0:
            return thumb_path
    return None


def concat_videos_ffmpeg(video_paths: list[Path], output_path: Path) -> Path:
    """Merge >=2 MP4 clips cleanly using FFmpeg concat demuxer with re-encode fallback."""
    existing = [p.resolve() for p in video_paths if p.is_file()]
    if len(existing) < 2:
        raise ValueError("至少需要 2 个有效的视频片段才能拼接")
    ffmpeg = find_ffmpeg_bin()
    if not ffmpeg:
        raise FileNotFoundError("未检测到 FFmpeg，请先安装便携 FFmpeg")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    with tempfile.TemporaryDirectory() as tmp:
        list_file = Path(tmp) / "concat_list.txt"
        lines = [f"file '{str(p).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for p in existing]
        list_file.write_text("\n".join(lines), encoding="utf-8")

        fast_cmd = [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(output_path)]
        res = subprocess.run(fast_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, creationflags=creationflags)
        if res.returncode == 0 and output_path.is_file() and output_path.stat().st_size > 0:
            return output_path

        # Fallback: re-encode to uniform H.264 + AAC when source streams differ
        reencode_cmd = [
            ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", str(output_path),
        ]
        res2 = subprocess.run(reencode_cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, creationflags=creationflags)
        if res2.returncode == 0 and output_path.is_file() and output_path.stat().st_size > 0:
            return output_path
        err_line = (res2.stderr or res.stderr or "").strip().splitlines()[-1:]
        raise RuntimeError(f"FFmpeg 拼接失败: {err_line[0] if err_line else res2.returncode}")


def pick_folder_dialog(initial_dir: str = "", title: str = "选择文件夹") -> dict[str, Any]:
    """Open a native Windows folder browser dialog via PowerShell STA."""
    if os.name != "nt":
        return {"ok": False, "cancelled": True, "path": "", "error": "仅支持 Windows 目录选择弹窗"}
    safe_init = initial_dir.replace("'", "''")
    safe_title = title.replace("'", "''")
    ps_script = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
        f"$d.Description = '{safe_title}'; "
        + (f"if (Test-Path '{safe_init}') {{ $d.SelectedPath = '{safe_init}' }}; " if safe_init else "")
        + "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }"
    )
    encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(
        ["powershell", "-NoProfile", "-STA", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        creationflags=creationflags,
    )
    chosen = (res.stdout or "").strip().splitlines()
    path = chosen[-1].strip() if chosen and chosen[-1].strip() else ""
    return {"ok": True, "cancelled": not bool(path), "path": path}


def get_temp_cache_stats(uploads_dir: Path | None = None, prompts_dir: Path | None = None) -> dict[str, Any]:
    """Measure file count and size inside temporary uploads & prompts directories only."""
    targets = [uploads_dir or ea.UPLOADS_DIR, prompts_dir or ea.PROMPTS_DIR]
    count = 0
    total_bytes = 0
    for d in targets:
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            if p.is_file():
                count += 1
                try:
                    total_bytes += p.stat().st_size
                except OSError:
                    pass
    return {"file_count": count, "total_mb": round(total_bytes / (1024 * 1024), 2)}


def cleanup_temp_cache(uploads_dir: Path | None = None, prompts_dir: Path | None = None) -> dict[str, Any]:
    """Safely remove temporary uploaded references and generated prompt text files."""
    targets = [uploads_dir or ea.UPLOADS_DIR, prompts_dir or ea.PROMPTS_DIR]
    deleted = 0
    freed = 0
    for d in targets:
        if not d.is_dir():
            continue
        for p in list(d.rglob("*")):
            if p.is_file():
                try:
                    sz = p.stat().st_size
                    p.unlink()
                    deleted += 1
                    freed += sz
                except OSError:
                    pass
    return {"ok": True, "deleted_files": deleted, "freed_mb": round(freed / (1024 * 1024), 2)}


def create_desktop_shortcut(target_dir: Path | None = None) -> dict[str, Any]:
    """Create a Windows Desktop .lnk shortcut pointing to ChengcanTelaStudio.exe or 启动桌面版.bat."""
    if os.name != "nt":
        raise RuntimeError("桌面快捷方式仅支持 Windows 系统")
    import sys

    if getattr(sys, "frozen", False):
        target = Path(sys.executable).resolve()
    elif (ea.ROOT_DIR / "ChengcanTelaStudio.exe").is_file():
        target = ea.ROOT_DIR / "ChengcanTelaStudio.exe"
    elif (ea.ROOT_DIR / "dist" / "ChengcanTelaStudio" / "ChengcanTelaStudio.exe").is_file():
        target = ea.ROOT_DIR / "dist" / "ChengcanTelaStudio" / "ChengcanTelaStudio.exe"
    else:
        target = ea.ROOT_DIR / "启动桌面版.bat"

    icon_candidates = [
        ea.ROOT_DIR / "assets" / "icon.ico",
        ea.BUNDLE_DIR / "icon.ico",
        target,
    ]
    icon_path = next((p for p in icon_candidates if p.is_file()), target)
    t_esc = str(target).replace("'", "''")
    w_esc = str(target.parent if target.suffix.lower() == ".exe" else ea.ROOT_DIR).replace("'", "''")
    i_esc = str(icon_path).replace("'", "''")
    dest_expr = (
        f"'{str(target_dir).replace(chr(39), chr(39)*2)}'"
        if target_dir
        else "[Environment]::GetFolderPath('Desktop')"
    )
    ps_script = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$dir = {dest_expr}; "
        "$lnkPath = Join-Path $dir '澄璨的Tela工作台.lnk'; "
        "$s = $ws.CreateShortcut($lnkPath); "
        f"$s.TargetPath = '{t_esc}'; "
        f"$s.WorkingDirectory = '{w_esc}'; "
        f"$s.IconLocation = '{i_esc}'; "
        "$s.Save(); "
        "Write-Output $lnkPath"
    )
    encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(
        ["powershell", "-NoProfile", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        creationflags=creationflags,
    )
    if res.returncode != 0:
        raise RuntimeError((res.stderr or res.stdout or "创建快捷方式失败").strip())
    created = (res.stdout or "").strip().splitlines()[-1].strip()
    return {"ok": True, "shortcut_path": created}


def _parse_semver(ver: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", ver or "")
    return tuple(int(x) for x in nums[:3]) if nums else (0,)


def check_app_update(github_repo: str = "", current_version: str = "") -> dict[str, Any]:
    """Check GitHub Releases API for a newer Studio version if repo owner/name is configured."""
    repo = str(github_repo or "").strip()
    cur = current_version or str(ea.load_schema().get("app_version") or "2.0.0")
    if not repo or "/" not in repo:
        return {
            "ok": True,
            "configured": False,
            "current_version": cur,
            "latest_version": cur,
            "has_update": False,
            "release_url": "",
            "message": "请先填写开源 GitHub 仓库（格式如 owner/Chengcan-Tela-Studio）再检查更新。",
        }
    api_url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        api_url,
        headers={"User-Agent": "Chengcan-Tela-Studio/2.0", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    latest = str(data.get("tag_name") or "").lstrip("vV")
    rel_url = str(data.get("html_url") or f"https://github.com/{repo}/releases")
    has_update = _parse_semver(latest) > _parse_semver(cur)
    return {
        "ok": True,
        "configured": True,
        "current_version": cur,
        "latest_version": latest or cur,
        "has_update": has_update,
        "release_url": rel_url,
        "message": f"发现新版本 v{latest}！" if has_update else f"当前已是最新版本 v{cur}。",
    }
