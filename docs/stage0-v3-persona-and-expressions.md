# Stage 0 V3 · 原创人格自动塑造、参考角色引导、解耦表情与自动配音指南

> 本指南对应 **DEMON-WORKFLOW-V3-002 / V3-002A**。即使你手里**只有一张喜欢的原创插画**（没有任何剧情、设定、表情表或语音样本），也可以通过本流程零硬编码生成外貌、人格、语言、表情、动作与声音相互协调的 2.5D AI 桌宠；同时 **100% 兼容 V2.5 旧角色包与 `c01–c16` / `e01–e16` 表情表**。

---

## 一、Stage 0 四种模式（自动判断，允许 `--mode` 覆盖）

| 模式 | `--mode` | 自动触发条件 | 核心规则 |
|---|---|---|---|
| **Canon Reconstruction**（原作还原） | `canon` | 提供了非原创 `source_work` | 依据原作设定、台词与原画表情还原 |
| **Reference-Guided**（参考角色引导原创） | `reference` | 无原作，但提供了参考角色（含自然语言如「我喜欢 XX 的 YY」） | 提取 9 维度抽象特质做三源融合，**严禁**复制姓名/职业/服装/剧情/台词库/声优 |
| **Assisted Creation**（辅助补全原创） | `assisted` | 无原作，提供了零散性格/声音关键词（如「活泼开朗」） | 用户设定优先级最高，补全其余立体设定，**严禁**虚构官方出处 |
| **Autonomous Creation**（自主创作原创） | `autonomous` | 仅提供插画（无原作、无性格提示） | 基于视觉氛围与反刻板印象原则独立创作，**严禁**虚构官方出处 |

> **来源隔离（`provenance`）**：生成的 `character_profile.json`（Schema `3.0.0`）严格区分：
> - **来源 A `user_facts` / `user_constraints`**：用户明确设定与锁定要求（**最高优先级**）。
> - **来源 B `reference_inspirations`**：参考角色 9 维度调研结果（区分 `confirmed_facts` / `behavioral_inferences` / `uncertainties`）。
> - **来源 C `visual_inspirations` & `ai_created`**：来自 Stage −1 `identity.json` 的客观视觉线索（仅作审美灵感，不作事实）与 AI 补全内容。

---

## 二、常用命令速查（全部与 V3 CLI 真实接线）

### 1. 一句自然语言或稀疏关键词创建原创人格 + 表情规划 + 低成本预览

```bash
# 自主创作（仅插画 / 无任何设定）
python tools/demon_workflow.py create-persona \
  --char my_oc --name-zh "晴澄" --name-en "Harumi" \
  --identity-json ./work/my_oc/stage_minus1/identity.json \
  --auto-llm

# 辅助创作（仅关键词）
python tools/demon_workflow.py create-persona \
  --char my_oc --name-zh "晴澄" --name-en "Harumi" \
  --user-hints "性格：活泼开朗；声音：自然清脆" \
  --auto-llm

# 参考角色引导（直接写一句自然语言，或用 --ref-char / --speech-ref / --expression-ref 分别指定）
python tools/demon_workflow.py create-persona \
  --char my_oc --name-zh "晴澄" --name-en "Harumi" \
  --user-hints "性格：活泼开朗；声音偏好：自然可爱的童声风格；我喜欢《示例作品》的示例角色，希望有类似的认真性格。" \
  --ref-research-json ./work/my_oc/ref_research.json \
  --auto-llm
```

> **无 API 密钥 / 纯网页版接力**：去掉 `--auto-llm`，命令会先输出离线结构化骨架、低成本预览与 `00_STAGE0_V3_LLM_PROMPT.md`（若含未核验参考角色还会输出 `00A_REFERENCE_RESEARCH_PROMPT.md`）。将网页 DeepSeek / 豆包 / Gemini / ChatGPT 返回的 JSON 保存后，追加 `--import-json ./draft.json` 即可导入并生成豆包/Gemini 生图提示词。

### 2. 低成本预览 & 锁定满意字段后局部重生成（不重跑拆层与建模！）

```bash
# 查看/刷新低成本预览卡片（人格摘要 + 典型场景对话 + 表情清单 + 候选音色）
python tools/demon_workflow.py preview-persona --char my_oc

# 锁定已满意的字段，再重新运行 create-persona 时不会覆盖它们
python tools/demon_workflow.py lock-persona --char my_oc --lock personality.core_traits,voice_profile

# 仅将更新后的人设热绑定到运行时（完全不触碰 assets/ 视觉网格）
python tools/demon_workflow.py install-profile --char my_oc
```

### 3. 反模板化语义表情与行为节奏系统（自由数量、任意网格、同情绪差异化）

