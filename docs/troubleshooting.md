# 09 · 常见问题排查（Troubleshooting）

本清单全部基于真实多角色实测踩坑整理：

## Q1：导入 `Anime2.5DRig` 后出现黑色或白色不透明方块？
- **原因**：使用某些脚本以 3 通道 `RGB` 模式写入 PSD 时，`psd-tools` 会把 Alpha 存进 `USER_LAYER_MASK (-2)` 而非 `TRANSPARENCY_MASK (-1)`，而浏览器端 `ag-psd` 不渲染用户图层蒙版。
- **解决**：务必使用本仓库 `python tools/demon_workflow.py repair-psd ...` 重新导出，它会强制使用 **4 通道 `RGBA`** 写入标准透明通道 `-1`（自动化测试 `test_02` 已锁定该防回归检查）。

## Q2：`Anime2.5DRig` 提示「未分類のレイヤー」或「片側だけ見つかりました」？
- **原因 1**：直接拖入了开启 L/R 拆分的原始 See-through PSD（图层名带 `-l` / `-r` 后缀）。
- **原因 2**：角色单只眼睛被厚重刘海完全遮挡，或者左右眼像素粘连成一个连通块。
- **解决**：先运行 `repair-psd`（默认自动合并 `-l/-r` 成对图层并清理粘连噪点）；若角色设计确实只有一只眼可见，可在 `Anime2.5DRig` 中按 `E` 手动微调眼睛锚点。

## Q3：拆层后皇冠、发卡或手持法杖不见了？
- **原因**：See-through 基于固定 23 类动漫服饰/五官语义标签，超出词表的特殊头饰或大件武器容易被丢弃。
- **解决**：
  1. 运行 `repair-psd` 时传入 `--src <原图> --diag-dir ./diag --recover-headwear`：脚本会生成 `*_dropped_regions_diag.png`（品红色标出所有漏拆区域），并**自动找回脸部上方的皇冠/头饰**。
  2. 若缺失的是**手持武器/长法杖**（报告中标记为 `dropped_prop_or_accessory`），目前无法 100% 全自动补全背后手部与武器绑定，请按需在 PS/GIMP 从原图手动抠取 1 张道具层叠加，或接受 See-through 自动补全后的空手正面姿。

## Q4：全身立绘放进预览器显得太小？
- **解决**：`build-pack` 会自动检测 `footwear` 或头部高度占比 `<15%`，将其标记为 `framing.mode = "full_body"` 并计算合适的桌面半身看板缩放倍率（如 `×1.77`）；预览器右上角支持一键切换「视图：智能取景 / 全身原画」。

## Q5：运行 `validate-pack --require-public-safe` 报错 `redistributable=false`？
- **原因**：这是保护你的**版权安全门禁**。默认构建的私人角色包 `redistributable` 为 `false`，防止你不小心把未授权的 Galgame/动漫素材提交到公开 GitHub 仓库。
- **解决**：仅当你 **100% 拥有该素材的公开再分发权**（原创画作或 CC0/CC-BY 开源素材）时，才在 `build-pack` 中添加 `--redistributable --license "CC0-1.0"`。

## Q6：HuggingFace Space 提示 ZeroGPU 额度不足？
- **解决**：登录 HuggingFace 账号以获得更多额度，或改用已登录的 **ModelScope 创空间**（`https://www.modelscope.cn/studios/ljsabc/See-Through`）；有 NVIDIA >=16 GB 显卡时可直接切本地模式。
