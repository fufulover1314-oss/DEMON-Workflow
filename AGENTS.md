# AGENTS.md — DEMON-Workflow V3.0 AI 协作操作手册

> 本文件供 **任何 AI 编程助手（Antigravity / Codex / Claude Code / Cursor 等）** 在全新独立会话中打开本仓库时直接遵循。当用户提供一张动漫或 Galgame 角色立绘要求制作 2.5D 桌宠角色时，必须严格按本手册执行，**严禁偷懒降级**。

---

## 一、7 条不可妥协的架构铁律（详见 `docs/architectural-baseline-protocol.md`）

1. **严禁降级为 Canvas2D 刚体旋转引擎**：必须使用 `runtime/` 下的 **WebGL2 ArtMesh + 统一运动学层级**（`webgl_mesh.js` + `v2_engine.js`），严禁重写成简单 2D 图片平移/旋转预览器。
2. **面部五官零脱模**：所有面部部件、上半脸原画覆盖层、眨眼帘幕与透明口型必须先合成至同一张离屏 `faceCanvas`，再上传至单一 `faceMesh`。
3. **发丝与耳饰「根固梢柔」**：发根与耳垂顶部 `100%` 焊死在头部坐标系，仅发梢与吊坠施加级联弹簧物理。
4. **半身 2K 清晰度基线**：逻辑画布 `1280×1620`，人脸高度 `>= 240px`（推荐 `300–420px`）；本地配齐 `realesrgan-ncnn-vulkan`（`REALESRGAN_EXE` 或 `tools_bin/realesrgan/`）时自动启用 4x 去白边超分。
5. **严禁使用粗糙矢量 Emoji 敷衍微表情与口型**：禁止在 2K 精绘脸上贴蓝色卡通水滴汗珠 `💧` 或粗糙几何椭圆嘴；必须使用 Stage 0 原画表情表提取的**上半脸覆盖层 + 无白边原画透明口型**。
6. **保留完整光影与角色独立配置**：每个角色拥有独立的 `character_profile.json`、`voice_config.json`、`expressions_rig.json` 与 `assets/rig_manifest.json`，零硬编码切换。
7. **强制前置 Stage 0 全网角色挖掘**：拿到立绘后**先调研、再建角**，绝不把上一角色的固定表情模板硬套到新角色身上。

---

## 二、标准端到端建角 SOP（单张立绘 → V2.5 2.5D 交互角色）

假设用户提供了立绘 `<src_image>`，规划英文 ID `<char_id>`（小写字母/数字/下划线，如 `heroine_a`）：

### Stage −1：任意插画标准化（若输入非干净正面立绘，优先执行）
- 当用户提供的是带复杂背景、歪头、侧脸、眨眼/闭眼、举手或道具遮挡的插画时，先运行 `python tools/demon_workflow.py normalize-source --src "<src_image>" --id "<char_id>" --mode auto`（详见 `docs/stage-minus1-illustration-normalization.md`）。
- 视觉分析与 `identity.json` 必须严格使用**画面左右**（观察者视角），区分画面证据、允许调整项、不可见推断与配件清单；若缺少视觉能力则未知填 `unknown`，严禁编造。
- 始终以 `refs/01_original.<ext>` 作为 Tier 1 身份真值；返修时禁止只把上一轮生成图作为唯一参考。对白裙/浅发严禁全图按亮度抠白。
- 若使用会话内图像编辑，导入候选时必须显式标注 `--channel agent_assisted --model-label "<模型>"`；网页接力标注 `--channel web_manual_relay`。
- 下游 See-through 与 `repair-psd --src` **必须**使用 `standardized/<char_id>_seethrough_ready.png`，严禁回填带场景的 `01_original.*`。合格标准立绘可使用 `--mode keep` 跳过重绘，或直接跳过 Stage −1 进入 Stage 0 + Step 1。

