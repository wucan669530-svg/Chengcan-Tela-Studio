<div align="center">

<img src="assets/icon.svg" width="84" height="84" alt="澄璨的Tela工作台 Logo" />

# 澄璨的Tela工作台 · Chengcan's Tela Studio

**极简高质感 · 开箱即用 · 面向 MiniMax-H3 的 Windows 本地 AI 视频与图像创作工作台**

[English](README.md) · 简体中文 · [更新日志](CHANGELOG.md) · [发布说明](docs/RELEASE_NOTES_v2.1.0.md)

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6?style=flat-square&logo=windows)
![Engine](https://img.shields.io/badge/Engine-sfumato--ai%2Ftela%200.5.22-6366f1?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-22c55e?style=flat-square)
![CUDA](https://img.shields.io/badge/CUDA-12.8%20%2F%2013.4-76B900?style=flat-square&logo=nvidia)

<br />

<img src="assets/preview-studio.png" width="92%" alt="澄璨的Tela工作台主界面截图" />

</div>

---

> **为什么做这个工作台？**  
> 官方 [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela) 是性能极强的纯 C++20/CUDA 原生推理引擎，但命令行门槛较高；传统开源整合包又常把几十个技术参数堆满屏幕。  
> **澄璨的Tela工作台** 将主流程克制地收拢为 **「选模式 → 放素材写提示词 → 一键生成」**，同时在「专业模式」与后台中保留完整的硬件自适应、常驻加速、分镜与精细参数控制。

---

## 核心亮点

### 1. 极简 / 专业双模式 UI（Obsidian Minimal）
* **✨ 极简模式（默认）**：隐藏复杂的负向提示词、采样步数曲线与底层调试项，新手打开即会用。
* **🎛️ 专业模式**：一键展开 3 档画质/出图策略、硬件适配档位、风格 LoRA、批次抽卡（`×1` / `×2` / `×4`）、沿用上次种子及全部 CLI 进阶控制，可自由滚动并吸底悬浮「开始生成」。
* **中英双语 (`中 / EN`) + 浅色/深色主题**，支持独立桌面窗口运行，也支持源码直接启动。

### 2. ⚡ 常驻引擎加速模式（`tela serve` Keep-Alive & OpenAI 兼容 API）
* 顶栏点击 **`⚡ 常驻`** 即可预热并将主模型保留在显存中，**连续生图/生视频免去每次重新读盘加载等待**；配合 `tela v0.5.22` 提供本地 OpenAI 兼容接口（可直接在「引擎体检」弹窗一键复制地址）。
* 切换不同模型时自动平滑重启热切换；任务取消、关闭软件或切换回纯 CLI 高级参数时自动安全卸载并释放显存。

### 3. 🎙️ 网页端一键「麦克风直录参考声音」
* 在所有视频模式下无需第三方录音软件，点击 **「🎙️ 麦克风直录」** 即可实时录制并自动转码为 24kHz 单声道 16-bit PCM `.wav`，自动挂载为 `&lt;Audio 1&gt;` 音色克隆参考（支持实时音量电平条与角色库直接录制绑定）。

### 4. 🎨 真正好用的多模态智能「图像编辑」
* **自动视觉锚定**：智能修图直接以 `--ref &lt;Picture 1&gt;:match` 将原图送入 Qwen3-VL 多模态模型，短指令即可精准改字/换风格（如“改成文字加油”），并支持 ⚡ 常驻加速。
* **交互式涂抹蒙版**：支持仅针对涂抹区域进行 `--canvas` + `--mask:feather=12` 边缘羽化重绘，重开画笔自动回显已有蒙版；上传原图自动按本机显存上限匹配 32 倍数尺寸。

### 5. 🧩 7 大创作模式差异化配置 + 9 档硬件智能适配（全面适配 `tela v0.5.22`）
* 每个创作模式都有各自独立的推荐尺寸、默认时长、出图策略与草稿记忆，切换模式互不串值：
  * **参考生视频 (`ref2va`)**：`480P / 720P / 1080P`，支持多图 `&lt;Picture N&gt;` + 真声克隆 `&lt;Audio N&gt;`
  * **文生视频 (`t2va`)**：纯文本直接生视频配音，支持更长时长预算
  * **首尾帧 (`fl2va`)**：2–8 秒平滑转场预设 + 上传首帧自动匹配画幅比例 + 尾帧续拍衔接
  * **⏩ 视频续拍 (`extend`)**：`tela v0.5.22` 原生 `--extend`，上传已有成片或从预览栏一键填入，支持末尾衔接帧数 / 柔和过渡 / 重配声音
  * **🎙️ 视频配音 (`dub`)**：`tela v0.5.22` 原生 `--dub`，**原画面 0 重编码无损直通 (`-c:v copy`)**，按提示词或 `<Audio 1>` 音色克隆重新生成同步配音与音效
  * **文生图 (`image`)**：图像专属 **`1K 标准 / 2K 高清 / 3K 超清 / 4K 原生`**（最高原生 `4096×4096`）与 **`原生 PDD (6步) / 细节增强 (12步) / 深度精绘 (20步) / 自定义步数 (1~100步)`**，自动隐藏无关视频参数
  * **图像编辑 (`edit`)**：默认 **`跟随原图`** 比例，兼顾指令修图与局部蒙版精修（支持 `--diff-diffusion`、`--facefix`）
* **内置 9 档显存 × 内存适配方案（6G–24G+ 显存 × 16G–64G+ 内存）**：自动检测硬件并下发 `--vram-budget`、`--ram-budget`、`--preload-codecs`、`--refiner-residency host`（省 ~1.5G 显存）与 `--window-frames`；支持 `v0.5.22` Windows WDDM 锁页安全区展示、`CFG-Zero* / APG / TCFG` 引导与 `--slg` 跳层引导。

### 6. 🔗 开箱即用在线装机 & ComfyUI 模型零重复共用
* **合规纯净发布**：代码库与安装包本身不包含任何引擎二进制或大模型权重，完全合规轻量（安装包仅 ~21 MB）。
* **一键初始化 & 断点续传**：内置官方 `tela` 引擎、便携版 `FFmpeg` 与硬件匹配模型包一键拉取，支持国内 `hf-mirror.com` 镜像与剩余磁盘预检。
* **ComfyUI 智能挂载**：自动发现本地 ComfyUI `models/` 目录并只读共用，同时在启动前自动检测 `.safetensors` 文件头中的 `adaln_t_table` 防止未裁剪模型报错。

### 7. 🎬 完整短剧 & 视频创作配套工具
* **🎭 角色音色库**（绑定人像图、`&lt;SubjectN&gt;` 固定音色与现场录音 / `tela refmod`）
* **🎞️ 视频分镜连拍队列 & FFmpeg 一键拼接合并**
* **🔄 成品视频一键提取尾帧续拍**、双片并排对比、`Ctrl+V` 剪贴板粘贴、模板库、延迟缩略图与工作台维护工具。

---

## 电脑配置分模式适配矩阵

工作台启动时会自动识别显卡显存（`nvidia-smi`）与物理内存（`GlobalMemoryStatusEx`），也可随时在「更多 ▾ → 配置适配」中手动切换：

| 显存 + 物理内存 | 调度策略 (`VRAM` / `RAM` / `预加载`) | 参考生视频 | 首尾帧转场 | 文生图 | 图像编辑上限 | 推荐权重精度 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **6G + ≥16G** | `4gb` / `10gb` / `off` (`win=73`) | 480P · 3s | 480P · 2s | 1K · 3:4 | 跟随原图 ≤1280px | **INT4** 轻量版 |
| **8G + 16G** | `6gb` / `10gb` / `off` (`win=73`) | 480P · 3s | 480P · 3s | 1K · 3:4 | 跟随原图 ≤1280px | **INT4** 轻量防爆 |
| **8G + ≥32G** | `6gb` / `22gb` / `off` | 480P · 5s | 480P · 3s | 1K · 3:4 | 跟随原图 ≤1600px | **INT4** 流畅流式 |
| **12G + 16G** | `10gb` / `10gb` / `off` | 720P · 3s | 720P · 3s | 1K · 3:4 | 跟随原图 ≤1600px | **INT4** + INT4 文本编码器 |
| **12G + ≥32G** | `10gb` / `24gb` / `off` | 720P · 5s | 720P · 3s | 2K · 3:4 | 跟随原图 ≤2048px | **INT4** 主流甜点 |
| **16G + 16G** | `14gb` / `10gb` / `off` | 720P · 5s | 720P · 3s | 2K · 3:4 | 跟随原图 ≤2048px | **INT4** 控内存 |
| **16G + 32G** | `14gb` / `24gb` / `off` | 720P · 5s | 720P · 3s | 2K · 3:4 | 跟随原图 ≤2560px | **INT8 Pruned** / INT4 |
| **16G + ≥64G** | `14gb` / `48gb` / `on` | 720P · 8s | 720P · 5s | 2K (支持 4K) | 跟随原图 ≤3072px | **INT8 Pruned** 大内存全速 |
| **≥24G + ≥32G** | `auto` / `auto` / `on` | 720P · 8s | 720P · 5s | 2K (支持 4K) | 跟随原图 ≤3840px | **INT8 Pruned** 满血旗舰 |

---

## 快速开始

### 方式一：安装包安装（推荐新手，含桌面/开始菜单快捷方式与完整卸载）
1. 前往本仓库 **[Releases](https://github.com/wucan669530-svg/Chengcan-Tela-Studio/releases)** 页面下载 **`ChengcanTelaStudio-Setup-v2.1.0.exe`**。
2. 双击运行安装向导（支持自定义目录、高分屏自适应、覆盖升级自动保留您的 `models/`、`outputs/` 与个人设置）。
3. 启动软件后，按顶部引导一键下载官方 `tela` 引擎、便携 FFmpeg，并配齐模型或挂载已有 ComfyUI 模型目录即可开画/出片。

### 方式二：绿色免安装版
下载 **`ChengcanTelaStudio-v2.1.0-Portable-Win64.zip`** 解压到任意纯英文路径，双击 **`ChengcanTelaStudio.exe`** 即可使用。

### 方式三：从源码直接运行（Python 3.10+ 仅用标准库，零额外 `pip` 依赖）
```powershell
git clone https://github.com/wucan669530-svg/Chengcan-Tela-Studio.git
cd Chengcan-Tela-Studio
# 独立桌面窗口模式
.\启动桌面版.bat
# 或传统本地网页模式
.\一键启动.bat
```

### 自己构建发行版 & 安装向导
```powershell
python -m venv .build_venv
.\.build_venv\Scripts\pip install -r requirements-desktop.txt
.\.build_venv\Scripts\python packaging\build_installer.py
```
构建产物将自动通过隐私体检并输出至 `release\` 目录（`Setup.exe`、`Portable-Win64.zip` 与 `SHA256SUMS.txt`）。

---

<a id="sponsor"></a>
## ☕ 支持作者 / 赞赏

**本软件工作台代码永远免费开源（MIT License）。**  
如果 **澄璨的Tela工作台** 帮您节省了配环境、写命令或剪辑时间，欢迎通过以下方式支持项目持续迭代：

* ⭐ 前往 [wucan669530-svg/Chengcan-Tela-Studio](https://github.com/wucan669530-svg/Chengcan-Tela-Studio) 给本仓库点一个 **Star** 并分享给更多本地 AI 创作者！
* 💖 点击仓库顶部的 **`Sponsor`** 按钮即可直达下方赞赏码，或在软件右上角打开 **「更多 ▾ → ☕ 支持作者 / 赞赏」**。

<div align="center">

<table>
  <tr>
    <td align="center" width="260">
      <img src="assets/sponsor_wechat.png" width="220" alt="微信支付赞赏码" /><br />
      <strong>微信支付 / 赞赏</strong>
    </td>
    <td align="center" width="260">
      <img src="assets/sponsor_alipay.jpg" width="220" alt="支付宝收款码" /><br />
      <strong>支付宝 / 赞赏</strong>
    </td>
  </tr>
</table>

</div>

> **透明声明**：任何赞赏均属自愿鼓励；本工作台源码 MIT 开源，底层 `sfumato-ai/tela` 引擎与 MiniMax-H3 模型权重版权均归原项目方所有。

---

## 开源许可与致谢

| 组件 | 开源协议 | 说明 |
| :--- | :--- | :--- |
| **澄璨的Tela工作台** | **MIT License** | 桌面端、前后端服务、安装向导与所有工作流源码，详见 [LICENSE](LICENSE) |
| **底层推理引擎 [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela)** | **BSL 1.1** | 运行时由用户端从官方 GitHub Release 下载，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) |
| **便携版 FFmpeg** | **LGPL / GPL** | 运行时由用户端单独获取，用于音视频合成、缩略图与尾帧提取 |
