"""
DEMON-Workflow V2.5 · Universal Stage-0 Prompt Kit Generator
============================================================
Eliminates vendor lock-in and image-quota bottlenecks so ANY user can complete Stage 0 using:
  - Domestic China stack (no VPN required): DeepSeek (Web or API) + Doubao / Jimeng + ModelScope
  - Global web-only stack: Gemini Web (Task / Nano Banana) or ChatGPT + HuggingFace / ModelScope
  - Agentic IDE stack: Antigravity / Codex / Claude Code / Cursor

Outputs copy-paste-ready Markdown prompt packs into `<out_dir>`:
  1. `01_DEEPSEEK_CHARACTER_RESEARCH_PROMPT.md` (character dossier + 12-16 iconic expression planner)
  2. `02_DOUBAO_IMAGE_PROMPTS_ZH.md` (Chinese reference-image prompts tuned for 豆包 / 即梦, both 2x2 & single-image!)
  3. `03_GEMINI_GPT_IMAGE_PROMPTS_EN.md` (English reference-image prompts tuned for Gemini Web / Nano Banana / ChatGPT)
  4. Optional `--auto-deepseek`: calls user's DeepSeek API directly (if DEEPSEEK_API_KEY is configured in .env)
     to auto-draft tailored `character_profile.json` and character-specific expression prompts!
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv_if_present() -> None:
    for cand in (REPO_ROOT / ".env", REPO_ROOT / "runtime" / ".env"):
        if not cand.is_file():
            continue
        for raw in cand.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


def _clean_key(val: str | None) -> str:
    s = (val or "").strip()
    if not s or (s.startswith("your_") and s.endswith("_here")):
        return ""
    return s


def call_deepseek_stage0_research(
    char_id: str,
    name_zh: str,
    name_en: str,
    source_work: str,
    *,
    api_key: str,
    base_url: str = "https://api.deepseek.com/v1",
    model: str = "deepseek-chat",
) -> dict:
    """Call DeepSeek (or compatible) chat completions to generate tailored Stage-0 dossier & 12 expression specs."""
    sys_prompt = (
        "你是资深二次元角色设定与 Live2D/2.5D 表情总监。请严格输出纯 JSON（严禁 Markdown 代码块或多余文字），"
        "为目标角色生成深度人设档案与 12 套最符合原作灵魂的标志性表情（C02-C13，严禁蓝色卡通水滴汗珠 Emoji）。"
    )
    user_prompt = f"""目标角色：{name_zh}（{name_en}，ID: {char_id}），原作出处：{source_work or '原创/待补充'}。
