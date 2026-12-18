# DEMON-Workflow V3.0 — 面向普通用户的 2.5D 角色生产开源工作流

> **只需一张任意动漫 / Galgame 插画（哪怕带复杂背景、歪头、眨眼或遮挡），通过 Stage −1 立绘标准化 → Stage 0 V3 人格塑造与反模板化表情规划 → See-through 自动拆层 → 确定性 PSD 修复 → 2K Real-ESRGAN 超分与 WebGL2 ArtMesh 零脱模编译 → 原画级专属表情对齐提取与无残影动态精修，零美术基础与零代码修改即可打造拥有灵魂的 2.5D AI 桌面陪伴角色。**

![DEMON-Workflow V3.0 实时运行效果（官方原创看板娘 · 小汐 Shio）](docs/images/shio_runtime_seaside.png)

| `X01` 呆毛弹簧弹起（发根锁死） | 2.5D 透视转头（防发夹拉伸） | 可开关海边配件与共相微风 |
| :---: | :---: | :---: |
| ![X01 呆毛弹起](docs/images/shio_x01_ahoge_pop.gif) | ![2.5D 立体转头](docs/images/shio_yaw_turn.gif) | ![海边配件与微风](docs/images/shio_seaside_extras.gif) |

<details>
<summary>展开查看：小汐全部 9 套 Stage 0 原画表情 & 分表情 <code>eye_rig</code> 眨眼残影修复对比</summary>

![小汐 9 套 Stage 0 原画专属表情（无背景母版）](docs/images/shio_expressions_9.png)

![分表情 eye_rig 眨眼正反向修复前后对比](docs/images/shio_blink_compare.png)

</details>

## 核心特性（严格遵守 7 条防降级架构铁律）

