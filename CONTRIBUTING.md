# Contributing to DEMON-Workflow

感谢你关注 **DEMON-Workflow**（面向普通用户的 2.5D 角色生产开源工作流）。欢迎提交 Bug 修复、文档改进、新的通用拆层后处理规则与角色包校验增强。

## 贡献红线（必须遵守）

1. **严禁提交受版权保护的素材**：不得在 PR 中包含任何未获再分发授权的 Galgame 立绘、商业动漫素材、原始游戏解包文件或受版权保护的角色语音。
2. **严禁提交模型权重与密钥**：不得上传 `.safetensors` / `.ckpt` / `.bin` 权重文件或 `.env` / API Key / 个人本机绝对路径。
3. **示例素材与溯源规范**：新增或修改公开图像/示例资产必须 100% 拥有合法开源再分发权（如 CC0 / 原创 MIT），内置示例 `aria` 须能由 `tools/generate_open_sample_psd.py` 确定性重建并通过溯源校验（禁止直接替换为未授权图片并手工改写清单）：
   ```bash
   python -B tools/demon_workflow.py validate-pack examples/<your_pack> --require-public-safe
   python -B tools/audit_public_repo.py . --verify-provenance
   ```

## 本地验证清单（提交 PR 前运行）

```bash
pip install -r requirements.txt
python -B -m unittest discover -s tests -v
python -B tools/audit_public_repo.py . --verify-provenance
```

所有单元测试通过且安全/溯源扫描器 0 告警后即可提交 PR。
