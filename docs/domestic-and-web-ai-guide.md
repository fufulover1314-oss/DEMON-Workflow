# 国内零翻墙路线（DeepSeek + 豆包）与纯网页 AI 路线（Gemini / GPT）全流程指南

> **为什么写这篇指南？**
> 很多开源用户没有安装高阶 AI 编程 IDE，或遇到生图模型额度耗尽、或身处国内网络环境不方便访问海外服务。本指南确保**在 100% 保留 V2.5 WebGL2 零脱模画质与 Stage 0 原画表情品质的前提下**，只靠 **DeepSeek + 豆包/即梦 + 魔搭（零翻墙）** 或 **Gemini 网页版 / ChatGPT（纯网页）** 同样能跑出完全一致的高水准 2.5D 桌宠！

---

## 一、三大零门槛 AI 组合路线对比

| 制作环节 | 路线 A：国内零翻墙（推荐国内用户） | 路线 B：国际纯网页（零 IDE） | 路线 C：AI 编程助手全自动 |
|---|---|---|---|
| **1. 自动拆层 PSD** | **ModelScope 魔搭** See-through（国内直连免费登录） | HuggingFace ZeroGPU See-through | 本地 NVIDIA CUDA 或在线站 |
| **2. Stage 0 角色挖掘 & 人设** | **DeepSeek 网页版**（开联网）或 `gen-stage0-kit --auto-deepseek` | **Gemini 网页版**（Deep Research / Task）或 ChatGPT | 自动联网挖掘（遵循 `AGENTS.md`） |
| **3. 原画表情图（2×2 或单张）** | **豆包（Doubao）/ 即梦 AI** 参考图编辑（支持 `.jpg/.webp/.png`，自动抗角落水印） | **Gemini 网页版 Nano Banana** 或 **ChatGPT** 图片编辑 | 内置图像生成（额度用尽时自动降级为输出提示词包让用户接力） |
| **4. 2.5D 实时对话与语音** | `.env` 填 **`DEEPSEEK_API_KEY`** + 中文 Edge-TTS / 本地 VOICEVOX | `.env` 填 **`OPENAI_API_KEY`**（或 `--mock` 零密钥离线静音） | 同左 |

---

## 二、路线 A 实操：只有 DeepSeek + 豆包（国内零翻墙完整 6 步）

> 你只需要本机安装 Python 3.10+ 和 `pip install -r requirements.txt`（甚至可以全程用 `python tools/demon_workflow.py wizard` 中文菜单引导！）。

### Step 1：纯白底预处理
```bash
python tools/demon_workflow.py prep-source ./my_char.png --out-dir ./work/my_char/prep
```
得到 `./work/my_char/prep/my_char_seethrough_ready.png`。

### Step 2：魔搭 ModelScope 在线拆层（国内直连）
1. 浏览器打开 `https://www.modelscope.cn/studios/ljsabc/See-Through` 并登录免费账号。
2. 上传 `my_char_seethrough_ready.png`，勾选 **左右拆分（L/R split）**，等待 2–3 分钟下载 `.psd` 到 `./work/my_char/raw.psd`。

### Step 3：PSD 确定性修复 + 编译 V2.5 WebGL2 骨架 + 导出锚点
```bash
python tools/demon_workflow.py repair-psd \
  --psd ./work/my_char/raw.psd \
  --src ./work/my_char/prep/my_char_seethrough_ready.png \
  --out ./work/my_char/repaired.psd \
  --recover-headwear

python tools/demon_workflow.py compile-v2 \
  --psd ./work/my_char/repaired.psd \
  --out-dir ./runtime/characters/my_char \
  --id my_char --name-zh "你的角色" --name-en "MyChar" --theme moonlight
```
> 编译会自动把胸像/半身立绘贴齐舞台底边防悬空，并输出纯白底 `512×512` 锚点图：`runtime/characters/my_char/stage0/face_anchor_512.png`。