### Stage 0：角色情报、原创人格塑造与解耦专属表情规划（强制前置 · V3 四模式）
- 详见 `docs/stage0-v3-persona-and-expressions.md` 与 `docs/stage0-character-research-and-expressions.md`。支持 `canon`（原作还原）、`reference`（参考角色引导原创）、`assisted`（关键词辅助原创）、`autonomous`（仅插画自主原创）四种模式（`--mode auto` 自动判断，允许覆盖）。
- **原创与参考边界**：对原创角色**严禁虚构**官方原作、发行年份、制作公司或声优；明确区分来源 A `user_facts`（最高优先级）、来源 B `reference_inspirations`（先联网调研 9 维度抽象特质，**严禁**继承姓名/职业/服装/剧情/台词库/声优克隆）与来源 C `visual_inspirations`（仅作灵感，不作事实）。表情生图提示词严禁混入参考角色姓名或外貌特征。
- **低成本预览与按需增量重建**：在生成整套表情图前，先用 `create-persona` 生成 `character_profile.json`、`expression_plan.json` 与 `STAGE0_PREVIEW.md`，并用 `match-voice --audition` 匹配公开音色（严禁克隆）。修改性格/声音/表情方案只更新对应 JSON，严禁重跑 See-through 或覆盖 `assets/`。
- **解耦表情 ID**：支持任意语义化 snake_case ID 与 4–24 套表情（不再强绑 `c01–c16`），生图前可用 `compile-expression-plan` 预览，生图后用 `patch-expressions --plan ...` 编译；同时 100% 兼容 V2.5 旧包。
1. **动漫角色**：联网搜索目标角色的官方设定、原作动画原画帧与高人气二创表情包（详见 `docs/stage0-character-research-and-expressions.md`）；**Galgame 角色**：优先直接解析游戏剧本与代表性人物台词深剖性格，并用游戏原画差分立绘直接提供表情参考。
2. 总结该角色的**原作视觉语法**（例如：是否禁用卡通汗滴、惯用斜线红晕还是柔粉渐变、额头压迫阴影风格、招牌嘴型）。
3. 精选 **10–16 套最贴合该角色灵魂的互动表情**（日常淡然、招牌得意、委屈泪目、大哭/惊恐、呆滞、惊讶、兴奋星星眼、开心大笑、死鱼眼、鼓腮、眨眼彩蛋、犯困、闭眼享受、温柔笑、冷酷认真等）。
4. 编写深度角色档案 `./work/<char_id>/character_profile.json`（参考 `templates/character_profile.template.json`，包含原作出处、世界观、重要羁绊/伙伴、经典名场面梗、喜好/厌恶、不可 OOC 底线、口癖与摸头/戳一戳示例台词；私有版权角色务必保持 `"redistributable": false`）。若使用 `gen-stage0-kit --auto-deepseek`，程序会自动将其绑定到 `runtime/characters/<char_id>/character_profile.json`；也可随时执行 `python tools/demon_workflow.py install-profile --char "<char_id>"` 一键绑定。

### Step 1：立绘体检与纯白底归正
```bash
python tools/demon_workflow.py prep-source "<src_image>" --out-dir "./work/<char_id>/prep"
```
输出文件固定为 `./work/<char_id>/prep/<原文件名>_seethrough_ready.png`（请务必核对真实输出文件名，切勿写错）。

### Step 2：See-through 自动拆层与遮挡补绘
- 若本机有 NVIDIA CUDA 显卡（≥16GB）：执行 `python tools/demon_workflow.py auto-layer --src ... --out-dir ./work/<char_id>/seethrough --mode local --seethrough-dir <路径>`。
- 若无 NVIDIA 显卡（Intel Arc / AMD / 核显 / Mac）：执行 `auto-layer --mode online-guide` 引导用户在浏览器登录 ModelScope / HuggingFace 官方演示站上传 `*_seethrough_ready.png`（勾选 L/R 拆分），下载原始 `.psd` 至 `./work/<char_id>/raw.psd`。
- **隐私红线**：未经用户明确授权，不得代用户把受版权或隐私保护的图片上传至任何公开在线服务。

### Step 3：确定性 PSD 修复
```bash
python tools/demon_workflow.py repair-psd \
  --psd "./work/<char_id>/raw.psd" \
  --src "./work/<char_id>/prep/<原文件名>_seethrough_ready.png" \
  --out "./work/<char_id>/repaired.psd" \
  --recover-headwear
```
检查控制台诊断输出（若 `--src` 路径不存在脚本会主动报错）。可选将 `repaired.psd` 拖入本地浏览器端 `https://852wa.github.io/Anime2.5DRig/` 复核部件与发丝物理。

### Step 4：编译 V2.5 2K WebGL2 骨架 + 自动导出 Stage 0 纯白底正脸锚点
```bash
python tools/demon_workflow.py compile-v2 \
  --psd "./work/<char_id>/repaired.psd" \
  --out-dir "./runtime/characters/<char_id>" \
  --id "<char_id>" \
  --name-zh "<中文名>" \
  --name-en "<英文名>" \
  --profile-json "./work/<char_id>/character_profile.json" \
  --theme moonlight
```
- `--theme` 可选 `moonlight`（冷月星辉）、`gothic`（哥特绯红）、`daylight`（清透日间）。
- 编译完成后会自动生成纯白底 `512×512` 正脸锚点：`./runtime/characters/<char_id>/stage0/face_anchor_512.png`，并在 `assets/rig_manifest.json` 写入精确的 `stage0_anchor_box`。