0. **Stage −1 任意插画标准化（`normalize-source` / `stage_minus1_normalizer.py`）**：支持 `auto / keep / rebuild` 三种模式与最小改动分流——合格立绘零重画直通，仅边距偏紧时纯代码补白边（边界泛洪保护白裙/浅发），带场景/歪头/眨眼/遮挡插画则先提取可编辑身份表（严格区分画面左右与配件清单）再动态生成中英文参考图重绘提示词，支持 `agent_assisted` / `api_adapter` / `web_manual_relay` 三通道与候选归档、对比图、定向返修及版本锁定（详见 [Stage −1 指南](docs/stage-minus1-illustration-normalization.md)）。
1. **Stage 0 V3 角色人格塑造与反模板化表情系统（支持原作 / 原创 / 参考角色引导）**：支持 `canon_reconstruction`、`reference_guided_creation`（一句自然语言即可解析参考角色，按 9 维度抽象特质做三源融合，严禁复制姓名/外貌/剧情/台词库/声优）、`assisted_creation`（稀疏关键词补全）与 `autonomous_creation`（仅插画自主创作）四种模式；彻底解除 `c01–c16` 固定编号语义绑定，支持任意语义 ID、**自由数量（`1–40` 套或 `--expr-count auto` / `0`，宁缺毋滥）**、`expression_profile`（同情绪差异化外显习惯、刻意省略的情绪 `omitted_emotions`、5 档 `reaction_speed` 反应速度驱动弹簧与淡入淡出）、字段锁定局部重生成、低成本预览卡片（`STAGE0_PREVIEW.md`）、自动音色发现与统一台词试听（`match-voice`，严禁克隆），并 100% 兼容 V2.5 旧角色包（详见 [Stage 0 V3 指南](docs/stage0-v3-persona-and-expressions.md) 与 [Stage 0 原画表情指南](docs/stage0-character-research-and-expressions.md)）。
2. **自动拆层与确定性 PSD 修复器（`seethrough_psd_repair.py`）**：对接 [See-through](https://github.com/shitagaki-lab/see-through)，2 秒自动清理浮空噪点、修正面部 Z 序、保留服饰深度序、强制写入 4 通道 RGBA `TRANSPARENCY_MASK (-1)`（适配 [Anime2.5DRig](https://852wa.github.io/Anime2.5DRig/)），并支持对比原图找回漏拆的皇冠/头饰。
3. **V2.5 2K WebGL2 ArtMesh 零脱模编译器（`v2_pack_compiler.py`）**：自动半身取景（脸高 ≥ 300px）+ 本地 Vulkan `realesrgan-x4plus-anime` 4x 去白边超分 + 面部分层拆分 + 自动导出 `512×512` 纯白底 Stage 0 正脸锚点。
4. **全平台 AI 零门槛适配（国内 DeepSeek + 豆包/即梦 & 海外 Gemini 网页版 / GPT 全打通）**：
   - 新增一键提示词包生成器 `gen-stage0-kit`（支持 `--auto-deepseek` 自动调用 DeepSeek API 定制人设与中英生图提示词），无翻墙、无海外付费生图额度也能跑出同规格原画品质（详见 [国内 DeepSeek+豆包 / 纯网页版指南](docs/domestic-and-web-ai-guide.md)）。
   - `v2_expression_patcher.py` 原生兼容 **任意 `cols×rows` 宫格（`2×2` / `3×2` / `3×3` / `4×4` / `single`）**、**免规划自由命名单张（如 `polite_cold_smile.png`）**、声明式 `composites` 合成及旧版 **`c02..c13` 单张覆盖**，支持 `.png/.jpg/.webp`、自动抗角落水印与内部分割线、亚像素对齐（误差 `< 0.3px`）与锁文件 100% 原子回滚。
5. **开箱即用的独立 WebGL2 + AI 陪伴运行时（`runtime/`）**：
   - 纯 WebGL2 ArtMesh 统一运动学层级（发根/耳垂焊死 + 3 级级联弹簧物理 + Sobel 轮廓光 + GPU 粒子）；
   - **V3.0 数据驱动动态精修（全部由角色 JSON 驱动，零硬编码）**：分表情 `eye_rig` 无残影眨眼（匹配眼眶肤色贴片 + 4.5px 柔边眼睑擦除 + 紧贴眼球上缘下移睫毛，消除半闭肤色横带与全闭双道眼线）、睁眼贴片实时虹膜视线追踪（眼白裁剪 + 高光 4 角星芒）、移除切段强制眨眼、`motion_tuning` 2.5D 透视与发夹防拉伸、独立 `ahoge` 呆毛弹簧、`cheekPuff` 局部鼓腮、语音停顿收口与句尾轻抬头（不逐音节晃头）、以及可独立开关的 `extras` 图层（前后弧分层光环、刚性头顶墨镜、海景波光与共相棕榈叶、`backdrop_css` 渐变留边）和透明桌宠背景模式；
   - 独立 Python 服务端 `runtime/server.py`（零私人仓库依赖），支持任何 OpenAI 兼容接口（DeepSeek / OpenAI / Ollama）、零密钥 `--mock` 离线演示、可选 Edge-TTS / 本地 VOICEVOX、运行时候选音色切换与试听（`/api/brain/voices` / `voice_select` / `voice_audition`）、**单轮多阶段表情/语气演出（`beats`）与真实音频时长同步（打断即取消未执行动作与口型）**、麦克风防回声打断与**结构化跨会话长期记忆库**（自动提取身份/偏好/忌口/约定、混合相关性召回并实时注入大模型 Prompt，支持 `/api/brain/memories` 增删查与 `/api/brain/reload` 人设热重载）；
   - 全仓通过 `.gitattributes` 统一 `LF` 换行符并配备 Windows + Linux GitHub Actions 自动 CI（`27` 项自动化单元测试 + `--verify-provenance --check-lf` 安全溯源扫描）；
   - 内置两位官方原创内置角色：**小汐（Shio）**（`runtime/characters/shio/`，作者原创 2K 官方看板娘，含 9 套 Stage 0 原画表情、`eye_rig` 眨眼/视线、独立呆毛与可开关海边配件，CC-BY-NC-4.0）与 **艾莉娅（Aria）**（`runtime/characters/aria/` 与 `examples/open_mascot_aria/`，轻量程序化示例，CC0-1.0 / MIT）。

---

## 3 分钟快速上手（零立绘、零 API 密钥即可体验）

### 1. 安装依赖（Python 3.10+）

```bash
pip install -r requirements.txt
```

### 2. 运行全部 27 项自动化单元测试与安全合规扫描

```bash
python -B -m unittest discover -s tests -v
python -B tools/audit_public_repo.py . --verify-provenance --check-lf
```

### 3. 启动独立 V3.0 WebGL2 2.5D 运行时（内置官方看板娘小汐 + 示例 Aria）

```bash
python runtime/server.py --port 8766 --mock
```

浏览器打开 `http://127.0.0.1:8766/?char=shio` 即可体验官方原创看板娘 **小汐（Shio）**（9 套 Stage 0 原画表情、无残影 `eye_rig` 眨眼与视线追踪、`X01` 呆毛弹起、`A01` 鼓腮、可开关天使光环/粉色墨镜/海边场景与透明背景），也可通过顶栏下拉框切换或访问 `/?char=aria` 体验轻量程序化示例 **艾莉娅（Aria）**。若要接入真实 DeepSeek/OpenAI 对话，复制 `.env.example` 为 `.env` 填入密钥后去掉 `--mock` 即可。

---

## 用你自己的角色立绘端到端制作（5 步实操命令）

```bash
# Step 0（可选 · V3 新增）. 若手里是带背景/歪头/眨眼/遮挡的任意插画，先做 Stage -1 标准化
# （合格正面立绘会自动跳过重绘；也可加 --mode keep 强制保留原画、或直接跳到 Step 1 使用旧版 prep-source）
python tools/demon_workflow.py normalize-source --src ./my_illustration.webp --id my_char --mode auto
# 若走网页/Agent 接力重绘，拿到候选图后回填验收并导出 ./work/my_char/stage_minus1/standardized/my_char_seethrough_ready.png：
# python tools/demon_workflow.py normalize-source --id my_char --resume --candidate ./returned.png --channel web_manual_relay

# Step 1（旧版直通）. 若已是干净纯白/透明底标准立绘，可直接预处理为纯白底 PNG（输出 ./work/my_char/prep/my_art_seethrough_ready.png）
python tools/demon_workflow.py prep-source ./my_art.png --out-dir ./work/my_char/prep

# Step 2. 使用 See-through（在线演示站或本地 CUDA）拆出 raw.psd 后，执行自动修复
python tools/demon_workflow.py repair-psd \
  --psd ./work/my_char/raw.psd \
  --src ./work/my_char/prep/my_art_seethrough_ready.png \
  --out ./work/my_char/repaired.psd \
  --recover-headwear

# Step 3. 编译为 V2.5 2K WebGL2 角色并自动生成 Stage 0 纯白底正脸锚点
# （若已配置 REALESRGAN_EXE 环境变量或放置 tools_bin/realesrgan/，将自动启用 4x 超分）
python tools/demon_workflow.py compile-v2 \
  --psd ./work/my_char/repaired.psd \
  --out-dir ./runtime/characters/my_char \
  --id my_char --name-zh "你的角色" --name-en "MyChar" --theme moonlight

# Step 4A. 一键生成 DeepSeek / 豆包(即梦) / Gemini 网页版 / ChatGPT 复制即用 Stage 0 提示词包
# （若 .env 已配置 DEEPSEEK_API_KEY，追加 --auto-deepseek 可自动定制人设并**直接安装**到 runtime/characters/my_char/；
#  若使用纯网页版 AI，将得到的 character_profile.json 保存后执行 install-profile 即可一键绑定）
python tools/demon_workflow.py gen-stage0-kit \
  --char my_char --name-zh "你的角色" --name-en "MyChar" --source-work "作品名"
# （可选：纯网页版手动保存人设 JSON 后一键绑定到运行时；运行 patch-expressions 时也会自动检测并绑定）
# python tools/demon_workflow.py install-profile --char my_char --profile ./work/my_char/stage0_kit/character_profile.json

# Step 4B.（核心灵魂）在豆包/即梦/Gemini网页版/GPT 中上传 runtime/characters/my_char/stage0/face_anchor_512.png
# 生成任意 cols×rows 表情表（如 batch1_raw.png/.jpg/.webp）或自由命名单张图（如 polite_cold_smile.png），然后执行自动对齐编译：
python tools/demon_workflow.py patch-expressions \
  --char my_char --stage0-dir ./work/my_char/stage0_expressions

# Step 5. 启动 V2.5 运行时（默认无密钥时进入离线零联网静音演示；配置 .env 后自动开启真实 AI 对话）
python tools/demon_workflow.py serve --port 8766 --char my_char --open-browser
```

---

## 完整中文教程与协议目录

| 文档 | 说明 |
|---|---|
| [Stage −1 · 任意插画标准化指南](docs/stage-minus1-illustration-normalization.md) | 带背景/歪头/眨眼/遮挡插画如何归正为正面基础立绘，`auto/keep/rebuild`、回填与防漂移返修 |
| [国内零翻墙（DeepSeek + 豆包）与纯网页 AI 路线指南](docs/domestic-and-web-ai-guide.md) | 零翻墙、零海外额度、零 IDE 也能用 DeepSeek + 豆包/即梦或 Gemini/GPT 网页版跑通全流程 |
| [AI 协作操作手册（AGENTS.md）](AGENTS.md) | 任意新窗口/AI 编程助手打开本仓库后直接遵循的端到端建角 SOP 与防降级规范 |
| [架构质量基线与 7 条防降级铁律](docs/architectural-baseline-protocol.md) | 禁止降级 Canvas2D / 禁止 Emoji 矢量嘴 / 强制 Stage 0 门禁 |
| [Stage 0 V3 · 原创人格塑造、参考引导、解耦表情与自动配音](docs/stage0-v3-persona-and-expressions.md) | 4 种模式、自然语言参考解析、三源融合、字段锁定、低成本预览、任意语义 ID 表情与音色试听 |
| [Stage 0 · 角色全网情报与专属表情挖掘指南](docs/stage0-character-research-and-expressions.md) | 10–16 套原作表情挑选、锚点生成提示词规范与亚像素解耦提取 |
| [01 · 项目介绍与工作流理念](docs/introduction.md) | 适合谁、自动化边界与人工介入说明 |
| [02 · 端到端标准生产流程](docs/workflow.md) | 全流程地图与效率对比 |
| [03 · 环境安装与硬件路线选择](docs/environment.md) | Python / Vulkan Real-ESRGAN / 非 NVIDIA 显卡路线 |
| [04 · 素材准备与纯白底预处理](docs/character-extraction.md) | 立绘体检与纯白底归正 |
| [05 · 自动拆层与 PSD 自动化修复](docs/auto-layering.md) | See-through 使用方法与 `repair-psd` 原理 |
| [06 · 自动绑定与发丝物理调优](docs/auto-rigging.md) | `Anime2.5DRig` 实操与 `.rig.json` 导出 |
| [07 · 统一角色包规范](docs/character-pack.md) | 目录结构、JSON Schema、SHA-256 校验与热切换 |
| [08 · 性格设定与 VOICEVOX 语音配置](docs/voice-and-personality.md) | 深度人设 Prompt、VOICEVOX 与 Edge-TTS 配置 |
| [更新日志（CHANGELOG.md）](CHANGELOG.md) | `v1.0.0` → `v1.1.0` → `v3.0.0` 版本演进与主要变更记录 |
| [09 · 常见问题排查（Troubleshooting）](docs/troubleshooting.md) | 透明通道异常、头饰漏拆、表情对齐排错 |

---

## 开源合规与版权声明

- 本仓库代码遵循 [MIT License](LICENSE)。
- 内置程序化示例角色 **艾莉娅（Aria）**（`examples/open_mascot_aria/`、`runtime/characters/aria/` 与 `docs/images/aria_*.png`）为 100% 原创程序化绘制资产（**CC0-1.0 / MIT**）。
- 官方原创看板娘 **小汐（Shio）**（`runtime/characters/shio/` 与 `docs/images/shio_*`）为仓库作者（`fufulover1314-oss`）拥有的 100% 原创角色与立绘衍生资产，遵循 **CC-BY-NC-4.0**（署名—非商业性使用，详见 [runtime/characters/shio/ASSET_LICENSE.md](runtime/characters/shio/ASSET_LICENSE.md)），并已全部登记 SHA-256 至 `schemas/public_media_manifest.json`；默认关闭后台主动发言（`proactive_enabled: false`）以避免产生意外 LLM API 调用。
- 本仓库**不包含**任何第三方模型权重、受版权保护的第三方动漫 / Galgame 立绘、商用音源或 API 密钥；上游工具与权重条款详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [MODEL_LICENSES.md](MODEL_LICENSES.md)。
- 私人体验第三方版权角色时务必保持本地隔离（`.gitignore` 默认忽略除 `aria` 与 `shio` 外的全部 `runtime/characters/*` 与 `work/`），公开发布前请执行 `python tools/audit_public_repo.py . --verify-provenance --check-lf` 完成零错误自检。
