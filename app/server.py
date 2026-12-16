"""Local HTTP API server and sequential render queue for Tela Studio."""

from __future__ import annotations

import argparse
import atexit
import collections
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import downloader as dl  # noqa: E402
import engine_adapter as ea  # noqa: E402
import studio_features as sf  # noqa: E402

WEB_DIR = ea.BUNDLE_DIR / "web"

mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("audio/wav", ".wav")

_SPONSOR_ASSET_NAMES = (
    "sponsor_wechat.png",
    "sponsor_wechat.jpg",
    "sponsor_alipay.png",
    "sponsor_alipay.jpg",
)


def _resolve_sponsor_asset(fname: str) -> Path | None:
    if fname not in _SPONSOR_ASSET_NAMES:
        return None
    for base in (ea.ROOT_DIR / "assets", ea.BUNDLE_DIR / "assets"):
        p = base / fname
        if p.is_file():
            return p
    return None


def _find_sponsor_assets() -> dict[str, str]:
    found = {"wechat": "", "alipay": ""}
    for fname in ("sponsor_wechat.png", "sponsor_wechat.jpg"):
        if _resolve_sponsor_asset(fname):
            found["wechat"] = f"/api/sponsor-asset/{fname}"
            break
    for fname in ("sponsor_alipay.png", "sponsor_alipay.jpg"):
        if _resolve_sponsor_asset(fname):
            found["alipay"] = f"/api/sponsor-asset/{fname}"
            break
    return found


class _ServeFallbackError(RuntimeError):
    """Raised when `tela serve` cannot satisfy a request and one-shot fallback is needed."""


