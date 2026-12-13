# Changelog

## v2.0.0 — Minimal Pro Workbench, Keep-Alive Daemon & Per-Mode Adaptation
- **Keep-Alive Engine Daemon (`tela serve`)**: Added `TelaDaemonManager` (`app/server.py`, `app/engine_adapter.py`, `app/desktop.py`) with `GET /readyz` health checks, `POST /render` warm rendering, automatic checkpoint hot-switch, immediate VRAM release, clean exit cleanup, and transparent one-shot CLI fallback.
- **In-Browser Microphone WAV Recorder**: Added pure Web Audio 24kHz mono PCM16 `.wav` recording (`app/web/studio_tools.js`) with live level meter & timer directly in video reference bars and the Character & Voice Library.
- **Simple / Pro Dual-View Obsidian Minimal UI**: Streamlined topbar (`更多 ▾` tools popover), single scrollable left composer with sticky `Generate` footer, `.pro-only` progressive disclosure (default `simple` for beginners), dynamic `--topbar-h` sync, and proper flex-scroll handling (`app/web/styles.css`, `app/web/index.html`, `app/web/app.js`).
- **Multimodal Image Edit Upgrade**: Automatically binds source photo via `--ref <Picture 1>:match` and anchors prompt `<Picture 1>` (making instruction editing crisp and `tela serve` compatible), adds `:feather=12` edge blending for masked inpainting, preserves native 6-step PDD schedules for image/edit checkpoints, auto-matches source aspect ratios, and upgrades the mask brush canvas with 1:1 aligned magenta overlay + mask reload.
- **Per-Mode Settings & Hardware Matrix**: Differentiated all 5 modes (`ref2va`, `t2va`, `fl2va`, `image`, `edit`) across all 9 GPU × RAM profiles with `1K`/`1.5K`/`2K` image presets, PDD/8-step/12-step image sampling tiers, `2s–8s` `fl2va` transition presets, `Follow Source` editing cap, auto hiding of video-only advanced fields in image modes, and isolated per-mode draft persistence.
- **Open-Source Release & Sponsorship Ready**: Added native `.github/FUNDING.yml`, in-app `☕ Support / Sponsor` modal (`#sponsorModal`), standalone GUI Windows installer (`ChengcanTelaStudio-Setup-v2.0.0.exe`), Portable Win64 ZIP, `SHA256SUMS.txt`, strict privacy audit, and updated GitHub Actions workflow.

## v1.3.0
- Added **PC Hardware Auto-Adaptation** across 9 VRAM × RAM tiers (`6G`, `8G+16G`, `8G+32G`, `12G+16G`, `12G+32G`, `16G+16G`, `16G+32G`, `16G+64G`, `24G+`) with native Windows `GlobalMemoryStatusEx` + `nvidia-smi` detection.
- Added `--ram-budget`, `--preload-codecs`, and `--window-frames` orchestration plus safe resolution/duration soft OOM guardrails in the UI.
- Added `minimax-h3-image-int4.safetensors` and `qwen3vl_32b_minimax_h3_int4.safetensors` to the resumable catalog with dynamic per-hardware `Recommended` badges.

## v1.2.0
- Rebranded as **澄璨的Tela工作台 (Chengcan's Tela Studio)** with custom multi-res desktop icon.
- Added full **Chinese / English (`zh` / `en`)** UI switcher (`app/web/i18n.js`).
- Added resumable in-app downloader (`app/downloader.py`) for official `sfumato-ai/tela` releases (`cu134`/`cu128`), portable FFmpeg, and curated MiniMax-H3 Pruned models (`hf-mirror` / `huggingface`).
- Added native Windows desktop shell (`app/desktop.py`) and PyInstaller packaging script (`packaging/build_exe.py`).

## v1.1.0
- Added FFmpeg last-frame extraction (`提取尾帧续拍`), clipboard `Ctrl+V` paste, prompt templates, batch generation (`×1`/`×2`/`×4`), seed reuse, custom resolutions, real `tela` telemetry parsing, and gallery search/favorites.

## v1.0.0
- Initial portable Web UI workbench for `sfumato-ai/tela` v0.5.20 with ComfyUI model sharing, `.safetensors` Pruned compatibility check, custom video duration, and in-app engine hot-upgrade/rollback.
