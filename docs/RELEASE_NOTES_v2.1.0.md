# 澄璨的Tela工作台 · Chengcan's Tela Studio v2.1.0

> Full `sfumato-ai/tela` v0.5.22 Workbench Edition · Native Video Extend & Lossless Dubbing · 4K Images & 1–100 Custom Steps

---

## 📦 下载方式 / Downloads

| 安装包类型 | 文件名 | 适用人群 |
| :--- | :--- | :--- |
| **Windows 安装向导（推荐）** | `ChengcanTelaStudio-Setup-v2.1.0.exe` | 普通用户推荐：支持自定义目录、高分屏自适应、快捷方式与无损覆盖升级 |
| **绿色免安装压缩包** | `ChengcanTelaStudio-v2.1.0-Portable-Win64.zip` | 免安装解压到纯英文路径，双击 `ChengcanTelaStudio.exe` 直接运行 |
| **校验文件** | `SHA256SUMS.txt` | 用于核对文件完整性 |

> **安全合规提示**：本发行包仅包含工作台客户端程序（约 21 MB），**不包含任何第三方引擎或模型权重**；打开软件后可在界内一键在线拉取最新官方 `tela v0.5.22` 引擎、便携 FFmpeg 与适配本机的模型，也可零复制挂载本地已有 ComfyUI `models/` 目录。

### SHA256 校验值 / Checksums

| File | SHA256 |
| :--- | :--- |
| `ChengcanTelaStudio-Setup-v2.1.0.exe` | `7751765f7952de8bfbcfd5ab1c637f002870c662e29e4ef35fb314a96614adb1` |
| `ChengcanTelaStudio-v2.1.0-Portable-Win64.zip` | `242b7c4fd8229b1c4e0a6d7037ea731c0d9f4e88de3b75627dc1e5ea5b330f66` |

---

## ✨ v2.1.0 重磅更新 / What's New

### 1. 🚀 全面适配官方 `sfumato-ai/tela` `v0.5.22`
- **默认引擎直连 `v0.5.22`**：直接带来官方 Windows WDDM 显存安全底线与锁页内存保护、12 项 CUDA 竞态/崩溃修复以及更稳的 SelfLift 音画连续性；引擎体检页新增 **WDDM 锁页安全区** 与 **CUDA 内核自检** 指示，并自动向引擎传递 `TELA_FFMPEG` / `TELA_FFPROBE`。
- **修复 `0.5.22` 新版遥测进度条解析**：识别 `[tela:perf]` / `stages prompt_ms=` 与峰值显存 `peak_vram`。

### 2. ⏩ 新增两大视频模式：`视频续拍 (--extend)` 与 `视频配音 (--dub)`
- **⏩ 视频续拍 (`extend`)**：上传前序视频或点击成片预览栏 **「⏩ 原生续拍」**，用 `tela` 原生 `--extend` 衔接动作、光影与声音继续生成，支持选择参考结尾帧数（`8 / 16 / 24 帧`）、柔和过渡与重配声音。
- **🎙️ 视频配音 (`dub`)**：上传任意视频或点击预览栏 **「🎙️ 换配音」**，**原画面 0 重编码无损直通 (`-c:v copy`)**，按文字描述与可选 `<Audio 1>` 麦克风直录参考音色重新生成同步配音和环境音效。

### 3. 🖼️ 文生图解锁原生 `1K / 2K / 3K / 4K`（最高 `4096×4096`）与 `1~100` 步自由采样
- **清晰度翻倍提升**：新增标准 `1K / 2K / 3K / 4K` 四档 32 倍数预设，自定义尺寸放开至 `4096×4096`。
- **出图策略放开**：专业模式提供 **原生 PDD (6步) / 细节增强 (12步) / 深度精绘 (20步) / 自定义步数 (1~100 步)** 四张卡片与快捷滑块，兼顾 PDD 极速稳定与精细微调需求。

### 4. 🛠️ 更多 `v0.5.22` 实用高阶控制 & 生态工具
- **精修器驻留系统内存 (`--refiner-residency host`)**：8G–12G 显存搭配 32G+ 内存自动推荐开启，可立省约 1.5 GiB 显存。
- **高阶生成参数**：支持 `--guidance`（`CFG-Zero*` / `APG` / `TCFG` / `Linear`）、`--slg` 跳层引导、`--facefix` 人脸精修、`--diff-diffusion` 局部差分扩散、`--metadata`（`embed / sidecar / none`）以及 `text` / `vae-video-dec` 新增精度档位（`w4a16` / `bf16` / `fp16`）。
- **常驻服务 `OpenAI` 兼容地址一键复制**（`http://127.0.0.1:<port>/v1`），以及模型下载器新增可选 ~10 MB **`taeh3.safetensors`** 预览解码器。

---

## ☕ 支持作者 / Support

如果本开源工具对您的创作有帮助，欢迎前往 [wucan669530-svg/Chengcan-Tela-Studio](https://github.com/wucan669530-svg/Chengcan-Tela-Studio) 点亮 **Star ⭐**，或通过仓库顶部 **Sponsor** / 软件内「更多 ▾ → ☕ 支持作者 / 赞赏」请作者喝杯咖啡！