class TelaDaemonManager:
    """Manages a local keep-alive `tela serve` daemon for warm renders."""

    def __init__(self) -> None:
        self._op_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._port: int = 0
        self._checkpoint: str = ""
        self._ready: bool = False
        self._loading: bool = False
        self._ready_s: float = 0.0
        self._error: str = ""
        self._recent_logs: collections.deque[str] = collections.deque(maxlen=200)
        self._log_callback: Callable[[str], None] | None = None
        self._stop_seq = 0

    @staticmethod
    def _pick_free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

    def _terminate_proc(self, proc: subprocess.Popen[str] | None) -> None:
        if proc is None:
            return
        try:
            proc.terminate()
            try:
                proc.wait(timeout=0.5)
                return
            except subprocess.TimeoutExpired:
                pass
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=3,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        except Exception:
            pass
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:
            pass

    def _reader_loop(self, proc: subprocess.Popen[str], seq: int) -> None:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.rstrip("\r\n")
            if not line:
                continue
            clean = ea.strip_ansi(line).strip()
            if not clean:
                continue
            m = re.search(r"ready_s=([0-9.]+)", clean)
            with self._state_lock:
                if seq != self._stop_seq:
                    break
                self._recent_logs.append(clean)
                if m:
                    try:
                        self._ready_s = float(m.group(1))
                    except ValueError:
                        pass
                cb = self._log_callback
            if cb is not None:
                try:
                    cb(line)
                except Exception:
                    pass

    def status(self) -> dict[str, Any]:
        cfg = ea.load_config()
        with self._state_lock:
            alive = self._proc is not None and self._proc.poll() is None
            if not alive and (self._ready or self._loading):
                self._ready = False
                self._loading = False
            return {
                "enabled": bool(cfg.get("daemon_mode", False)),
                "running": alive,
                "ready": bool(alive and self._ready),
                "loading": bool(alive and self._loading),
                "checkpoint": self._checkpoint if alive else "",
                "port": self._port if alive else 0,
                "ready_s": round(self._ready_s, 2) if alive else 0.0,
                "error": self._error,
            }

    def stop(self) -> dict[str, Any]:
        with self._state_lock:
            proc = self._proc
            self._stop_seq += 1
            self._proc = None
            self._port = 0
            self._checkpoint = ""
            self._ready = False
            self._loading = False
            self._ready_s = 0.0
            self._log_callback = None
        self._terminate_proc(proc)
        return self.status()

    def ensure_ready(
        self,
        checkpoint: str,
        config: dict[str, Any] | None = None,
        on_log: Callable[[str], None] | None = None,
        timeout_s: int = 90,
    ) -> int:
        ckpt = str(checkpoint or "").strip()
        if not ckpt:
            raise _ServeFallbackError("未指定常驻服务模型 checkpoint")
        cfg = config or ea.load_config()

        with self._op_lock:
            with self._state_lock:
                alive = self._proc is not None and self._proc.poll() is None
                if alive and self._ready and self._checkpoint == ckpt:
                    return self._port
                old_proc = self._proc
                self._stop_seq += 1
                self._proc = None
                self._ready = False
                self._loading = False
                self._error = ""
            self._terminate_proc(old_proc)

            tela_exe = ea.get_tela_exe()
            if not tela_exe.is_file():
                raise FileNotFoundError("未找到 engine\\tela\\bin\\tela.exe")

            port = self._pick_free_port()
            env = ea.build_env(cfg)
            vram = str(cfg.get("vram_budget") or "auto").strip()
            ram = str(cfg.get("ram_budget") or "auto").strip()
            preload = str(cfg.get("preload_codecs") or "auto").strip().lower()
            if vram and vram != "auto":
                env["TELA_VRAM_BUDGET"] = vram
            if ram and ram != "auto":
                env["TELA_RAM_BUDGET"] = ram
            if preload in ("on", "off"):
                env["TELA_PRELOAD_CODECS"] = preload

            cmd = [
                str(tela_exe),
                "serve",
                "--listen",
                f"127.0.0.1:{port}",
                "--checkpoint",
                ckpt,
                "--allow-local-paths",
                "--allow-legacy-render",
            ]
            t0 = time.time()
            proc = subprocess.Popen(
                cmd,
                env=env,
                cwd=str(ea.ROOT_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            with self._state_lock:
                seq = self._stop_seq
                self._proc = proc
                self._port = port
                self._checkpoint = ckpt
                self._loading = True
                self._ready = False
                self._ready_s = 0.0
                self._recent_logs.clear()
                if on_log is not None:
                    self._log_callback = on_log

            threading.Thread(
                target=self._reader_loop,
                args=(proc, seq),
                name="tela-serve-reader",
                daemon=True,
            ).start()

            deadline = time.time() + timeout_s
            ready_ok = False
            try:
                while time.time() < deadline:
                    if proc.poll() is not None:
                        break
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/readyz", timeout=2) as resp:
                            if resp.status == 200:
                                data = json.loads(resp.read().decode("utf-8"))
                                if data.get("ready"):
                                    ready_ok = True
                                    break
                    except Exception:
                        pass
                    time.sleep(0.35)
            finally:
                with self._state_lock:
                    if seq == self._stop_seq:
                        self._loading = False
                        if self._log_callback is on_log:
                            self._log_callback = None

            if not ready_ok:
                tail = " | ".join(list(self._recent_logs)[-3:])
                self.stop()
                with self._state_lock:
                    self._error = tail or "常驻服务启动超时"
                raise _ServeFallbackError(f"常驻服务加载模型失败: {self._error}")

            with self._state_lock:
                if seq == self._stop_seq:
                    self._ready = True
                    if self._ready_s <= 0:
                        self._ready_s = round(time.time() - t0, 2)
            return port

    def render_via_serve(
        self,
        payload: dict[str, Any],
        job: dict[str, Any],
        lock: threading.Lock,
    ) -> dict[str, Any]:
        with self._state_lock:
            port = self._port
            if not (self._proc and self._proc.poll() is None and self._ready and port > 0):
                raise _ServeFallbackError("常驻引擎服务未就绪")

            def _on_line(raw_line: str) -> None:
                with lock:
                    clean = ea.parse_progress_line(raw_line, job)
                    if clean:
                        logs = job["logs"]
                        logs.append(clean)
                        if len(logs) > 500:
                            del logs[: len(logs) - 500]

            self._log_callback = _on_line

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/render",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=1800) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                data = json.loads(raw)
                return data if isinstance(data, dict) else {"ok": True}
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if exc.code in (400, 404, 405, 422):
                raise _ServeFallbackError(f"HTTP {exc.code}: {err_body}") from exc
            raise RuntimeError(err_body or f"tela serve HTTP {exc.code}") from exc
        except (urllib.error.URLError, ConnectionError, OSError, TimeoutError) as exc:
            raise _ServeFallbackError(f"常驻服务连接中断: {exc}") from exc
        finally:
            with self._state_lock:
                self._log_callback = None


class JobManager:
    """Thread-safe sequential render queue wrapping tela.exe subprocesses."""

    def __init__(self, get_daemon: Callable[[], TelaDaemonManager] | None = None) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._get_daemon = get_daemon
        self._active: dict[str, Any] | None = None
        self._active_proc: subprocess.Popen[str] | None = None
        self._queue: collections.deque[dict[str, Any]] = collections.deque()
        self._history: collections.deque[dict[str, Any]] = collections.deque(maxlen=25)
        self._stop_worker = False
        self._last_seed: int | None = None
        self._worker = threading.Thread(target=self._run_loop, name="tela-worker", daemon=True)
        self._worker.start()

    @property
    def last_seed(self) -> int | None:
        with self._lock:
            return self._last_seed

    def is_busy(self) -> bool:
        with self._lock:
            return self._active is not None or len(self._queue) > 0

    def enqueue(
        self,
        params: dict[str, Any],
        engine_info: dict[str, Any],
        batch_count: int = 1,
    ) -> list[dict[str, Any]]:
        cfg = ea.load_config()
        outputs_dir = ea.get_outputs_dir(cfg)
        outputs_dir.mkdir(parents=True, exist_ok=True)

        schema = ea.load_schema()
        modes = {m["id"]: m for m in schema["modes"]}
        mode_id = str(params.get("mode") or "ref2va")
        mode_meta = modes.get(mode_id, modes["ref2va"])
        supported = set(engine_info.get("supported_flags") or [])
        models_info = ea.scan_models(cfg, engine_info)

        count = max(1, min(4, int(batch_count or 1)))
        raw_seed = params.get("seed")
        has_fixed_seed = False
        base_seed = 0
        if raw_seed not in (None, "", -1, "-1"):
            try:
                parsed_seed = int(raw_seed)
                if parsed_seed >= 0:
                    has_fixed_seed = True
                    base_seed = parsed_seed
            except (TypeError, ValueError):
                pass

        created_jobs: list[dict[str, Any]] = []
        for idx in range(count):
            actual_seed = (base_seed + idx) if has_fixed_seed else (secrets.randbelow(2147483647) + 1)
            item_params = dict(params)
            item_params["seed"] = actual_seed

            job_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
            out_name = f"tela_{mode_meta['id']}_{job_id}.{mode_meta['output_ext']}"
            output_path = outputs_dir / out_name

            cmd_info = ea.build_render_command(
                params=item_params,
                config=cfg,
                output_path=output_path,
                prompt_files_dir=ea.PROMPTS_DIR,
                supported_flags=supported,
                job_id=job_id,
                models_info=models_info,
                resolved_seed=actual_seed,
            )
            serve_spec = ea.build_serve_render_payload(
                params=item_params,
                config=cfg,
                output_path=output_path,
                models_info=models_info,
                resolved_seed=actual_seed,
            )

            job = {
                "id": job_id,
                "mode": mode_meta["id"],
                "mode_label": mode_meta["label"],
                "prompt": str(item_params.get("prompt") or "").strip(),
                "params": item_params,
                "argv": cmd_info["argv"],
                "display_command": cmd_info["display_command"],
                "serve_spec": serve_spec,
                "resolved_checkpoint": cmd_info.get("resolved_checkpoint") or "",
                "seed": actual_seed,
                "speed_str": "",
                "tops_str": "",
                "eta_str": "",
                "timings": {},
                "output_name": out_name,
                "output_path": str(output_path),
                "width": cmd_info["width"],
                "height": cmd_info["height"],
                "frames": cmd_info["frames"],
                "status": "queued",
                "stage": "queued",
                "percent": 0,
                "step": 0,
                "steps": 0,
                "error": "",
                "diagnosis": None,
                "created_at": time.time(),
                "started_at": None,
                "finished_at": None,
                "logs": [],
                "cancel_requested": False,
            }
            with self._cond:
                self._last_seed = actual_seed
                self._queue.append(job)
                self._cond.notify_all()
            created_jobs.append(self._public_job(job))

        return created_jobs

    def cancel(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            for item in list(self._queue):
                if item["id"] == job_id:
                    self._queue.remove(item)
                    item["status"] = "cancelled"
                    item["finished_at"] = time.time()
                    self._history.appendleft(item)
                    return {"ok": True, "status": "cancelled"}

            if self._active and self._active["id"] == job_id:
                self._active["cancel_requested"] = True
                proc = self._active_proc
                if proc and proc.poll() is None:
                    self._terminate_process_tree(proc)
                daemon = self._get_daemon() if self._get_daemon else None
                if daemon is not None:
                    daemon.stop()
                return {"ok": True, "status": "cancelling"}

        return {"ok": False, "error": "未找到对应任务"}

    def move_queued(self, job_id: str, direction: str) -> dict[str, Any]:
        with self._lock:
            q = list(self._queue)
            idx = next((i for i, j in enumerate(q) if j["id"] == job_id), -1)
            if idx < 0:
                return {"ok": False, "error": "任务不在等待队列中"}
            swap_idx = idx - 1 if direction == "up" else idx + 1
            if 0 <= swap_idx < len(q):
                q[idx], q[swap_idx] = q[swap_idx], q[idx]
                self._queue = collections.deque(q)
            return {"ok": True}

    def clear_queue(self) -> dict[str, Any]:
        with self._lock:
            cleared = len(self._queue)
            self._queue.clear()
            return {"ok": True, "cleared": cleared}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active": self._public_job(self._active) if self._active else None,
                "queue": [self._public_job(j) for j in self._queue],
                "history": [self._public_job(j) for j in self._history],
            }

    @staticmethod
    def _public_job(job: dict[str, Any]) -> dict[str, Any]:
        elapsed = 0.0
        if job.get("started_at"):
            end = job.get("finished_at") or time.time()
            elapsed = round(max(0.0, end - job["started_at"]), 1)
        return {
            "id": job["id"],
            "mode": job["mode"],
            "mode_label": job["mode_label"],
            "prompt": job["prompt"][:160],
            "display_command": job["display_command"],
            "resolved_checkpoint": job.get("resolved_checkpoint", ""),
            "seed": job.get("seed"),
            "speed_str": job.get("speed_str", ""),
            "tops_str": job.get("tops_str", ""),
            "eta_str": job.get("eta_str", ""),
            "timings": job.get("timings", {}),
            "output_name": job["output_name"],
            "width": job["width"],
            "height": job["height"],
            "frames": job["frames"],
            "status": job["status"],
            "stage": job["stage"],
            "percent": job["percent"],
            "step": job["step"],
            "steps": job["steps"],
            "error": job["error"],
            "diagnosis": job.get("diagnosis"),
            "elapsed_sec": elapsed,
            "logs": job["logs"][-120:],
        }

    @staticmethod
    def _terminate_process_tree(proc: subprocess.Popen[str]) -> None:
        try:
            proc.terminate()
            try:
                proc.wait(timeout=0.4)
                return
            except subprocess.TimeoutExpired:
                pass
            if os.name == "nt":
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=2,
                    creationflags=creationflags,
                )
        except Exception:
            pass
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:
            pass

    def _run_loop(self) -> None:
        while not self._stop_worker:
            with self._cond:
                while not self._queue and not self._stop_worker:
                    self._cond.wait(timeout=0.5)
                if self._stop_worker:
                    return
                job = self._queue.popleft()
                job["status"] = "running"
                job["stage"] = "loading"
                job["percent"] = 5
                job["started_at"] = time.time()
                self._active = job

            self._execute_job(job)

            with self._lock:
                self._active = None
                self._active_proc = None
                self._history.appendleft(job)

    def _append_job_log(self, job: dict[str, Any], raw_line: str) -> None:
        with self._lock:
            clean = ea.parse_progress_line(raw_line, job)
            if clean:
                logs = job["logs"]
                logs.append(clean)
                if len(logs) > 500:
                    del logs[: len(logs) - 500]

    def _execute_job(self, job: dict[str, Any]) -> None:
        cfg = ea.load_config()
        out_path = Path(job["output_path"])
        daemon = self._get_daemon() if self._get_daemon else None
        serve_spec = job.get("serve_spec") or {}

        if daemon is not None and cfg.get("daemon_mode") and serve_spec.get("can_use_serve"):
            try:
                ckpt = str(serve_spec.get("checkpoint") or "").strip()
                self._append_job_log(job, f"⚡ 常驻服务已启用，正在复用/准备模型：{ckpt}")
                daemon.ensure_ready(ckpt, cfg, on_log=lambda ln: self._append_job_log(job, ln))
                res = daemon.render_via_serve(serve_spec["payload"], job, self._lock)
                job["finished_at"] = time.time()
                if job.get("cancel_requested"):
                    job["status"] = "cancelled"
                    job["error"] = "已由用户手动停止"
                    return
                if out_path.is_file() and out_path.stat().st_size > 0:
                    with self._lock:
                        job["timings"] = {
                            "encode": f"{round(float(res.get('encode_ms') or 0) / 1000, 2)}s",
                            "dit": f"{round(float(res.get('dit_ms') or 0) / 1000, 2)}s",
                            "vae": f"{round(float(res.get('decode_ms') or 0) / 1000, 2)}s",
                            "total": f"{round(float(res.get('wall_ms') or 0) / 1000, 2)}s",
                        }
                    job["status"] = "completed"
                    job["stage"] = "done"
                    job["percent"] = 100
                    if out_path.suffix.lower() == ".mp4":
                        try:
                            sf.generate_video_thumbnail(out_path)
                        except Exception:
                            pass
                    self._write_metadata(job, out_path)
                    return
                raise _ServeFallbackError("常驻服务未生成输出文件")
            except _ServeFallbackError as fb_exc:
                if job.get("cancel_requested"):
                    job["status"] = "cancelled"
                    job["error"] = "已由用户手动停止"
                    job["finished_at"] = time.time()
                    return
                self._append_job_log(job, f"常驻服务不支持当前参数或连接中断（{fb_exc}），自动切换单次渲染...")
                daemon.stop()
            except Exception as exc:
                if job.get("cancel_requested"):
                    job["status"] = "cancelled"
                    job["error"] = "已由用户手动停止"
                    job["finished_at"] = time.time()
                    return
                job["finished_at"] = time.time()
                job["status"] = "failed"
                job["error"] = str(exc)
                try:
                    job["diagnosis"] = sf.diagnose_render_error(job["error"], job["logs"], ea.detect_hardware_profile(cfg))
                except Exception:
                    job["diagnosis"] = None
                return
        elif daemon is not None:
            # Release warm daemon VRAM before running one-shot CLI render
            daemon.stop()

        env = ea.build_env(cfg)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        try:
            proc = subprocess.Popen(
                job["argv"],
                env=env,
                cwd=str(ea.ROOT_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
            )
        except Exception as exc:
            job["status"] = "failed"
            job["error"] = f"无法启动 tela.exe: {exc}"
            job["finished_at"] = time.time()
            return

        with self._lock:
            self._active_proc = proc

        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.rstrip("\r\n")
            if not line:
                continue
            self._append_job_log(job, line)

        rc = proc.wait()
        job["finished_at"] = time.time()

        if job.get("cancel_requested"):
            job["status"] = "cancelled"
            job["error"] = "已由用户手动停止"
            return

        if rc == 0 and out_path.is_file() and out_path.stat().st_size > 0:
            job["status"] = "completed"
            job["stage"] = "done"
            job["percent"] = 100
            if out_path.suffix.lower() == ".mp4":
                try:
                    sf.generate_video_thumbnail(out_path)
                except Exception:
                    pass
            self._write_metadata(job, out_path)
        else:
            job["status"] = "failed"
            last_err = next((ln for ln in reversed(job["logs"]) if ln.strip()), "")
            job["error"] = last_err or f"渲染进程异常退出 (exit={rc})"
            try:
                job["diagnosis"] = sf.diagnose_render_error(
                    job["error"],
                    job["logs"],
                    ea.detect_hardware_profile(cfg),
                )
            except Exception:
                job["diagnosis"] = None

    @staticmethod
    def _write_metadata(job: dict[str, Any], out_path: Path) -> None:
        meta_path = out_path.with_name(f"{out_path.name}.meta.json")
        meta = {
            "id": job["id"],
            "mode": job["mode"],
            "mode_label": job["mode_label"],
            "prompt": job["prompt"],
            "params": job["params"],
            "display_command": job["display_command"],
            "resolved_checkpoint": job.get("resolved_checkpoint", ""),
            "seed": job.get("seed"),
            "timings": job.get("timings", {}),
            "width": job["width"],
            "height": job["height"],
            "frames": job["frames"],
            "created_at": int(time.time()),
            "elapsed_sec": round((job["finished_at"] or time.time()) - (job["started_at"] or time.time()), 1),
        }
        try:
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass


class StudioState:
    """Shared server state holding cached engine info, daemon manager, and job queue."""

    def __init__(self) -> None:
        self.daemon = TelaDaemonManager()
        self.jobs = JobManager(get_daemon=lambda: self.daemon)
        self.downloads = dl.DownloadManager()
        self._info_lock = threading.Lock()
        self._engine_info: dict[str, Any] | None = None

    def get_engine_info(self, refresh: bool = False) -> dict[str, Any]:
        with self._info_lock:
            if refresh or self._engine_info is None:
                self._engine_info = ea.get_engine_info()
            return self._engine_info


STATE = StudioState()
atexit.register(STATE.daemon.stop)


def list_outputs(config: dict[str, Any]) -> list[dict[str, Any]]:
    """List rendered media files in outputs_dir sorted newest-first."""
    out_dir = ea.get_outputs_dir(config)
    if not out_dir.is_dir():
        return []
    media_exts = {".mp4", ".png", ".jpg", ".jpeg", ".webp"}
    favorites = ea.load_favorites()
    items: list[dict[str, Any]] = []
    for p in out_dir.iterdir():
        if not p.is_file() or p.suffix.lower() not in media_exts or p.name.lower().endswith(".thumb.jpg"):
            continue
        meta: dict[str, Any] = {}
        meta_file = p.with_name(f"{p.name}.meta.json")
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        stat = p.stat()
        is_vid = p.suffix.lower() == ".mp4"
        thumb_file = p.with_name(f"{p.name}.thumb.jpg")
        items.append(
            {
                "name": p.name,
                "path": str(p),
                "url": f"/api/outputs/{urllib.parse.quote(p.name)}",
                "thumb_url": f"/api/outputs/{urllib.parse.quote(p.name)}/thumb" if is_vid else "",
                "has_thumb": thumb_file.is_file() if is_vid else False,
                "type": "video" if is_vid else "image",
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
                "mtime": int(stat.st_mtime),
                "is_favorite": p.name in favorites,
                "meta": meta,
            }
        )
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items


def _sanitize_filename(raw_name: str, fallback: str = "upload.bin") -> str:
    base = Path(raw_name).name.strip()
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base)
    return cleaned or fallback


def _safe_child(parent: Path, filename: str) -> Path | None:
    target = (parent / filename).resolve()
    try:
        target.relative_to(parent.resolve())
    except ValueError:
        return None
    return target


class StudioHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving static UI assets and Studio REST APIs."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy per-request logs; startup URL is printed cleanly.
        return

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _serve_file(self, path: Path, support_range: bool = False) -> None:
        if not path.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "文件不存在"})
            return

        size = path.stat().st_size
        ctype, _ = mimetypes.guess_type(str(path))
        ctype = ctype or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype = f"{ctype}; charset=utf-8"

        range_header = self.headers.get("Range") if support_range else None
        start = 0
        end = size - 1
        status = HTTPStatus.OK

        if range_header and size > 0:
            m = re.match(r"bytes=(\d*)-(\d*)", range_header.strip())
            if m:
                s_str, e_str = m.groups()
                if s_str:
                    start = int(s_str)
                    end = int(e_str) if e_str else size - 1
                elif e_str:
                    suffix_len = int(e_str)
                    start = max(0, size - suffix_len)
                    end = size - 1
                if start >= size or end < start:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                end = min(end, size - 1)
                status = HTTPStatus.PARTIAL_CONTENT

        length = max(0, end - start + 1) if size > 0 else 0
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        if support_range:
            self.send_header("Accept-Ranges", "bytes")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()

        if length == 0:
            return
        with path.open("rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_GET(self) -> None:
        try:
            self._handle_get()
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def _handle_get(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self._serve_file(WEB_DIR / "index.html")
            return
        if path in ("/styles.css", "/app.js", "/studio_tools.js", "/i18n.js", "/favicon.svg"):
            self._serve_file(WEB_DIR / path.lstrip("/"))
            return

        if path == "/api/health":
            info = STATE.get_engine_info()
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "app_version": ea.load_schema().get("app_version", "1.0.0"),
                    "engine_version": info.get("version"),
                    "installed": info.get("installed", False),
                },
            )
            return

        if path == "/api/bootstrap":
            cfg = ea.load_config()
            info = STATE.get_engine_info()
            models = ea.scan_models(cfg, info)
            gpu = ea.get_gpu_status()
            hardware = ea.detect_hardware_profile(cfg, info, gpu, models)
            self._send_json(
                HTTPStatus.OK,
                {
                    "schema": ea.load_schema(),
                    "config": cfg,
                    "engine": {**info, "gpu": gpu},
                    "hardware": hardware,
                    "models": models,
                    "prompt_templates": ea.load_prompt_templates(),
                    "characters": sf.load_characters(),
                    "cache_stats": sf.get_temp_cache_stats(),
                    "outputs": list_outputs(cfg),
                    "jobs": STATE.jobs.snapshot(),
                    "downloads": STATE.downloads.snapshot(),
                    "recommended_cuda": ea.detect_recommended_cuda_tag(),
                    "last_seed": STATE.jobs.last_seed,
                    "backups": ea.list_engine_backups(),
                    "daemon": STATE.daemon.status(),
                    "sponsor_assets": _find_sponsor_assets(),
                },
            )
            return

        if path == "/api/downloads":
            cfg = ea.load_config()
            info = STATE.get_engine_info()
            models = ea.scan_models(cfg, info)
            hardware = ea.detect_hardware_profile(cfg, info, None, models)
            qparams = urllib.parse.parse_qs(parsed.query)
            mirror = qparams.get("mirror", [None])[0]
            rec_ids = (hardware.get("active_profile") or {}).get("recommended_model_ids") or []
            self._send_json(
                HTTPStatus.OK,
                {
                    "catalog": dl.get_catalog_with_status(models, cfg, mirror_override=mirror, hardware_info=hardware),
                    "tasks": STATE.downloads.snapshot(),
                    "recommended_cuda": ea.detect_recommended_cuda_tag(),
                    "active_profile_id": hardware["active_profile_id"],
                    "bundle_preview": dl.check_bundle_requirements(rec_ids, models, cfg),
                },
            )
            return

        if path == "/api/characters":
            self._send_json(HTTPStatus.OK, {"characters": sf.load_characters()})
            return

        if path == "/api/maintenance/cache":
            self._send_json(HTTPStatus.OK, sf.get_temp_cache_stats())
            return

        if path == "/api/app/check-update":
            cfg = ea.load_config()
            qparams = urllib.parse.parse_qs(parsed.query)
            repo = str(qparams.get("repo", [cfg.get("github_repo", "")])[0] or "").strip()
            cur_ver = str(ea.load_schema().get("app_version") or "2.0.0")
            try:
                self._send_json(HTTPStatus.OK, sf.check_app_update(repo, cur_ver))
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"检查更新失败: {exc}"})
            return

        if path == "/api/hardware":
            cfg = ea.load_config()
            info = STATE.get_engine_info()
            models = ea.scan_models(cfg, info)
            self._send_json(HTTPStatus.OK, ea.detect_hardware_profile(cfg, info, ea.get_gpu_status(), models))
            return

        if path == "/api/prompt-templates":
            self._send_json(HTTPStatus.OK, {"prompt_templates": ea.load_prompt_templates()})
            return

        if path == "/api/gpu":
            self._send_json(HTTPStatus.OK, {**ea.get_gpu_status(), "memory": ea.get_system_memory()})
            return

        if path == "/api/config":
            self._send_json(HTTPStatus.OK, ea.load_config())
            return

        if path == "/api/jobs":
            self._send_json(HTTPStatus.OK, {**STATE.jobs.snapshot(), "daemon": STATE.daemon.status()})
            return

        if path == "/api/daemon/status":
            self._send_json(HTTPStatus.OK, STATE.daemon.status())
            return

        if path == "/api/outputs":
            self._send_json(HTTPStatus.OK, {"outputs": list_outputs(ea.load_config())})
            return

        if path == "/api/engine/backups":
            self._send_json(HTTPStatus.OK, {"backups": ea.list_engine_backups()})
            return

        if path.startswith("/api/outputs/") and path.endswith("/thumb"):
            fname = urllib.parse.unquote(path[len("/api/outputs/") : -len("/thumb")])
            out_dir = ea.get_outputs_dir(ea.load_config())
            target = _safe_child(out_dir, fname)
            if not target or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "文件不存在"})
                return
            thumb = target.with_name(f"{target.name}.thumb.jpg")
            if not thumb.is_file():
                gen = sf.generate_video_thumbnail(target)
                if not gen or not gen.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "缩略图不可用"})
                    return
            self._serve_file(thumb)
            return

        if path.startswith("/api/outputs/"):
            fname = urllib.parse.unquote(path[len("/api/outputs/") :])
            out_dir = ea.get_outputs_dir(ea.load_config())
            target = _safe_child(out_dir, fname)
            if not target:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "非法文件名"})
                return
            self._serve_file(target, support_range=True)
            return

        if path.startswith("/api/sponsor-asset/"):
            fname = urllib.parse.unquote(path[len("/api/sponsor-asset/") :]).strip()
            if fname not in _SPONSOR_ASSET_NAMES:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "赞赏图片不存在"})
                return
            found = _resolve_sponsor_asset(fname)
            if not found:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "赞赏图片不存在"})
                return
            self._serve_file(found)
            return

        if path.startswith("/api/uploads/"):
            fname = urllib.parse.unquote(path[len("/api/uploads/") :])
            target = _safe_child(ea.UPLOADS_DIR, fname)
            if not target:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "非法文件名"})
                return
            self._serve_file(target, support_range=True)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "接口不存在"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/doctor":
                cfg = ea.load_config()
                info = STATE.get_engine_info(refresh=True)
                models = ea.scan_models(cfg, info)
                gpu = ea.get_gpu_status(force=True)
                hardware = ea.detect_hardware_profile(cfg, info, gpu, models)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "engine": {**info, "gpu": gpu},
                        "hardware": hardware,
                        "models": models,
                        "backups": ea.list_engine_backups(),
                    },
                )
                return

            if path == "/api/hardware/apply":
                body = self._read_json_body()
                profile_id = str(body.get("profile_id") or "auto").strip()
                schema = ea.load_schema()
                valid_ids = {p["id"] for p in (schema.get("hardware_profiles") or []) if "id" in p}
                if profile_id != "auto" and profile_id not in valid_ids:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"未知硬件配置档位: {profile_id}"})
                    return
                cfg = ea.load_config()
                info = STATE.get_engine_info()
                models = ea.scan_models(cfg, info)
                gpu = ea.get_gpu_status()
                resolved_hw = ea.detect_hardware_profile({**cfg, "hardware_profile": profile_id}, info, gpu, models)
                ap = dict((resolved_hw.get("active_profile") or {}).get("apply_params") or {})
                ram_total_mb = int((resolved_hw.get("memory") or {}).get("ram_total_mb") or 0)
                if ram_total_mb > 0 and ram_total_mb < 22000 and resolved_hw.get("active_profile_id") == "vram24_plus":
                    ap["ram_budget"] = "10gb"
                    ap["preload_codecs"] = "off"
                updated_cfg = ea.save_config(
                    {
                        "hardware_profile": profile_id,
                        "vram_budget": ap.get("vram_budget", "auto"),
                        "ram_budget": ap.get("ram_budget", "auto"),
                        "preload_codecs": ap.get("preload_codecs", "auto"),
                    }
                )
                hardware = ea.detect_hardware_profile(updated_cfg, info, gpu, models)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "config": updated_cfg,
                        "hardware": hardware,
                        "applied_params": ap,
                    },
                )
                return

            if path == "/api/config":
                body = self._read_json_body()
                updated = ea.save_config(body)
                info = STATE.get_engine_info(refresh=True)
                models = ea.scan_models(updated, info)
                self._send_json(HTTPStatus.OK, {"config": updated, "engine": info, "models": models})
                return

            if path == "/api/presets/custom":
                body = self._read_json_body()
                presets = ea.save_custom_preset(body)
                self._send_json(HTTPStatus.OK, {"custom_presets": presets})
                return

            if path == "/api/prompt-templates":
                body = self._read_json_body()
                templates = ea.save_prompt_template(body)
                self._send_json(HTTPStatus.OK, {"prompt_templates": templates})
                return

            if path.startswith("/api/outputs/") and path.endswith("/favorite"):
                fname = urllib.parse.unquote(path[len("/api/outputs/") : -len("/favorite")])
                favs = ea.toggle_favorite(fname)
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "is_favorite": fname in favs, "outputs": list_outputs(ea.load_config())},
                )
                return

            if path.startswith("/api/outputs/") and path.endswith("/extract-last-frame"):
                fname = urllib.parse.unquote(path[len("/api/outputs/") : -len("/extract-last-frame")])
                out_dir = ea.get_outputs_dir(ea.load_config())
                target = _safe_child(out_dir, fname)
                if not target or not target.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "输出视频文件不存在"})
                    return
                frame = ea.extract_last_frame(target, ea.UPLOADS_DIR)
                self._send_json(HTTPStatus.OK, frame)
                return

            if path == "/api/upload":
                self._handle_upload()
                return

            if path == "/api/build-command":
                body = self._read_json_body()
                cfg = ea.load_config()
                info = STATE.get_engine_info()
                models_info = ea.scan_models(cfg, info)
                schema = ea.load_schema()
                modes = {m["id"]: m for m in schema["modes"]}
                mode_id = str(body.get("mode") or "ref2va")
                ext = modes.get(mode_id, modes["ref2va"])["output_ext"]
                preview_out = ea.get_outputs_dir(cfg) / f"preview_output.{ext}"
                cmd = ea.build_render_command(
                    params=body,
                    config=cfg,
                    output_path=preview_out,
                    prompt_files_dir=ea.PROMPTS_DIR,
                    supported_flags=set(info.get("supported_flags") or []),
                    job_id="preview",
                    models_info=models_info,
                )
                self._send_json(HTTPStatus.OK, cmd)
                return

            if path == "/api/jobs":
                body = self._read_json_body()
                validation_err = self._validate_job_params(body)
                if validation_err:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": validation_err})
                    return
                info = STATE.get_engine_info()
                if not info.get("installed"):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "未找到引擎 engine\\tela\\bin\\tela.exe"})
                    return
                compat_err = self._check_model_compatibility(body, info)
                if compat_err:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": compat_err})
                    return
                batch_count = int(body.get("batch_count") or 1)
                created = STATE.jobs.enqueue(body, info, batch_count=batch_count)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "job": created[0],
                        "jobs_created": created,
                        "jobs": STATE.jobs.snapshot(),
                        "last_seed": STATE.jobs.last_seed,
                    },
                )
                return

            if path == "/api/jobs/clear-queue":
                res = STATE.jobs.clear_queue()
                self._send_json(HTTPStatus.OK, {**res, "jobs": STATE.jobs.snapshot()})
                return

            if path.startswith("/api/jobs/") and path.endswith("/move"):
                job_id = path[len("/api/jobs/") : -len("/move")].strip("/")
                body = self._read_json_body()
                direction = str(body.get("direction") or "up").lower()
                res = STATE.jobs.move_queued(job_id, direction)
                self._send_json(HTTPStatus.OK, {**res, "jobs": STATE.jobs.snapshot()})
                return

            if path.startswith("/api/jobs/") and path.endswith("/cancel"):
                job_id = path[len("/api/jobs/") : -len("/cancel")].strip("/")
                self._send_json(HTTPStatus.OK, STATE.jobs.cancel(job_id))
                return

            if path == "/api/downloads/bundle":
                body = self._read_json_body()
                cfg = ea.load_config()
                info = STATE.get_engine_info()
                models = ea.scan_models(cfg, info)
                hardware = ea.detect_hardware_profile(cfg, info, None, models)
                model_ids = body.get("model_ids") or (hardware.get("active_profile") or {}).get("recommended_model_ids") or []
                mirror = str(body.get("mirror") or "").strip() or None
                ignore_space = bool(body.get("ignore_space"))
                res = STATE.downloads.start_model_bundle(
                    list(model_ids),
                    models,
                    cfg,
                    mirror=mirror,
                    ignore_space=ignore_space,
                )
                self._send_json(HTTPStatus.OK, {**res, "tasks": STATE.downloads.snapshot()})
                return

            if path == "/api/downloads/bundle/cancel":
                res = STATE.downloads.cancel_bundle()
                self._send_json(HTTPStatus.OK, {**res, "tasks": STATE.downloads.snapshot()})
                return

            if path == "/api/outputs/batch-delete":
                body = self._read_json_body()
                names = body.get("filenames") or []
                cfg = ea.load_config()
                out_dir = ea.get_outputs_dir(cfg)
                deleted = 0
                for fname in names:
                    target = _safe_child(out_dir, str(fname))
                    if target and target.is_file():
                        target.unlink(missing_ok=True)
                        target.with_name(f"{target.name}.meta.json").unlink(missing_ok=True)
                        target.with_name(f"{target.name}.thumb.jpg").unlink(missing_ok=True)
                        deleted += 1
                self._send_json(HTTPStatus.OK, {"ok": True, "deleted": deleted, "outputs": list_outputs(cfg)})
                return

            if path == "/api/outputs/concat":
                body = self._read_json_body()
                names = body.get("filenames") or []
                cfg = ea.load_config()
                out_dir = ea.get_outputs_dir(cfg)
                clips: list[Path] = []
                for fname in names:
                    target = _safe_child(out_dir, str(fname))
                    if target and target.is_file():
                        clips.append(target)
                out_name = f"tela_storyboard_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}.mp4"
                out_path = out_dir / out_name
                sf.concat_videos_ffmpeg(clips, out_path)
                try:
                    sf.generate_video_thumbnail(out_path)
                except Exception:
                    pass
                out_path.with_name(f"{out_path.name}.meta.json").write_text(
                    json.dumps(
                        {
                            "mode": "storyboard_concat",
                            "mode_label": "分镜拼接",
                            "prompt": f"合并片段：{', '.join(str(x) for x in names)}",
                            "created_at": int(time.time()),
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                outs = list_outputs(cfg)
                created_item = next((o for o in outs if o["name"] == out_name), None)
                self._send_json(HTTPStatus.OK, {"ok": True, "output": created_item, "outputs": outs})
                return

            if path == "/api/storyboard/render":
                body = self._read_json_body()
                shots = body.get("shots") or []
                shared = body.get("shared") or {}
                if not shots:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "请先添加至少一个分镜描述"})
                    return
                info = STATE.get_engine_info()
                if not info.get("installed"):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "未找到引擎 engine\\tela\\bin\\tela.exe"})
                    return
                all_created: list[dict[str, Any]] = []
                for s in shots:
                    prompt = str(s.get("prompt") or "").strip()
                    if not prompt:
                        continue
                    shot_params = {**shared}
                    shot_params["mode"] = str(s.get("mode") or shared.get("mode") or "ref2va")
                    shot_params["prompt"] = prompt
                    if s.get("duration_seconds"):
                        shot_params["duration_seconds"] = s["duration_seconds"]
                    compat_err = self._check_model_compatibility(shot_params, info)
                    if compat_err:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": compat_err})
                        return
                    all_created.extend(STATE.jobs.enqueue(shot_params, info, batch_count=1))
                if not all_created:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "没有有效的分镜提示词可提交"})
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "count": len(all_created), "jobs_created": all_created, "jobs": STATE.jobs.snapshot()},
                )
                return

            if path == "/api/characters":
                body = self._read_json_body()
                chars = sf.save_character(body)
                self._send_json(HTTPStatus.OK, {"ok": True, "characters": chars})
                return

            if path.startswith("/api/characters/") and path.endswith("/build-refmod"):
                cid = urllib.parse.unquote(path[len("/api/characters/") : -len("/build-refmod")])
                res = sf.build_character_refmod(cid)
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/browse-folder":
                body = self._read_json_body()
                res = sf.pick_folder_dialog(
                    initial_dir=str(body.get("initial_dir") or ""),
                    title=str(body.get("title") or "选择文件夹"),
                )
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/maintenance/clean-cache":
                res = sf.cleanup_temp_cache()
                self._send_json(HTTPStatus.OK, {**res, "cache_stats": sf.get_temp_cache_stats()})
                return

            if path == "/api/maintenance/desktop-shortcut":
                res = sf.create_desktop_shortcut()
                self._send_json(HTTPStatus.OK, res)
                return

            if path == "/api/downloads/model":
                body = self._read_json_body()
                cfg = ea.load_config()
                model_id = str(body.get("model_id") or "").strip()
                mirror = str(body.get("mirror") or "").strip() or None
                task = STATE.downloads.start_model_download(model_id, config=cfg, mirror=mirror)
                self._send_json(HTTPStatus.OK, {"task": task, "tasks": STATE.downloads.snapshot()})
                return

            if path == "/api/downloads/engine":
                if STATE.jobs.is_busy():
                    self._send_json(HTTPStatus.CONFLICT, {"error": "当前有渲染任务正在进行，请先停止后再更新引擎"})
                    return
                body = self._read_json_body()
                cfg = ea.load_config()
                cuda_tag = str(body.get("cuda_tag") or "").strip() or None
                proxy = str(body.get("github_proxy") if body.get("github_proxy") is not None else cfg.get("github_proxy") or "").strip()
                task = STATE.downloads.start_engine_download(cuda_tag=cuda_tag, github_proxy=proxy)
                self._send_json(HTTPStatus.OK, {"task": task, "tasks": STATE.downloads.snapshot()})
                return

            if path == "/api/downloads/ffmpeg":
                body = self._read_json_body()
                cfg = ea.load_config()
                proxy = str(
                    body.get("github_proxy") if body.get("github_proxy") is not None else cfg.get("github_proxy") or ""
                ).strip()
                task = STATE.downloads.start_ffmpeg_download(github_proxy=proxy)
                self._send_json(HTTPStatus.OK, {"task": task, "tasks": STATE.downloads.snapshot()})
                return

            if path.startswith("/api/downloads/") and path.endswith("/cancel"):
                tid = urllib.parse.unquote(path[len("/api/downloads/") : -len("/cancel")].strip("/"))
                res = STATE.downloads.cancel(tid)
                self._send_json(HTTPStatus.OK, {**res, "tasks": STATE.downloads.snapshot()})
                return

            if path == "/api/open-folder":
                body = self._read_json_body()
                self._handle_open_folder(body)
                return

            if path == "/api/daemon/toggle":
                body = self._read_json_body()
                enabled = bool(body.get("enabled"))
                updated = ea.save_config({"daemon_mode": enabled})
                if not enabled:
                    STATE.daemon.stop()
                self._send_json(HTTPStatus.OK, {"ok": True, "config": updated, "daemon": STATE.daemon.status()})
                return

            if path == "/api/daemon/start":
                body = self._read_json_body()
                cfg = ea.load_config()
                info = STATE.get_engine_info()
                models = ea.scan_models(cfg, info)
                defaults = models.get("default_checkpoints") or {}
                ckpt = str(body.get("checkpoint") or defaults.get("video") or defaults.get("image") or "").strip()
                if not ckpt:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "当前未找到可用主模型，请先配齐模型"})
                    return
                ea.save_config({"daemon_mode": True})

                def _warm_start() -> None:
                    try:
                        STATE.daemon.ensure_ready(ckpt, cfg)
                    except Exception:
                        pass

                threading.Thread(target=_warm_start, name="daemon-warm-start", daemon=True).start()
                self._send_json(HTTPStatus.OK, {"ok": True, "daemon": STATE.daemon.status()})
                return

            if path == "/api/daemon/stop":
                self._send_json(HTTPStatus.OK, {"ok": True, "daemon": STATE.daemon.stop()})
                return

            if path == "/api/engine/upgrade":
                STATE.daemon.stop()
                self._handle_engine_upgrade()
                return

            if path == "/api/engine/backups":
                self._send_json(HTTPStatus.OK, {"backups": ea.list_engine_backups()})
                return

            if path == "/api/engine/rollback":
                if STATE.jobs.is_busy():
                    self._send_json(HTTPStatus.CONFLICT, {"error": "当前有渲染任务正在进行，请先停止后再回滚引擎"})
                    return
                STATE.daemon.stop()
                body = self._read_json_body()
                res = ea.rollback_engine(str(body.get("backup_name") or ""))
                info = STATE.get_engine_info(refresh=True)
                self._send_json(HTTPStatus.OK, {**res, "engine": info, "backups": ea.list_engine_backups()})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "接口不存在"})
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    def do_DELETE(self) -> None:
        try:
            self._handle_delete()
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def _handle_delete(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/presets/custom/"):
            pid = urllib.parse.unquote(path[len("/api/presets/custom/") :])
            presets = ea.delete_custom_preset(pid)
            self._send_json(HTTPStatus.OK, {"custom_presets": presets})
            return

        if path.startswith("/api/prompt-templates/"):
            tid = urllib.parse.unquote(path[len("/api/prompt-templates/") :])
            templates = ea.delete_prompt_template(tid)
            self._send_json(HTTPStatus.OK, {"prompt_templates": templates})
            return

        if path.startswith("/api/characters/"):
            cid = urllib.parse.unquote(path[len("/api/characters/") :])
            chars = sf.delete_character(cid)
            self._send_json(HTTPStatus.OK, {"ok": True, "characters": chars})
            return

        if path.startswith("/api/outputs/"):
            fname = urllib.parse.unquote(path[len("/api/outputs/") :])
            out_dir = ea.get_outputs_dir(ea.load_config())
            target = _safe_child(out_dir, fname)
            if not target or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "输出文件不存在"})
                return
            target.unlink(missing_ok=True)
            target.with_name(f"{target.name}.meta.json").unlink(missing_ok=True)
            target.with_name(f"{target.name}.thumb.jpg").unlink(missing_ok=True)
            self._send_json(HTTPStatus.OK, {"ok": True, "outputs": list_outputs(ea.load_config())})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "接口不存在"})

    def _validate_job_params(self, params: dict[str, Any]) -> str | None:
        mode = str(params.get("mode") or "ref2va")
        prompt = str(params.get("prompt") or "").strip()
        if not prompt:
            return "请先填写画面描述（提示词）"
        if mode == "fl2va" and not str(params.get("first_frame") or "").strip():
            return "首尾帧视频模式需要至少上传一张「首帧图」"
        if mode == "extend" and not str(params.get("extend_video") or "").strip():
            return "视频续拍模式需要先上传一段「源视频」"
        if mode == "dub" and not str(params.get("dub_video") or "").strip():
            return "视频配音模式需要先上传一段「待配音视频」"
        if mode == "edit" and not str(params.get("canvas") or "").strip():
            return "图像编辑模式需要先上传一张「原图」"
        refs = params.get("refs") or []
        has_audio_ref = any(str(r.get("kind") or "").lower() == "audio" for r in refs if isinstance(r, dict))
        audio_mode = str(params.get("audio_mode") or "generate").strip()
        audio_file = str(params.get("audio_file") or "").strip()
        if has_audio_ref and audio_mode == "custom" and audio_file:
            return "参考声音（<Audio N> 音色克隆）需配合「自动配音」使用，不能同时与「锁定原声」混用；请将音频模式切换为「自动配音」或移除锁定原声文件。"
        a_start = str(params.get("audio_start") if params.get("audio_start") is not None else "").strip()
        a_end = str(params.get("audio_end") if params.get("audio_end") is not None else "").strip()
        if a_start or a_end:
            try:
                sv = float(a_start)
                ev = float(a_end)
                if sv < 0 or ev <= sv:
                    return "锁定原声裁剪时间需满足：起秒 ≥ 0 且 止秒 > 起秒。"
            except (TypeError, ValueError):
                return "锁定原声的起止时间（起秒 / 止秒）需填写有效数字。"
        return None

    @staticmethod
    def _check_model_compatibility(params: dict[str, Any], info: dict[str, Any]) -> str | None:
        cfg = ea.load_config()
        models_info = ea.scan_models(cfg, info)
        incompatible = {c["name"]: c for c in (models_info.get("incompatible_checkpoints") or [])}
        chosen_ckpt = str(params.get("checkpoint") or "").strip()
        chosen_preset = str(params.get("preset") or "").strip()
        mode = str(params.get("mode") or "ref2va")
        is_video = mode in ("ref2va", "t2va", "fl2va", "extend", "dub")
        defaults = models_info.get("default_checkpoints") or {}
        readiness = models_info.get("readiness") or {}

        if chosen_ckpt and chosen_ckpt in incompatible:
            img_ckpt = defaults.get("image")
            extra = (
                f"或切换到「文生图 / 图像编辑」模式使用已就绪的 {img_ckpt}。"
                if img_ckpt
                else "请打开「模型配置」下载适配的 *_pruned_* 或 INT4 主模型。"
            )
            return (
                f"所选模型「{chosen_ckpt}」是未裁剪版（缺少 adaln_t_table），仅 ComfyUI 可用，tela 引擎不支持加载。"
                f"请改用带 pruned / int4 标识的 MiniMax-H3 模型，{extra}"
            )

        lora_map = {l["name"]: l for l in (models_info.get("loras") or [])}
        for chosen_lora in (str(params.get("lora") or "").strip(), str(params.get("style_lora") or "").strip()):
            if chosen_lora and chosen_lora.lower() != "none":
                l_info = lora_map.get(chosen_lora)
                if l_info and l_info.get("tela_compatible") is False:
                    return (
                        f"所选 LoRA「{chosen_lora}」属于其他模型架构（如 Krea 2 / Flux / SDXL，仅 ComfyUI 可用），"
                        "不能被 tela MiniMax-H3 引擎加载。请更换为 MiniMax-H3 专用 LoRA 或设为不使用。"
                    )

        if is_video and not chosen_ckpt and not chosen_preset:
            if not defaults.get("video"):
                img_ckpt = defaults.get("image")
                extra = (
                    f"（当前「文生图 / 图像编辑」已就绪，可直接体验 {img_ckpt}）"
                    if img_ckpt
                    else ""
                )
                if incompatible:
                    first_incompat = next(iter(incompatible.keys()))
                    return (
                        f"当前没有 tela 可用的 Pruned 版视频主模型。检测到「{first_incompat}」为未裁剪版（缺 adaln_t_table，仅 ComfyUI 可用），"
                        f"请下载 MiniMax-H3 *_pruned_* 或 INT4 视频主模型放入 models\\diffusion_models{extra}。"
                    )
                return f"未找到可用的 MiniMax-H3 视频主模型，请打开「模型配置」一键下载或放入 models\\diffusion_models{extra}。"

        if not is_video and not chosen_ckpt and not chosen_preset:
            if not defaults.get("image"):
                return "未找到可用的 MiniMax-H3 图像主模型，请打开「模型配置」一键下载（如 minimax-h3-image-int4）。"

        if not readiness.get("has_text_encoder"):
            return "缺少文本编码器（Qwen3-VL），请在「模型配置」一键下载或挂载已有 ComfyUI 模型目录。"

        if is_video and not readiness.get("has_video_vae_dec"):
            return "视频模式缺少 INT8 解码 VAE（minimax_h3_video_vae_int8_convrot.safetensors，约 2.6 GB），请在「模型配置」一键下载后再生成视频。"

        if is_video and not readiness.get("has_ffmpeg"):
            return "生成 MP4 视频需要 FFmpeg/FFprobe，请在「引擎体检」点击「一键安装便携 FFmpeg」。"

        if not is_video and not readiness.get("has_vae"):
            return "缺少图像 VAE（minimax_h3_image_vae_fp16.safetensors），请在「模型配置」一键下载。"

        return None

    def _handle_upload(self) -> None:
        ea.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        raw_header = self.headers.get("X-Filename") or "upload.bin"
        decoded_name = urllib.parse.unquote(raw_header)
        safe_name = _sanitize_filename(decoded_name)
        unique_name = f"{int(time.time())}_{uuid.uuid4().hex[:6]}_{safe_name}"
        dest = ea.UPLOADS_DIR / unique_name

        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "上传内容为空"})
            return

        remaining = length
        with dest.open("wb") as fh:
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    break
                fh.write(chunk)
                remaining -= len(chunk)

        ext = dest.suffix.lower()
        kind = "image"
        if ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
            kind = "video"
        elif ext in (".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac"):
            kind = "audio"

        self._send_json(
            HTTPStatus.OK,
            {
                "filename": unique_name,
                "original_name": safe_name,
                "path": str(dest),
                "url": f"/api/uploads/{urllib.parse.quote(unique_name)}",
                "kind": kind,
            },
        )

    def _handle_open_folder(self, body: dict[str, Any]) -> None:
        cfg = ea.load_config()
        target_key = str(body.get("target") or "outputs")
        safe_dirs = {
            "outputs": ea.get_outputs_dir(cfg),
            "models": ea.get_models_dir(cfg),
            "loras": ea.get_models_dir(cfg) / "loras",
            "engine": ea.ENGINE_ROOT,
            "ffmpeg": ea.TOOLS_FFMPEG_BIN,
            "root": ea.ROOT_DIR,
        }
        if target_key not in safe_dirs:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "不支持的目录标识"})
            return

        folder = safe_dirs[target_key]
        folder.mkdir(parents=True, exist_ok=True)
        filename = str(body.get("filename") or "").strip()

        if os.name == "nt":
            if target_key == "outputs" and filename:
                file_path = _safe_child(folder, filename)
                if file_path and file_path.exists():
                    subprocess.Popen(["explorer", f"/select,{file_path}"])
                    self._send_json(HTTPStatus.OK, {"ok": True})
                    return
            os.startfile(str(folder))  # type: ignore[attr-defined]
        self._send_json(HTTPStatus.OK, {"ok": True})

    def _handle_engine_upgrade(self) -> None:
        if STATE.jobs.is_busy():
            self._send_json(HTTPStatus.CONFLICT, {"error": "当前有渲染任务正在进行，请先停止后再升级引擎"})
            return

        ctype = (self.headers.get("Content-Type") or "").lower()
        if "application/json" in ctype:
            body = self._read_json_body()
            src = str(body.get("source_path") or "").strip()
            if not src:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "请提供升级包 .zip 或解压目录路径"})
                return
            res = ea.upgrade_engine(src)
        else:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "上传升级包为空"})
                return
            ea.USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
            temp_zip = ea.USER_DATA_DIR / f"upgrade_{int(time.time())}.zip"
            remaining = length
            try:
                with temp_zip.open("wb") as fh:
                    while remaining > 0:
                        chunk = self.rfile.read(min(65536, remaining))
                        if not chunk:
                            break
                        fh.write(chunk)
                        remaining -= len(chunk)
                res = ea.upgrade_engine(temp_zip)
            finally:
                temp_zip.unlink(missing_ok=True)

        info = STATE.get_engine_info(refresh=True)
        models = ea.scan_models(ea.load_config(), info)
        self._send_json(
            HTTPStatus.OK,
            {**res, "engine": info, "models": models, "backups": ea.list_engine_backups()},
        )


