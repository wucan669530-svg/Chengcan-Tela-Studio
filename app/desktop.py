"""Native desktop launcher for Chengcan's Tela Studio (澄璨的Tela工作台).

Hosts the local ThreadingHTTPServer inside the same process and opens a native
Edge WebView2 desktop window (via pywebview when packaged, or Edge --app mode
when run directly from source). Supports `--smoke-test` for CI verification.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

if os.name == "nt":
    import winreg

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import engine_adapter as ea  # noqa: E402
import server as srv  # noqa: E402

MUTEX_NAME = "ChengcanTelaStudio_SingleInstance_Mutex"
UNINSTALL_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ChengcanTelaStudio"


def _log_startup_error(msg: str) -> None:
    try:
        ea.USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_file = ea.USER_DATA_DIR / "startup.log"
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {msg.rstrip()}\n")
    except Exception:
        pass


def _set_windows_app_id() -> None:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Chengcan.TelaStudio.1")
        except Exception:
            pass


def _find_edge_or_chrome() -> str | None:
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        / "Microsoft"
        / "Edge"
        / "Application"
        / "msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        / "Microsoft"
        / "Edge"
        / "Application"
        / "msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        / "Google"
        / "Chrome"
        / "Application"
        / "chrome.exe",
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    return shutil.which("msedge") or shutil.which("chrome")


def _cleanup_on_exit(http_server: srv.ThreadingHTTPServer) -> None:
    try:
        snap = srv.STATE.jobs.snapshot()
        active = snap.get("active")
        if active and active.get("id"):
            srv.STATE.jobs.cancel(active["id"])
    except Exception:
        pass
    try:
        srv.STATE.daemon.stop()
    except Exception:
        pass
    try:
        http_server.shutdown()
        http_server.server_close()
    except Exception:
        pass


def _run_smoke_test(host: str, port: int) -> int:
    http_server = srv.start_server(host, port, open_browser=False)
    actual_port = http_server.server_address[1]
    base = f"http://{host}:{actual_port}"
    t = threading.Thread(target=http_server.serve_forever, daemon=True)
    t.start()
    try:
        for path in ("/", "/i18n.js", "/api/bootstrap"):
            with urllib.request.urlopen(f"{base}{path}", timeout=10) as resp:
                assert resp.status == 200, f"GET {path} -> {resp.status}"
                raw = resp.read()
                assert len(raw) > 50, f"Empty response for {path}"
                if path == "/api/bootstrap":
                    data = json.loads(raw.decode("utf-8"))
                    assert data["schema"]["app_name"] == "澄璨的Tela工作台"
        print("DESKTOP_SMOKE_TEST_OK", flush=True)
        return 0
    finally:
        _cleanup_on_exit(http_server)


def _acquire_single_instance_mutex(show_prompt: bool = True):
    """Prevent launching duplicate desktop server instances on Windows."""
    if os.name != "nt":
        return None
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        err = kernel32.GetLastError()
        if handle and err == 183:  # ERROR_ALREADY_EXISTS
            if show_prompt:
                try:
                    ctypes.windll.user32.MessageBoxW(
                        0,
                        "澄璨的Tela工作台已在运行中，请直接切换已有窗口使用。",
                        "澄璨的Tela工作台",
                        0x40,
                    )
                except Exception:
                    pass
            kernel32.CloseHandle(handle)
            return False
        return handle
    except Exception:
        return None


def _run_uninstall(silent: bool = False, no_registry: bool = False, no_shortcuts: bool = False) -> int:
    """Cleanly uninstall shortcuts, registry entry, and application files."""
    if os.name != "nt":
        return 1

    user32 = ctypes.windll.user32
    install_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else ea.ROOT_DIR

    # Check if main app is currently running
    probe_mutex = _acquire_single_instance_mutex(show_prompt=False)
    if probe_mutex is False:
        if not silent:
            user32.MessageBoxW(0, "检测到「澄璨的Tela工作台」正在运行，请先关闭主窗口后再卸载。", "卸载提示", 0x30)
        return 1
    if probe_mutex:
        try:
            ctypes.windll.kernel32.CloseHandle(probe_mutex)
        except Exception:
            pass

    remove_user_data = False
    if not silent:
        ans = user32.MessageBoxW(
            0,
            "确定要卸载「澄璨的Tela工作台」吗？\n\n您的模型（models）与生成作品（outputs）默认会保留。",
            "卸载 澄璨的Tela工作台",
            0x24,  # MB_YESNO | MB_ICONQUESTION
        )
        if ans != 6:  # IDYES
            return 0
        ans_data = user32.MessageBoxW(
            0,
            "是否同时删除本地模型与作品数据目录（models、outputs、user_data、engine）？\n\n选「否」仅移除程序文件，完整保留个人数据。",
            "卸载选项",
            0x124,  # MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2
        )
        remove_user_data = ans_data == 6

    if not no_registry:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_PATH)
        except OSError:
            pass

    if not no_shortcuts:
        try:
            desktop_lnk = Path.home() / "Desktop" / "澄璨的Tela工作台.lnk"
            desktop_lnk.unlink(missing_ok=True)
        except Exception:
            pass
        try:
            ps_res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            real_desktop = (ps_res.stdout or "").strip()
            if real_desktop:
                (Path(real_desktop) / "澄璨的Tela工作台.lnk").unlink(missing_ok=True)
        except Exception:
            pass
        try:
            appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
            start_menu_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "澄璨的Tela工作台"
            if start_menu_dir.is_dir():
                shutil.rmtree(start_menu_dir, ignore_errors=True)
        except Exception:
            pass

    # Only delete binaries when running from a frozen install directory
    if getattr(sys, "frozen", False) and (install_dir / "ChengcanTelaStudio.exe").is_file():
        for fname in ("LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "README_ZH.md", "使用说明.txt"):
            try:
                (install_dir / fname).unlink(missing_ok=True)
            except Exception:
                pass
        if remove_user_data:
            dir_esc = str(install_dir).replace("'", "''")
            ps_code = (
                "for ($i = 0; $i -lt 8; $i++) { "
                "Start-Sleep -Milliseconds 600; "
                f"if (Test-Path -LiteralPath '{dir_esc}') {{ Remove-Item -LiteralPath '{dir_esc}' -Recurse -Force -ErrorAction SilentlyContinue }}; "
                f"if (-not (Test-Path -LiteralPath '{dir_esc}')) {{ break }} "
                "}"
            )
        else:
            exe_esc = str(install_dir / "ChengcanTelaStudio.exe").replace("'", "''")
            int_esc = str(install_dir / "_internal").replace("'", "''")
            ast_esc = str(install_dir / "assets").replace("'", "''")
            ps_code = (
                "for ($i = 0; $i -lt 8; $i++) { "
                "Start-Sleep -Milliseconds 600; "
                f"Remove-Item -LiteralPath '{exe_esc}' -Force -ErrorAction SilentlyContinue; "
                f"Remove-Item -LiteralPath '{int_esc}' -Recurse -Force -ErrorAction SilentlyContinue; "
                f"Remove-Item -LiteralPath '{ast_esc}' -Recurse -Force -ErrorAction SilentlyContinue; "
                f"if (-not (Test-Path -LiteralPath '{exe_esc}')) {{ break }} "
                "}"
            )
        encoded = base64.b64encode(ps_code.encode("utf-16-le")).decode("ascii")
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", encoded],
            cwd=str(Path(os.environ.get("TEMP") or "C:\\")),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    if not silent:
        msg = "「澄璨的Tela工作台」已卸载完成。"
        if not remove_user_data:
            msg += "\n\n您的 models 与 outputs 目录已按要求保留。"
        user32.MessageBoxW(0, msg, "卸载完成", 0x40)
    return 0


def _launch_ui(url: str, srv_thread: threading.Thread) -> int:
    try:
        import webview  # type: ignore

        webview.create_window(
            "澄璨的Tela工作台 — Chengcan's Tela Studio",
            url,
            width=1440,
            height=900,
            min_size=(1020, 680),
        )
        webview.start(gui="edgechromium")
        return 0
    except Exception as exc:
        _log_startup_error(f"WebView2 launch failed, falling back to browser: {exc}")

    browser = _find_edge_or_chrome()
    if browser:
        profile_dir = ea.USER_DATA_DIR / "app_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        proc = subprocess.Popen(
            [
                browser,
                f"--app={url}",
                "--window-size=1440,900",
                f"--user-data-dir={profile_dir}",
            ]
        )
        proc.wait()
        return 0

    import webbrowser

    webbrowser.open(url)
    srv_thread.join()
    return 0


def main() -> int:
    _set_windows_app_id()
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    parser = argparse.ArgumentParser(description="Chengcan's Tela Studio Desktop App")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=17860)
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--silent-uninstall", action="store_true")
    parser.add_argument("--no-registry", action="store_true")
    parser.add_argument("--no-shortcuts", action="store_true")
    args = parser.parse_args()

    try:
        if args.uninstall or args.silent_uninstall:
            return _run_uninstall(
                silent=args.silent_uninstall,
                no_registry=args.no_registry,
                no_shortcuts=args.no_shortcuts,
            )

        if args.smoke_test:
            return _run_smoke_test(args.host, 0)

        mutex_handle = _acquire_single_instance_mutex(show_prompt=True)
        if mutex_handle is False:
            return 0

        http_server = srv.start_server(args.host, args.port, open_browser=False)
        actual_port = http_server.server_address[1]
        url = f"http://{args.host}:{actual_port}"

        srv_thread = threading.Thread(target=http_server.serve_forever, name="tela-http", daemon=True)
        srv_thread.start()

        try:
            return _launch_ui(url, srv_thread)
        except KeyboardInterrupt:
            return 0
        finally:
            _cleanup_on_exit(http_server)
            if os.name == "nt" and mutex_handle:
                try:
                    ctypes.windll.kernel32.CloseHandle(mutex_handle)
                except Exception:
                    pass
    except Exception as exc:
        _log_startup_error(f"Fatal startup error:\n{traceback.format_exc()}")
        if os.name == "nt" and not args.smoke_test and not args.silent_uninstall:
            try:
                ctypes.windll.user32.MessageBoxW(
                    0,
                    f"澄璨的Tela工作台启动失败：{exc}\n\n详细日志已写入：{ea.USER_DATA_DIR / 'startup.log'}",
                    "澄璨的Tela工作台 — 启动错误",
                    0x10,
                )
            except Exception:
                pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
