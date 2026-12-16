"""Resumable in-app downloader for official tela releases, FFmpeg, and MiniMax-H3 models."""

from __future__ import annotations

import collections
import json
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

import engine_adapter as ea

USER_AGENT = "Chengcan-Tela-Studio/2.1"
FFMPEG_ESSENTIALS_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
FALLBACK_TELA_TAG = "v0.5.22"

MODEL_CATALOG: list[dict[str, Any]] = [
    {
        "id": "ref2va-int4",
        "name": "minimax-h3-ref2va-int4.safetensors",
        "title_zh": "参考图/文生视频 INT4（推荐 ≤16G 显存）",
        "title_en": "Ref2VA / T2VA INT4 (Recommended <=16GB VRAM)",
        "category": "video",
        "subdir": "diffusion_models",
        "repo": "sfumato-ai/MiniMax-H3-INT4",
        "file_path": "dit/minimax-h3-ref2va-int4.safetensors",
        "size_gb": 11.0,
        "tier_hint": "int4",
        "recommended": True,
    },
    {
        "id": "fl2va-int4",
        "name": "minimax-h3-fl2va-int4.safetensors",
        "title_zh": "首尾帧视频 INT4（轻量快速）",
        "title_en": "FL2VA First/Last-Frame INT4",
        "category": "video",
        "subdir": "diffusion_models",
        "repo": "sfumato-ai/MiniMax-H3-INT4",
        "file_path": "dit/minimax-h3-fl2va-int4.safetensors",
        "size_gb": 11.0,
        "tier_hint": "int4",
        "recommended": False,
    },
    {
        "id": "image-int4",
        "name": "minimax-h3-image-int4.safetensors",
        "title_zh": "文生图 / 图像编辑 INT4（轻量 · 推荐 6G-12G 显存）",
        "title_en": "Image Gen & Edit INT4 (Lightweight · 6-12GB VRAM)",
        "category": "image",
        "subdir": "diffusion_models",
        "repo": "sfumato-ai/MiniMax-H3-INT4",
        "file_path": "dit/minimax-h3-image-int4.safetensors",
        "size_gb": 11.0,
        "tier_hint": "int4",
        "recommended": True,
    },
    {
        "id": "text-int4",
        "name": "qwen3vl_32b_minimax_h3_int4.safetensors",
        "title_zh": "Qwen3-VL 32B 文本编码器 INT4（轻量 · 推荐 16G 内存 / 6-12G 显存）",
        "title_en": "Qwen3-VL 32B Text Encoder INT4 (Lightweight · 16GB RAM / 6-12GB VRAM)",
        "category": "text_encoder",
        "subdir": "text_encoders",
        "repo": "sfumato-ai/MiniMax-H3-INT4",
        "file_path": "text_encoders/qwen3vl_32b_minimax_h3_int4.safetensors",
        "size_gb": 13.7,
        "tier_hint": "int4",
        "recommended": True,
    },
    {
        "id": "ref2va-int8",
        "name": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
        "title_zh": "参考图/文生视频 INT8 Pruned（高画质 · ComfyUI 双通用）",
        "title_en": "Ref2VA INT8 Pruned (High Quality · ComfyUI Compatible)",
        "category": "video",
        "subdir": "diffusion_models",
        "repo": "Comfy-Org/MiniMax-H3",
        "file_path": "diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors",
        "size_gb": 19.5,
        "tier_hint": "int8",
        "recommended": False,
    },
    {
        "id": "fl2va-int8",
        "name": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
        "title_zh": "首尾帧视频 INT8 Pruned（高画质 · ComfyUI 双通用）",
        "title_en": "FL2VA INT8 Pruned (High Quality · ComfyUI Compatible)",
        "category": "video",
        "subdir": "diffusion_models",
        "repo": "Comfy-Org/MiniMax-H3",
        "file_path": "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
        "size_gb": 19.5,
        "tier_hint": "int8",
        "recommended": False,
    },
    {
        "id": "image-int8",
        "name": "minimax_h3_image_pruned_int8_convrot.safetensors",
        "title_zh": "文生图 / 图像编辑 INT8 Pruned",
        "title_en": "Image Gen & Edit INT8 Pruned",
        "category": "image",
        "subdir": "diffusion_models",
        "repo": "Comfy-Org/MiniMax-H3-Image",
        "file_path": "diffusion_models/minimax_h3_image_pruned_int8_convrot.safetensors",
        "size_gb": 19.5,
        "tier_hint": "int8",
        "recommended": True,
    },
    {
        "id": "text-int8",
        "name": "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
        "title_zh": "Qwen3-VL 32B 文本编码器 INT8（必需组件）",
        "title_en": "Qwen3-VL 32B Text Encoder INT8 (Required)",
        "category": "text_encoder",
        "subdir": "text_encoders",
        "repo": "Comfy-Org/MiniMax-H3",
        "file_path": "text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
        "size_gb": 25.3,
        "tier_hint": "int8",
        "recommended": True,
    },
    {
        "id": "video-vae",
        "name": "minimax_h3_video_vae_fp16.safetensors",
        "title_zh": "视频 VAE FP16（视频编码必需）",
        "title_en": "Video VAE FP16 (Required for Video Encode)",
        "category": "vae",
        "subdir": "vae",
        "repo": "Comfy-Org/MiniMax-H3",
        "file_path": "vae/minimax_h3_video_vae_fp16.safetensors",
        "size_gb": 4.9,
        "tier_hint": "common",
        "recommended": True,
    },
    {
        "id": "video-vae-int8",
        "name": "minimax_h3_video_vae_int8_convrot.safetensors",
        "title_zh": "视频解码 VAE INT8（tela 视频解码必需）",
        "title_en": "Video VAE Decoder INT8 (Required for Video Decode)",
        "category": "vae",
        "subdir": "vae",
        "repo": "Comfy-Org/MiniMax-H3",
        "file_path": "vae/minimax_h3_video_vae_int8_convrot.safetensors",
        "size_gb": 2.6,
        "tier_hint": "common",
        "recommended": True,
    },
    {
        "id": "image-vae",
        "name": "minimax_h3_image_vae_fp16.safetensors",
        "title_zh": "图像 VAE FP16（生图/改图必需）",
        "title_en": "Image VAE FP16 (Required for Image)",
        "category": "vae",
        "subdir": "vae",
        "repo": "Comfy-Org/MiniMax-H3-Image",
        "file_path": "vae/minimax_h3_image_vae_fp16.safetensors",
        "size_gb": 1.1,
        "tier_hint": "common",
        "recommended": True,
    },
    {
        "id": "audio-vae",
        "name": "minimax_h3_audio_vae_fp32.safetensors",
        "title_zh": "音频 VAE FP32（视频配音必需）",
        "title_en": "Audio VAE FP32 (Required for Audio)",
        "category": "vae",
        "subdir": "vae",
        "repo": "Comfy-Org/MiniMax-H3",
        "file_path": "vae/minimax_h3_audio_vae_fp32.safetensors",
        "size_gb": 0.6,
        "tier_hint": "common",
        "recommended": True,
    },
    {
        "id": "taeh3-preview",
        "name": "taeh3.safetensors",
        "title_zh": "TAEH3 轻量实时预览解码器（约 10 MB · v0.5.22 可选）",
        "title_en": "TAEH3 Fast Preview Decoder (~10 MB · Optional v0.5.22)",
        "category": "vae",
        "subdir": "vae",
        "repo": "Kijai/MiniMax-H3-TAE",
        "file_path": "vae_approx/taeh3.safetensors",
        "size_gb": 0.01,
        "tier_hint": "common",
        "recommended": False,
    },
]