def start_server(host: str, port: int, open_browser: bool) -> ThreadingHTTPServer:
    ea.ensure_directories()
    chosen_port = port
    server: ThreadingHTTPServer | None = None
    for offset in range(15):
        candidate = port + offset
        try:
            server = ThreadingHTTPServer((host, candidate), StudioHandler)
            chosen_port = server.server_address[1]
            break
        except OSError:
            continue
    if server is None:
        raise RuntimeError(f"端口 {port}~{port + 14} 均已被占用")

    url = f"http://{host}:{chosen_port}"
    print(f"READY {url}", flush=True)

    try:
        cfg = ea.load_config()
        info = STATE.get_engine_info()
        models = ea.scan_models(cfg, info)
        gpu = ea.get_gpu_status()
        r = models.get("readiness") or {}
        comfy_dir = cfg.get("comfyui_models_dir") or "未配置"
        print("==================================================", flush=True)
        print(f"  澄璨的Tela工作台 已就绪：{url}", flush=True)
        print(f"  引擎版本：tela {info.get('version', '?')}  |  显卡：{gpu.get('name', '未知')}", flush=True)
        print(f"  ComfyUI 共享模型：{comfy_dir}", flush=True)
        print(
            f"  就绪状态：主模型 {'✓' if r.get('has_checkpoint') else '✗'}  "
            f"编码器 {'✓' if r.get('has_text_encoder') else '✗'}  "
            f"VAE {'✓' if r.get('has_vae') else '✗'}  "
            f"FFmpeg {'✓' if r.get('has_ffmpeg') else '✗'}",
            flush=True,
        )
        print("  保持此窗口打开即可使用，关闭窗口将停止服务。", flush=True)
        print("==================================================", flush=True)
    except Exception:
        pass

    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    return server


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    env_port = os.environ.get("TELA_STUDIO_PORT", "").strip()
    default_port = int(env_port) if env_port.isdigit() else 7860
    env_no_browser = os.environ.get("TELA_STUDIO_NO_BROWSER", "").strip() == "1"

    parser = argparse.ArgumentParser(description="Tela Studio Web Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=default_port)
    parser.add_argument("--no-browser", action="store_true", default=env_no_browser)
    args = parser.parse_args()

    server = start_server(args.host, args.port, open_browser=not args.no_browser)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
