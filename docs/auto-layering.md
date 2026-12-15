# 05 · 自动拆层与 PSD 自动化修复

## 一、使用 See-through 自动拆层

### 方式 A：在线演示站（非 NVIDIA 显卡首选）

1. 运行引导命令自动准备好纯白底输入图：
   ```bash
   python tools/demon_workflow.py auto-layer --src ./my_char.png --out-dir ./work/st --mode online-guide
   ```
2. 登录 **ModelScope 创空间**（`https://www.modelscope.cn/studios/ljsabc/See-Through`）或 **HuggingFace Space**（`https://huggingface.co/spaces/24yearsold/see-through-demo`）。
3. 上传 `./work/st/prepared_inputs/` 中的纯白底 PNG，勾选 **L/R split（左右拆分）**，点击运行等待约 2–3 分钟，下载生成的 `.psd`。

### 方式 B：本地 NVIDIA CUDA 推理

如果你已安装官方 [shitagaki-lab/see-through](https://github.com/shitagaki-lab/see-through) 并具备 >=16 GB VRAM：

```bash
python tools/demon_workflow.py auto-layer \
  --src ./work/prepped/my_char_seethrough_ready.png \
  --out-dir ./work/st_out \
  --mode local \
  --seethrough-dir /path/to/see-through \
  --resolution 1280
```

## 二、为什么必须执行 `repair-psd`？

在多角色实测中，我们发现 See-through 的原始 PSD 存在 4 类高频共性问题：

1. **面部图层 Z 序倒挂**：常见 `eyebrow` 跑到 `face` 下面、`eyelash` 跑到 `irides` 下面、或 `irides` 盖过 `front hair` 导致眼球浮在刘海上。
2. **`-l/-r` 后缀与 `Anime2.5DRig` 命名冲突**：开启 L/R 拆分后生成的 `eyewhite-l/r`、`irides-l/r`、`eyelash-l/r`、`eyebrow-l/r` 等 12 个图层会被 `Anime2.5DRig` 标为未分类（它需要合并后的单数名再按连通域自动拆分左右眼）。
3. **非标准头饰 / 武器丢失**：复杂皇冠、蝠翼头饰或长法杖超出 See-through 23 类标签时会被忽略。
4. **普通脚本写 PSD 极易踩坑 `USER_LAYER_MASK (-2)`**：如果使用 `psd-tools` 的 `RGB` 3 通道模式重建 PSD，浏览器 `ag-psd` 会把所有图层渲染成不透明黑框/白框。

## 三、运行确定性修复器（< 2 秒）

```bash
python tools/demon_workflow.py repair-psd \
  --psd ./raw_seethrough.psd \
  --src ./work/prepped/my_char_seethrough_ready.png \
  --out ./work/my_char_repaired.psd \
  --recover-headwear \
  --diag-dir ./work/diag
```

`repair-psd` 会自动完成：
- 清理 `<40px` 浮空噪点岛（同时保护鼻、嘴等小五官主区域）。
- **混合深度排序**：身体、服装、后发与面部后方发影严格保留 See-through 原始深度序（避免不同服装裙/斗篷前后穿帮），仅对面表子栈（`face → nose → mouth → eyewhite → irides → eyelash → eyebrow → front hair`）执行解剖学顺序。
- 自动合并 `-l/-r` 成对图层为单数名。
- 对比原图与透明合图输出 `*_dropped_regions_diag.png`（品红色高亮漏拆区域）；开启 `--recover-headwear` 时自动找回面部上方的缺失头饰。
- 强制以 **4 通道 RGBA (`TRANSPARENCY_MASK -1`)** 写出 PSD，确保 `Anime2.5DRig` 与 Photoshop 100% 透明兼容。
