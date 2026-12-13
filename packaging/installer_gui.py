"""Graphical & silent Windows installer for Chengcan's Tela Studio (澄璨的Tela工作台)."""

from __future__ import annotations

import argparse
import base64
import ctypes
import os
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path
from typing import Callable

if os.name == "nt":
    import winreg

APP_DISPLAY_NAME = "澄璨的Tela工作台 (Chengcan's Tela Studio)"
APP_VERSION = "2.0.0"
PUBLISHER = "Chengcan"
MUTEX_NAME = "ChengcanTelaStudio_SingleInstance_Mutex"
UNINSTALL_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ChengcanTelaStudio"

SKELETON_DIRS = (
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
)


def _resource_path(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def _default_install_dir() -> Path:
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_app) / "ChengcanTelaStudio"


def _is_app_running() -> bool:
    if os.name != "nt":
        return False
    try:
        k32 = ctypes.windll.kernel32
        handle = k32.CreateMutexW(None, False, MUTEX_NAME)
        err = k32.GetLastError()
        if handle:
            k32.CloseHandle(handle)
        return err == 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return False


def _create_windows_shortcuts(
    install_dir: Path,
    create_desktop: bool,
    create_start_menu: bool,
) -> None:
    if os.name != "nt" or (not create_desktop and not create_start_menu):
        return
    exe_path = install_dir / "ChengcanTelaStudio.exe"
    icon_file = install_dir / "assets" / "icon.ico"
    ico_str = str(icon_file if icon_file.is_file() else exe_path).replace("'", "''")
    exe_str = str(exe_path).replace("'", "''")
    dir_str = str(install_dir).replace("'", "''")

    lines = [
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8;",
        "$ws = New-Object -ComObject WScript.Shell;",
    ]
    if create_desktop:
        lines.extend(
            [
                "$desk = [Environment]::GetFolderPath('Desktop');",
                "$s1 = $ws.CreateShortcut((Join-Path $desk '澄璨的Tela工作台.lnk'));",
                f"$s1.TargetPath = '{exe_str}';",
                f"$s1.WorkingDirectory = '{dir_str}';",
                f"$s1.IconLocation = '{ico_str}';",
                "$s1.Description = 'MiniMax-H3 本地 AI 视频与图像工作台';",
                "$s1.Save();",
            ]
        )
    if create_start_menu:
        lines.extend(
            [
                "$smRoot = Join-Path ([Environment]::GetFolderPath('Programs')) '澄璨的Tela工作台';",
                "New-Item -ItemType Directory -Force -Path $smRoot | Out-Null;",
                "$s2 = $ws.CreateShortcut((Join-Path $smRoot '澄璨的Tela工作台.lnk'));",
                f"$s2.TargetPath = '{exe_str}';",
                f"$s2.WorkingDirectory = '{dir_str}';",
                f"$s2.IconLocation = '{ico_str}';",
                "$s2.Save();",
                "$s3 = $ws.CreateShortcut((Join-Path $smRoot '卸载 澄璨的Tela工作台.lnk'));",
                f"$s3.TargetPath = '{exe_str}';",
                "$s3.Arguments = '--uninstall';",
                f"$s3.WorkingDirectory = '{dir_str}';",
                f"$s3.IconLocation = '{ico_str}';",
                "$s3.Save();",
            ]
        )

    ps_script = "\n".join(lines)
    encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
    res = subprocess.run(
        ["powershell", "-NoProfile", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if res.returncode != 0:
        raise RuntimeError(f"创建快捷方式失败: {(res.stderr or res.stdout).strip()}")


def _register_uninstaller(install_dir: Path, estimated_kb: int) -> None:
    if os.name != "nt":
        return
    exe_path = install_dir / "ChengcanTelaStudio.exe"
    icon_file = install_dir / "assets" / "icon.ico"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_PATH) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_DISPLAY_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(
            key,
            "DisplayIcon",
            0,
            winreg.REG_SZ,
            str(icon_file if icon_file.is_file() else exe_path),
        )
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{exe_path}" --uninstall')
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, max(1024, int(estimated_kb)))
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def perform_install(
    install_dir: Path,
    *,
    create_desktop: bool = True,
    create_start_menu: bool = True,
    register_uninstall: bool = True,
    on_progress: Callable[[int, str], None] | None = None,
) -> Path:
    """Extract payload.zip upgrade-safely into `install_dir` and finalize OS integration."""
    payload = _resource_path("payload.zip")
    if not payload.is_file():
        raise FileNotFoundError(f"安装包内部缺少 payload.zip: {payload}")

    if _is_app_running():
        raise RuntimeError("检测到「澄璨的Tela工作台」正在运行，请先关闭窗口后再安装或覆盖升级。")

    install_dir.mkdir(parents=True, exist_ok=True)
    probe = install_dir / f".install_probe_{os.getpid()}"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except Exception as exc:
        raise PermissionError(f"目标目录没有写入权限：{install_dir}\n请更换目录（推荐默认 AppData 目录）。\n({exc})") from exc

    total_bytes = 0
    with zipfile.ZipFile(payload, "r") as zf:
        members = [m for m in zf.infolist() if not m.is_dir()]
        total_files = max(1, len(members))
        for idx, member in enumerate(members, start=1):
            rel = Path(member.filename)
            if rel.is_absolute() or ".." in rel.parts:
                continue
            target = (install_dir / rel).resolve()
            try:
                target.relative_to(install_dir.resolve())
            except ValueError:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            total_bytes += member.file_size
            if on_progress and (idx % 12 == 0 or idx == total_files):
                pct = min(88, int((idx / total_files) * 88))
                on_progress(pct, f"正在解压文件 ({idx}/{total_files})：{rel.name}")

    for rel_dir in SKELETON_DIRS:
        (install_dir / rel_dir).mkdir(parents=True, exist_ok=True)

    exe_path = install_dir / "ChengcanTelaStudio.exe"
    if not exe_path.is_file():
        raise FileNotFoundError(f"安装异常：未找到 {exe_path}")

    if on_progress:
        on_progress(92, "正在创建快捷方式...")
    _create_windows_shortcuts(install_dir, create_desktop=create_desktop, create_start_menu=create_start_menu)

    if register_uninstall:
        if on_progress:
            on_progress(96, "正在写入卸载信息...")
        _register_uninstaller(install_dir, max(1024, total_bytes // 1024))

    if on_progress:
        on_progress(100, "安装完成！")
    return exe_path


def _launch_app(exe_path: Path) -> None:
    subprocess.Popen(
        [str(exe_path)],
        cwd=str(exe_path.parent),
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
    )


def _format_free_space(path_str: str) -> str:
    try:
        p = Path(path_str)
        probe = p
        while probe and not probe.exists() and probe.parent != probe:
            probe = probe.parent
        free_gb = shutil.disk_usage(probe).free / (1024 ** 3)
        return f"当前磁盘可用空间：{free_gb:.1f} GB（推荐预留 25+ GB 用于后续下载模型）"
    except Exception:
        return "请选择有充足剩余空间的目录（推荐 ≥25 GB）"


def _enable_dark_titlebar(root) -> None:
    """Apply Windows 10/11 immersive dark mode title bar to a Tkinter root window."""
    if os.name != "nt":
        return
    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
        val = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (Win11 / Win10 1904+)
            try:
                res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    ctypes.c_void_p(hwnd),
                    ctypes.c_uint(attr),
                    ctypes.byref(val),
                    ctypes.sizeof(val),
                )
                if res == 0:
                    break
            except Exception:
                continue
    except Exception:
        pass


def run_gui(layout_check: bool = False) -> int:
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    BG = "#0b0e14"
    CARD = "#131823"
    FOOTER_BG = "#0f1420"
    BORDER = "#242c3d"
    TEXT = "#f1f5f9"
    MUTED = "#94a3b8"
    ACCENT = "#6366f1"
    OK = "#10b981"

    root = tk.Tk()
    root.title(f"安装 澄璨的Tela工作台 v{APP_VERSION}")
    root.configure(bg=BG)

    scale = max(1.0, min(2.5, float(root.winfo_fpixels("1i")) / 96.0))

    def dp(v: int | float) -> int:
        return max(1, int(round(v * scale)))

    ico = _resource_path("icon.ico")
    if ico.is_file():
        try:
            root.iconbitmap(default=str(ico))
        except Exception:
            pass

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(
        "Obs.Horizontal.TProgressbar",
        troughcolor="#1a2130",
        background=ACCENT,
        bordercolor=BORDER,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        thickness=dp(8),
    )

    # Top accent line
    tk.Frame(root, bg=ACCENT, height=dp(3)).pack(side="top", fill="x")

    # Sticky bottom footer (packed BEFORE body so action buttons can never be clipped)
    footer = tk.Frame(root, bg=FOOTER_BG, highlightbackground=BORDER, highlightthickness=1)
    footer.pack(side="bottom", fill="x")
    footer_inner = tk.Frame(footer, bg=FOOTER_BG, padx=dp(24), pady=dp(14))
    footer_inner.pack(fill="x")

    prog_var = tk.IntVar(value=0)
    status_var = tk.StringVar(value="准备就绪，点击「立即安装」开始。")
    prog_bar = ttk.Progressbar(footer_inner, style="Obs.Horizontal.TProgressbar", maximum=100, variable=prog_var)
    prog_bar.pack(fill="x", pady=(0, dp(6)))
    status_lbl = tk.Label(
        footer_inner,
        textvariable=status_var,
        font=("Microsoft YaHei UI", 9),
        fg=MUTED,
        bg=FOOTER_BG,
        anchor="w",
        wraplength=dp(600),
        justify="left",
    )
    status_lbl.pack(fill="x", pady=(0, dp(10)))

    btn_row = tk.Frame(footer_inner, bg=FOOTER_BG)
    btn_row.pack(fill="x")

    # Scrollable / padded main body
    outer = tk.Frame(root, bg=BG, padx=dp(24), pady=dp(16))
    outer.pack(side="top", fill="both", expand=True)

    # Header
    hdr = tk.Frame(outer, bg=BG)
    hdr.pack(fill="x", pady=(0, dp(12)))
    tk.Label(hdr, text=f"澄璨的Tela工作台  v{APP_VERSION}", font=("Microsoft YaHei UI", 16, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
    tk.Label(
        hdr,
        text="Chengcan's Tela Studio · MiniMax-H3 本地 AI 视频与图像创作工作台",
        font=("Microsoft YaHei UI", 9),
        fg=MUTED,
        bg=BG,
    ).pack(anchor="w", pady=(dp(3), 0))

    # Info card
    info_card = tk.Frame(outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=dp(14), pady=dp(12))
    info_card.pack(fill="x", pady=(0, dp(12)))
    notes = (
        "• 安装向导仅释放桌面工作台程序，不包含任何个人配置或大型 AI 模型，开箱纯净。\n"
        "• 首次打开后，可在界面内「一键初始化 tela 引擎」「一键配置 FFmpeg」，\n"
        "  并根据电脑显存/内存智能配齐模型（或直接挂载已有 ComfyUI models 零重复下载）。\n"
        "• 覆盖安装时自动保留现有 models/、outputs/ 与个人设置。"
    )
    tk.Label(
        info_card,
        text=notes,
        font=("Microsoft YaHei UI", 9),
        fg=TEXT,
        bg=CARD,
        justify="left",
        anchor="w",
        wraplength=dp(580),
    ).pack(fill="x")

    # Install directory selector
    dir_card = tk.Frame(outer, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=dp(14), pady=dp(12))
    dir_card.pack(fill="x", pady=(0, dp(10)))
    tk.Label(
        dir_card,
        text="安装目录（建议保留默认路径，免管理员权限、方便更新）：",
        font=("Microsoft YaHei UI", 9, "bold"),
        fg=TEXT,
        bg=CARD,
        wraplength=dp(580),
        justify="left",
    ).pack(anchor="w")

    dir_var = tk.StringVar(value=str(_default_install_dir()))
    free_var = tk.StringVar(value=_format_free_space(dir_var.get()))

    row_dir = tk.Frame(dir_card, bg=CARD)
    row_dir.pack(fill="x", pady=(dp(8), dp(4)))
    dir_entry = tk.Entry(
        row_dir,
        textvariable=dir_var,
        font=("Consolas", 9),
        bg="#0e131c",
        fg=TEXT,
        insertbackground=TEXT,
        relief="flat",
        highlightthickness=1,
        highlightbackground=BORDER,
        highlightcolor=ACCENT,
    )
    dir_entry.pack(side="left", fill="x", expand=True, ipady=dp(6), padx=(0, dp(8)))

    def on_browse() -> None:
        chosen = filedialog.askdirectory(initialdir=dir_var.get() or str(_default_install_dir()), title="选择安装文件夹")
        if chosen:
            p = Path(chosen)
            if p.name.lower() != "chengcantelastudio" and (not p.is_dir() or any(p.iterdir())):
                p = p / "ChengcanTelaStudio"
            dir_var.set(str(p))
            free_var.set(_format_free_space(str(p)))

    browse_btn = tk.Button(
        row_dir,
        text="浏览目录...",
        command=on_browse,
        font=("Microsoft YaHei UI", 9),
        bg="#1e293b",
        fg=TEXT,
        activebackground="#334155",
        activeforeground=TEXT,
        relief="flat",
        padx=dp(12),
        pady=dp(4),
        cursor="hand2",
    )
    browse_btn.pack(side="right")

    dir_var.trace_add("write", lambda *_: free_var.set(_format_free_space(dir_var.get())))
    tk.Label(
        dir_card,
        textvariable=free_var,
        font=("Microsoft YaHei UI", 8),
        fg=MUTED,
        bg=CARD,
        wraplength=dp(580),
        justify="left",
    ).pack(anchor="w", pady=(dp(2), 0))

    # Options
    opts_frame = tk.Frame(outer, bg=BG)
    opts_frame.pack(fill="x", pady=(dp(2), 0))
    desk_var = tk.BooleanVar(value=True)
    sm_var = tk.BooleanVar(value=True)
    launch_var = tk.BooleanVar(value=True)

    for var, label in (
        (desk_var, "创建桌面快捷方式（澄璨的Tela工作台）"),
        (sm_var, "创建开始菜单快捷方式（含快捷卸载入口）"),
        (launch_var, "安装完成后立即启动 澄璨的Tela工作台"),
    ):
        chk = tk.Checkbutton(
            opts_frame,
            text=label,
            variable=var,
            font=("Microsoft YaHei UI", 9),
            fg=TEXT,
            bg=BG,
            activebackground=BG,
            activeforeground=TEXT,
            selectcolor=CARD,
            highlightthickness=0,
        )
        chk.pack(anchor="w", pady=dp(2))

    installing = {"active": False, "done_exe": None}

    def start_install() -> None:
        if installing["done_exe"] is not None:
            if launch_var.get():
                _launch_app(installing["done_exe"])
            root.destroy()
            return
        if installing["active"]:
            return
        raw_dir = dir_var.get().strip()
        if not raw_dir:
            messagebox.showwarning("提示", "请先填写或选择安装目录。")
            return
        target = Path(raw_dir)
        installing["active"] = True
        install_btn.config(state="disabled", text="正在安装...")
        cancel_btn.config(state="disabled")
        browse_btn.config(state="disabled")
        dir_entry.config(state="disabled")

        def worker() -> None:
            try:
                exe = perform_install(
                    target,
                    create_desktop=desk_var.get(),
                    create_start_menu=sm_var.get(),
                    register_uninstall=True,
                    on_progress=lambda p, msg: root.after(0, lambda p=p, msg=msg: (prog_var.set(p), status_var.set(msg))),
                )

                def on_done() -> None:
                    installing["active"] = False
                    installing["done_exe"] = exe
                    status_lbl.config(fg=OK)
                    status_var.set(f"安装成功！已安装至：{target}")
                    install_btn.config(state="normal", text="完成并退出", bg=OK)
                    if launch_var.get():
                        _launch_app(exe)
                        root.after(400, root.destroy)

                root.after(0, on_done)
            except Exception as exc:

                def on_err(e=exc) -> None:
                    installing["active"] = False
                    install_btn.config(state="normal", text="立即安装")
                    cancel_btn.config(state="normal")
                    browse_btn.config(state="normal")
                    dir_entry.config(state="normal")
                    status_var.set(f"安装未完成：{e}")
                    messagebox.showerror("安装失败", str(e))

                root.after(0, on_err)

        threading.Thread(target=worker, daemon=True).start()

    install_btn = tk.Button(
        btn_row,
        text="立即安装",
        command=start_install,
        font=("Microsoft YaHei UI", 10, "bold"),
        bg=ACCENT,
        fg="#ffffff",
        activebackground="#4f46e5",
        activeforeground="#ffffff",
        relief="flat",
        padx=dp(24),
        pady=dp(7),
        cursor="hand2",
    )
    install_btn.pack(side="right")

    cancel_btn = tk.Button(
        btn_row,
        text="取消",
        command=root.destroy,
        font=("Microsoft YaHei UI", 9),
        bg="#1e293b",
        fg=TEXT,
        activebackground="#334155",
        activeforeground=TEXT,
        relief="flat",
        padx=dp(16),
        pady=dp(7),
        cursor="hand2",
    )
    cancel_btn.pack(side="right", padx=(0, dp(10)))

    # Compute actual DPI-aware geometry AFTER packing all widgets
    root.update_idletasks()
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    win_w = min(sw - dp(40), max(dp(660), root.winfo_reqwidth() + dp(16)))
    win_h = min(sh - dp(80), max(dp(560), root.winfo_reqheight() + dp(16)))
    pos_x = max(0, (sw - win_w) // 2)
    pos_y = max(0, (sh - win_h) // 2)
    root.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
    root.minsize(win_w, win_h)
    root.resizable(False, False)
    _enable_dark_titlebar(root)

    if layout_check:
        root.update_idletasks()
        root.update()
        rw = root.winfo_width()
        rh = root.winfo_height()
        rx = root.winfo_rootx()
        ry = root.winfo_rooty()
        checks = {
            "dir_entry": dir_entry,
            "prog_bar": prog_bar,
            "status_lbl": status_lbl,
            "cancel_btn": cancel_btn,
            "install_btn": install_btn,
        }
        lines = [f"SCALE={scale:.2f} WIN={rw}x{rh}"]
        for name, w in checks.items():
            wx = w.winfo_rootx() - rx
            wy = w.winfo_rooty() - ry
            ww = w.winfo_width()
            wh = w.winfo_height()
            lines.append(f"{name}: x={wx}, y={wy}, w={ww}, h={wh}, right={wx + ww}, bottom={wy + wh}")
            assert ww > 10 and wh > 5, f"{name} zero size: {ww}x{wh}"
            assert wx >= 0 and wy >= 0, f"{name} negative offset: ({wx},{wy})"
            assert wx + ww <= rw, f"{name} clipped right: {wx + ww} > {rw}"
            assert wy + wh <= rh, f"{name} clipped bottom: {wy + wh} > {rh}"
        lines.append("GUI_LAYOUT_OK")
        report = "\n".join(lines)
        if sys.stdout is not None:
            print(report, flush=True)
        log_path = os.environ.get("TELA_INSTALLER_LAYOUT_LOG", "").strip()
        if log_path:
            Path(log_path).write_text(report + "\n", encoding="utf-8")
        root.destroy()
        return 0

    root.mainloop()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Chengcan's Tela Studio Installer")
    parser.add_argument("--silent", action="store_true", help="Install silently without GUI")
    parser.add_argument("--dir", dest="install_dir", default="", help="Target install directory")
    parser.add_argument("--no-shortcuts", action="store_true")
    parser.add_argument("--no-registry", action="store_true")
    parser.add_argument("--no-launch", action="store_true")
    parser.add_argument("--layout-check", action="store_true", help="Verify HiDPI widget bounds and exit")
    args = parser.parse_args()

    if args.silent:
        target = Path(args.install_dir).resolve() if args.install_dir else _default_install_dir()
        exe = perform_install(
            target,
            create_desktop=not args.no_shortcuts,
            create_start_menu=not args.no_shortcuts,
            register_uninstall=not args.no_registry,
        )
        if not args.no_launch:
            _launch_app(exe)
        return 0

    return run_gui(layout_check=args.layout_check)


if __name__ == "__main__":
    sys.exit(main())
