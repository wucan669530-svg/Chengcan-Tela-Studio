# Changelog

## v2.1.0 — `tela v0.5.22` Full Adaptation, Native Extend & Dub, 4K Images & Custom Steps
- **`sfumato-ai/tela v0.5.22` Engine Integration**: Updated default release fallback to `v0.5.22` (bringing Windows WDDM VRAM floor + host pin guardrails, 12 verified CUDA bugfixes, and OpenAI Images/Videos compatible `tela serve`), wired `TELA_FFMPEG`/`TELA_FFPROBE` environment exports, fixed `[tela:perf]` / `stages prompt_ms=` progress stage parsing, and surfaced WDDM pin safety & CUDA kernel self-check status in Engine Doctor.
- **New Creation Modes — Native Video Extend (`--extend`) & Lossless Dubbing (`--dub`)**: Added dedicated `extend` (multi-frame A/V continuation with bridge frame count, soft transition, and re-audio options) and `dub` (`-c:v copy` lossless video passthrough with AI synchronized foley/voice cloning) tabs, plus 1-click **`⏩ Native Extend`** and **`🎙️ Dub Audio`** buttons on every rendered video preview.
- **Native 1K–4K Image Presets & 1–100 Custom Sampling Steps**: Raised image & edit resolution limit from `2560px` to `4096px` (`1K / 2K / 3K / 4K` aligned to 32px, with legacy `1.5K` mapped to `2K`), and added 4-tier sampling cards (`Native PDD 6-step / 12-step / 20-step / Custom 1–100`) with inline quick step chips and slider.
- **`v0.5.22` Pro Controls & Downloader Additions**: Added `--refiner-residency host` (saves ~1.5 GiB VRAM on 8–12 GB + 32 GB+ systems), `--guidance` (`zero-star` / `apg` / `tcfg` / `linear`), `--slg`, `--facefix`, `--diff-diffusion`, `--metadata` (`embed` / `sidecar` / `none`), 1-click OpenAI `/v1` API URL copy in daemon panel, expanded `quant` (`w4a16`, `bf16`, `fp16`), and added optional `taeh3.safetensors` (~10 MB preview decoder) to the model catalog.

## v2.0.0 — Minimal Pro Workbench, Keep-Alive Daemon & Per-Mode Adaptation
- **Keep-Alive Engine Daemon (`tela serve`)**: Added `TelaDaemonManager` (`app/server.py`, `app/engine_adapter.py`, `app/desktop.py`) with `GET /readyz` health checks, `POST /render` warm rendering, automatic checkpoint hot-switch, immediate VRAM release, clean exit cleanup, and transparent one-shot CLI fallback.
- **In-Browser Microphone WAV Recorder**: Added pure Web Audio 24kHz mono PCM16 `.wav` recording (`app/web/studio_tools.js`) with live level meter & timer directly in video reference bars and the Character & Voice Library.
- **Simple / Pro Dual-View Obsidian Minimal UI**: Streamlined topbar (`更多 ▾` tools popover), single scrollable left composer with sticky `Generate` footer, `.pro-only` progressive disclosure (default `simple` for beginners), dynamic `--topbar-h` sync, and proper flex-scroll handling (`app/web/styles.css`, `app/web/index.html`, `app/web/app.js`).
- **Multimodal Image Edit Upgrade**: Automatically binds source photo via `--ref <Picture 1>:match` and anchors prompt `<Picture 1>` (making instruction editing crisp and `tela serve` compatible), adds `:feather=12` edge blending for masked inpainting, preserves native 6-step PDD schedules for image/edit checkpoints, auto-matches source aspect ratios, and upgrades the mask brush canvas with 1:1 aligned magenta overlay + mask reload.
- **Per-Mode Settings & Hardware Matrix**: Differentiated all 5 modes (`ref2va`, `t2va`, `fl2va`, `image`, `edit`) across all 9 GPU × RAM profiles with native `1K`/`2K`/`3K`/`4K` (up to `4096×4096`) image presets, `Native PDD (6-step)`/`12-step`/`20-step`/`Custom (1-100)` sampling tiers, `2s–8s` `fl2va` transition presets, `Follow Source` editing cap, auto hiding of video-only advanced fields in image modes, and isolated per-mode draft persistence.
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