请返回严格 JSON：
{{
  "character_profile": {{
    "schema_version": "2.0.0",
    "character_id": "{char_id}",
    "display_name": {{"zh": "{name_zh}", "en": "{name_en}"}},
    "redistributable": false,
    "copyright_notice": "仅供个人本地体验使用；若未取得原作再分发授权，请勿上传至公开仓库。",
    "lore_and_relationships": {{
      "source_work": "{source_work or name_zh}",
      "worldview": "一句话概括所属世界观与身份背景",
      "former_party": "重要过往羁绊或师承",
      "current_party": "当前重要伙伴或宿敌",
      "signature_gags": ["经典名场面/梗1", "经典名场面/梗2", "经典名场面/梗3"]
    }},
    "personality": {{
      "archetype": "一句话核心人设定位",
      "traits": ["性格特征1", "性格特征2", "性格特征3", "性格特征4"],
      "likes": ["明确喜欢的事物1", "明确喜欢的事物2"],
      "dislikes": ["明确讨厌或回避的事物1", "明确讨厌的事物2"],
      "boundaries": ["绝不能 OOC 的底线1", "绝不能 OOC 的底线2"],
      "speech_style": {{
        "tone": "英文语气关键词",
        "avg_sentence_length": "short_to_medium",
        "address_user_as": "对用户的称呼（如 伙伴/你/契约者）",
        "verbal_habits": ["标志性口癖1", "标志性口癖2", "标志性口癖3"]
      }},
      "system_prompt_template": "给桌宠 AI 大脑的角色扮演提示词（2-3句，严禁括号动作描写）"
    }},
    "interaction_reactions": {{
      "head_pat": {{"emotion": "shy", "sample_lines": ["被摸头时的典型反应台词1", "台词2"]}},
      "poke": {{"emotion": "angry", "sample_lines": ["被戳时的典型反应台词1", "台词2"]}},
      "idle_long": {{"emotion": "sleepy", "sample_lines": ["久未互动时的典型台词1", "台词2"]}}
    }}
  }},
  "expressions": [
    {{"id": "c02", "label": "4字中文名", "zh_prompt": "给豆包/即梦的精准面部五官表情中文描述（仅改眉眼嘴与腮红/泪光/阴影）", "en_prompt": "Concise English anime facial expression description for Gemini/GPT"}},
    ...共 12 项，覆盖 c02 到 c13（得意/委屈/大哭/呆滞/惊恐/惊讶/兴奋星星眼/开心大笑/死鱼眼/鼓腮/眨眼wink/犯困）
  ]
}}"""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.7,
        "max_tokens": 2200,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "DEMON-Workflow-Stage0/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=40) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    raw = str(body["choices"][0]["message"]["content"]).strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", raw, flags=re.S).strip()
    return json.loads(raw)


DEFAULT_12_EXPRS = [
    ("c02", "得意猫嘴", "半眯自信眼神，微扬放松细眉，招牌可爱小猫嘴（ω / w），双颊淡粉细斜线红晕", "Smug half-lidded eyes, relaxed eyebrows, cute small cat mouth (ω), soft diagonal pink blush strokes on cheeks"),
    ("c03", "委屈泪目", "内挑八字委屈细眉，睁大晶莹含泪双眸（下睫毛边缘有细碎泪光），微颤下弯小撇嘴，鼻梁双颊浅粉", "Delicately upturned worried eyebrows, wide glistening watery eyes with tears pooling on lower lashes, tiny quivering sad pout mouth, soft warm cheek blush"),
    ("c04", "夸张大哭", "紧蹙八字眉，双眼紧闭呈 >< 哭眼并流下清透泪痕，张大哭喊嘴型（露出牙齿与舌头），额头上方柔和暗灰纵向阴影", "Steeply pinched eyebrows, tightly squeezed shut >< crying eyes with translucent tears streaming down cheeks, wide open crying mouth, vertical dark slate forehead gloom shadow"),
    ("c05", "豆豆眼呆滞", "极淡细眉，原作经典极简实心黑豆豆眼（•  •，无瞳孔高光细节），极简短横平静嘴，呆滞放空神态", "Minimalist faint eyebrows, iconic deadpan solid dark oval dot-eyes (• •, no iris detail), tiny short flat horizontal mouth line, blank stunned face"),
    ("c06", "惊恐石化", "高挑僵硬细眉，睁大眼白配极小收缩针尖瞳孔，发颤波浪惊恐小嘴，额头至眉骨覆盖冷青灰纵向压迫阴影", "High tense eyebrows, wide sclera with tiny contracted pinpoint pupils, stiff wavy quivering shocked mouth, dramatic vertical slate-indigo dread shadow across upper forehead"),
    ("c07", "惊讶「欸？」", "高扬圆弧细眉，睁大明亮清澈双眸，精致小巧垂直椭圆 o 惊讶张口", "High arched eyebrows, wide startled bright eyes with crisp catchlights, small neat vertical oval 'o' surprised mouth"),
    ("c08", "闪亮星星眼", "欣喜上扬细眉，睁大明亮双眼且双瞳内部闪烁精致四角白色星芒高光，开心温和微笑张口，柔和粉颊", "Eager raised eyebrows, wide bright eyes sparkling with crisp glowing 4-point white anime star catchlights inside both irises, joyful open anime smile, warm rosy blush"),
    ("c09", "开心大笑", "舒展开心弯眉，双眼闭起呈温柔上扬弯月笑眼（◠ ◠）配精细睫毛，灿烂开心张口笑容，温暖弥散粉颊", "Relaxed happy eyebrows, smoothly closed upturned joyful crescent laugh eyes (◠ ◠) with delicate eyelashes, radiant joyful open anime smile, warm diffuse pink blush"),
    ("c10", "嫌弃死鱼眼", "平直压低细眉，平顶重眼皮半遮瞳孔的无语死鱼眼（ジト目），极简冷淡小短横嘴，面无表情", "Flat low horizontal eyebrows, heavy flat-top half-lidded unimpressed deadpan stare (jitome), tiny flat indifferent dash mouth"),
    ("c11", "别扭鼓腮", "微蹙别扭眉，半眯眼向左侧斜瞥，精致可爱微鼓双腮小撇嘴，双颊浅粉红晕", "Slightly furrowed petulant eyebrows, half-lidded sideways glance, cute subtle puffed-cheek contour with tiny pinched downturned pout mouth, soft pink blush"),
    ("c12", "俏皮轻眨", "一侧眉放松另一侧微挑，左眼俏皮闭合呈利落 Wink 弧线，右眼半眯含笑闪烁，俏皮微翘浅笑嘴型，柔和红晕", "Left eye playfully winked shut in a sleek curved anime wink, right eye sparkling half-lidded glance, cute mischievous upturned smile mouth, soft rosy cheek blush (no hands)"),
    ("c13", "犯困嗜睡", "下垂无神睡眉，沉重不对称半眯睡眼与淡淡倦意眼影，微张轻叹/打哈欠小嘴", "Droopy uneven sleepy eyebrows, heavy-lidded barely-open unfocused drowsy eyes with faint tired shading, small slack softly parted yawning mouth"),
]


TEMPLATE_PLACEHOLDER_MARKERS = (
    "在这里填写角色定位",
    "你的角色中文名",
    "性格特征一",
    "my_character_id",
)


def is_template_profile(profile: dict | None) -> bool:
    """Return True if a profile dict is empty or still holds unedited template placeholders."""
    if not isinstance(profile, dict) or not profile:
        return True
    blob = json.dumps(profile, ensure_ascii=False)
    return any(m in blob for m in TEMPLATE_PLACEHOLDER_MARKERS)


def install_character_profile(
    profile_src: Path,
    char_id: str,
    *,
    runtime_chars_dir: Path | None = None,
    create_dir: bool = False,
    backup: bool = True,
    only_if_missing_or_template: bool = False,
) -> dict:
    """
    Validate, normalize to LF, and atomically bind a Stage-0 `character_profile.json`
    into `runtime/characters/<char_id>/character_profile.json`.
    """
    cid = (char_id or "").strip().lower()
    if not cid:
        raise ValueError("char_id must be non-empty")
    if not profile_src.is_file():
        raise FileNotFoundError(f"Profile JSON not found: {profile_src}")

    raw_text = profile_src.read_text(encoding="utf-8")
    obj = json.loads(raw_text)
    if not isinstance(obj, dict):
        raise ValueError(f"Profile JSON must be an object: {profile_src}")

    if not obj.get("character_id"):
        obj["character_id"] = cid

    rt_root = Path(runtime_chars_dir) if runtime_chars_dir is not None else (REPO_ROOT / "runtime" / "characters")
    target_dir = rt_root / cid
    if not target_dir.is_dir():
        if create_dir:
            target_dir.mkdir(parents=True, exist_ok=True)
        else:
            return {
                "installed": False,
                "reason": "runtime_character_dir_not_found",
                "target": str(target_dir / "character_profile.json"),
            }

    target = target_dir / "character_profile.json"
    if target.is_file() and only_if_missing_or_template:
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except Exception:
            existing = None
        if not is_template_profile(existing):
            return {
                "installed": False,
                "reason": "existing_custom_profile_preserved",
                "target": str(target),
            }

    normalized = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    if target.is_file():
        old_txt = target.read_text(encoding="utf-8").replace("\r\n", "\n")
        if old_txt == normalized:
            return {
                "installed": True,
                "unchanged": True,
                "target": str(target),
                "source": str(profile_src),
            }
        if backup:
            try:
                old_obj = json.loads(old_txt)
            except Exception:
                old_obj = None
            if not is_template_profile(old_obj):
                bak = target.with_suffix(".json.bak")
                bak.write_text(old_txt, encoding="utf-8", newline="\n")

    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(normalized, encoding="utf-8", newline="\n")
    tmp.replace(target)
    return {
        "installed": True,
        "unchanged": False,
        "target": str(target),
        "source": str(profile_src),
        "character_id": obj.get("character_id", cid),
    }


def render_image_prompt_files(
    char_id: str,
    name_zh: str,
    name_en: str,
    out_dir: Path,
    *,
    anchor_display: str,
    batches: list[tuple[str, list[tuple[str, str, str, str]], str]],
    expr_items: list[tuple[str, str, str, str]],
    plan_hint: str = "",
) -> tuple[Path, Path]:
    """Write copy-paste Doubao/Jimeng (ZH) and Gemini/ChatGPT (EN) 2x2 + single-image prompt packs."""
    plan_flag = f" --plan {plan_hint}" if plan_hint else ""
    sample_id = expr_items[0][0] if expr_items else "expr_01"
    last_id = expr_items[-1][0] if expr_items else "expr_12"
    n_expr = len(expr_items)
    n_batches = len(batches)

    zh_lines = [
        f"# Step 2A：国内零翻墙生图提示词 — 豆包（Doubao）/ 即梦（Jimeng）专用（角色：{name_zh}）",
        "",
        "> **零翻墙推荐用法**：",
        f"> 1. 打开 **豆包网页版/App** 或 **即梦 AI**，选择「图片生成 / 参考图编辑」，上传本机生成的纯白底正脸锚点图：`{anchor_display}`。",
        f"> 2. 画幅选择 **`1:1`（正方形）**，优先尝试下方 **【四宫格高效版】**（共 {n_batches} 批、覆盖 {n_expr} 套角色专属表情）；如果四宫格头型不够稳定，直接改用下方 **【单张高稳版】** 一张一张生成并命名为 `{sample_id}.png` 等——对齐脚本**同时支持四宫格与单张语义 ID 模式，支持 `.png / .jpg / .webp`，自动免疫角落水印与微弱网格线**！",
        f"> 3. 将下载的图片放入目录：`./work/{char_id}/stage0_expressions/`，再运行一条命令自动对齐编译：",
        "> ```bash",
        f"> python tools/demon_workflow.py patch-expressions --char {char_id} --stage0-dir ./work/{char_id}/stage0_expressions{plan_flag}",
        "> ```",
        "",
        "---",
        "",
        f"## 方式一：2×2 四宫格高效版（保存为 `batch1_raw.png` ~ `batch{max(1, n_batches)}_raw.png`，亦支持 `.jpg` / `.webp`）",
        "",
    ]
    for bname, slots, title in batches:
        pos_names = ["左上格", "右上格", "左下格", "右下格"]
        zh_lines.append(f"### {title} → 保存为 `{bname}.png`（或 `.jpg` / `.webp`）")
        zh_lines.append("```text")
        zh_lines.append(f"严格基于上传的「{name_zh}」参考正脸图进行局部表情编辑，输出一张 1:1 正方形 2×2 四宫格动漫原画表情图（纯白背景 #FFFFFF，严禁画网格分割线、严禁任何文字标签、严禁水印和卡通蓝色水滴汗珠 Emoji）。")
        zh_lines.append("")
        zh_lines.append("【绝对一致性锁定规则】")
        zh_lines.append("四格中的人物必须 100% 保持与参考图完全相同的正脸机位、头部大小、头型、发色、刘海轮廓、耳朵/发饰、衣领、肤色和原画线稿风格；只允许修改眉毛、眼睛、嘴巴以及贴合画风的腮红/泪光/额头阴影，禁止添加手部或改变姿势！")
        zh_lines.append("")
        for pnm, (cid, lbl, zhp, _) in zip(pos_names, slots):
            zh_lines.append(f"- {pnm}（{cid} · {lbl}）：{zhp}。")
        for unused_pos in pos_names[len(slots):]:
            zh_lines.append(f"- {unused_pos}（备用空位）：保留纯白背景 #FFFFFF（本格不会被编译）。")
        zh_lines.append("```")
        zh_lines.append("")

    zh_lines.extend([
        "---",
        "",
        f"## 方式二：单张高稳版（豆包/即梦单图一致性最高！保存为 `{sample_id}.png` ~ `{last_id}.png` 或 `.jpg` / `.webp`）",
        "",
        "> 提示：无需一次做完全部表情！先生成任意几张最常用的（如 4 张），直接运行 `patch-expressions` 即可生效；也支持用单张图覆盖替换四宫格里不满意的某一格！",
        "",
    ])
    for cid, lbl, zhp, _ in expr_items:
        zh_lines.append(f"- **`{cid}.png`（{lbl}）**：")
        zh_lines.append(f"  `严格保持上传参考图「{name_zh}」的头部位置、大小、发型、耳朵、发饰、衣领、肤色、纯白背景和原画线稿完全不变，不要添加文字、边框或手部，仅将面部表情修改为【{lbl}】：{zhp}。`")
    p2 = out_dir / "02_DOUBAO_IMAGE_PROMPTS_ZH.md"
    p2.write_text("\n".join(zh_lines) + "\n", encoding="utf-8", newline="\n")

    en_lines = [
        f"# Step 2B: Global Web-Only Prompts — Gemini Web (Nano Banana / Task) & ChatGPT ({name_en})",
        "",
        f"> Upload `{anchor_display}` in **Gemini Web** or **ChatGPT**, choose **1:1 square output**, and paste any batch below (or use Single-Image mode `<expr_id>.png`). Save outputs into `./work/{char_id}/stage0_expressions/` (`.png`, `.jpg`, or `.webp` all accepted) and run:",
        "> ```bash",
        f"> python tools/demon_workflow.py patch-expressions --char {char_id} --stage0-dir ./work/{char_id}/stage0_expressions{plan_flag}",
        "> ```",
        "",
    ]
    for bname, slots, title in batches:
        pos_en = ["Top-Left", "Top-Right", "Bottom-Left", "Bottom-Right"]
        en_lines.append(f"### {title} -> save as `{bname}.png` (or `.jpg` / `.webp`)")
        en_lines.append("```text")
        en_lines.append(f"Edit the uploaded reference portrait of {name_en} into a clean 1:1 square 2x2 grid of 4 authentic anime facial expression variations on a pure white #FFFFFF background (NO grid divider lines, NO text labels, NO watermarks, NO hands, NO cartoon blue sweat-drop emojis).")
        en_lines.append("")
        en_lines.append("CRITICAL CONSISTENCY RULES:")
        en_lines.append("- Every quadrant MUST keep the EXACT same camera framing, head position, head scale, hair silhouette, ears, accessories, collar, skin tone, and crisp anime line art as the uploaded reference portrait.")
        en_lines.append("- ONLY modify eyebrows, eyes, mouth, and authentic anime blush/tears/forehead shadow.")
        en_lines.append("")
        for pnm, (cid, lbl, _, enp) in zip(pos_en, slots):
            en_lines.append(f"- {pnm} ({cid} · {lbl}): {enp}.")
        for unused_pos in pos_en[len(slots):]:
            en_lines.append(f"- {unused_pos} (unused slot): keep plain pure white #FFFFFF background.")
        en_lines.append("```")
        en_lines.append("")

    en_lines.append(f"## Single-Image Override Mode (save as `{sample_id}.png` .. `{last_id}.png` or `.jpg` / `.webp`)")
    en_lines.append("")
    for cid, lbl, _, enp in expr_items:
        en_lines.append(f"- **`{cid}.png` ({lbl})**: `Edit the uploaded reference portrait of {name_en} keeping exact head framing, hair, ears, accessories, collar, skin tone, pure white background, and anime line art identical (no text, no hands, no emoji icons); ONLY change facial expression to: {enp}.`")
    p3 = out_dir / "03_GEMINI_GPT_IMAGE_PROMPTS_EN.md"
    p3.write_text("\n".join(en_lines) + "\n", encoding="utf-8", newline="\n")
    return p2, p3


def render_image_prompts_from_plan(plan: dict, out_dir: Path, *, anchor_hint: str = "", plan_hint: str = "") -> tuple[Path, Path]:
    """Render ZH & EN 2x2 + single-image prompt packs directly from a V3 `expression_plan.json`."""
    char_id = str(plan.get("character_id", "my_char"))
    disp = plan.get("display_name") or {}
    name_zh = str(disp.get("zh") or char_id)
    name_en = str(disp.get("en") or char_id)
    anchor_display = anchor_hint or f"runtime/characters/{char_id}/stage0/face_anchor_512.png"

    by_id: dict[str, tuple[str, str, str, str]] = {}
    ordered_items: list[tuple[str, str, str, str]] = []
    for it in (plan.get("expressions") or []):
        if it.get("mode") == "base_live":
            continue
        eid = str(it.get("id", ""))
        lbl = str(it.get("label", eid))
        vf = it.get("visual_features") if isinstance(it.get("visual_features"), dict) else {}
        zhp = str(vf.get("zh") or it.get("desc") or lbl)
        enp = str(vf.get("en") or zhp)
        tup = (eid, lbl, zhp, enp)
        by_id[eid] = tup
        ordered_items.append(tup)

    batches: list[tuple[str, list[tuple[str, str, str, str]], str]] = []
    for idx, b in enumerate(plan.get("batches") or [], start=1):
        bname = str(b.get("name") or f"batch{idx}_raw")
        slots = [by_id[sid] for sid in (b.get("slots") or []) if sid in by_id]
        if slots:
            ids_str = " / ".join(s[0] for s in slots)
            batches.append((bname, slots, f"第 {idx} 批（{ids_str}）"))
    if not batches and ordered_items:
        for idx in range(0, len(ordered_items), 4):
            chunk = ordered_items[idx : idx + 4]
            batches.append((f"batch{idx // 4 + 1}_raw", chunk, f"第 {idx // 4 + 1} 批"))

    return render_image_prompt_files(
        char_id, name_zh, name_en, out_dir,
        anchor_display=anchor_display,
        batches=batches,
        expr_items=ordered_items,
        plan_hint=plan_hint or f"./work/{char_id}/stage0_kit/expression_plan.json",
    )


def generate_stage0_kit(
    char_id: str,
    name_zh: str,
    name_en: str,
    source_work: str,
    out_dir: Path,
    *,
    anchor_hint: str = "",
    auto_deepseek: bool = False,
    install_to_runtime: bool = True,
    runtime_chars_dir: Path | None = None,
    create_runtime_dir: bool = False,
    mode: str = "auto",
    user_hints: str | dict | None = None,
    voice_hints: str | None = None,
    identity_json: Path | None = None,
    expr_count: int = 14,
    lock_fields: list[str] | None = None,
    import_bundle: Path | None = None,
    expression_plan_path: Path | None = None,
    ref_chars: list[str] | str | None = None,
    ref_research_json: Path | None = None,
) -> dict:
    """
    Generate complete DeepSeek + Doubao/Jimeng + Gemini Web/ChatGPT Stage-0 prompt kit.
    Supports V3 Stage 0 modes (`canon`, `assisted`, `autonomous`, or `auto`) and decoupled
    `expression_plan.json` while remaining 100% backward compatible with legacy V2.5 callers.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    anchor_display = anchor_hint or f"runtime/characters/{char_id}/stage0/face_anchor_512.png"

    tools_dir = Path(__file__).resolve().parent
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))
    import persona_architect as pa

    parsed_hints = pa.parse_user_hints(user_hints, voice_hints, ref_chars=ref_chars)
    mode_info = pa.detect_stage0_mode(source_work, user_hints=parsed_hints, requested_mode=mode)
    use_v3_architect = bool(
        mode_info["is_original"]
        or mode_info["mode_overridden"]
        or import_bundle is not None
        or identity_json is not None
        or ref_research_json is not None
        or lock_fields
        or any(parsed_hints.values())
    )

    if use_v3_architect and expression_plan_path is None:
        bundle_res = pa.create_persona_bundle(
            char_id=char_id,
            name_zh=name_zh,
            name_en=name_en,
            out_dir=out_dir,
            source_work=source_work,
            mode=mode,
            user_hints=parsed_hints,
            ref_research_json=ref_research_json,
            identity_json=identity_json,
            expr_count=expr_count,
            auto_llm=auto_deepseek,
            import_bundle=import_bundle,
            lock_fields=lock_fields,
        )
        plan_p = Path(bundle_res["expression_plan"])
        plan = json.loads(plan_p.read_text(encoding="utf-8"))
        p2, p3 = render_image_prompts_from_plan(plan, out_dir, anchor_hint=anchor_display)
        # Keep familiar 01_DEEPSEEK filename alongside 00_STAGE0_V3_LLM_PROMPT.md
        p1 = out_dir / "01_DEEPSEEK_CHARACTER_RESEARCH_PROMPT.md"
        p1.write_text(Path(bundle_res["prompt_markdown"]).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")

        prof_path = Path(bundle_res["character_profile"])
        install_result: dict | None = None
        if install_to_runtime and prof_path.is_file():
            install_result = install_character_profile(
                prof_path,
                char_id,
                runtime_chars_dir=runtime_chars_dir,
                create_dir=create_runtime_dir,
                only_if_missing_or_template=(bundle_res["generator"] == "offline_scaffold"),
            )
        return {
            "ok": True,
            "character_id": char_id,
            "mode": bundle_res["mode"],
            "is_original": bundle_res["is_original"],
            "generator": bundle_res["generator"],
            "out_dir": str(out_dir),
            "deepseek_auto_used": bool(auto_deepseek),
            "expression_plan": str(plan_p),
            "expression_counts": bundle_res["expression_counts"],
            "preview_markdown": bundle_res.get("preview_markdown", ""),
            "reference_leakage_hits": bundle_res.get("reference_leakage_hits", []),
            "generated_files": [bundle_res["prompt_markdown"], str(p1), str(p2), str(p3), str(prof_path), str(plan_p)],
            "runtime_profile_installed": bool(install_result and install_result.get("installed")),
            "runtime_profile_target": (install_result or {}).get("target", ""),
        }

    if expression_plan_path is not None and expression_plan_path.is_file():
        plan = json.loads(expression_plan_path.read_text(encoding="utf-8"))
        p2, p3 = render_image_prompts_from_plan(plan, out_dir, anchor_hint=anchor_display, plan_hint=str(expression_plan_path))
        return {
            "ok": True,
            "character_id": char_id,
            "mode": mode_info["mode"],
            "out_dir": str(out_dir),
            "deepseek_auto_used": False,
            "expression_plan": str(expression_plan_path),
            "generated_files": [str(p2), str(p3)],
            "runtime_profile_installed": False,
            "runtime_profile_target": "",
        }

    expr_items = list(DEFAULT_12_EXPRS)
    deepseek_used = False
    profile_written = ""
    install_result: dict | None = None

    if auto_deepseek:
        _load_dotenv_if_present()
        ds_key = _clean_key(os.environ.get("DEEPSEEK_API_KEY")) or _clean_key(os.environ.get("LLM_API_KEY"))
        if not ds_key:
            raise RuntimeError("`--auto-deepseek` requires DEEPSEEK_API_KEY in `.env` or environment variables.")
        base_url = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com/v1").strip() or "https://api.deepseek.com/v1"
        model = os.environ.get("LLM_MODEL", "deepseek-chat").strip() or "deepseek-chat"
        ds_data = call_deepseek_stage0_research(char_id, name_zh, name_en, source_work, api_key=ds_key, base_url=base_url, model=model)
        deepseek_used = True

        if isinstance(ds_data.get("character_profile"), dict):
            prof_obj = dict(ds_data["character_profile"])
            prof_obj.setdefault("character_id", char_id.strip().lower())
            prof_path = out_dir / "character_profile.json"
            prof_path.write_text(json.dumps(prof_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            profile_written = str(prof_path)
            if install_to_runtime:
                install_result = install_character_profile(
                    prof_path,
                    char_id,
                    runtime_chars_dir=runtime_chars_dir,
                    create_dir=create_runtime_dir,
                )

        ds_exprs = ds_data.get("expressions") or []
        if isinstance(ds_exprs, list) and len(ds_exprs) >= 4:
            by_id = {str(x.get("id", "")).lower(): x for x in ds_exprs if isinstance(x, dict)}
            merged = []
            for cid, lbl, zh_d, en_d in DEFAULT_12_EXPRS:
                ov = by_id.get(cid)
                if ov:
                    merged.append((
                        cid,
                        str(ov.get("label") or lbl),
                        str(ov.get("zh_prompt") or zh_d),
                        str(ov.get("en_prompt") or en_d),
                    ))
                else:
                    merged.append((cid, lbl, zh_d, en_d))
            expr_items = merged

    # 1. DeepSeek / Gemini Web Research Prompt
    p1 = out_dir / "01_DEEPSEEK_CHARACTER_RESEARCH_PROMPT.md"
    p1.write_text(f"""# Step 1：DeepSeek / Gemini 网页版 Stage 0 角色情报与表情规划提示词

> **适用平台**：DeepSeek 网页版（推荐打开「联网搜索」）、豆包对话框、Gemini 网页版或 ChatGPT。
> **操作方法**：直接复制下面整段提示词发给 AI，即可自动拿到该角色的 `character_profile.json` 和贴合原作灵魂的 12 套表情描述！

```text
请先联网检索动漫/游戏角色「{name_zh}（{name_en}）」（出处：{source_work or '请自动识别原作出处'}）的官方设定、动画/游戏原画表情与高人气二创表情包，然后严格按以下要求输出两部分内容：

【第一部分】输出一份可直接保存为 `character_profile.json` 的纯 JSON（包含原作出处、世界观、重要伙伴/羁绊、3-5 个标志性名场面梗、明确喜好 likes、厌恶 dislikes、不可 OOC 的底线 boundaries、口癖、摸头/戳一戳/久未互动示例台词，并将 `"character_id"` 设为 `"{char_id}"`，`"redistributable"` 设为 `false`）。
> 若为 **Galgame 角色**：请一并粘贴该角色的代表性剧本片段/台词，让 AI 直接基于原作台词深剖性格，并用游戏原画差分立绘作为表情参考。

保存后执行一键绑定到运行时：
`python tools/demon_workflow.py install-profile --char {char_id} --profile ./work/{char_id}/stage0_kit/character_profile.json`

【第二部分】基于原作神态，为「{name_zh}」精选 12 套最适合 2.5D 桌宠互动的标志性表情（编号 c02 到 c13，严禁使用蓝色卡通水滴汗珠 Emoji），按 3 组（每组 4 个）列出每个表情的：
1. 4 字中文表情名；
2. 适合粘贴进【豆包 / 即梦】参考图生图的精准中文五官描述（仅改变眉、眼、嘴、腮红/泪光/额头阴影，禁止改变发型、服饰和视角）；
3. 适合粘贴进【Gemini 网页版 / ChatGPT】的对应英文五官描述。
```
""", encoding="utf-8", newline="\n")

    # 2. Doubao / Jimeng Chinese & Gemini/GPT English Image Generation Prompts
    batches = [
        ("batch1_raw", expr_items[0:4], "第 1 批（核心标志情绪：C02–C05）"),
        ("batch2_raw", expr_items[4:8], "第 2 批（惊讶/兴奋/大笑：C06–C09）"),
        ("batch3_raw", expr_items[8:12], "第 3 批（反差/互动/犯困：C10–C13）"),
    ]
    p2, p3 = render_image_prompt_files(
        char_id, name_zh, name_en, out_dir,
        anchor_display=anchor_display,
        batches=batches,
        expr_items=expr_items,
    )

    # Also auto-sync an existing web-generated character_profile.json if user saved it into out_dir beforehand
    existing_prof = out_dir / "character_profile.json"
    if not auto_deepseek and install_to_runtime and existing_prof.is_file():
        install_result = install_character_profile(
            existing_prof,
            char_id,
            runtime_chars_dir=runtime_chars_dir,
            create_dir=create_runtime_dir,
            only_if_missing_or_template=True,
        )

    out_payload = {
        "ok": True,
        "character_id": char_id,
        "out_dir": str(out_dir),
        "deepseek_auto_used": deepseek_used,
        "generated_files": [str(p1), str(p2), str(p3)] + ([profile_written] if profile_written else []),
        "runtime_profile_installed": bool(install_result and install_result.get("installed")),
        "runtime_profile_target": (install_result or {}).get("target", ""),
    }
    if install_result and not install_result.get("installed") and profile_written:
        out_payload["runtime_profile_note"] = (
            "Runtime character directory does not exist yet; run `compile-v2` (auto-binds) "
            f"or `python tools/demon_workflow.py install-profile --char {char_id}` after compiling."
        )
    return out_payload


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate copy-paste Stage-0 prompt packs for DeepSeek, Doubao/Jimeng, Gemini Web, and ChatGPT")
    ap.add_argument("--char", required=True, help="Character ID (e.g. my_char)")
    ap.add_argument("--name-zh", required=True, help="Character Chinese name")
    ap.add_argument("--name-en", required=True, help="Character English name")
    ap.add_argument("--source-work", default="", help="Anime / Galgame title (optional)")
    ap.add_argument("--out-dir", default="", help="Output folder (default: ./work/<char>/stage0_kit)")
    ap.add_argument("--anchor-hint", default="", help="Optional path hint for face_anchor_512.png")
    ap.add_argument("--auto-deepseek", action="store_true", help="Call DeepSeek API from .env to auto-tailor character profile & prompts")
    ap.add_argument("--no-install", action="store_true", help="Do not auto-copy generated character_profile.json into runtime/characters/<char>/")
    ap.add_argument("--runtime-dir", default="", help="Override runtime characters directory (default: ./runtime/characters)")
    ap.add_argument("--create-runtime-dir", action="store_true", help="Create runtime/characters/<char>/ if it does not exist yet when installing profile")
    ap.add_argument("--mode", choices=["auto", "canon", "assisted", "reference", "autonomous"], default="auto", help="Stage 0 mode (default: auto)")
    ap.add_argument("--user-hints", default="", help="Sparse user hints for original character (e.g. '性格：活泼开朗；声音：自然清脆的萝莉音')")
    ap.add_argument("--voice-hints", default="", help="Optional voice hint keywords")
    ap.add_argument("--identity-json", default="", help="Optional Stage -1 identity.json path")
    ap.add_argument("--expr-count", type=int, default=14, help="Target expression count for V3 original mode (4-24, default 14)")
    ap.add_argument("--lock", default="", help="Comma-separated dotted field paths to lock during regeneration")
    ap.add_argument("--ref-char", action="append", default=[], help="Reference character for personality (repeatable)")
    ap.add_argument("--ref-research-json", default="", help="Optional verified 9-dimension reference research JSON")
    ap.add_argument("--import-json", default="", help="Import drafted persona+expression JSON from Agent or web LLM")
    ap.add_argument("--plan", default="", help="Existing expression_plan.json to render image prompts from")
    args = ap.parse_args()

    out_dir = Path(args.out_dir) if args.out_dir else (REPO_ROOT / "work" / args.char / "stage0_kit")
    rt_dir = Path(args.runtime_dir) if args.runtime_dir else None
    lock_list = [s.strip() for s in args.lock.split(",") if s.strip()] if args.lock else None
    try:
        res = generate_stage0_kit(
            args.char,
            args.name_zh,
            args.name_en,
            args.source_work,
            out_dir,
            anchor_hint=args.anchor_hint,
            auto_deepseek=args.auto_deepseek,
            install_to_runtime=not args.no_install,
            runtime_chars_dir=rt_dir,
            create_runtime_dir=args.create_runtime_dir,
            mode=args.mode,
            user_hints=args.user_hints,
            voice_hints=args.voice_hints,
            identity_json=Path(args.identity_json) if args.identity_json else None,
            expr_count=args.expr_count,
            lock_fields=lock_list,
            import_bundle=Path(args.import_json) if args.import_json else None,
            expression_plan_path=Path(args.plan) if args.plan else None,
            ref_chars=args.ref_char,
            ref_research_json=Path(args.ref_research_json) if args.ref_research_json else None,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
