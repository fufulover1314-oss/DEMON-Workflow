# 08 · 性格设定与 VOICEVOX 语音配置

在 Character Pack v1 中，**外观图层**与**灵魂（性格 + 语音）**完全解耦，修改性格或换音色无需重新拆层或绑定。

## 一、配置角色性格（`personality/character_profile.json`）

可以直接复制 [`templates/character_profile.template.json`](../templates/character_profile.template.json) 修改：

- `personality.archetype` / `traits` / `speech_style`：定义角色语气、口癖与禁区。
- `personality.system_prompt_template`：对接 DeepSeek / OpenAI / 本地 Ollama 等大模型时的标准系统提示词模板，约定返回情绪标签（`normal / happy / surprised / sleepy / smug / wink / shy`）。
- `interaction_reactions`：定义 `head_pat`（摸头）、`poke`（戳一戳）、`idle_long`（久置）触发的默认表情与示例台词。

## 二、配置本地语音引擎（`voice/voice_config.json`）

可以直接复制 [`templates/voice_config.template.json`](../templates/voice_config.template.json) 修改：

1. **主引擎推荐：VOICEVOX（本地 `http://127.0.0.1:50021`）**
   - 下载并启动 [VOICEVOX](https://voicevox.hiroshiba.jp/)。
   - 通过 `GET http://127.0.0.1:50021/speakers` 查看所有可用 `speaker_id`。
   - 调整 `speed_scale`（语速，如慢热角色可设为 `0.92`，活泼角色 `1.05`）、`pitch_scale`（音高）、`intonation_scale`（语调起伏）。
   - **重要署名合规**：在 `credit_required` 中写明官方要求的署名字符串（如 `VOICEVOX:冥鳴ひまり`、`VOICEVOX:ずんだもん`），公开演示视频或网页时必须按 VOICEVOX 官网条款署名。
2. **零安装兜底：Web Speech API**
   - 当本机未启动 VOICEVOX 时，兼容运行时可自动回退到浏览器自带的 `web_speech_fallback`（`zh-CN`）。
3. **口型同步（`lip_sync`）**
   - 推荐使用 `audio_rms_envelope` 实时音频能量包络驱动 `mouth` 图层平滑张合。

## 三、修改配置后刷新 SHA-256

直接修改角色包内的 JSON 后，重新运行一次 `build-pack`（或在修改前先准备好 `--profile-json` 与 `--voice-json`）即可自动刷新 `manifest.json` 的全部 SHA-256，确保通过 `validate-pack`。