### Step 5：基于锚点生成原画级表情图（反模板化 · 任意网格或自由单张）& 亚像素解耦编译（灵魂所在）
1. **严禁机械套用固定 `C02–C13` 情绪槽位凑数**！优先用 `create-persona --expr-count auto --grid <2x2|3x2|3x3|single>` 按角色真实情绪分布、`expression_style_map`（如生气是鼓腮/沉默/冷笑还是异常礼貌）与 `omitted_emotions` 生成解耦的 `expression_plan.json`（1–40 套，宁缺毋滥）。若本机/会话具备内置生图能力，以 `runtime/characters/<char_id>/stage0/face_anchor_512.png` 为严格一致性参考图生成对应原画表情表或单张图。
   - **额度耗尽或无内置生图时的标准接力策略（严禁降级为 Emoji！）**：立即运行 `python tools/demon_workflow.py gen-stage0-kit --char "<char_id>" --name-zh "<中文名>" --name-en "<英文名>" --source-work "<作品名>" --expr-count auto`（如有 `DEEPSEEK_API_KEY` 可加 `--auto-deepseek`），直接把生成的**豆包/即梦中文提示词**或**Gemini 网页版/ChatGPT 英文提示词**与 `face_anchor_512.png` 交给用户，用户用网页端生好宫格（`batch1_raw.jpg/.webp/.png`）或自由命名单张图（如 `polite_cold_smile.png`，也兼容旧版 `c02..c13`）放回 `./work/<char_id>/stage0_expressions/` 即可无缝继续！
   - **强制提示词约束**：纯白 `#FFFFFF` 背景；无网格分割线、无文字、无水印、无卡通 Emoji 蓝汗滴；必须保持与参考锚点**完全一致的头位、头型、发丝、耳朵、耳饰、衣领与原画线稿风格**，仅变化眉、眼、嘴、腮红、泪光或额头阴影。
   - 必须**目视检查**每张生成图无崩坏、无错位、无纯白空格后再进入下一步。
2. 执行亚像素对齐、上半脸与透明口型解耦编译（原生兼容 `.png/.jpg/.webp`、任意 `cols×rows` 网格、免规划自由命名单张与旧版 `c02..c13` 覆盖模式，自动免疫角落水印与内部分割线，支持锁文件全量回滚，自动写入 `expressions_rig.json` 与更新 `rig_manifest.json`）：
```bash
python tools/demon_workflow.py patch-expressions \
  --char "<char_id>" \
  --stage0-dir "./work/<char_id>/stage0_expressions"
```
3. 根据 Stage 0 挖掘的角色专属台词与名称，润色 `runtime/characters/<char_id>/expressions_rig.json` 中各表情的 `label` / `desc`（确保 `character_id` 与目录名一致），让 AI 大脑更精准地自主挑表情。

### Step 6：启动 V2.5 独立运行时并实机验收
```bash
# 无密钥零联网离线验收（默认静音防外网请求）
python tools/demon_workflow.py serve --port 8766 --char "<char_id>" --mock --open-browser

# 已在 .env 配置 DEEPSEEK_API_KEY 或 OPENAI_API_KEY 时开启真实 AI 对话与语音
python tools/demon_workflow.py serve --port 8766 --char "<char_id>" --open-browser
```
在浏览器中逐项确认：
- **0 Console 报错 / 0 WebGL 报错 / 0 HTTP 404**；
- 鼠标移动时转头、视线、3 级发丝与耳饰物理自然且**零脱模**；
- 点击全部专属表情按钮过渡顺滑、无下颌色差接缝；睁眼表情正反向眨眼（`0 → 0.5 → 1 → 0`）无双道眼线与肤色横带（若提供 `eye_rig` 需同步验证锁头视线追踪与原画闭眼笑不被覆绘），切换表情及多段演出不强制插播眨眼；
- 说话测试时嘴部停顿收口干净、句尾轻抬头（不逐音节晃头）、**零双嘴重影**，按住头顶揉头发可触发闭眼享受；
- 若配置了独立 `ahoge` 呆毛或可开关 `extras`（光环/墨镜/场景），验证发根锁死、配件默认关闭、透明背景切换正常且旧角色（如 `aria`）无回归；
- 「清记忆」可同步重置对话历史、笔记与羁绊值。

---

## 三、开源合规与安全自检命令（提交或分享前必跑）

1. 私人实验角色（放于 `runtime/characters/<char_id>/` 与 `work/`，仅官方内置 `aria` 与 `shio` 受跟踪）**严禁提交至公开 Git 仓库**；`.env` 与 `runtime/data/` 严禁提交。
2. 改动仓库代码或准备公开推送前，必须全部通过：
```bash
python -B -m unittest discover -s tests -v
python -B tools/audit_public_repo.py . --verify-provenance --check-lf
```
