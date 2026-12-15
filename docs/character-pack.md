# 07 · 统一角色包规范（Unified Character Pack v1）

## 核心设计目标

**更换桌宠角色不需要修改一行核心代码，只需导入另一个通过校验的 Character Pack 目录。**

完整 JSON Schema 见 [`schemas/character_pack_v1.schema.json`](../schemas/character_pack_v1.schema.json)。

## 目录结构

```text
<pack_dir>/
├── character.json                # 角色 ID、名称、授权、画布、智能取景、归一化锚点、图层列表
├── manifest.json                 # 逐文件字节数与 SHA-256 哈希清单
├── source/
│   ├── preview.png               # 透明合图预览
│   └── <name>.psd                # （可选）当指定 --include-psd 时附带标准 4 通道 RGBA PSD
├── layers/
│   ├── 00_back_hair.png
│   └── ...                       # 全部图层均为同画布尺寸 RGBA PNG，按自底向上 Z 序编号
├── expressions/
│   └── expressions.json          # 7 套参数化表情预设
├── animations/
│   └── rig_config.json           # 呼吸/眨眼/视线/物理配置 + 可选 Anime2.5DRig 导出快照
├── voice/
│   └── voice_config.json         # VOICEVOX / Web Speech 兜底 / 口型包络配置
└── personality/
    └── character_profile.json    # 性格设定、System Prompt 模板与摸头/戳一戳/久置互动台词
```

## 一键生成与校验

```bash
# 生成角色包
python tools/demon_workflow.py build-pack \
  --psd ./work/my_char_repaired.psd \
  --out-dir ./packs/my_char \
  --id my_char \
  --name-zh "示例角色" \
  --name-en "MyChar" \
  --profile-json ./my_profile.json \
  --voice-json ./my_voice.json

# 本地完整性与格式校验（检查 Schema、每层 RGBA 尺寸、逐文件 SHA-256）
python tools/demon_workflow.py validate-pack ./packs/my_char

# 公开分享前严格门禁（若 license.redistributable 为 false 将直接报错拦截）
python tools/demon_workflow.py validate-pack ./packs/my_char --require-public-safe
```

## 本地 V2.5 WebGL2 运行时热加载预览

```bash
python tools/demon_workflow.py preview examples/open_mascot_aria --open-browser
```

![V2.5 WebGL2 运行时预览开源示例 Aria](images/aria_runtime_live.png)

> 任何符合 V2.5 规范的角色目录（放于 `runtime/characters/<id>/`）或附带 `source/*.psd` 的 v1 角色包均可通过 `serve` / `preview` 直接热加载，无需改动 `runtime/v2_engine.js` 的任何核心代码。
