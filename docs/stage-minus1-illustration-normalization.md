# Stage −1：任意插画标准化（Illustration Normalization）

> **解决什么问题？**
> V2.5 流水线要求输入为干净纯白/透明底的正面立绘，但实际用户手头往往只有一张带复杂背景、歪头、眨眼、举手、手持道具或遮挡的插画。**Stage −1** 接入在 `prep-source` 与 `See-through` 拆层之间，负责「先分析、再提取身份、按最小改动路径分流」，把任意插画安全转换为可供自动拆层的正面基础立绘——同时让原本合格的标准立绘**零重画直接通过**。

---

## 一、三层参考资产与防漂移原则

Stage −1 在 `work/<char_id>/stage_minus1/` 中维护三类分工明确的参考资产：

| 层级 | 文件位置 | 职责 | 防漂移铁律 |
|---|---|---|---|
| **Tier 1 · 身份真值** | `refs/01_original.<ext>` | 原始插画（按原字节保留 + SHA-256） | 永远作为身份、画风、配色与左右非对称的唯一依据；**返修时禁止只拿上一轮生成图做唯一参考** |
| **Tier 2 · 结构真值** | `standardized/standard_master.png` 与 `standardized/<id>_seethrough_ready.png` | 归正后的正面基础立绘 | **See-through 拆层与 `repair-psd --src` 必须使用同一张 `*_seethrough_ready.png`**，严禁回填原始带背景插画 |
| **Tier 3 · 表情坐标** | `runtime/characters/<id>/stage0/face_anchor_512.png` | `compile-v2` 导出的 512×512 纯白正脸 | 仅用于 Stage 0 表情对齐与透明口型提取 |

> **白裙 / 浅发保护**：Stage −1 仅使用**从四边像素出发的连通泛洪（border flood fill）**估算背景与留白，**严禁全图按亮度抠白**，确保白色服装、眼白、浅色头发与抗锯齿轮廓不被误伤。

---

## 二、三种用户模式与五种最小改动分流路径

通过 `--mode` 控制策略：
- **`auto`（默认）**：结合确定性像素指标与可选视觉分析 JSON，自动选择最小改动路径。
- **`keep`（保留已有立绘）**：绝不触发任何生成式重绘；仅按需做 EXIF 归正、透明铺白与顶/左/右安全白边补齐。
- **`rebuild`（强制重建）**：强制走参考图引导的正面姿势重建。

| 路由 (`route`) | 触发条件 | 是否调用生图模型 |
|---|---|---|
| `pass_through` | 干净白底/透明底 + 安全边距 + 无明显姿态/遮挡问题 | 否（确定性导出） |
| `deterministic_pad` | 干净白底/透明底，仅头顶或左右边缘偏紧（或 `--mode keep`） | 否（仅补白边，不重画） |
| `local_inpaint` | 基本正面直立、干净背景，仅存在局部小范围道具/遮挡 | 是（局部清理提示词） |
| `reference_rebuild` | 复杂背景、明显歪头/侧脸、眨眼/闭眼、手臂/道具挡躯干，或 `--mode rebuild` | 是（参考图正面重建） |
| `blocked_needs_user` | 多人主体不明（`person_count > 1`）、纯背面（`back_only`）或面部信息严重不足 | 暂停（需裁切选人或加 `--accept-inferred-rebuild`） |

---

## 三、三条诚实执行通道（绝不混淆）

| 通道 (`--channel`) | 说明 |
|---|---|
| `deterministic` | 纯代码确定性处理（EXIF 归正 / 透明铺白 / 补白边 / 等比导出），零费用 |
| `api_adapter` | 可编程参考图编辑 API（显式传 `--backend api`，读取 `IMAGE_EDIT_API_KEY` / `OPENAI_API_KEY` 与 `IMAGE_EDIT_MODEL`） |
| `agent_assisted` | AI 编程助手（如 Antigravity）在会话内执行参考图编辑后，通过 `--resume --candidate` 导入并标记 |
| `web_manual_relay` | 默认零门槛网页接力：导出中英文提示词（豆包/即梦/Gemini 网页版/ChatGPT），生成后通过 `--resume --candidate` 导入 |

---

## 四、常用命令速查

```bash
# 1. 自动分析并生成标准稿（或导出中英文提示词包）
python tools/demon_workflow.py normalize-source \
  --src "./my_illustration.webp" --id my_char --mode auto

# 1B. 若已有 Agent/人工产出的结构化分析与身份 JSON，可一并传入（左右严格按画面左右记录）
python tools/demon_workflow.py normalize-source \
  --src "./my_illustration.webp" --id my_char --mode auto \
  --analysis-json "./analysis.json" --identity-json "./identity.json"

# 2. 已有标准正面立绘：强制跳过重绘，仅按需补安全白边
python tools/demon_workflow.py normalize-source \
  --src "./clean_portrait.png" --id my_char --mode keep

# 3. 外部网页 / Agent 生成候选图后回填验收（自动生成原图 vs 候选 vs 脸部放大对比图与 *_seethrough_ready.png）
python tools/demon_workflow.py normalize-source \
  --id my_char --resume --candidate "./returned.png" \
  --channel web_manual_relay --model-label "doubao"

# 4. 若局部不满意：基于 01_original 生成定向返修提示词（默认最多重试 2 次）
python tools/demon_workflow.py normalize-source \
  --id my_char --resume \
  --retry-reason "画面左侧发卡被镜像" --failed-regions "画面左侧发卡,右眼高光"

# 5. 锁定最终满意的候选版本
python tools/demon_workflow.py normalize-source --id my_char --lock-candidate round_01

# 6. （可选）可编程 API 模式（需在 .env 配置 IMAGE_EDIT_API_KEY 或 OPENAI_API_KEY）
python tools/demon_workflow.py normalize-source \
  --src "./my_illustration.webp" --id my_char --mode rebuild --backend api
```

### 接回旧版 V2.5 拆层与 `repair-psd` 接线规则
- 将 `work/<id>/stage_minus1/standardized/<id>_seethrough_ready.png` 上传至 See-through（或运行 `auto-layer --mode local`，现已自动兼容 `inference/scripts/inference_psd.py` 与旧版根目录 `inference_psd.py`，并支持含空格路径）。
- 执行 `repair-psd` 时，`--src` **必须**指向同一张 `<id>_seethrough_ready.png`（CLI 已内置安全守卫，禁止误传 `refs/01_original.*`；如确需强行覆盖请传 `--allow-raw-src`）。
- 若要完全回退旧流程，直接继续使用 `python tools/demon_workflow.py prep-source <image> --out-dir ...` 即可，旧命令与旧角色包 100% 保持兼容。
