# 澄璨的Tela工作台 · Chengcan's Tela Studio v2.0.0

> Clean, portable Windows Desktop Workbench for [`sfumato-ai/tela`](https://github.com/sfumato-ai/tela) v0.5.20 (MiniMax-H3 Video / Audio / Image AI)

---

## 📦 下载方式 / Downloads

| 安装包类型 | 文件名 | 适用人群 |
| :--- | :--- | :--- |
| **Windows 安装向导（推荐）** | `ChengcanTelaStudio-Setup-v2.0.0.exe` | 普通用户推荐：支持自定义目录、创建桌面/开始菜单快捷方式、覆盖升级自动保留模型与作品、规范卸载 |
| **绿色免安装压缩包** | `ChengcanTelaStudio-v2.0.0-Portable-Win64.zip` | 免安装解压到纯英文路径，双击 `ChengcanTelaStudio.exe` 直接运行 |
| **校验文件** | `SHA256SUMS.txt` | 用于核对文件完整性 |

> **安全合规提示**：本发行包仅包含工作台客户端程序（约 21 MB），**不包含任何第三方引擎或模型权重**；打开软件后可在界内一键在线下载官方 `tela` 引擎、便携 FFmpeg 与适配本机的模型，也可直接零复制挂载您本地已有的 ComfyUI `models/` 目录。

### SHA256 校验值 / Checksums

| File | SHA256 |
| :--- | :--- |
| `ChengcanTelaStudio-Setup-v2.0.0.exe` | `becaaed744b03dc35347276f4f5d82b766c59da07952833ac010f4e623b073eb` |
| `ChengcanTelaStudio-v2.0.0-Portable-Win64.zip` | `6ecec4de17a4711a6cccb571b61805c88c0369165f1f72c6931030eb58934ffb` |

---

## ✨ v2.0.0 重磅更新 / What's New

### 1. ⚡ 常驻引擎加速模式 (`tela serve` Keep-Alive)
- 顶栏新增 **「⚡ 常驻」** 开关，可将当前模型预热驻留显存，连续生图/生视频省去重复读盘加载耗时；切换模型自动热切换，关闭窗口或点击释放立即卸载。

### 2. 🎙️ 网页端一键「麦克风直录参考声音」
- 所有视频模式与「角色音色库」内新增纯前端 Web Audio 24kHz 单声道 `.wav` 录音器，说话即刻录入 `<Audio N>` 音色参考，自带实时电平条与 30 秒上限。

### 3. ✨ 极简 / 专业双模式高质感界面重构
- **极简模式（默认）**：界面清爽无干扰，新手打开「选模式 → 放素材写提示词 → 开始生成」直接出片。
- **专业模式**：一键切换展开 3 档画质/出图策略、硬件档位、风格 LoRA、批次抽卡、高级采样/量化/ControlNet/超分控制。

### 4. 🎨 多模态智能「图像编辑」全面重做
- 自动以 `--ref <Picture 1>:match` 传递原图与提示词锚点，短指令即可精准改字/局部换元素/光影风格化，且支持常驻加速。
- 涂抹蒙版改用 1:1 对齐高清洋红高亮画笔与自动 `:feather=12` 边缘羽化融合；上传原图自动按本机显存上限匹配 32 倍数尺寸。

### 5. 🧩 五大创作模式差异化配置 × 9 档硬件智能适配
- 为 **参考图生视频 / 文生视频 / 首尾帧视频 / 文生图 / 图像编辑** 全面区分独立参数与专属 preset（图像支持原生 **`1K / 2K / 3K / 4K`** 最高 `4096×4096` 与 `原生 PDD (6步) / 12步 / 20步 / 自定义 1~100 步`，视频/编辑各模式参数互不串值）。
- 自动检测本机 **显存（6G–24G+）× 内存（16G–64G+）**，自动匹配安全预算并支持报错中文智能诊断与一键降档恢复。

---

## ☕ 支持作者 / Support

如果本开源工具对您的创作有帮助，欢迎前往 [wucan669530-svg/Chengcan-Tela-Studio](https://github.com/wucan669530-svg/Chengcan-Tela-Studio) 点亮 **Star ⭐**，或通过仓库顶部 **Sponsor** / 软件内「更多 ▾ → ☕ 支持作者 / 赞赏」请作者喝杯咖啡！