### Step 4：一键生成 DeepSeek + 豆包「复制即用」提示词工作包
```bash
# 方式 1：零 API 密钥，生成三份离线通用提示词包（贴进 DeepSeek/豆包网页版即可）
python tools/demon_workflow.py gen-stage0-kit \
  --char my_char --name-zh "你的角色" --name-en "MyChar" --source-work "作品名"

# 方式 2（推荐）：若 .env 已配置 DEEPSEEK_API_KEY，直接让 DeepSeek API 10 秒量身定制人设与 12 套豆包专属提示词！
python tools/demon_workflow.py gen-stage0-kit \
  --char my_char --name-zh "你的角色" --name-en "MyChar" --source-work "作品名" --auto-deepseek
```
打开 `./work/my_char/stage0_kit/`：
- 若使用 `--auto-deepseek`（且已先完成 Step 3 `compile-v2`），程序会**自动**把生成的 `character_profile.json` 校验并绑定到 `runtime/characters/my_char/character_profile.json`（无需再手动复制！若先跑了 Step 4 再跑 `compile-v2`，`compile-v2` 也会自动发现并导入；如需取消自动安装可追加 `--no-install`）。
- 若使用 DeepSeek 网页版，把 `01_DEEPSEEK_CHARACTER_RESEARCH_PROMPT.md` 贴给 DeepSeek 网页版拿到 JSON 保存到 `./work/my_char/stage0_kit/character_profile.json`，然后执行一键绑定（或在运行 Step 5 `patch-expressions` 时自动导入）：
  ```bash
  python tools/demon_workflow.py install-profile --char my_char
  ```
- 打开 **`02_DOUBAO_IMAGE_PROMPTS_ZH.md`**！

### Step 5：用豆包 / 即梦生成原画表情图（支持四宫格 AND 单张高稳模式！）
1. 打开 **豆包网页版 / App**（或 **即梦 AI**），上传 `runtime/characters/my_char/stage0/face_anchor_512.png`，比例选 **`1:1`**。
2. **两种方式任选（可混用）**：
   - **四宫格高效版**：复制提示词包中的 3 段四宫格提示词，下载保存为 `batch1_raw.jpg` ~ `batch3_raw.jpg`（`.png/.jpg/.webp` 均可）。
   - **单张高稳版（豆包强烈推荐！）**：如果发现豆包四宫格偶尔画风飘移，直接用单张提示词一张一张生图，保存为 `c02.jpg`, `c03.jpg`, `c04.jpg` ...（不需要一次做满 12 张，先做 4–6 张招牌表情就能立刻用！如果四宫格里某 1 格不满意，也可以单独生 1 张 `c11.jpg` 精准覆盖那一格！）。
3. 把下载好的图片放进 `./work/my_char/stage0_expressions/`，执行自动对齐与透明口型编译：
```bash
python tools/demon_workflow.py patch-expressions \
  --char my_char --stage0-dir ./work/my_char/stage0_expressions
```
> **专为豆包/即梦/GPT 做的兼容增强**：自动支持 `.jpg/.jpeg/.webp/.png`、自动裁除 2×2 中心细分割线、自动放宽 `scale 0.86–1.14 / 偏移 ±40px` 粗配准、并屏蔽底角配准权重彻底免疫「豆包AI生成」等角落水印！

### Step 6：启动 V2.5 WebGL2 桌宠并接入 DeepSeek 对话
```bash
# 复制 .env.example 为 .env 并填入 DEEPSEEK_API_KEY
python tools/demon_workflow.py serve --port 8766 --char my_char --open-browser
```

---

## 三、路线 B 实操：只有 Gemini 网页版（Task / Nano Banana）或 ChatGPT

与路线 A 完全相同，仅在 Step 4–5 改用提示词包中的 **`03_GEMINI_GPT_IMAGE_PROMPTS_EN.md`**：
1. 在 **Gemini 网页版**（或 **ChatGPT**）中开启一个对话/Task，先发送 `01_DEEPSEEK_CHARACTER_RESEARCH_PROMPT.md` 联网整理角色档案 `character_profile.json` 与 12 套表情设计；
2. 随后在同一对话中上传 `runtime/characters/my_char/stage0/face_anchor_512.png`，按 `03_GEMINI_GPT_IMAGE_PROMPTS_EN.md` 生成 1–3 张 `2×2` 四宫格（或 `c02.png`..`c13.png` 单张图）；
3. 存入 `./work/my_char/stage0_expressions/` 并运行 `patch-expressions` 和 `serve` 即可在浏览器中享受完全一致的 60 FPS WebGL2 原画级交互体验！