def build_hf_url(repo: str, file_path: str, mirror: str = "hf-mirror") -> str:
    """Build a direct Hugging Face or hf-mirror download URL."""
    host = "https://huggingface.co" if mirror == "huggingface" else "https://hf-mirror.com"
    clean_path = file_path.lstrip("/")
    return f"{host}/{repo}/resolve/main/{clean_path}"


def apply_github_proxy(url: str, github_proxy: str = "") -> str:
    """Optionally prepend a user-configured GitHub release mirror prefix."""
    proxy = str(github_proxy or "").strip()
    if not proxy:
        return url
    if not proxy.endswith("/"):
        proxy += "/"
    return f"{proxy}{url}"


def get_catalog_with_status(
    models_info: dict[str, Any],
    config: dict[str, Any],
    mirror_override: str | None = None,
    hardware_info: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Annotate curated catalog entries with installation state, partial bytes, and URLs."""
    mirror = mirror_override or str(config.get("hf_mirror") or "hf-mirror")
    rec_ids = set(((hardware_info or {}).get("active_profile") or {}).get("recommended_model_ids") or [])
    installed_names: set[str] = set()
    for key in ("diffusion_models", "text_encoders", "vae"):
        for item in models_info.get(key) or []:
            installed_names.add(str(item.get("filename") or item.get("name") or "").strip())

    models_root = ea.get_models_dir(config)
    result: list[dict[str, Any]] = []
    for entry in MODEL_CATALOG:
        dest = models_root / entry["subdir"] / entry["name"]
        part = dest.with_name(f"{dest.name}.part")
        is_installed = (entry["name"] in installed_names) or dest.is_file()
        part_mb = round(part.stat().st_size / (1024 * 1024), 1) if part.is_file() else 0.0
        result.append(
            {
                **entry,
                "installed": is_installed,
                "recommended_for_hw": (entry["id"] in rec_ids) if rec_ids else bool(entry.get("recommended")),
                "partial_mb": part_mb,
                "dest_path": str(dest),
                "download_url": build_hf_url(entry["repo"], entry["file_path"], mirror),
                "mirror": mirror,
            }
        )
    return result


def fetch_latest_tela_release(cuda_tag: str | None = None, github_proxy: str = "") -> dict[str, Any]:
    """Query latest Windows sfumato-ai/tela release without hitting GitHub REST rate limits."""
    chosen_cuda = cuda_tag if cuda_tag in ("cu134", "cu128") else ea.detect_recommended_cuda_tag()
    tag = ""
    size_mb = 0.0
    asset_name = f"tela-windows-x86_64-{chosen_cuda}.zip"

    # Primary: GitHub web /releases/latest redirect (zero API rate limit)
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(
                "https://github.com/sfumato-ai/tela/releases/latest",
                method=method,
                headers={"User-Agent": USER_AGENT},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                final_url = str(getattr(resp, "url", "") or "")
                if "/releases/tag/" in final_url:
                    tag = final_url.rsplit("/releases/tag/", 1)[-1].split("?")[0].strip("/")
                    if tag:
                        break
        except Exception:
            continue

    # Secondary: GitHub REST API (if redirect check did not yield tag)
    if not tag:
        try:
            api_url = "https://api.github.com/repos/sfumato-ai/tela/releases/latest"
            req = urllib.request.Request(
                api_url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/vnd.github+json",
                },
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name") or "").strip()
            assets = data.get("assets") or []
            matched = next((a for a in assets if a.get("name") == asset_name), None)
            if not matched:
                matched = next(
                    (a for a in assets if str(a.get("name") or "").startswith("tela-windows-x86_64") and str(a.get("name")).endswith(".zip")),
                    None,
                )
            if matched:
                asset_name = str(matched["name"])
                size_mb = round(float(matched.get("size") or 0) / (1024 * 1024), 1)
                raw_url = str(matched["browser_download_url"])
                return {
                    "tag": tag or FALLBACK_TELA_TAG,
                    "asset_name": asset_name,
                    "cuda_tag": chosen_cuda,
                    "size_mb": size_mb,
                    "raw_url": raw_url,
                    "url": apply_github_proxy(raw_url, github_proxy),
                }
        except Exception:
            pass

    if not tag:
        tag = FALLBACK_TELA_TAG

    raw_url = f"https://github.com/sfumato-ai/tela/releases/download/{tag}/{asset_name}"
    return {
        "tag": tag,
        "asset_name": asset_name,
        "cuda_tag": chosen_cuda,
        "size_mb": size_mb,
        "raw_url": raw_url,
        "url": apply_github_proxy(raw_url, github_proxy),
    }


def _install_ffmpeg_from_zip(zip_path: Path) -> None:
    """Extract ffmpeg.exe and ffprobe.exe from a downloaded archive into tools/ffmpeg/bin."""
    ea.TOOLS_FFMPEG_BIN.mkdir(parents=True, exist_ok=True)
    extracted = {"ffmpeg.exe": False, "ffprobe.exe": False}
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                base = Path(member.filename).name.lower()
                if base in extracted:
                    target = ea.TOOLS_FFMPEG_BIN / base
                    with zf.open(member, "r") as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    extracted[base] = True
        if not extracted["ffmpeg.exe"] or not extracted["ffprobe.exe"]:
            raise RuntimeError("压缩包内未同时找到 ffmpeg.exe 和 ffprobe.exe")
    finally:
        zip_path.unlink(missing_ok=True)


def check_bundle_requirements(
    model_ids: list[str],
    models_info: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    """Compute missing models, remaining download GB, and free disk space on models_dir."""
    catalog_map = {item["id"]: item for item in get_catalog_with_status(models_info, config)}
    missing_ids: list[str] = []
    required_gb = 0.0
    for mid in model_ids:
        entry = catalog_map.get(mid)
        if not entry or entry.get("installed"):
            continue
        if mid not in missing_ids:
            missing_ids.append(mid)
            rem = max(0.0, float(entry.get("size_gb") or 0.0) - float(entry.get("partial_mb") or 0.0) / 1024.0)
            required_gb += rem

    models_root = ea.get_models_dir(config)
    models_root.mkdir(parents=True, exist_ok=True)
    try:
        free_gb = round(shutil.disk_usage(models_root).free / (1024 ** 3), 1)
    except Exception:
        free_gb = 0.0
    required_gb = round(required_gb, 1)
    enough_space = True if not missing_ids else (free_gb == 0.0 or free_gb >= (required_gb + 2.0))
    return {
        "missing_ids": missing_ids,
        "missing_count": len(missing_ids),
        "required_gb": required_gb,
        "free_gb": free_gb,
        "enough_space": enough_space,
        "dest_dir": str(models_root),
    }


class DownloadManager:
    """Background resumable HTTP download manager with safe post-install hooks."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: dict[str, dict[str, Any]] = {}
        self._recent_order: collections.deque[str] = collections.deque(maxlen=20)
        self._cancel_flags: dict[str, threading.Event] = {}
        self._bundle_cancel = threading.Event()
        self._bundle_active = False

    def start_download(
        self,
        task_id: str,
        label: str,
        url: str,
        dest_path: Path,
        post_action: Callable[[Path], Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            existing = self._tasks.get(task_id)
            if existing and existing["status"] in ("downloading", "installing"):
                return self._public_task(existing)

            cancel_ev = threading.Event()
            self._cancel_flags[task_id] = cancel_ev
            task: dict[str, Any] = {
                "id": task_id,
                "label": label,
                "url": url,
                "dest_path": str(dest_path),
                "status": "downloading",
                "downloaded_bytes": 0,
                "total_bytes": 0,
                "percent": 0,
                "speed_mb_s": 0.0,
                "error": "",
                "started_at": time.time(),
                "finished_at": None,
            }
            self._tasks[task_id] = task
            if task_id in self._recent_order:
                self._recent_order.remove(task_id)
            self._recent_order.appendleft(task_id)

        t = threading.Thread(
            target=self._download_worker,
            args=(task_id, url, dest_path, post_action, cancel_ev),
            name=f"dl-{task_id}",
            daemon=True,
        )
        t.start()
        return self._public_task(task)

    def start_model_download(
        self,
        model_id: str,
        config: dict[str, Any] | None = None,
        mirror: str | None = None,
    ) -> dict[str, Any]:
        cfg = config or ea.load_config()
        chosen_mirror = mirror or str(cfg.get("hf_mirror") or "hf-mirror")
        entry = next((m for m in MODEL_CATALOG if m["id"] == model_id), None)
        if not entry:
            raise ValueError(f"未知的模型 ID: {model_id}")
        dest = ea.get_models_dir(cfg) / entry["subdir"] / entry["name"]
        url = build_hf_url(entry["repo"], entry["file_path"], chosen_mirror)
        return self.start_download(
            task_id=f"model_{model_id}",
            label=entry["name"],
            url=url,
            dest_path=dest,
        )

    def _register_sync_task(self, task_id: str, label: str, url: str, dest_path: Path) -> tuple[dict[str, Any], threading.Event]:
        with self._lock:
            cancel_ev = threading.Event()
            self._cancel_flags[task_id] = cancel_ev
            task: dict[str, Any] = {
                "id": task_id,
                "label": label,
                "url": url,
                "dest_path": str(dest_path),
                "status": "downloading",
                "downloaded_bytes": 0,
                "total_bytes": 0,
                "percent": 0,
                "speed_mb_s": 0.0,
                "error": "",
                "started_at": time.time(),
                "finished_at": None,
            }
            self._tasks[task_id] = task
            if task_id in self._recent_order:
                self._recent_order.remove(task_id)
            self._recent_order.appendleft(task_id)
            return task, cancel_ev

    def cancel_bundle(self) -> dict[str, Any]:
        with self._lock:
            self._bundle_cancel.set()
            for tid, ev in list(self._cancel_flags.items()):
                if tid.startswith("model_"):
                    ev.set()
            self._bundle_active = False
        return {"ok": True}

    def start_model_bundle(
        self,
        model_ids: list[str],
        models_info: dict[str, Any],
        config: dict[str, Any],
        mirror: str | None = None,
        ignore_space: bool = False,
    ) -> dict[str, Any]:
        req = check_bundle_requirements(model_ids, models_info, config)
        if not req["missing_ids"]:
            return {"ok": True, "queued": [], "message": "本机推荐模型组件已全部就绪", **req}
        if not req["enough_space"] and not ignore_space:
            raise RuntimeError(
                f"磁盘可用空间不足：还需约 {req['required_gb']} GB（建议预留 2 GB），当前剩余 {req['free_gb']} GB（{req['dest_dir']}）"
            )

        with self._lock:
            if self._bundle_active:
                return {"ok": True, "queued": req["missing_ids"], "already_running": True, **req}
            self._bundle_active = True
            self._bundle_cancel.clear()

        chosen_mirror = mirror or str(config.get("hf_mirror") or "hf-mirror")
        cat_map = {m["id"]: m for m in MODEL_CATALOG}

        def _bundle_worker() -> None:
            try:
                for mid in req["missing_ids"]:
                    if self._bundle_cancel.is_set():
                        break
                    entry = cat_map.get(mid)
                    if not entry:
                        continue
                    dest = ea.get_models_dir(config) / entry["subdir"] / entry["name"]
                    if dest.is_file():
                        continue
                    url = build_hf_url(entry["repo"], entry["file_path"], chosen_mirror)
                    _, cancel_ev = self._register_sync_task(f"model_{mid}", entry["name"], url, dest)
                    self._download_worker(f"model_{mid}", url, dest, None, cancel_ev)
            finally:
                with self._lock:
                    self._bundle_active = False

        t = threading.Thread(target=_bundle_worker, name="dl-bundle", daemon=True)
        t.start()
        return {"ok": True, "queued": req["missing_ids"], **req}

    def start_engine_download(self, cuda_tag: str | None = None, github_proxy: str = "") -> dict[str, Any]:
        rel = fetch_latest_tela_release(cuda_tag=cuda_tag, github_proxy=github_proxy)
        ea.USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
        dest_zip = ea.USER_DATA_DIR / rel["asset_name"]

        def _post_install(zip_file: Path) -> None:
            try:
                ea.upgrade_engine(zip_file)
            finally:
                zip_file.unlink(missing_ok=True)

        return self.start_download(
            task_id="engine_latest",
            label=f"tela {rel['tag']} ({rel['cuda_tag']})",
            url=rel["url"],
            dest_path=dest_zip,
            post_action=_post_install,
        )

    def start_ffmpeg_download(self, github_proxy: str = "") -> dict[str, Any]:
        ea.USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
        dest_zip = ea.USER_DATA_DIR / "ffmpeg-release-essentials.zip"
        url = apply_github_proxy(FFMPEG_ESSENTIALS_URL, github_proxy)
        return self.start_download(
            task_id="tool_ffmpeg",
            label="FFmpeg 便携版 (ffmpeg + ffprobe)",
            url=url,
            dest_path=dest_zip,
            post_action=_install_ffmpeg_from_zip,
        )

    def cancel(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            ev = self._cancel_flags.get(task_id)
            task = self._tasks.get(task_id)
            if not task:
                return {"ok": False, "error": "未找到对应下载任务"}
            if ev:
                ev.set()
            if task["status"] == "downloading":
                task["status"] = "cancelled"
                task["finished_at"] = time.time()
            return {"ok": True, "status": task["status"]}

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._public_task(self._tasks[tid]) for tid in self._recent_order if tid in self._tasks]

    @staticmethod
    def _public_task(t: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": t["id"],
            "label": t["label"],
            "status": t["status"],
            "downloaded_mb": round(t["downloaded_bytes"] / (1024 * 1024), 1),
            "total_mb": round(t["total_bytes"] / (1024 * 1024), 1),
            "percent": t["percent"],
            "speed_mb_s": t["speed_mb_s"],
            "error": t["error"],
        }

    def _download_worker(
        self,
        task_id: str,
        url: str,
        dest_path: Path,
        post_action: Callable[[Path], Any] | None,
        cancel_ev: threading.Event,
    ) -> None:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        part_path = dest_path.with_name(f"{dest_path.name}.part")
        offset = part_path.stat().st_size if part_path.is_file() else 0

        headers = {"User-Agent": USER_AGENT}
        if offset > 0:
            headers["Range"] = f"bytes={offset}-"

        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                status_code = getattr(resp, "status", 200)
                if status_code == 206 and offset > 0:
                    mode = "ab"
                    content_range = resp.headers.get("Content-Range", "")
                    if "/" in content_range and content_range.rsplit("/", 1)[-1].isdigit():
                        total_bytes = int(content_range.rsplit("/", 1)[-1])
                    else:
                        clen = int(resp.headers.get("Content-Length") or "0")
                        total_bytes = offset + clen if clen > 0 else 0
                else:
                    offset = 0
                    mode = "wb"
                    clen = int(resp.headers.get("Content-Length") or "0")
                    total_bytes = clen if clen > 0 else 0

                with self._lock:
                    task = self._tasks[task_id]
                    task["downloaded_bytes"] = offset
                    task["total_bytes"] = total_bytes
                    task["percent"] = int((offset / total_bytes) * 100) if total_bytes > 0 else 0

                downloaded = offset
                last_ts = time.time()
                last_bytes = offset

                with part_path.open(mode) as fh:
                    while not cancel_ev.is_set():
                        chunk = resp.read(262144)
                        if not chunk:
                            break
                        fh.write(chunk)
                        downloaded += len(chunk)
                        now = time.time()
                        dt = now - last_ts
                        if dt >= 0.4:
                            speed = round(((downloaded - last_bytes) / (1024 * 1024)) / dt, 2)
                            last_ts = now
                            last_bytes = downloaded
                            with self._lock:
                                task = self._tasks[task_id]
                                task["downloaded_bytes"] = downloaded
                                task["speed_mb_s"] = speed
                                if total_bytes > 0:
                                    task["percent"] = min(99, int((downloaded / total_bytes) * 100))

            if cancel_ev.is_set():
                with self._lock:
                    task = self._tasks[task_id]
                    task["status"] = "cancelled"
                    task["finished_at"] = time.time()
                return

            actual_size = part_path.stat().st_size if part_path.is_file() else 0
            if actual_size <= 0 or (total_bytes > 0 and actual_size < total_bytes):
                raise RuntimeError(f"文件传输不完整（{actual_size}/{total_bytes} 字节），请点击继续下载")

            if dest_path.exists():
                dest_path.unlink()
            part_path.replace(dest_path)

            if post_action is not None:
                with self._lock:
                    task = self._tasks[task_id]
                    task["status"] = "installing"
                    task["percent"] = 99
                post_action(dest_path)

            with self._lock:
                task = self._tasks[task_id]
                task["downloaded_bytes"] = downloaded
                if task["total_bytes"] == 0:
                    task["total_bytes"] = downloaded
                task["percent"] = 100
                task["status"] = "completed"
                task["finished_at"] = time.time()
        except urllib.error.HTTPError as exc:
            # Handle stale .part exceeding remote size (416) by clearing .part once
            if exc.code == 416 and part_path.is_file():
                part_path.unlink(missing_ok=True)
            with self._lock:
                task = self._tasks[task_id]
                task["status"] = "failed"
                task["error"] = f"HTTP {exc.code}: {exc.reason}"
                task["finished_at"] = time.time()
        except Exception as exc:
            with self._lock:
                task = self._tasks[task_id]
                if cancel_ev.is_set():
                    task["status"] = "cancelled"
                else:
                    task["status"] = "failed"
                    task["error"] = str(exc)
                task["finished_at"] = time.time()