`expression_plan.json`（支持 `--expr-count 1..40` 或 `--expr-count auto` / `0` 由 AI 按角色真实性格自主决定数量，宁缺毋滥；默认 `14`）彻底解除 `c01–c16` 固定编号语义绑定，按 `base` / `personality` / `signature` / `canon` / `subtle` / `custom` 自由分类。

配套写入 `character_profile.json` 的 `expression_profile` 负责区分“不同角色对同一种情绪的表达方式”：
- `expression_style_map`：`when_angry / when_happy / when_sad / when_shy / ...`（例如生气可以是鼓腮、沉默、冷笑或异常礼貌微笑发冷）；
- `omitted_emotions`：显式列出本角色刻意不做的情绪（如克制角色省略「夸张大哭」「惊恐石化」），不再硬凑模板格；
- `reaction_speed`：`instant / snappy / measured / slow_deadpan / guarded_then_soft` 五档反应节奏，直接驱动 WebGL2 参数混合速率、贴片淡入淡出、头部弹簧刚度/阻尼与服务端回落延迟（`return_to_base_delay_s`）；
- 每条表情支持可选 `transition`（单表情覆写混合速率与停留时长）、`viseme_chain`（专属说话口型序列）与 `source_reference`（原作分镜/立绘差分出处）；顶层支持声明式 `composites`（`mirror_eye_blend` / `forehead_shadow`）取代硬编码 `c14`/`c16`。

```bash
# 方式 A：生图前先用程序化表情方案联调运行时（诚实标注 asset_mode: procedural_plan）
python tools/demon_workflow.py compile-expression-plan --char my_oc

# 方式 B：用豆包/即梦/Gemini/GPT 按提示词生成任意网格（--grid 2x2 / 3x2 / 3x3 / 4x4 / single）或单张 `<expr_id>.png` 后正式编译
python tools/demon_workflow.py patch-expressions \
  --char my_oc \
  --stage0-dir ./work/my_oc/stage0_expressions \
  --plan ./work/my_oc/stage0_kit/expression_plan.json

# 方式 C：无 expression_plan.json 时，直接把任意自由命名的单张原画差分（如 polite_cold_smile.png）丢进目录即可编译
python tools/demon_workflow.py patch-expressions \
  --char my_oc \
  --stage0-dir ./work/my_oc/stage0_expressions
```

> **防外貌污染检查**：`create-persona` 会自动检测 `expression_plan.json` 的 `visual_features` 是否意外混入参考角色姓名或禁用视觉词（`reference_leakage_hits`）。

### 4. 自动发现可用音色、匹配并生成统一试听（严禁声优克隆）

```bash
# 探测本机已安装/可用的 Edge-TTS 与本地 VOICEVOX，排序推荐并生成前 3 个统一台词试听
python tools/demon_workflow.py match-voice --char my_oc --audition

# 离线/无语音服务时自动走静音兜底，不阻塞后续流程
python tools/demon_workflow.py match-voice --char my_oc --offline

# 手动切换指定候选音色并写入运行时 voice_config.json
python tools/demon_workflow.py match-voice --char my_oc --select edge_tts:zh-CN-XiaoyiNeural
```

> **安全边界**：系统强制 `cloning_allowed: false`，仅匹配公开标准 TTS 音色，**严禁**克隆真人或原作声优声音。

---

## 三、运行时联动与多阶段演出

1. **真实人设注入**：`runtime/server.py` 直接读取 `contrast`、`habits`、`flaws`、`user_relationship`、`emotional_speech_shifts`、`situational_reactions`、防虚构/防抄袭边界与当前角色真实可用的表情清单，并在 `idle_and_proactivity` 中驱动前端呼吸速度、头部摆动幅度、眨眼间隔与可选主动搭话。
2. **单轮多阶段演出（`beats`）与音频同步**：LLM 可在一轮回复中返回 1–3 段 `beats`（不同表情、语气与物理冲量）。服务端用纯 Python 解析真实 WAV/MP3 音频时长并按字数比例分配每段 `start_s / end_s / start_ratio / end_ratio`；前端在播放期间直接对齐 `audio.currentTime` 切换表情。
3. **打断即取消**：用户发新消息、切换角色或触发语音打断时，`stopCurrentSpeech()` 立即递增 `timelineRunId` 并清空待执行 `beats` 与口型包络，确保不会在打断后继续触发旧动作或旧口型。
4. **运行时语音切换接口**：`GET /api/brain/voices`、`POST /api/brain/voice_select`、`POST /api/brain/voice_audition`（离线 `--mock` 模式下自动跳过外网请求）。
