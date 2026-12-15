# 01 · 项目介绍与适用边界

## DEMON-Workflow 是什么？

**DEMON-Workflow** 是一套面向普通二次元爱好者、独立开发者和桌宠作者的 **2.5D 角色生产工作流与自动化工具集**。它源自 Project Demon 的桌宠工程实践，目标是在**不需要专业原画拆层能力、不需要手工编写每角色硬编码坐标**的前提下，将单张 2D 立绘高效转化为可交互的 2.5D 桌面陪伴角色包。

## 真实能力与诚实边界（不夸大、不伪造自动化）

| 能力项 | 本工作流实际表现 |
|---|---|
| **单图自动拆层 + 遮挡补绘** | 由开源 `See-through` 完成（2–3 分钟产出 20+ 语义图层），替代约 **80%–85%** 的传统 PS 拆层与补绘工作 |
| **PSD 噪点清理 / 面部 Z 序修正 / 4通道透明兼容** | 由本仓库 `seethrough_psd_repair.py` 全自动完成（<2 秒） |
| **自动发丝物理 / 自动眨眼 / 视线追踪** | 由 `Anime2.5DRig`（纯浏览器本地）与本仓库 V2.5 WebGL2 `runtime/` 自动完成，替代约 **75%–85%** 的绑定工作 |
| **Stage 0 原画级专属表情与透明口型** | 由 `v2_pack_compiler.py` 导出 `512×512` 纯白底锚点，结合角色全网原画/表情包生成 2×2 表情表，再经 `v2_expression_patcher.py` 亚像素对齐解耦提取为上半脸覆盖层 + 无白边原画口型（详见 [Stage 0 指南](stage0-character-research-and-expressions.md)） |
| **跨角色零代码切换** | 通过 `Character Pack v1` 规范 + 自动锚点 + 半身/全身智能取景，实测在半身角色、全身角色、原创示例间无缝切换 |
| **仍需人工介入的边界** | ① **大型手持道具/武器**（如长法杖、剑）常被 See-through 忽略，需按诊断图决定是否手工抠出 1 张道具层；② **复杂非标准头饰**自动找回后若追求极致发丝穿插可进 PS/GIMP 微修边缘；③ **在线拆层登录**在无 NVIDIA 显卡的电脑上需用户自行在浏览器登录官方 ModelScope / HuggingFace 演示站完成上传与下载 |

## 仓库核心组成

- `tools/`：CLI 总入口（`demon_workflow.py`）、批量立绘预处理、PSD 自动化修复、V2.5 2K WebGL2 编译器（`v2_pack_compiler.py`）、Stage 0 表情对齐提取器（`v2_expression_patcher.py`）、角色包构建与 SHA-256 校验器、合规与溯源扫描器（`audit_public_repo.py`）以及 CC0 示例生成器。
- `schemas/`：统一角色包 JSON Schema 与公开媒体哈希清单（`public_media_manifest.json`）。
- `runtime/`：独立开源 V2.5 WebGL2 ArtMesh 零脱模 2.5D 运行时与 Python 服务端（`127.0.0.1` 本地运行，内置零联网 `--mock` 模式与 CC0 示例角色 `aria`）。
- `templates/`：角色专属表情（`expressions_rig.template.json`）、性格设定、VOICEVOX 语音与表情预设模板。
- `examples/open_mascot_aria/`：100% 原创 CC0/MIT 开源示例角色包（含 15 层标准 RGBA PSD）。
- `tests/`：端到端自动化单元测试套件。
