<div align="center">

<img src="assets/icon.svg" width="84" height="84" alt="Chengcan's Tela Studio Logo" />

# Chengcan's Tela Studio (澄璨的Tela工作台)

**Clean · Portable · Per-Mode Adaptive Windows Desktop Workbench for MiniMax-H3 (`sfumato-ai/tela`)**

English · [简体中文](README_ZH.md) · [Changelog](CHANGELOG.md) · [Release Notes](docs/RELEASE_NOTES_v2.1.0.md)

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6?style=flat-square&logo=windows)
![Engine](https://img.shields.io/badge/Engine-sfumato--ai%2Ftela%200.5.22-6366f1?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-22c55e?style=flat-square)
![CUDA](https://img.shields.io/badge/CUDA-12.8%20%2F%2013.4-76B900?style=flat-square&logo=nvidia)

<br />

<img src="assets/preview-studio.png" width="92%" alt="Chengcan's Tela Studio Preview" />

</div>

---

> **Why build this studio?**  
> [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela) delivers blazing C++20/CUDA inference speed for MiniMax-H3, but its CLI requires memorizing dozens of flags — while typical WebUI packs overwhelm newcomers with unorganized knobs.  
> **Chengcan's Tela Studio** streamlines creation into a calm **Mode → Media & Prompt → Generate** workflow while exposing a full Pro Mode, live keep-alive daemon, hardware auto-adaptation, and native Windows installer.

---

## Key Features

### 1. Simple / Pro Dual-View UI (Obsidian Minimal)
* **✨ Simple Mode (Default)**: Progressive disclosure hides negative prompts, seed locks, LoRA tuning, and low-level CLI flags so beginners can create immediately.
* **🎛️ Pro Mode**: Reveals quality tiers, hardware profile switcher, Style LoRA, batch runs (`×1` / `×2` / `×4`), seed reuse, and expandable Advanced Settings inside a smooth scrollable composer with a sticky `Generate` footer.
* **Bilingual (`EN / 中`) & Dual Theme (`Dark / Light`)** in a native standalone desktop window or browser.

### 2. ⚡ Keep-Alive VRAM Daemon (`tela serve` & OpenAI-Compatible API)
* Toggle **`⚡ Serve`** in the topbar to warm up the checkpoint in VRAM via `GET /readyz` and run consecutive `POST /render` jobs with **zero checkpoint reload delay**; with `tela v0.5.22`, also exposes OpenAI Images & Videos compatible endpoints (1-click copy URL in Engine Doctor).
* Automatically hot-restarts on checkpoint changes, frees VRAM on stop/upgrade/window exit, and transparently falls back to one-shot `tela render` for CLI-only workflows.

### 3. 🎙️ One-Click In-Browser Microphone Voice Recorder
* Pure Web Audio **24kHz mono 16-bit PCM `.wav`** recorder with live timer, input meter, echo/feedback protection, and instant upload as `<Audio N>` in all video modes as well as directly inside the **Character & Voice Library**.

### 4. 🎨 Multimodal Smart Image Editing & Feathered Brush Mask
* **Instruction Editing**: Automatically passes your source photo as `--ref <Picture 1>:match` so short instructions cleanly modify text, objects, or lighting without wiping the subject — and works seamlessly on `tela serve`.
* **Masked Inpainting (`:feather=12`)**: Paint high-contrast magenta strokes on a 1:1 locked overlay canvas (auto-reloaded when reopened, exported as strict binary mask PNG) for seamless edge-blended edits.
* **Auto Aspect & PDD Schedule**: Uploaded images auto-snap to 32-aligned dimensions capped to your GPU profile, and native 6-step PDD image schedules are preserved unless explicitly overridden.

### 5. 🧩 7 Creation Modes Isolation + 9-Tier Hardware Auto-Adaptation (`tela v0.5.22` Ready)
* Every creation mode keeps its own isolated state, presets, and hardware-calibrated defaults:
  * **Ref-to-Video (`ref2va`)**: `480P / 720P / 1080P`, multi-ref `<Picture N>` + voice cloning `<Audio N>`
  * **Text-to-Video (`t2va`)**: Tailored budgets without reference latent overhead
  * **First/Last-Frame (`fl2va`)**: `2s–8s` transition presets + auto aspect-ratio detection from first frame + mute default
  * **⏩ Native Extend (`extend`)**: Built on `tela 0.5.22 --extend` for seamless video + audio continuation (adjustable bridge frames, soft transition, or audio re-dub)
  * **🎙️ Lossless Dubbing (`dub`)**: Built on `tela 0.5.22 --dub` (`-c:v copy` lossless video passthrough + AI synchronized foley/dialogue & optional `<Audio 1>` voice cloning)
  * **Text-to-Image (`image`)**: Dedicated **`1K / 2K / 3K / 4K`** presets (native up to **`4096×4096`**) and **`Native PDD (6-step) / Detail+ (12-step) / Fine Render (20-step) / Custom Steps (1-100)`** tiers (video-only CLI fields automatically hidden)
  * **Image Edit (`edit`)**: Defaults to **`Follow Source`** resolution capped per GPU VRAM/RAM (`--diff-diffusion`, `--facefix`)
* **9 Calibrated GPU × RAM Profiles (`6GB`–`24GB+` VRAM × `16GB`–`64GB+` RAM)** automatically tune `--vram-budget`, `--ram-budget`, `--preload-codecs`, `--refiner-residency host`, and `--window-frames`, plus `CFG-Zero* / APG / TCFG`, `--slg`, WDDM pin safety telemetry, and 1-click profile downgrade recovery.

### 6. 🔗 Clean Zero-Bundled-Binaries Setup & ComfyUI Sharing
* **Zero Bloat**: Neither third-party binaries nor multi-GB checkpoints are bundled in this repo or the ~21 MB installer.
* **1-Click Setup & Resumable Bundles**: Fetch official `tela` releases (`cu134`/`cu128`), portable FFmpeg, or entire hardware-matched model bundles (`hf-mirror` / `huggingface`) with disk-space pre-checks.
* **ComfyUI Read-Only Mounting**: Auto-discovers existing ComfyUI `models/` directories and validates `.safetensors` headers (`adaln_t_table`) before launch.

### 7. 🎬 Creator Productivity Suite
* **🎭 Character & Voice Library** (`<SubjectN>` prompts + live mic capture + optional `tela refmod`)
* **🎞️ Video Storyboard Queue & FFmpeg Merger**
* **🔄 Extract Last Frame to Continue Shooting**, Side-by-Side Comparison, Global `Ctrl+V` Paste, Prompt Templates, Lazy Thumbnails, Cache Cleanup & Windows Shortcut Creator.

---

## Per-Mode Hardware Adaptation Matrix

| VRAM + RAM | Engine Budgets (`VRAM` / `RAM` / `Preload`) | `ref2va` Default | `fl2va` Default | `image` Default | `edit` Cap | Suggested Quant |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **6GB + ≥16GB** | `4gb` / `10gb` / `off` (`win=73`) | 480P · 3s | 480P · 2s | 1K · 3:4 | Source ≤1280px | **INT4** |
| **8GB + 16GB** | `6gb` / `10gb` / `off` (`win=73`) | 480P · 3s | 480P · 3s | 1K · 3:4 | Source ≤1280px | **INT4** (RAM-Safe) |
| **8GB + ≥32GB** | `6gb` / `22gb` / `off` | 480P · 5s | 480P · 3s | 1K · 3:4 | Source ≤1600px | **INT4** |
| **12GB + 16GB** | `10gb` / `10gb` / `off` | 720P · 3s | 720P · 3s | 1K · 3:4 | Source ≤1600px | **INT4** + INT4 Text Enc |
| **12GB + ≥32GB** | `10gb` / `24gb` / `off` | 720P · 5s | 720P · 3s | 2K · 3:4 | Source ≤2048px | **INT4** Sweet Spot |
| **16GB + 16GB** | `14gb` / `10gb` / `off` | 720P · 5s | 720P · 3s | 2K · 3:4 | Source ≤2048px | **INT4** (RAM-Safe) |
| **16GB + 32GB** | `14gb` / `24gb` / `off` | 720P · 5s | 720P · 3s | 2K · 3:4 | Source ≤2560px | **INT8 Pruned** / INT4 |
| **16GB + ≥64GB** | `14gb` / `48gb` / `on` | 720P · 8s | 720P · 5s | 2K (up to 4K) | Source ≤3072px | **INT8 Pruned** Preloaded |
| **≥24GB + ≥32GB** | `auto` / `auto` / `on` | 720P · 8s | 720P · 5s | 2K (up to 4K) | Source ≤3840px | **INT8 Pruned** Flagship |

---

## Quick Start

### Option A: Windows Installer (Recommended)
1. Download **`ChengcanTelaStudio-Setup-v2.1.0.exe`** from **[Releases](https://github.com/wucan669530-svg/Chengcan-Tela-Studio/releases)**.
2. Run the wizard (supports custom install directory, high-DPI scaling, Start Menu/Desktop shortcuts, and non-destructive upgrades preserving `models/`, `outputs/`, and settings).
3. Use the in-app setup buttons to fetch `tela`, portable FFmpeg, and models (or point to your existing ComfyUI `models` folder).

### Option B: Portable ZIP
Extract **`ChengcanTelaStudio-v2.1.0-Portable-Win64.zip`** to any ASCII path and launch **`ChengcanTelaStudio.exe`**.

### Option C: Run from Source (Python 3.10+ stdlib only)
```powershell
git clone https://github.com/wucan669530-svg/Chengcan-Tela-Studio.git
cd Chengcan-Tela-Studio
.\启动桌面版.bat   # Desktop window
.\一键启动.bat     # Browser mode
```

### Build Installer & Portable Package Yourself
```powershell
python -m venv .build_venv
.\.build_venv\Scripts\pip install -r requirements-desktop.txt
.\.build_venv\Scripts\python packaging\build_installer.py
```

---

<a id="sponsor"></a>
## ☕ Support the Author

Chengcan's Tela Studio is completely **free and open-source (MIT License)**. If it saves you time in local AI video/image creation:

* ⭐ Give [wucan669530-svg/Chengcan-Tela-Studio](https://github.com/wucan669530-svg/Chengcan-Tela-Studio) a **Star**!
* 💖 Click **Sponsor** at the top of the repo or open **`More ▾ → ☕ Support / Sponsor`** inside the studio.

<div align="center">

<table>
  <tr>
    <td align="center" width="260">
      <img src="assets/sponsor_wechat.png" width="220" alt="WeChat Pay QR Code" /><br />
      <strong>WeChat Pay</strong>
    </td>
    <td align="center" width="260">
      <img src="assets/sponsor_alipay.jpg" width="220" alt="Alipay QR Code" /><br />
      <strong>Alipay</strong>
    </td>
  </tr>
</table>

</div>

> **Transparency Note**: Donations are completely voluntary; the studio source code is MIT-licensed, while the underlying `sfumato-ai/tela` engine and MiniMax-H3 model weights belong to their respective authors.

---

## License & Compliance

| Component | License | Notes |
| :--- | :--- | :--- |
| **Chengcan's Tela Studio** | **MIT License** | Desktop UI, backend queue, daemon manager, installer & tools ([LICENSE](LICENSE)) |
| **[`sfumato-ai/tela`](https://github.com/sfumato-ai/tela)** | **BSL 1.1** | Downloaded separately by the end user at runtime ([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)) |
| **Portable FFmpeg** | **LGPL / GPL** | Downloaded separately by the end user for muxing, thumbnails & last-frame extraction |
