# Third-Party Notices

**Chengcan's Tela Studio (澄璨的Tela工作台)** is an open-source desktop frontend and orchestration layer released under the **MIT License**. This repository does **not** bundle third-party engine binaries, FFmpeg executables, or AI model weights.

When you use the built-in setup tools inside the application, the following third-party components may be downloaded directly from their official upstream distributions:

1. **Sfumato AI — Tela (`sfumato-ai/tela`)**
   - Upstream: https://github.com/sfumato-ai/tela
   - License: **Business Source License 1.1 (BSL 1.1)** — free for personal, academic, non-commercial, and qualifying small-entity production use (< USD $1,000,000 total finances). Please review the upstream `LICENSE` file in your downloaded `engine/tela/` folder for full terms.

2. **FFmpeg (`ffmpeg.exe` & `ffprobe.exe`)**
   - Upstream: https://ffmpeg.org / https://www.gyan.dev/ffmpeg/builds/
   - License: LGPL v2.1+ / GPL v2+ depending on build configuration.

3. **pywebview & pythonnet**
   - `pywebview` (BSD-3-Clause) and `pythonnet` (MIT) are used solely when packaging the standalone Windows WebView2 desktop executable.
