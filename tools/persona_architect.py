"""
DEMON-Workflow V3 · Stage 0 Original Persona Architect & Semantic Expression Planner
====================================================================================
Supports three explicit Stage 0 creation modes (auto-detected, user-overridable):
  1. `canon_reconstruction`  — Existing anime / game / Galgame character with a known work.
  2. `assisted_creation`     — Original character completed from sparse user hints (e.g. "活泼开朗").
  3. `autonomous_creation`   — Original character created strictly from an illustration (no user hints).

Core guarantees:
  - Strict provenance separation: `user_facts` (highest priority, auto-locked) vs
    `visual_observations` (objective cues from Stage -1 `identity.json` or user) vs `ai_created`.
  - Anti-fabrication guard: original characters NEVER receive invented official works,
    release dates, studios, or canon lore.
  - Anti-stereotype & anti-cliche guidance: never infer factual occupation/backstory purely
    from appearance; avoid meaningless cutesy filler and repetitive catchphrase spam.
  - Field locking: users can edit and lock any dotted JSON path (e.g. `personality.core_traits`,
    `voice_profile`) and regenerate the remaining fields without overwriting locked content.
  - Decoupled semantic expressions: generates character-specific `expression_plan.json` (1-40
    expressions, or `0`/`auto` for character-driven count; arbitrary semantic snake_case IDs,
    `expression_profile` with same-emotion habit mapping, `omitted_emotions`, `reaction_speed`,
    arbitrary `cols x rows` or single-image grids, and declarative `composites`).
  - 100% V2.5 backward compatible: writes `personality.traits`, `interaction_reactions`,
    `display_name`, and `expressions_rig.json` keys expected by legacy runtime code.
  - Zero character hardcoding: never embeds any specific private or copyrighted character.
"""

from __future__ import annotations

import argparse
import copy
import datetime
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

STAGE0_MODES = ("canon_reconstruction", "assisted_creation", "reference_guided_creation", "autonomous_creation")
MODE_ALIASES = {
    "auto": "auto",
    "canon": "canon_reconstruction",
    "canon_reconstruction": "canon_reconstruction",
    "assisted": "assisted_creation",
    "assisted_creation": "assisted_creation",
    "reference": "reference_guided_creation",
    "ref": "reference_guided_creation",
    "reference_guided": "reference_guided_creation",
    "reference_guided_creation": "reference_guided_creation",
    "autonomous": "autonomous_creation",
    "autonomous_creation": "autonomous_creation",
}
DEFAULT_EXCLUDED_CANON_ELEMENTS = [
    "参考角色姓名",
    "官方身份与职业设定",
    "专属剧情与世界观",
    "标志性服装/头饰/道具外貌",
    "原作专属台词库与固定口头禅",
    "参考角色声优声音克隆",
]
ORIGINAL_WORK_MARKERS = {
    "", "原创", "原创角色", "原创人物", "无", "无原作", "original", "oc",
    "none", "n/a", "na", "null", "未知", "待补充", "待定", "原创角色（无官方原作）",
}
VALID_EXPR_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
VALID_CATEGORIES = ("base", "personality", "signature", "canon", "subtle", "custom")
VALID_SPEECH_TONES = ("neutral", "happy", "soft", "angry", "flustered", "cry")
VALID_COMPOSITE_RECIPES = ("mirror_eye_blend", "forehead_shadow")
MAX_EXPRESSIONS_PER_PLAN = 40

# Character-specific reaction speed & transition presets (`measured` matches the V2.5 baseline).
REACTION_SPEED_PRESETS: dict[str, dict[str, float]] = {
    "instant": {
        "param_blend_rate": 13.5,
        "overlay_fade_in_s": 0.09,
        "overlay_fade_out_s": 0.14,
        "head_stiffness_scale": 1.35,
        "head_damping_scale": 0.88,
        "return_to_base_delay_s": 0.9,
    },
    "snappy": {
        "param_blend_rate": 10.8,
        "overlay_fade_in_s": 0.11,
        "overlay_fade_out_s": 0.18,
        "head_stiffness_scale": 1.18,
        "head_damping_scale": 0.94,
        "return_to_base_delay_s": 1.0,
    },
    "measured": {
        "param_blend_rate": 8.5,
        "overlay_fade_in_s": 0.154,
        "overlay_fade_out_s": 0.22,
        "head_stiffness_scale": 1.0,
        "head_damping_scale": 1.0,
        "return_to_base_delay_s": 1.2,
    },
    "slow_deadpan": {
        "param_blend_rate": 4.8,
        "overlay_fade_in_s": 0.28,
        "overlay_fade_out_s": 0.36,
        "head_stiffness_scale": 0.72,
        "head_damping_scale": 1.22,
        "return_to_base_delay_s": 2.0,
    },
    "guarded_then_soft": {
        "param_blend_rate": 6.2,
        "overlay_fade_in_s": 0.22,
        "overlay_fade_out_s": 0.30,
        "head_stiffness_scale": 0.86,
        "head_damping_scale": 1.12,
        "return_to_base_delay_s": 1.6,
    },
}

DEFAULT_STYLE_MAP_KEYS = (
    "when_angry",
    "when_happy",
    "when_sad",
    "when_shy",
    "when_surprised",
    "when_affectionate",
    "when_tired",
    "when_confused",
)
DEFAULT_FORBIDDEN_FX = [
    "cartoon blue sweat-drop emoji",
    "text labels or speech bubbles",
    "grid divider lines or borders",
    "platform watermarks",
    "hands or props covering face",
]
STANDARD_MOUTH_LABELS = {
    "mouth_closed": "平静闭嘴",
    "mouth_smile": "微笑",
    "mouth_parted": "微张",
    "mouth_small_o": "小O",
    "mouth_open_soft": "自然张口",
    "mouth_open_happy": "开心张口",
    "mouth_open_shout": "大喊/高声",
    "mouth_grit": "轻咬/倔强",
    "mouth_cat": "猫嘴",
    "mouth_pout": "撇嘴",
    "mouth_sulk": "鼓腮",
    "mouth_dread": "发抖小嘴",
    "mouth_open_cry": "哭喊张口",
    "mouth_smirk": "浅勾笑",
}


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_expr_count(val: Any, default: int = 14) -> int:
    """Parse `--expr-count`: accepts `'auto'` / `'0'` (meaning character-driven free count) or `1..40`."""
    if val is None:
        return default
    if isinstance(val, str):
        s = val.strip().lower()
        if not s:
            return default
        if s in ("auto", "free", "dynamic"):
            return 0
        try:
            n = int(s)
        except ValueError as e:
            raise ValueError(f"Invalid expr_count '{val}': expected 'auto' or integer 0..{MAX_EXPRESSIONS_PER_PLAN}.") from e
    else:
        n = int(val)
    if n <= 0:
        return 0
    return max(1, min(MAX_EXPRESSIONS_PER_PLAN, n))


def parse_grid_spec(val: Any) -> tuple[int, int]:
    """Parse a contact-sheet grid spec such as `'2x2'`, `'3x2'`, `'3x3'`, `'4x4'`, `'single'`, `'1x1'`, or `[3, 2]`."""
    if val is None:
        return (2, 2)
    if isinstance(val, (tuple, list)) and len(val) == 2:
        try:
            c, r = int(val[0]), int(val[1])
        except (TypeError, ValueError) as e:
            raise ValueError(f"Invalid grid tuple '{val}'.") from e
    elif isinstance(val, str):
        s = val.strip().lower().replace("×", "x").replace("*", "x")
        if not s:
            return (2, 2)
        if s in ("single", "none", "1"):
            return (1, 1)
        m = re.fullmatch(r"(\d+)\s*x\s*(\d+)", s)
        if not m:
            raise ValueError(f"Invalid grid spec '{val}': expected '<cols>x<rows>' (e.g. 2x2, 3x2, 3x3) or 'single'.")
        c, r = int(m.group(1)), int(m.group(2))
    else:
        raise ValueError(f"Invalid grid spec '{val}'.")
    if c < 1 or r < 1 or c > 6 or r > 6:
        raise ValueError(f"Grid dimensions {c}x{r} out of supported range 1x1..6x6.")
    return (c, r)


def _safe_float_clamp(v: Any, lo: float, hi: float, fb: float) -> float:
    if isinstance(v, bool) or v is None:
        return fb
    try:
        return round(max(lo, min(hi, float(v))), 3)
    except (TypeError, ValueError):
        return fb


def normalize_reaction_speed(raw_rs: Any, axis: str = "balanced") -> dict[str, Any]:
    """Normalize `reaction_speed` block into clamped numeric physics/fade timings."""
    default_preset = "snappy" if axis == "bright" else ("slow_deadpan" if axis == "low" else "measured")
    rs = raw_rs if isinstance(raw_rs, dict) else {}
    preset_raw = raw_rs if isinstance(raw_rs, str) else rs.get("preset")
    preset = str(preset_raw or default_preset).strip().lower().replace("-", "_").replace(" ", "_")
    if preset not in REACTION_SPEED_PRESETS:
        preset = default_preset
    base = REACTION_SPEED_PRESETS[preset]

    # Guard against LLM copying literal measured baseline (8.5 / 0.154) when selecting a different preset
    echoed_baseline = False
    if preset != "measured" and rs:
        try:
            pb = float(rs.get("param_blend_rate", -1))
            fi = float(rs.get("overlay_fade_in_s", -1))
            echoed_baseline = abs(pb - 8.5) < 1e-3 and abs(fi - 0.154) < 1e-3
        except (TypeError, ValueError):
            echoed_baseline = False

    if echoed_baseline or not rs:
        out = {"preset": preset, **base}
    else:
        out = {
            "preset": preset,
            "param_blend_rate": _safe_float_clamp(rs.get("param_blend_rate"), 2.0, 20.0, base["param_blend_rate"]),
            "overlay_fade_in_s": _safe_float_clamp(rs.get("overlay_fade_in_s"), 0.05, 0.8, base["overlay_fade_in_s"]),
            "overlay_fade_out_s": _safe_float_clamp(rs.get("overlay_fade_out_s"), 0.05, 1.0, base["overlay_fade_out_s"]),
            "head_stiffness_scale": _safe_float_clamp(rs.get("head_stiffness_scale"), 0.45, 1.8, base["head_stiffness_scale"]),
            "head_damping_scale": _safe_float_clamp(rs.get("head_damping_scale"), 0.65, 1.7, base["head_damping_scale"]),
            "return_to_base_delay_s": _safe_float_clamp(rs.get("return_to_base_delay_s"), 0.4, 4.5, base["return_to_base_delay_s"]),
        }
    return out


def _normalize_omitted_emotions(raw: Any) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                emo = str(item.get("emotion") or item.get("name") or "").strip()
                reason = str(item.get("reason") or item.get("why") or "").strip()
                if emo:
                    out.append(f"{emo}：{reason}" if reason else emo)
            elif isinstance(item, str) and item.strip():
                out.append(item.strip())
    elif isinstance(raw, str):
        out.extend(_split_list(raw))
    return list(dict.fromkeys(out))[:20]


def normalize_expression_profile(raw_ep: Any, axis: str = "balanced") -> dict[str, Any]:
    """
    Normalize a character's anti-template `expression_profile`:
      - `emotional_distribution`: relative frequency / range across emotions (asymmetric, character-driven)
      - `expression_style_map`: how THIS character uniquely expresses the same emotion (e.g. `when_angry`)
      - `omitted_emotions`: emotions intentionally NOT forced into the expression sheet
      - `reaction_speed`: runtime blend rate, overlay fade, head spring scale, return delay
      - `micro_habits` & `behavioral_notes`: subtle behavioral cadence & restraint rules
    """
    ep = raw_ep if isinstance(raw_ep, dict) else {}

    if axis == "bright":
        default_style = {
            "when_angry": "直接且短促地表达不满（如轻蹙眉或微微鼓腮抗议），不冷嘲热讽",
            "when_happy": "眉眼明显舒展、笑容外放自然，反应快",
            "when_sad": "情绪外露片刻、眼眸微垂放轻声音，很快尝试振作",
            "when_shy": "短暂视线躲闪并泛起明显浅红，语速微快",
            "when_surprised": "双眉与眼睛立刻睁大，反应干脆利落",
            "when_affectionate": "弯眼浅笑、姿态放松靠近",
            "when_tired": "精力明显下降、半眯眼轻叹，但仍勉强回应",
            "when_confused": "略微歪头挑眉，直白追问",
        }
        default_dist = {"calm_daily": 0.28, "bright_playful": 0.34, "warm_care": 0.16, "annoyed_pout": 0.10, "surprised_shy": 0.08, "tired_low": 0.04}
        default_omitted = ["阴冷讥笑（与明朗直率底色不符）"]
    elif axis == "low":
        default_style = {
            "when_angry": "不提高音量、不鼓腮撒娇；转为沉默、眼神微冷或平直死鱼眼",
            "when_happy": "极少夸张大笑，多为眼尾轻微放松或单侧唇角极浅一勾",
            "when_sad": "安静移开视线、压低声音，几乎不嚎啕大哭",
            "when_shy": "克制移开目光、耳颊泛起极淡红晕，迅速切回正题",
            "when_surprised": "仅微微一顿、瞳孔与眉梢轻抬，幅度克制",
            "when_affectionate": "动作与语气极轻，用安静陪伴代替直白表达",
            "when_tired": "眼皮沉重微垂、减少说话字数，顺势闭目歇息",
            "when_confused": "单侧眉极轻挑起，静静审视片刻",
        }
        default_dist = {"calm_daily": 0.42, "dry_deadpan": 0.22, "tired_lazy": 0.14, "subtle_warm": 0.12, "cool_annoyed": 0.06, "brief_surprise": 0.04}
        default_omitted = ["夸张大哭（克制沉静性格不会轻易嚎啕失控）", "满眼星光大叫（幅度过于外放）"]
    else:
        default_style = {
            "when_angry": "保持分寸感地轻蹙眉与收起笑意，直接说出不满点",
            "when_happy": "温和自然地舒展眉眼微笑，仅在特别开心时弯眼笑开",
            "when_sad": "眼神略暗、语速放缓，平静坦诚低落而不夸大",
            "when_shy": "视线轻移、泛起淡粉红晕，微笑略显腼腆",
            "when_surprised": "眼神微睁、短暂停顿一拍",
            "when_affectionate": "柔和注视、语气温润安定",
            "when_tired": "眼神略显倦怠、轻叹放慢节奏",
            "when_confused": "微微偏头、轻眨眼确认细节",
        }
        default_dist = {"calm_daily": 0.34, "warm_gentle": 0.24, "playful_curious": 0.18, "serious_focus": 0.10, "mild_annoyed": 0.08, "tired_soft": 0.06}
        default_omitted: list[str] = []

    raw_smap = ep.get("expression_style_map") if isinstance(ep.get("expression_style_map"), dict) else {}
    style_map: dict[str, str] = {}
    for k in DEFAULT_STYLE_MAP_KEYS:
        val = str(raw_smap.get(k) or "").strip()
        style_map[k] = val if val else default_style[k]
    for k, v in raw_smap.items():
        ks = str(k).strip()
        vs = str(v or "").strip()
        if ks and ks not in style_map and vs:
            style_map[ks] = vs

    raw_dist = ep.get("emotional_distribution") if isinstance(ep.get("emotional_distribution"), dict) else {}
    dist: dict[str, Any] = {}
    for k, v in raw_dist.items():
        ks = str(k).strip()
        if not ks:
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            dist[ks] = round(max(0.0, float(v)), 3)
        elif isinstance(v, str) and v.strip():
            dist[ks] = v.strip()
    if not dist:
        dist = dict(default_dist)

    omitted = _normalize_omitted_emotions(ep.get("omitted_emotions"))
    if not omitted and not raw_ep:
        omitted = list(default_omitted)

    rs = normalize_reaction_speed(ep.get("reaction_speed"), axis=axis)
    micro_habits = _split_list(ep.get("micro_habits"))[:10]
    behavioral_notes = str(ep.get("behavioral_notes") or "").strip()

    return {
        "emotional_distribution": dist,
        "expression_style_map": style_map,
        "omitted_emotions": omitted,
        "reaction_speed": rs,
        "micro_habits": micro_habits,
        "behavioral_notes": behavioral_notes,
    }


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


def _clean_secret(val: str | None) -> str:
    s = (val or "").strip()
    if not s or (s.startswith("your_") and s.endswith("_here")):
        return ""
    return s


def resolve_llm_config() -> dict[str, str]:
    """Resolve DeepSeek or OpenAI-compatible chat endpoint with strict provider isolation."""
    _load_dotenv_if_present()
    explicit_url = (os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/")
    explicit_model = (os.environ.get("LLM_MODEL") or "").strip()
    llm_key = _clean_secret(os.environ.get("LLM_API_KEY"))
    ds_key = _clean_secret(os.environ.get("DEEPSEEK_API_KEY"))
    oa_key = _clean_secret(os.environ.get("OPENAI_API_KEY"))

    if explicit_url:
        low = explicit_url.lower()
        if "deepseek" in low:
            key = llm_key or ds_key
            return {"provider": "deepseek", "base_url": explicit_url, "model": explicit_model or "deepseek-chat", "api_key": key}
        if "openai.com" in low:
            key = llm_key or oa_key
            return {"provider": "openai", "base_url": explicit_url, "model": explicit_model or "gpt-4o-mini", "api_key": key}
        key = llm_key or oa_key or ds_key
        return {"provider": "openai-compat", "base_url": explicit_url, "model": explicit_model or "gpt-4o-mini", "api_key": key}
    if ds_key:
        return {"provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "model": explicit_model or "deepseek-chat", "api_key": ds_key}
    if oa_key:
        return {"provider": "openai", "base_url": "https://api.openai.com/v1", "model": explicit_model or "gpt-4o-mini", "api_key": oa_key}
    return {"provider": "", "base_url": "", "model": "", "api_key": ""}


def _split_list(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, str):
        parts = re.split(r"[,，、;；\n]+", val.strip())
        return [p.strip() for p in parts if p.strip()]
    if isinstance(val, (list, tuple)):
        return [str(x).strip() for x in val if str(x).strip()]
    return [str(val).strip()] if str(val).strip() else []


def slugify_expr_id(raw: str, fallback: str = "expr_item") -> str:
    s = re.sub(r"[^a-zA-Z0-9_]+", "_", (raw or "").strip().lower()).strip("_")
    s = re.sub(r"_+", "_", s)
    if not s or not s[0].isalpha():
        s = f"expr_{s}" if s else fallback
    if len(s) < 2:
        s = f"{s}_0"
    return s[:48]


def _get_dotted(obj: dict, path: str) -> tuple[bool, Any]:
    cur: Any = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, copy.deepcopy(cur)


def _set_dotted(obj: dict, path: str, value: Any) -> None:
    parts = [p for p in path.split(".") if p]
    if not parts:
        return
    cur = obj
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = copy.deepcopy(value)


def merge_preserving_locks(old_obj: dict | None, new_obj: dict, locked_fields: list[str]) -> dict:
    """Return a copy of `new_obj` with every locked dotted path restored from `old_obj`."""
    merged = copy.deepcopy(new_obj)
    if not isinstance(old_obj, dict):
        return merged
    for path in locked_fields:
        p = str(path or "").strip()
        if not p:
            continue
        found, val = _get_dotted(old_obj, p)
        if found:
            _set_dotted(merged, p, val)
    return merged


def normalize_mode(requested: str | None) -> str:
    key = (requested or "auto").strip().lower()
    if key not in MODE_ALIASES:
        raise ValueError(f"Unsupported Stage 0 mode '{requested}'. Expected one of: auto, canon, assisted, autonomous.")
    return MODE_ALIASES[key]


def detect_stage0_mode(
    source_work: str = "",
    *,
    user_hints: str | dict | list[str] | None = None,
    voice_hints: str | list[str] | None = None,
    requested_mode: str = "auto",
) -> dict[str, Any]:
    """Auto-detect Stage 0 creation mode (or honor explicit user override)."""
    req = normalize_mode(requested_mode)
    work_clean = (source_work or "").strip()
    has_canon_work = work_clean.lower() not in ORIGINAL_WORK_MARKERS

    has_user_hints = False
    if isinstance(user_hints, dict):
        has_user_hints = any(bool(_split_list(v)) for v in user_hints.values())
    elif isinstance(user_hints, (list, tuple)):
        has_user_hints = bool(_split_list(user_hints))
    elif isinstance(user_hints, str):
        has_user_hints = bool(user_hints.strip())
    if _split_list(voice_hints):
        has_user_hints = True

    if req != "auto":
        return {
            "mode": req,
            "mode_overridden": True,
            "is_original": req != "canon_reconstruction",
            "reason": f"User explicitly requested mode '{req}'.",
        }
    has_refs = False
    if isinstance(user_hints, dict):
        has_refs = any(
            bool(user_hints.get(rk))
            for rk in ("personality_references", "speech_references", "expression_inspirations")
        )
    if has_canon_work:
        return {
            "mode": "canon_reconstruction",
            "mode_overridden": False,
            "is_original": False,
            "reason": f"Known source work provided ('{work_clean}'); using Canon Reconstruction.",
        }
    if has_refs:
        return {
            "mode": "reference_guided_creation",
            "mode_overridden": False,
            "is_original": True,
            "reason": "No official source work; user supplied reference character inspiration(s) -> Reference-Guided Character Creation.",
        }
    if has_user_hints:
        return {
            "mode": "assisted_creation",
            "mode_overridden": False,
            "is_original": True,
            "reason": "No official source work; user supplied partial personality/voice hints -> Assisted Character Creation.",
        }
    return {
        "mode": "autonomous_creation",
        "mode_overridden": False,
        "is_original": True,
        "reason": "No official source work and no user personality hints -> Autonomous Character Creation.",
    }


def load_visual_identity(
    *,
    identity_json: Path | None = None,
    visual_json: Path | None = None,
    char_id: str = "",
    work_root: Path | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """
    Load objective visual identity cues from Stage -1 `identity.json` or an explicit visual JSON.
    Never fabricates appearance attributes when no file is available.
    """
    src_path: Path | None = None
    source_kind = "unknown"
    if identity_json and identity_json.is_file():
        src_path = identity_json
        source_kind = "stage_minus1_identity"
    elif visual_json and visual_json.is_file():
        src_path = visual_json
        source_kind = "user_visual_json"
    elif char_id:
        wr = work_root if work_root is not None else (REPO_ROOT / "work")
        auto_id = wr / char_id / "stage_minus1" / "identity.json"
        if auto_id.is_file():
            src_path = auto_id
            source_kind = "stage_minus1_identity"

    if src_path is None:
        return {
            "source": "unknown",
            "hair": "unknown",
            "eyes": "unknown",
            "face_and_vibe": "unknown",
            "outfit": "unknown",
            "palette_and_style": "unknown",
            "distinctive_motifs": [],
            "non_human_features": "unknown",
        }, []

    raw = json.loads(src_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Visual/identity JSON must be an object: {src_path}")

    core = raw.get("core_identity") if isinstance(raw.get("core_identity"), dict) else raw
    evidence = [str(x).strip() for x in (raw.get("visual_evidence") or []) if str(x).strip()]
    asym = [str(x).strip() for x in (raw.get("screen_left_right_asymmetry") or []) if str(x).strip()]
    motifs: list[str] = []
    for a in asym:
        motifs.append(a)
    for acc in (raw.get("accessories") or []):
        if isinstance(acc, dict) and acc.get("action") in ("keep_on_body", "detach_temporarily"):
            nm = str(acc.get("name", "")).strip()
            if nm and nm not in motifs:
                motifs.append(nm)
    for m in (raw.get("distinctive_motifs") or []):
        ms = str(m).strip()
        if ms and ms not in motifs:
            motifs.append(ms)

    vi = {
        "source": source_kind,
        "source_file": src_path.name,
        "hair": str(core.get("hair") or "unknown").strip(),
        "eyes": str(core.get("eyes") or "unknown").strip(),
        "face_and_vibe": str(core.get("face_and_expression_vibe") or core.get("face_and_vibe") or "unknown").strip(),
        "outfit": str(core.get("outfit") or "unknown").strip(),
        "palette_and_style": str(core.get("art_style_and_palette") or core.get("palette_and_style") or "unknown").strip(),
        "distinctive_motifs": motifs[:12],
        "non_human_features": str(core.get("non_human_features") or "none_observed").strip(),
    }
    observations = evidence[:12] if evidence else [
        f"{k}: {vi[k]}" for k in ("hair", "eyes", "outfit", "palette_and_style") if vi.get(k) not in ("", "unknown")
    ]
    return vi, observations


def _normalize_ref_entry(item: Any, default_aspect: str = "personality") -> dict[str, Any] | None:
    if isinstance(item, dict):
        ch = str(item.get("character") or item.get("name") or "").strip()
        wk = str(item.get("work") or item.get("source_work") or "").strip()
        if not ch:
            return None
        return {
            "character": ch,
            "work": wk,
            "aspect": str(item.get("aspect") or default_aspect).strip().lower(),
            "weight": float(item.get("weight", 1.0) or 1.0),
            "notes": str(item.get("notes") or "").strip(),
        }
    s = str(item or "").strip()
    if not s:
        return None
    m_bk = re.search(r"《([^》]+)》\s*(?:的)?\s*([^\s，,。；;（(]{1,20})", s)
    if m_bk:
        return {"character": m_bk.group(2).strip(), "work": m_bk.group(1).strip(), "aspect": default_aspect, "weight": 1.0, "notes": ""}
    m_of = re.match(r"^([^\s《》的:：]{2,18})的([^\s，,。；;]{1,16})$", s)
    if m_of:
        return {"character": m_of.group(2).strip(), "work": m_of.group(1).strip(), "aspect": default_aspect, "weight": 1.0, "notes": ""}
    return {"character": s[:24], "work": "", "aspect": default_aspect, "weight": 1.0, "notes": ""}


def extract_reference_mentions(text: str) -> list[dict[str, Any]]:
    """
    Generic natural-language parser extracting reference character mentions from free text
    (e.g. '我喜欢工作细胞的血小板，希望这个原创角色也有类似的性格。' or '《作品》的角色').
    Zero hardcoded character names.
    """
    t = (text or "").strip()
    if not t:
        return []
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def _aspect_for(ctx: str) -> str:
        if any(w in ctx for w in ("表情", "神态", "微表情", "expression")):
            return "expression"
        if any(w in ctx for w in ("说话", "语气", "台词", "口吻", "speech")):
            return "speech"
        return "personality"

    def _add(ch: str, wk: str, ctx: str) -> None:
        c = re.sub(r"[，,。；;！？!?.：:「」\"'（）()]+$", "", ch).strip()
        c = re.sub(r"(?:的人格|的性格|的风格|那样|一样|类似).*$", "", c).strip()
        w = wk.strip("《》 ")
        if not c or len(c) > 20 or c in ("性格", "声音", "风格", "角色", "人物", "感觉", "气质"):
            return
        key = (w.lower(), c.lower())
        if key in seen:
            return
        seen.add(key)
        found.append({"character": c, "work": w, "aspect": _aspect_for(ctx), "weight": 1.0, "notes": ""})

    for m in re.finditer(r"《([^》]{1,30})》\s*(?:的)?\s*([^\s，,。；;！？!?、]{1,18})", t):
        _add(m.group(2), m.group(1), t[max(0, m.start() - 12) : min(len(t), m.end() + 20)])

    for m in re.finditer(r"(?:喜欢|参考|类似|像)\s*([^\s《》的，,。；;:：]{2,18})的([^\s，,。；;！？!?、]{1,14})", t):
        wk, ch = m.group(1), m.group(2)
        if wk in ("这个", "那个", "她", "他", "我", "你", "原创", "自然", "可爱", "自然可爱", "活泼", "安静"):
            continue
        _add(ch, wk, t[max(0, m.start() - 12) : min(len(t), m.end() + 20)])

    for m in re.finditer(r"(?:参考(?:角色|人物)|喜欢的(?:角色|人物)|reference\s*character)\s*[:：]\s*([^，,。；;\n]+)", t, re.I):
        ent = _normalize_ref_entry(m.group(1), _aspect_for(t[max(0, m.start() - 8) : min(len(t), m.end() + 20)]))
        if ent:
            _add(ent["character"], ent["work"], ent["aspect"])

    return found


def parse_user_hints(
    user_hints: str | dict | None = None,
    voice_hints: str | None = None,
    traits: str | None = None,
    relationship: str | None = None,
    ref_chars: list[str] | str | None = None,
    speech_refs: list[str] | str | None = None,
    expression_refs: list[str] | str | None = None,
    interaction_prefs: str | list[str] | None = None,
    user_constraints: str | list[str] | None = None,
    locked_traits: str | list[str] | None = None,
) -> dict[str, Any]:
    """Normalize arbitrary sparse user hints & V3-002A reference inputs into structured `user_facts`."""
    facts: dict[str, Any] = {
        "personality": [],
        "voice": [],
        "voice_preferences": [],
        "relationship": [],
        "likes": [],
        "dislikes": [],
        "interaction_preferences": [],
        "user_constraints": [],
        "locked_traits": [],
        "personality_references": [],
        "speech_references": [],
        "expression_inspirations": [],
        "notes": [],
    }
    if isinstance(user_hints, dict):
        for k, v in user_hints.items():
            lk = k.strip().lower()
            if lk in ("personality", "traits", "核心性格", "性格", "性格特征"):
                facts["personality"].extend(_split_list(v))
            elif lk in ("voice", "sound", "voice_preferences", "voice_preference", "声音", "声音偏好", "音色"):
                facts["voice"].extend(_split_list(v))
            elif lk in ("relationship", "relation", "关系", "称呼"):
                facts["relationship"].extend(_split_list(v))
            elif lk in ("likes", "喜好"):
                facts["likes"].extend(_split_list(v))
            elif lk in ("dislikes", "厌恶", "讨厌"):
                facts["dislikes"].extend(_split_list(v))
            elif lk in ("interaction_preferences", "interaction", "互动需求", "互动偏好"):
                facts["interaction_preferences"].extend(_split_list(v))
            elif lk in ("user_constraints", "constraints", "约束", "要求", "禁忌"):
                facts["user_constraints"].extend(_split_list(v))
            elif lk in ("locked_traits", "锁定特质", "锁定性格"):
                facts["locked_traits"].extend(_split_list(v))
            elif lk in ("personality_references", "references", "ref_chars", "参考角色", "喜欢的角色"):
                arr = v if isinstance(v, list) else _split_list(v)
                for it in arr:
                    ent = _normalize_ref_entry(it, "personality")
                    if ent:
                        facts["personality_references"].append(ent)
            elif lk in ("speech_references", "speech_refs", "语言参考"):
                arr = v if isinstance(v, list) else _split_list(v)
                for it in arr:
                    ent = _normalize_ref_entry(it, "speech")
                    if ent:
                        facts["speech_references"].append(ent)
            elif lk in ("expression_inspirations", "expression_refs", "表情参考"):
                arr = v if isinstance(v, list) else _split_list(v)
                for it in arr:
                    ent = _normalize_ref_entry(it, "expression")
                    if ent:
                        facts["expression_inspirations"].append(ent)
            else:
                facts["notes"].extend(_split_list(v))
    elif isinstance(user_hints, str) and user_hints.strip():
        txt = user_hints.strip()
        for ent in extract_reference_mentions(txt):
            if ent["aspect"] == "speech":
                facts["speech_references"].append(ent)
            elif ent["aspect"] == "expression":
                facts["expression_inspirations"].append(ent)
            else:
                facts["personality_references"].append(ent)
        for seg in re.split(r"[;；\n]+", txt):
            s = seg.strip()
            if not s:
                continue
            m = re.match(r"^(?:核心)?(性格|性格特征|personality|traits)\s*[:：]\s*(.+)$", s, re.I)
            if m:
                facts["personality"].extend(_split_list(m.group(2)))
                continue
            m = re.match(r"^(声音(?:偏好)?|音色|语音|voice|sound)\s*[:：]\s*(.+)$", s, re.I)
            if m:
                facts["voice"].extend(_split_list(m.group(2)))
                continue
            m = re.match(r"^(关系|定位|称呼|relationship)\s*[:：]\s*(.+)$", s, re.I)
            if m:
                facts["relationship"].extend(_split_list(m.group(2)))
                continue
            m = re.match(r"^(互动(?:需求|偏好)|interaction)\s*[:：]\s*(.+)$", s, re.I)
            if m:
                facts["interaction_preferences"].extend(_split_list(m.group(2)))
                continue
            m = re.match(r"^(约束|限制|禁忌|constraints?)\s*[:：]\s*(.+)$", s, re.I)
            if m:
                facts["user_constraints"].extend(_split_list(m.group(2)))
                continue
            m = re.match(r"^(?:参考(?:角色|人物)|喜欢的(?:角色|人物))\s*[:：]\s*(.+)$", s, re.I)
            if m:
                continue  # already parsed by extract_reference_mentions
            m = re.match(r"^(喜好|喜欢|likes)\s*[:：]\s*(.+)$", s, re.I)
            if m:
                facts["likes"].extend(_split_list(m.group(2)))
                continue
            m = re.match(r"^(厌恶|讨厌|dislikes)\s*[:：]\s*(.+)$", s, re.I)
            if m:
                facts["dislikes"].extend(_split_list(m.group(2)))
                continue
            # If segment was a natural-language reference sentence, store in notes rather than polluting trait list
            if any(w in s for w in ("参考", "类似", "《", "希望这个原创角色")):
                facts["notes"].append(s)
            else:
                facts["personality"].extend(_split_list(s))

    for raw_r in (_split_list(ref_chars) if not isinstance(ref_chars, list) else ref_chars):
        ent = _normalize_ref_entry(raw_r, "personality")
        if ent:
            facts["personality_references"].append(ent)
    for raw_r in (_split_list(speech_refs) if not isinstance(speech_refs, list) else speech_refs):
        ent = _normalize_ref_entry(raw_r, "speech")
        if ent:
            facts["speech_references"].append(ent)
    for raw_r in (_split_list(expression_refs) if not isinstance(expression_refs, list) else expression_refs):
        ent = _normalize_ref_entry(raw_r, "expression")
        if ent:
            facts["expression_inspirations"].append(ent)

    facts["personality"].extend(_split_list(traits))
    facts["voice"].extend(_split_list(voice_hints))
    facts["voice_preferences"] = list(facts["voice"])
    facts["relationship"].extend(_split_list(relationship))
    facts["interaction_preferences"].extend(_split_list(interaction_prefs))
    facts["user_constraints"].extend(_split_list(user_constraints))
    facts["locked_traits"].extend(_split_list(locked_traits))
    for lt in facts["locked_traits"]:
        if lt not in facts["personality"]:
            facts["personality"].insert(0, lt)

    for k in ("personality", "voice", "voice_preferences", "relationship", "likes", "dislikes", "interaction_preferences", "user_constraints", "locked_traits", "notes"):
        facts[k] = list(dict.fromkeys(facts[k]))
    for rk in ("personality_references", "speech_references", "expression_inspirations"):
        seen_r: set[tuple[str, str]] = set()
        dedup: list[dict[str, Any]] = []
        for ent in facts[rk]:
            if not isinstance(ent, dict) or not ent.get("character"):
                continue
            key = (str(ent.get("work", "")).lower(), str(ent["character"]).lower())
            if key not in seen_r:
                seen_r.add(key)
                dedup.append(ent)
        facts[rk] = dedup
    return facts


def normalize_reference_dossiers(
    refs: list[dict[str, Any]],
    research_data: dict[str, Any] | list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build normalized 9-dimension reference character dossiers with strict epistemic separation."""
    provided_list: list[dict[str, Any]] = []
    if isinstance(research_data, dict):
        if isinstance(research_data.get("dossiers"), list):
            provided_list = [x for x in research_data["dossiers"] if isinstance(x, dict)]
        elif research_data.get("character") or research_data.get("dimensions"):
            provided_list = [research_data]
    elif isinstance(research_data, list):
        provided_list = [x for x in research_data if isinstance(x, dict)]

    by_key = {(str(d.get("work", "")).strip().lower(), str(d.get("character", "")).strip().lower()): d for d in provided_list}
    by_name = {str(d.get("character", "")).strip().lower(): d for d in provided_list}

    dim_keys = (
        "core_traits", "motivations", "emotional_expression", "adversity_response",
        "social_habits", "contrast_and_flaws", "speech_rhythm_and_style",
        "situational_patterns", "abstract_voice_impression",
    )
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    all_refs = list(refs) + [
        {"character": d.get("character", ""), "work": d.get("work", ""), "aspect": d.get("aspect", "personality")}
        for d in provided_list if d.get("character")
    ]
    for r in all_refs:
        ch = str(r.get("character", "")).strip()
        wk = str(r.get("work", "")).strip()
        if not ch:
            continue
        key = (wk.lower(), ch.lower())
        if key in seen:
            continue
        seen.add(key)
        src = by_key.get(key) or by_name.get(ch.lower()) or {}
        raw_dims = src.get("dimensions") if isinstance(src.get("dimensions"), dict) else {}
        dims = {dk: raw_dims.get(dk, src.get(dk, "unknown / needs verification")) for dk in dim_keys}
        verified = bool(src) and any(str(v).strip() not in ("", "unknown", "unknown / needs verification") for v in dims.values())
        out.append({
            "character": ch,
            "work": wk,
            "aspect": str(r.get("aspect") or src.get("aspect") or "personality"),
            "research_status": "verified_external_research" if verified else "unverified_placeholder",
            "dimensions": dims,
            "confirmed_facts": _split_list(src.get("confirmed_facts")),
            "behavioral_inferences": _split_list(src.get("behavioral_inferences")),
            "uncertainties": _split_list(src.get("uncertainties")) or ([] if verified else ["尚未提供外部核验资料，请先联网检索官方设定或传入 --ref-research-json。"]),
            "sources": _split_list(src.get("sources")),
            "excluded_canon_elements": list(dict.fromkeys(DEFAULT_EXCLUDED_CANON_ELEMENTS + _split_list(src.get("excluded_canon_elements")))),
            "forbidden_visual_terms": list(dict.fromkeys([ch] + ([wk] if wk else []) + _split_list(src.get("forbidden_visual_terms")))),
        })
    return out


def check_reference_leakage(text: str, dossiers: list[dict[str, Any]]) -> list[str]:
    """Detect whether reference character names or forbidden visual/canon terms leaked into image prompts."""
    hits: list[str] = []
    if not text or not dossiers:
        return hits
    low = text.lower()
    for d in dossiers:
        for term in (d.get("forbidden_visual_terms") or []):
            ts = str(term or "").strip()
            if len(ts) >= 2 and ts.lower() in low and ts not in hits:
                hits.append(ts)
    return hits


def render_persona_preview_markdown(
    profile: dict[str, Any],
    plan: dict[str, Any],
    *,
    voice_cfg: dict[str, Any] | None = None,
    dossiers: list[dict[str, Any]] | None = None,
) -> str:
    """Render a concise low-cost Stage 0 preview report before generating full expression art sheets."""
    disp = profile.get("display_name") or {}
    name_zh = disp.get("zh") or profile.get("character_id", "")
    name_en = disp.get("en") or ""
    cid = profile.get("character_id", "")
    cmeta = profile.get("creation_meta") or {}
    pers = profile.get("personality") or {}
    contrast = pers.get("contrast") or {}
    speech = pers.get("speech_style") or {}
    rel = profile.get("user_relationship") or {}
    vp = profile.get("voice_profile") or {}
    idle = profile.get("idle_and_proactivity") or {}
    sit = profile.get("situational_reactions") or {}

    lines = [
        f"# Stage 0 低成本预览 — {name_zh}（{name_en} / `{cid}`）",
        "",
        f"> **模式**：`{cmeta.get('mode', 'unknown')}` ｜ **生成来源**：`{cmeta.get('generator', 'unknown')}` ｜ **是否原创**：`{cmeta.get('is_original', True)}`",
        "> 修改性格、语音或表情规划**不会**触碰 `assets/` 视觉拆层与 WebGL2 骨架，可随时按需增量重建。",
        "",
        "## 1. 简洁人格档案",
        f"- **核心定位**：{pers.get('archetype', '')}",
        f"- **核心特质**：{' / '.join(pers.get('core_traits') or [])}",
        f"- **性格反差**：外在「{contrast.get('surface', '')}」 ↔ 内在「{contrast.get('inner', '')}」",
        f"- **喜好**：{'、'.join(pers.get('likes') or [])} ｜ **厌恶**：{'、'.join(pers.get('dislikes') or [])}",
        f"- **习惯**：{'；'.join(pers.get('habits') or [])}",
        f"- **小缺点**：{'；'.join(pers.get('flaws') or [])}",
        f"- **与用户关系**：{rel.get('role', '')}（称呼「{rel.get('address_user_as', '你')}」，{rel.get('dynamic', '')}）",
        f"- **语气与节奏**：{speech.get('tone', '')} ｜ {speech.get('sentence_rhythm', '')}",
        f"- **待机气质**：能量 `{idle.get('energy_level', 'medium')}`，呼吸 `{idle.get('breath_speed', 1.42)}`，晃动 `{idle.get('head_sway_amp', 0.17)}`，眨眼 `{idle.get('blink_interval_min', 2.8)}–{idle.get('blink_interval_max', 5.6)}s`",
        "",
    ]

    if dossiers:
        lines.append("### 参考角色灵感融合（仅继承抽象特质，严禁复制姓名/外貌/剧情/台词库/声优）")
        for d in dossiers:
            wk = f"《{d['work']}》" if d.get("work") else ""
            lines.append(f"- {wk}{d['character']}（影响维度：`{d.get('aspect', 'personality')}`，核验状态：`{d.get('research_status')}`）")
        lines.append("")

    lines.extend(["## 2. 典型场景模拟对话（低成本预览）", ""])
    sample_scenarios = [
        ("daily", "日常寒暄"),
        ("serious", "认真讨论"),
        ("comfort", "情绪安慰"),
        ("tired", "深夜疲惫"),
        ("head_pat", "摸头互动"),
    ]
    shown = 0
    for sk, slbl in sample_scenarios:
        rv = sit.get(sk) or {}
        s_arr = rv.get("sample_lines") or []
        if s_arr:
            lines.append(f"- **{slbl}**（倾向表情 `{rv.get('preferred_expression', '')}`）：「{s_arr[0]}」")
            shown += 1
    if shown == 0:
        lines.append("- （尚无示例台词，可使用 `--auto-llm` 或网页提示词补全。）")
    lines.append("")

    lines.extend([
        f"## 3. 专属表情规划清单（共 {len(plan.get('expressions') or [])} 套，网格 `{plan.get('grid', [2, 2])[0]}×{plan.get('grid', [2, 2])[1]}`，默认 `{plan.get('default_preset')}`，摸头 `{plan.get('headrub_preset')}`，戳一戳 `{plan.get('poke_preset')}`）",
        "",
    ])
    ep = profile.get("expression_profile") or {}
    rs = ep.get("reaction_speed") or plan.get("reaction_speed") or {}
    smap = ep.get("expression_style_map") or plan.get("expression_style_map") or {}
    omitted = ep.get("omitted_emotions") or plan.get("omitted_emotions") or []
    if rs:
        lines.append(
            f"- **反应速度档位**：`{rs.get('preset', 'measured')}`"
            f"（参数混合 `{rs.get('param_blend_rate', 8.5)}`，淡入/淡出 `{rs.get('overlay_fade_in_s', 0.154)}s / {rs.get('overlay_fade_out_s', 0.22)}s`，"
            f"头部弹簧 `{rs.get('head_stiffness_scale', 1.0)}×`，回落延迟 `{rs.get('return_to_base_delay_s', 1.2)}s`）"
        )
    if smap:
        lines.append("- **同情绪差异化表达习惯**：")
        for sk in ("when_angry", "when_happy", "when_sad", "when_shy", "when_surprised", "when_affectionate"):
            if smap.get(sk):
                lines.append(f"  - `{sk}`：{smap[sk]}")
    if omitted:
        lines.append(f"- **刻意省略的情绪（不硬凑模板格）**：{'；'.join(str(x) for x in omitted)}")
    lines.extend([
        "",
        "| ID | 编号 | 名称 | 分类 | 强度 | 语气 | 触发场景 |",
        "|---|---|---|---|---:|---|---|",
    ])
    for it in (plan.get("expressions") or []):
        trigs = "、".join(it.get("trigger_conditions") or [])
        st = (it.get("voice_style") or {}).get("speechTone", "neutral")
        lines.append(f"| `{it['id']}` | {it.get('code', '')} | {it.get('label', '')} | {it.get('category', '')} | {it.get('intensity', 0.5):.1f} | {st} | {trigs} |")
    lines.append("")

    lines.extend([
        "## 4. 声音画像与候选音色（严禁声优克隆）",
        f"- **目标声线**：{vp.get('summary', '')}（语种 `{vp.get('language', 'zh-CN')}`，年龄感 `{vp.get('age_feel', 'teen')}`，音高 `{vp.get('pitch', 'medium')}`，音质 `{vp.get('timbre', 'natural')}`）",
    ])
    if voice_cfg and voice_cfg.get("candidates"):
        lines.append(f"- **当前默认选中**：`{voice_cfg.get('selected_voice_id', '')}`")
        for c in voice_cfg["candidates"][:4]:
            pros = c.get("recommended_prosody") or {}
            ptxt = f"rate={pros.get('rate', '+0%')}, pitch={pros.get('pitch', '+0Hz')}" if pros else "mute"
            lines.append(f"  - `{c.get('id')}` — {c.get('label', '')}（评分 {c.get('score', 0)}，{ptxt}）")
    else:
        lines.append(f"- 尚未执行音色匹配，运行：`python tools/demon_workflow.py match-voice --char {cid} --audition`")
    lines.append("")
    lines.extend([
        "## 5. 按需增量重建命令（不重跑拆层与 WebGL2 编译）",
        "```bash",
        f"# 锁定已满意字段后重生成其余设定（示例）",
        f"python tools/demon_workflow.py lock-persona --char {cid} --lock personality.core_traits,voice_profile",
        f"# 仅更新运行人设 / 音色 / 程序化表情方案（不改 assets/）",
        f"python tools/demon_workflow.py install-profile --char {cid}",
        f"python tools/demon_workflow.py match-voice --char {cid} --audition",
        f"python tools/demon_workflow.py compile-expression-plan --char {cid}",
        "```",
        "",
    ])
    return "\n".join(lines)


def infer_voice_profile_from_hints(user_facts: dict[str, Any], energy_axis: str = "balanced") -> dict[str, Any]:
    """Derive a structured voice profile from explicit user voice hints + general energy axis."""
    voice_items = list(user_facts.get("voice") or [])
    pers_items = list(user_facts.get("personality") or [])
    joined = " ".join(voice_items + pers_items).lower()
    voice_joined = " ".join(voice_items).lower()

    pitch = "medium"
    timbre = "clear"
    pace = "medium"
    energy = "medium"
    age_feel = "teen"
    language = "zh-CN"
    tags: list[str] = []

    if any(w in joined for w in ("日语", "日文", "japanese", "ja-jp")):
        language = "ja-JP"
    elif any(w in joined for w in ("英文", "英语", "english", "en-us")):
        language = "en-US"

    if any(w in voice_joined for w in ("萝莉", "幼", "少女感", "童声", "稚嫩", "loli", "childlike", "young")):
        age_feel = "young"
        pitch = "high"
        tags.extend(["young", "high_pitch"])
    if any(w in voice_joined for w in ("可爱", "cute", "萌")):
        tags.append("cute")
    elif any(w in voice_joined for w in ("御姐", "成熟", "低沉", "大姐姐", "mature", "deep")):
        age_feel = "adult"
        pitch = "low"
        tags.extend(["mature", "low_pitch"])
    elif any(w in voice_joined for w in ("少年", "男声", "male", "boy")):
        age_feel = "teen_male"
        tags.append("male")

    if any(w in voice_joined for w in ("清脆", "清亮", "明亮", "脆", "crisp", "bright")):
        timbre = "crisp"
        tags.extend(["crisp", "bright"])
    elif any(w in voice_joined for w in ("自然", "干净", "natural", "clean")):
        timbre = "natural"
        tags.append("natural")
    elif any(w in voice_joined for w in ("软", "轻柔", "温柔", "气声", "soft", "gentle", "breathy")):
        timbre = "soft"
        tags.extend(["soft", "gentle"])
    elif any(w in voice_joined for w in ("冷", "沙哑", "清冷", "平淡", "cool", "dry")):
        timbre = "cool"
        tags.extend(["cool", "dry"])

    if "自然" in voice_joined and "natural" not in tags:
        tags.append("natural")

    if energy_axis == "bright" or any(w in joined for w in ("活泼", "开朗", "元气", "热情", "外向", "bright", "lively")):
        energy = "high"
        pace = "fast"
        if pitch == "medium":
            pitch = "medium_high"
        tags.extend(["lively", "energetic"])
    elif energy_axis == "low" or any(w in joined for w in ("安静", "慵懒", "懒散", "毒舌", "冷淡", "慢", "quiet", "lazy", "dry")):
        energy = "low"
        pace = "slow"
        if pitch == "medium" and age_feel != "young":
            pitch = "medium_low"
        if timbre == "clear":
            timbre = "cool"
        tags.extend(["calm", "lazy" if "慵懒" in joined or "lazy" in joined else "composed"])
        if any(w in joined for w in ("毒舌", "吐槽", "sarcastic", "dry", "sharp")):
            tags.append("dry")
    else:
        tags.extend(["balanced", "warm"])

    dedup_tags = list(dict.fromkeys(tags))
    summary = "、".join(voice_items) if voice_items else f"{language} · {age_feel} / {pitch} / {timbre} / {energy}"
    return {
        "summary": summary,
        "pitch": pitch,
        "timbre": timbre,
        "pace": pace,
        "energy": energy,
        "age_feel": age_feel,
        "language": language,
        "tags": dedup_tags,
        "user_specified": voice_items,
        "cloning_allowed": False,
        "source": "user_fact" if voice_items else "ai_created",
    }


def _detect_energy_axis(user_facts: dict[str, Any]) -> str:
    txt = " ".join(
        list(user_facts.get("personality") or [])
        + list(user_facts.get("voice") or [])
        + list(user_facts.get("notes") or [])
    ).lower()
    bright_hits = sum(1 for w in ("活泼", "开朗", "元气", "阳光", "外向", "热情", "搞怪", "lively", "cheerful", "energetic") if w in txt)
    low_hits = sum(1 for w in ("安静", "慵懒", "懒散", "冷淡", "三无", "毒舌", "淡定", "内向", "慢热", "quiet", "lazy", "aloof", "dry", "deadpan") if w in txt)
    if bright_hits > low_hits:
        return "bright"
    if low_hits > bright_hits:
        return "low"
    return "balanced"


def build_rig_params_from_tags(tags: list[str], speech_tone: str = "neutral", motion: dict | None = None) -> dict[str, Any]:
    """Generate clean 20-parameter WebGL2 micro-expression defaults from semantic tags."""
    tset = {str(t).strip().lower() for t in tags}
    p: dict[str, Any] = {
        "browLY": 0.0, "browRY": 0.0, "browLRot": 0.0, "browRRot": 0.0, "browLCurve": 0.0, "browRCurve": 0.0,
        "eyeSquint": 0.0, "happyEye": 0.0, "closedHappy": 0.0, "closedCalm": 0.0,
        "irisScale": 1.0, "eyeSparkle": 0.20, "blush": 0.04, "blushLines": 0.0,
        "tears": 0.0, "sweat": 0.0, "gazeAvertX": 0.0, "gazeAvertY": 0.0,
        "headTilt": 0.0, "headPitch": 0.0, "shiver": 0.0,
    }
    if tset & {"laugh", "headrub", "bliss", "cozy_happy", "delighted"}:
        p.update(browLY=-6.0, browRY=-6.0, browLRot=-0.09, browRRot=0.09, browLCurve=4.6, browRCurve=4.6, closedHappy=1.0, blush=0.42, headTilt=0.048, headPitch=-0.06, eyeSparkle=0.0)
    elif tset & {"happy", "grin", "cheerful", "warm", "excited", "sparkle"}:
        p.update(browLY=-4.8, browRY=-4.8, browLRot=-0.06, browRRot=0.06, browLCurve=3.8, browRCurve=3.8, happyEye=0.22, irisScale=1.05, eyeSparkle=0.88 if "sparkle" in tset else 0.65, blush=0.30, headTilt=0.040, headPitch=-0.08)
    elif tset & {"smug", "tease", "smirk", "playful", "mischief", "wink"}:
        p.update(browLY=-3.8, browRY=1.6, browLRot=-0.06, browRRot=-0.04, browLCurve=3.2, browRCurve=0.6, eyeSquint=0.18, happyEye=0.14, irisScale=1.02, eyeSparkle=0.64, blush=0.16, headTilt=0.044, headPitch=-0.07)
    elif tset & {"comfort", "gentle", "soft", "kind", "listen", "empathy"}:
        p.update(browLY=-1.6, browRY=-1.6, browLRot=-0.10, browRRot=0.10, browLCurve=2.2, browRCurve=2.2, eyeSquint=0.06, happyEye=0.12, irisScale=1.03, eyeSparkle=0.45, blush=0.18, headTilt=0.032, headPitch=0.04)
    elif tset & {"shy", "flustered", "blush", "embarrassed"}:
        p.update(browLY=-1.4, browRY=-1.4, browLRot=-0.18, browRRot=0.18, browLCurve=3.0, browRCurve=3.0, eyeSquint=0.12, irisScale=1.05, eyeSparkle=0.65, blush=0.82, blushLines=0.55, gazeAvertX=4.0, gazeAvertY=1.2, headTilt=-0.038, headPitch=0.14)
    elif tset & {"sleepy", "tired", "yawn", "drowsy", "rest", "lazy_closed"}:
        closed = 0.85 if tset & {"rest", "lazy_closed"} else 0.0
        p.update(browLY=2.0, browRY=2.0, browLRot=-0.10, browRRot=0.10, browLCurve=0.8, browRCurve=0.8, eyeSquint=0.38 if not closed else 0.0, closedCalm=closed, eyeSparkle=0.05, blush=0.08, gazeAvertY=1.2, headTilt=0.045, headPitch=0.15)
    elif tset & {"deadpan", "lazy", "dry", "unimpressed", "sigh", "skeptical"}:
        p.update(browLY=2.6, browRY=2.6, browLRot=0.04, browRRot=-0.04, browLCurve=-1.2, browRCurve=-1.2, eyeSquint=0.32, irisScale=0.95, eyeSparkle=0.06, blush=0.0, gazeAvertX=-2.4, gazeAvertY=0.4, headTilt=-0.022, headPitch=0.04)
    elif tset & {"annoyed", "poke", "pout", "sulk", "angry", "sharp"}:
        p.update(browLY=5.6, browRY=5.6, browLRot=0.18, browRRot=-0.18, browLCurve=-3.4, browRCurve=-3.4, eyeSquint=0.20, irisScale=0.92, eyeSparkle=0.0, blush=0.22, gazeAvertX=-1.8, headTilt=-0.036, headPitch=0.07)
    elif tset & {"sad", "teary", "worried", "cry", "gloom"}:
        p.update(browLY=-0.6, browRY=-0.6, browLRot=-0.19, browRRot=0.19, browLCurve=2.4, browRCurve=2.4, eyeSquint=0.14, irisScale=1.04, eyeSparkle=0.48, blush=0.22, tears=0.65 if tset & {"teary", "cry"} else 0.0, gazeAvertY=1.4, headTilt=-0.034, headPitch=0.14, shiver=0.22 if "cry" in tset else 0.0)
    elif tset & {"surprised", "shock", "startled", "huh"}:
        p.update(browLY=-8.0, browRY=-8.0, browLRot=-0.10, browRRot=0.10, browLCurve=5.2, browRCurve=5.2, eyeSquint=-0.24, irisScale=0.82, eyeSparkle=0.38, blush=0.12, headTilt=0.020, headPitch=-0.12)
    elif tset & {"serious", "focus", "calm_firm", "determined", "think", "curious"}:
        if "curious" in tset or "think" in tset:
            p.update(browLY=-2.8, browRY=0.6, browLRot=-0.08, browRRot=0.04, browLCurve=2.2, browRCurve=0.2, irisScale=1.03, eyeSparkle=0.48, gazeAvertX=1.8, gazeAvertY=-0.8, headTilt=0.046, headPitch=-0.04)
        else:
            p.update(browLY=2.4, browRY=2.4, browLRot=0.10, browRRot=-0.10, browLCurve=-1.6, browRCurve=-1.6, eyeSquint=0.10, irisScale=0.96, eyeSparkle=0.20, blush=0.0, headTilt=-0.014, headPitch=-0.09)
    elif speech_tone == "happy":
        p.update(happyEye=0.12, eyeSparkle=0.45, blush=0.16)
    elif speech_tone == "angry":
        p.update(browLY=3.8, browRY=3.8, browLRot=0.12, browRRot=-0.12, eyeSquint=0.14)

    if isinstance(motion, dict):
        for k in ("headTilt", "headPitch", "shiver"):
            if k in motion and motion[k] is not None:
                p[k] = float(motion[k])
    return p


def sanitize_expression_plan(
    raw_exprs: list[dict[str, Any]],
    *,
    char_id: str,
    name_zh: str,
    name_en: str,
    default_hint: str = "",
    headrub_hint: str = "",
    poke_hint: str = "",
    style_summary: str = "",
    forbidden_fx: list[str] | None = None,
    grid: Any = (2, 2),
    expression_profile: dict[str, Any] | None = None,
    omitted_emotions: list[Any] | None = None,
    composites: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Validate and normalize a character-specific decoupled `expression_plan.json` (schema 3.0.0)."""
    seen_ids: set[str] = set()
    cat_counters = {c: 0 for c in VALID_CATEGORIES}
    cat_prefix = {"base": "B", "personality": "P", "signature": "S", "canon": "K", "subtle": "U", "custom": "X"}
    items: list[dict[str, Any]] = []
    global_forbidden = list(dict.fromkeys((forbidden_fx or []) + DEFAULT_FORBIDDEN_FX))

    for idx, raw in enumerate(raw_exprs[:MAX_EXPRESSIONS_PER_PLAN]):
        if not isinstance(raw, dict):
            continue
        base_id = slugify_expr_id(str(raw.get("id") or f"expr_{idx+1:02d}"), f"expr_{idx+1:02d}")
        eid = base_id
        suffix = 2
        while eid in seen_ids:
            eid = f"{base_id[:44]}_{suffix}"
            suffix += 1
        seen_ids.add(eid)

        cat = str(raw.get("category") or ("base" if idx == 0 else "personality")).strip().lower()
        if cat not in VALID_CATEGORIES:
            cat = "personality"
        cat_counters[cat] += 1
        default_code = f"{cat_prefix[cat]}{cat_counters[cat]:02d}"
        code = str(raw.get("code") or default_code).strip().upper()[:8]

        mode = str(raw.get("mode") or ("base_live" if idx == 0 else "overlay")).strip().lower()
        if mode not in ("base_live", "overlay", "procedural"):
            mode = "overlay"

        tags = [str(t).strip().lower() for t in _split_list(raw.get("semantic_tags") or raw.get("tags"))]
        if idx == 0 and "neutral" not in tags and "default" not in tags:
            tags.insert(0, "neutral")

        vs_raw = raw.get("voice_style") if isinstance(raw.get("voice_style"), dict) else {}
        speech_tone = str(vs_raw.get("speechTone") or vs_raw.get("speech_tone") or raw.get("speechTone") or "neutral").strip().lower()
        if speech_tone not in VALID_SPEECH_TONES:
            speech_tone = "neutral"
        voice_style = {
            "speechTone": speech_tone,
            "rate_delta": str(vs_raw.get("rate_delta") or "+0%").strip(),
            "pitch_delta": str(vs_raw.get("pitch_delta") or "+0Hz").strip(),
            "energy": str(vs_raw.get("energy") or "medium").strip().lower(),
        }

        m_raw = raw.get("motion") if isinstance(raw.get("motion"), dict) else {}
        motion = {
            "blinkable": bool(m_raw.get("blinkable", not bool(set(tags) & {"laugh", "wink", "cry", "rest", "lazy_closed"}))),
            "shiver": float(m_raw.get("shiver", raw.get("shiver", 0.0)) or 0.0),
            "headTilt": float(m_raw.get("headTilt", raw.get("headTilt", 0.0)) or 0.0),
            "headPitch": float(m_raw.get("headPitch", raw.get("headPitch", 0.0)) or 0.0),
            "impulse_rot": float(m_raw.get("impulse_rot", 0.0) or 0.0),
            "impulse_bounce": float(m_raw.get("impulse_bounce", 0.0) or 0.0),
            "particles": m_raw.get("particles") if m_raw.get("particles") in (None, "", "headrub", "angry", "sparkle", "soft") else None,
        }
        if motion["particles"] == "":
            motion["particles"] = None

        rig_params = build_rig_params_from_tags(tags, speech_tone, motion)
        if isinstance(raw.get("rig_params"), dict):
            for rk, rv in raw["rig_params"].items():
                if rk in rig_params and isinstance(rv, (int, float)):
                    rig_params[rk] = float(rv)
        # Keep motion headTilt/headPitch/shiver aligned with rig_params if motion omitted them
        for mk in ("headTilt", "headPitch", "shiver"):
            if mk not in m_raw and mk not in raw:
                motion[mk] = rig_params[mk]

        mouth_raw = raw.get("mouth") if isinstance(raw.get("mouth"), dict) else {}
        mouth_id = str(mouth_raw.get("mouth_id") or (raw.get("mouth") if isinstance(raw.get("mouth"), str) else "mouth_closed")).strip().lower()
        if not mouth_id.startswith("mouth_"):
            mouth_id = "mouth_" + slugify_expr_id(mouth_id, "closed")
        mouth_spec = {
            "mouth_id": mouth_id,
            "extract_mouth": bool(mouth_raw.get("extract_mouth", mode == "overlay" and mouth_id != "mouth_closed")),
            "wide_mouth": bool(mouth_raw.get("wide_mouth", mouth_id in ("mouth_open_cry", "mouth_open_shout"))),
            "mouth_rx": float(mouth_raw.get("mouth_rx", 56.0 if mouth_id in ("mouth_open_cry", "mouth_open_shout") else 48.0)),
            "mouth_ry": float(mouth_raw.get("mouth_ry", 42.0 if mouth_id in ("mouth_open_cry", "mouth_open_shout") else 34.0)),
            "label": str(mouth_raw.get("label") or STANDARD_MOUTH_LABELS.get(mouth_id, mouth_id.replace("mouth_", ""))).strip(),
        }

        vf_raw = raw.get("visual_features") if isinstance(raw.get("visual_features"), dict) else {}
        zh_prompt = str(vf_raw.get("zh") or raw.get("zh_prompt") or raw.get("desc") or "").strip()
        en_prompt = str(vf_raw.get("en") or raw.get("en_prompt") or zh_prompt).strip()
        vf = {
            "zh": zh_prompt,
            "en": en_prompt,
            "forbidden_fx": list(dict.fromkeys(_split_list(vf_raw.get("forbidden_fx")) + global_forbidden)),
        }

        label = str(raw.get("label") or eid).strip()[:12]
        triggers = _split_list(raw.get("trigger_conditions") or raw.get("triggers"))
        desc = str(raw.get("desc") or ("；".join(triggers) if triggers else label)).strip()

        fa_raw = raw.get("facial_anatomy") if isinstance(raw.get("facial_anatomy"), dict) else {}
        facial_anatomy = {
            "brows_and_lids": str(fa_raw.get("brows_and_lids") or "").strip(),
            "pupils_and_gaze": str(fa_raw.get("pupils_and_gaze") or "").strip(),
            "mouth_and_blush": str(fa_raw.get("mouth_and_blush") or "").strip(),
        }
        try:
            intensity = round(max(0.1, min(1.0, float(raw.get("intensity", 0.35 if mode == "base_live" else (0.75 if cat == "signature" else 0.55))))), 2)
        except Exception:
            intensity = 0.55

        tr_raw = raw.get("transition") if isinstance(raw.get("transition"), dict) else {}
        transition: dict[str, float] = {}
        if tr_raw:
            if "blend_rate" in tr_raw and tr_raw["blend_rate"] is not None:
                transition["blend_rate"] = _safe_float_clamp(tr_raw["blend_rate"], 1.5, 24.0, 8.5)
            if "overlay_fade_in_s" in tr_raw and tr_raw["overlay_fade_in_s"] is not None:
                transition["overlay_fade_in_s"] = _safe_float_clamp(tr_raw["overlay_fade_in_s"], 0.05, 1.0, 0.16)
            if "overlay_fade_out_s" in tr_raw and tr_raw["overlay_fade_out_s"] is not None:
                transition["overlay_fade_out_s"] = _safe_float_clamp(tr_raw["overlay_fade_out_s"], 0.05, 1.2, 0.22)
            if "hold_s" in tr_raw and tr_raw["hold_s"] is not None:
                transition["hold_s"] = _safe_float_clamp(tr_raw["hold_s"], 0.3, 12.0, 1.5)

        vc_raw = raw.get("viseme_chain")
        viseme_chain: list[str] = []
        if isinstance(vc_raw, list):
            for vm in vc_raw:
                vms = str(vm or "").strip().lower()
                if not vms:
                    continue
                if not vms.startswith("mouth_"):
                    vms = "mouth_" + slugify_expr_id(vms, "closed")
                if vms not in viseme_chain:
                    viseme_chain.append(vms)
                if len(viseme_chain) >= 8:
                    break

        sr_raw = raw.get("source_reference")
        source_reference: Any = None
        if isinstance(sr_raw, dict):
            source_reference = {
                "kind": str(sr_raw.get("kind") or "reference").strip(),
                "label": str(sr_raw.get("label") or "").strip(),
                "file": str(sr_raw.get("file") or "").strip(),
                "note": str(sr_raw.get("note") or "").strip(),
            }
            if not any(source_reference.values()):
                source_reference = None
        elif isinstance(sr_raw, str) and sr_raw.strip():
            source_reference = sr_raw.strip()

        entry_obj: dict[str, Any] = {
            "id": eid,
            "code": code,
            "label": label,
            "category": cat,
            "mode": mode,
            "intensity": intensity,
            "semantic_tags": tags,
            "trigger_conditions": triggers or [label],
            "desc": desc,
            "facial_anatomy": facial_anatomy,
            "visual_features": vf,
            "mouth": mouth_spec,
            "voice_style": voice_style,
            "motion": motion,
            "rig_params": rig_params,
        }
        if transition:
            entry_obj["transition"] = transition
        if viseme_chain:
            entry_obj["viseme_chain"] = viseme_chain
        if source_reference is not None:
            entry_obj["source_reference"] = source_reference
        items.append(entry_obj)

    if not items:
        raise ValueError("Expression plan must contain at least 1 expression.")

    if not any(it["mode"] == "base_live" for it in items):
        items[0]["mode"] = "base_live"
        items[0]["category"] = "base"

    id_set = {it["id"] for it in items}

    def pick_by_tags(preferred: list[str], fallback: str) -> str:
        for tag in preferred:
            for it in items:
                if tag in it["semantic_tags"]:
                    return it["id"]
        return fallback

    default_preset = default_hint if default_hint in id_set else next((it["id"] for it in items if it["mode"] == "base_live"), items[0]["id"])
    headrub_preset = headrub_hint if headrub_hint in id_set else pick_by_tags(["headrub", "bliss", "cozy_happy", "shy", "comfort", "laugh", "happy"], default_preset)
    poke_preset = poke_hint if poke_hint in id_set else pick_by_tags(["poke", "annoyed", "pout", "sulk", "tease", "deadpan", "surprised"], default_preset)

    cols, rows = parse_grid_spec(grid)
    per_batch = cols * rows
    overlay_ids = [it["id"] for it in items if it["mode"] == "overlay"]
    batches: list[dict[str, Any]] = []
    if per_batch > 1:
        for b_idx in range(0, len(overlay_ids), per_batch):
            chunk = overlay_ids[b_idx : b_idx + per_batch]
            batches.append({
                "name": f"batch{len(batches) + 1}_raw",
                "grid": [cols, rows],
                "slots": chunk,
            })

    clean_composites: list[dict[str, Any]] = []
    for comp in (composites or []):
        if not isinstance(comp, dict):
            continue
        recipe = str(comp.get("recipe") or "").strip().lower()
        if recipe not in VALID_COMPOSITE_RECIPES:
            continue
        comp_id = slugify_expr_id(str(comp.get("id") or ""), f"comp_{len(clean_composites)+1}")
        if not comp_id:
            continue
        sources = [slugify_expr_id(str(s), "") for s in (comp.get("sources") or []) if str(s or "").strip()]
        sources = [s for s in sources if s]
        if len(sources) < 2:
            continue
        params = comp.get("params") if isinstance(comp.get("params"), dict) else {}
        clean_composites.append({
            "id": comp_id,
            "label": str(comp.get("label") or comp_id).strip()[:12],
            "recipe": recipe,
            "sources": sources[:2],
            "params": params,
            "category": str(comp.get("category") or "custom").strip().lower() if str(comp.get("category") or "custom").strip().lower() in VALID_CATEGORIES else "custom",
            "mouth": str(comp.get("mouth") or "mouth_closed").strip().lower(),
            "semantic_tags": [str(t).strip().lower() for t in _split_list(comp.get("semantic_tags"))],
            "desc": str(comp.get("desc") or "").strip(),
            "speechTone": str(comp.get("speechTone") or "neutral").strip().lower() if str(comp.get("speechTone") or "neutral").strip().lower() in VALID_SPEECH_TONES else "neutral",
        })

    ep = expression_profile if isinstance(expression_profile, dict) else {}
    merged_omitted = _normalize_omitted_emotions(omitted_emotions if omitted_emotions is not None else ep.get("omitted_emotions"))

    plan_out: dict[str, Any] = {
        "schema_version": "3.0.0",
        "character_id": char_id.strip().lower(),
        "display_name": {"zh": name_zh, "en": name_en},
        "generated_at_utc": utc_now_iso(),
        "style_summary": style_summary,
        "grid": [cols, rows],
        "default_preset": default_preset,
        "headrub_preset": headrub_preset,
        "poke_preset": poke_preset,
        "counts": {
            "total": len(items),
            "base": sum(1 for it in items if it["category"] == "base"),
            "personality": sum(1 for it in items if it["category"] == "personality"),
            "signature": sum(1 for it in items if it["category"] == "signature"),
            "canon": sum(1 for it in items if it["category"] == "canon"),
            "subtle": sum(1 for it in items if it["category"] == "subtle"),
            "custom": sum(1 for it in items if it["category"] == "custom"),
            "overlay_slots": len(overlay_ids),
            "composites": len(clean_composites),
        },
        "omitted_emotions": merged_omitted,
        "batches": batches,
        "composites": clean_composites,
        "expressions": items,
    }
    if isinstance(ep.get("reaction_speed"), dict) and ep["reaction_speed"]:
        plan_out["reaction_speed"] = dict(ep["reaction_speed"])
    if isinstance(ep.get("expression_style_map"), dict) and ep["expression_style_map"]:
        plan_out["expression_style_map"] = dict(ep["expression_style_map"])
    return plan_out


def compile_expression_plan_to_rig(
    plan: dict[str, Any],
    *,
    char_id: str = "",
    compiled_overlays: dict[str, str] | None = None,
    available_mouths: set[str] | None = None,
    include_uncompiled_as_procedural: bool = False,
) -> dict[str, Any]:
    """
    Convert an `expression_plan.json` (plus any compiled overlay/mouth paths) into a
    runtime-ready `expressions_rig.json` (schema v3, backward compatible with V2.5 renderer).
    """
    cid = (char_id or plan.get("character_id") or "").strip().lower()
    disp_zh = (plan.get("display_name") or {}).get("zh") or cid
    overlays = compiled_overlays or {}
    mouths = set(available_mouths) if available_mouths is not None else {
        "mouth_closed", "mouth_smile", "mouth_parted", "mouth_small_o",
        "mouth_open_soft", "mouth_open_happy", "mouth_open_shout", "mouth_grit",
    }

    presets: dict[str, dict[str, Any]] = {}
    mouth_ui_seen: set[str] = set()
    mouth_ui: list[dict[str, str]] = []
    overlay_used = 0
    procedural_used = 0

    for it in (plan.get("expressions") or []):
        eid = str(it.get("id", "")).strip()
        if not eid:
            continue
        mode = str(it.get("mode", "overlay")).strip().lower()
        ov_rel = overlays.get(eid)
        if mode == "overlay" and not ov_rel and not include_uncompiled_as_procedural:
            continue
        if ov_rel:
            overlay_used += 1
        elif mode != "base_live":
            procedural_used += 1

        mspec = it.get("mouth") if isinstance(it.get("mouth"), dict) else {}
        want_mouth = str(mspec.get("mouth_id") or "mouth_closed")
        if want_mouth not in mouths:
            # Map gracefully to nearest standard viseme
            fallback_map = {
                "mouth_cat": "mouth_smile",
                "mouth_smirk": "mouth_smile",
                "mouth_pout": "mouth_closed",
                "mouth_sulk": "mouth_grit",
                "mouth_dread": "mouth_small_o",
                "mouth_open_cry": "mouth_open_shout",
            }
            fb = fallback_map.get(want_mouth, "mouth_closed")
            want_mouth = fb if fb in mouths else ("mouth_closed" if "mouth_closed" in mouths else next(iter(sorted(mouths)), "mouth_closed"))

        if want_mouth in mouths and want_mouth not in mouth_ui_seen:
            mouth_ui_seen.add(want_mouth)
            mouth_ui.append({"id": want_mouth, "label": str(mspec.get("label") or STANDARD_MOUTH_LABELS.get(want_mouth, want_mouth))})

        vs = it.get("voice_style") if isinstance(it.get("voice_style"), dict) else {}
        mot = it.get("motion") if isinstance(it.get("motion"), dict) else {}
        rp = it.get("rig_params") if isinstance(it.get("rig_params"), dict) else {}
        defaults_rp = build_rig_params_from_tags(it.get("semantic_tags") or [], str(vs.get("speechTone") or "neutral"), mot)

        preset: dict[str, Any] = {
            "code": str(it.get("code") or eid.upper()[:6]),
            "label": str(it.get("label") or eid),
            "category": str(it.get("category") or "personality"),
            "intensity": float(it.get("intensity", 0.55) or 0.55),
            "desc": str(it.get("desc") or it.get("label") or eid),
            "semantic_tags": list(it.get("semantic_tags") or []),
            "trigger_conditions": list(it.get("trigger_conditions") or []),
            "facial_anatomy": dict(it.get("facial_anatomy") or {}),
            "speechTone": str(vs.get("speechTone") or "neutral"),
            "voice_style": {
                "speechTone": str(vs.get("speechTone") or "neutral"),
                "rate_delta": str(vs.get("rate_delta") or "+0%"),
                "pitch_delta": str(vs.get("pitch_delta") or "+0Hz"),
                "energy": str(vs.get("energy") or "medium"),
            },
            "mouth": want_mouth,
            "overlay": ov_rel,
            "render_mode": "overlay" if ov_rel else ("base_live" if mode == "base_live" else "procedural"),
            "blinkable": bool(mot.get("blinkable", True)),
            "motion": {
                "impulse_rot": float(mot.get("impulse_rot", 0.0) or 0.0),
                "impulse_bounce": float(mot.get("impulse_bounce", 0.0) or 0.0),
                "particles": mot.get("particles"),
            },
        }
        for rk, dv in defaults_rp.items():
            # When a real overlay is active, avoid double-applying procedural brow/eye/blush offsets except head/shiver
            if ov_rel and rk not in ("headTilt", "headPitch", "shiver", "irisScale"):
                preset[rk] = 0.0
            else:
                preset[rk] = float(rp.get(rk, dv)) if isinstance(rp.get(rk, dv), (int, float)) else dv
        if isinstance(it.get("transition"), dict) and it["transition"]:
            preset["transition"] = dict(it["transition"])
        if isinstance(it.get("viseme_chain"), list) and it["viseme_chain"]:
            preset["viseme_chain"] = [str(v) for v in it["viseme_chain"] if str(v)]
        if it.get("source_reference") is not None:
            preset["source_reference"] = it["source_reference"]
        if ov_rel:
            preset["irisScale"] = 1.0
        presets[eid] = preset

    # Ensure standard mouths remain inspectable in UI
    for mid, mlbl in STANDARD_MOUTH_LABELS.items():
        if mid in mouths and mid not in mouth_ui_seen:
            mouth_ui_seen.add(mid)
            mouth_ui.append({"id": mid, "label": mlbl})

    if not presets:
        raise ValueError("No expressions were available to compile into expressions_rig.json.")

    def _pick(cand: str, tags: list[str], fb: str) -> str:
        if cand and cand in presets:
            return cand
        for t in tags:
            for k, v in presets.items():
                if t in (v.get("semantic_tags") or []):
                    return k
        return fb

    first_key = next(iter(presets.keys()))
    default_preset = _pick(str(plan.get("default_preset") or ""), ["neutral", "default"], first_key)
    headrub_preset = _pick(str(plan.get("headrub_preset") or ""), ["headrub", "bliss", "cozy_happy", "shy", "comfort", "laugh", "happy"], default_preset)
    poke_preset = _pick(str(plan.get("poke_preset") or ""), ["poke", "annoyed", "pout", "tease", "deadpan", "surprised"], default_preset)

    if overlay_used > 0 and procedural_used == 0:
        asset_mode = "stage0_overlays"
        title = f"{len(presets)} 套「{disp_zh}」Stage 0 专属原画表情"
    elif overlay_used > 0:
        asset_mode = "hybrid"
        title = f"{len(presets)} 套「{disp_zh}」专属表情（{overlay_used} 贴片 + {procedural_used} 程序化）"
    else:
        asset_mode = "procedural_plan"
        title = f"{len(presets)} 套「{disp_zh}」专属表情方案（程序化预览 · 待注入原画贴片）"

    out = {
        "schema_version": 3,
        "character_id": cid,
        "asset_mode": asset_mode,
        "default_preset": default_preset,
        "headrub_preset": headrub_preset,
        "poke_preset": poke_preset,
        "ui_title": title,
        "mouth_ui": mouth_ui,
        "presets": presets,
    }
    if isinstance(plan.get("reaction_speed"), dict) and plan["reaction_speed"]:
        out["reaction_speed"] = dict(plan["reaction_speed"])
    if isinstance(plan.get("expression_style_map"), dict) and plan["expression_style_map"]:
        out["expression_style_map"] = dict(plan["expression_style_map"])
    if isinstance(plan.get("omitted_emotions"), list) and plan["omitted_emotions"]:
        out["omitted_emotions"] = list(plan["omitted_emotions"])
    if asset_mode == "procedural_plan":
        out["demo_badge"] = "程序化表情方案（尚未注入 Stage 0 原画贴片）"
    return out


def sanitize_and_validate_profile(
    raw_profile: dict[str, Any],
    *,
    char_id: str,
    name_zh: str,
    name_en: str,
    mode_info: dict[str, Any],
    user_facts: dict[str, Any],
    visual_identity: dict[str, Any],
    visual_observations: list[str],
    generator: str,
    expression_plan_ref: str = "expression_plan.json",
    existing_profile: dict[str, Any] | None = None,
    locked_fields: list[str] | None = None,
    reference_dossiers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Normalize, guard against canon fabrication, tag provenance, and preserve locked fields."""
    cid = char_id.strip().lower()
    prof = copy.deepcopy(raw_profile) if isinstance(raw_profile, dict) else {}
    prof["schema_version"] = "3.0.0"
    prof["character_id"] = cid
    disp = prof.get("display_name") if isinstance(prof.get("display_name"), dict) else {}
    prof["display_name"] = {
        "zh": str(disp.get("zh") or name_zh or cid).strip(),
        "en": str(disp.get("en") or name_en or cid).strip(),
        "ja": str(disp.get("ja") or disp.get("en") or name_en or cid).strip(),
    }
    if "redistributable" not in prof:
        prof["redistributable"] = False
    prof.setdefault("copyright_notice", "仅供个人本地体验使用；若未取得合法再分发授权，请勿上传至公开仓库。")

    prof["creation_meta"] = {
        "mode": mode_info["mode"],
        "mode_reason": mode_info["reason"],
        "mode_overridden": bool(mode_info["mode_overridden"]),
        "is_original": bool(mode_info["is_original"]),
        "source_policy": "never_fabricate_canon" if mode_info["is_original"] else "canon_grounded",
        "generated_at_utc": utc_now_iso(),
        "generator": generator,
    }
    prof["visual_identity"] = visual_identity

    lore = prof.get("lore_and_relationships") if isinstance(prof.get("lore_and_relationships"), dict) else {}
    if mode_info["is_original"]:
        lore["source_work"] = "原创角色（无官方原作）"
        lore.pop("official_release", None)
        lore.pop("official_studio", None)
        lore.setdefault("worldview", "日常桌面陪伴设定（原创，无官方原作背景）。")
    else:
        lore.setdefault("source_work", name_zh)
    prof["lore_and_relationships"] = lore

    pers = prof.get("personality") if isinstance(prof.get("personality"), dict) else {}
    core_traits = _split_list(pers.get("core_traits") or pers.get("traits"))
    # User-specified personality traits MUST always appear first and never be dropped!
    for uf in reversed(user_facts.get("personality") or []):
        if uf not in core_traits:
            core_traits.insert(0, uf)
    pers["core_traits"] = core_traits
    pers["traits"] = list(core_traits)  # V2.5 compatibility alias
    contrast = pers.get("contrast")
    if not isinstance(contrast, dict):
        pers["contrast"] = {"surface": str(contrast or "").strip() or (core_traits[0] if core_traits else "待补充"), "inner": ""}
    else:
        pers["contrast"] = {
            "surface": str(contrast.get("surface") or "").strip(),
            "inner": str(contrast.get("inner") or "").strip(),
        }
    pers["likes"] = list(dict.fromkeys((user_facts.get("likes") or []) + _split_list(pers.get("likes"))))
    pers["dislikes"] = list(dict.fromkeys((user_facts.get("dislikes") or []) + _split_list(pers.get("dislikes"))))
    pers["habits"] = _split_list(pers.get("habits"))
    pers["flaws"] = _split_list(pers.get("flaws"))
    boundaries = _split_list(pers.get("boundaries"))
    if mode_info["is_original"]:
        anti_fab = "本角色为原创角色，严禁虚构官方原作、发行年份、制作公司或不存在的官方剧情。"
        if anti_fab not in boundaries:
            boundaries.insert(0, anti_fab)
    anti_cliche = "避免无意义卖萌、堆砌颜文字或在每句话中机械重复口癖。"
    if anti_cliche not in boundaries:
        boundaries.append(anti_cliche)
    if reference_dossiers:
        anti_copy = "参考角色仅作为抽象性格与行为灵感；严禁继承其姓名、官方身份、专属剧情、世界观、标志性服装/头饰外貌、原作固定台词库或声优声音克隆。"
        if anti_copy not in boundaries:
            boundaries.insert(1 if mode_info["is_original"] else 0, anti_copy)
    for uc in (user_facts.get("user_constraints") or []):
        if uc and uc not in boundaries:
            boundaries.append(uc)
    pers["boundaries"] = boundaries

    speech = pers.get("speech_style") if isinstance(pers.get("speech_style"), dict) else {}
    rel = prof.get("user_relationship") if isinstance(prof.get("user_relationship"), dict) else {}
    addr = str(speech.get("address_user_as") or rel.get("address_user_as") or "你").strip()
    speech["tone"] = str(speech.get("tone") or "natural, expressive").strip()
    speech["avg_sentence_length"] = str(speech.get("avg_sentence_length") or "short_to_medium").strip()
    speech["sentence_rhythm"] = str(speech.get("sentence_rhythm") or "自然口语节奏，随情绪调整长短").strip()
    speech["address_user_as"] = addr
    speech["verbal_habits"] = _split_list(speech.get("verbal_habits"))
    speech["habit_frequency_rule"] = str(speech.get("habit_frequency_rule") or "低频自然点缀，严禁每句重复同一口癖或无意义卖萌").strip()
    speech["forbidden_cliches"] = _split_list(speech.get("forbidden_cliches")) or ["无意义重复叠词卖萌", "强行自称或每句加固定语气词", "括号动作旁白"]
    pers["speech_style"] = speech
    pers["archetype"] = str(pers.get("archetype") or f"{prof['display_name']['zh']} 原创桌面陪伴角色").strip()
    pers["system_prompt_template"] = str(pers.get("system_prompt_template") or "").strip()
    prof["personality"] = pers

    prof["user_relationship"] = {
        "role": str(rel.get("role") or "桌面日常同伴").strip(),
        "distance": str(rel.get("distance") or "自然亲近、尊重边界").strip(),
        "address_user_as": addr,
        "dynamic": str(rel.get("dynamic") or "平等相处，日常轻松互动，认真时能可靠回应").strip(),
        "trust_progression": str(rel.get("trust_progression") or "随羁绊提升更愿意分享个人想法与小缺点").strip(),
    }

    shifts = prof.get("emotional_speech_shifts") if isinstance(prof.get("emotional_speech_shifts"), dict) else {}
    for sk in ("daily", "excited", "serious", "comfort", "tired", "annoyed", "shy"):
        shifts[sk] = str(shifts.get(sk) or "").strip()
    prof["emotional_speech_shifts"] = shifts

    sit = prof.get("situational_reactions") if isinstance(prof.get("situational_reactions"), dict) else {}
    norm_sit: dict[str, dict[str, Any]] = {}
    for sk in ("daily", "serious", "comfort", "tired", "praise", "tease", "head_pat", "poke", "idle_long"):
        rv = sit.get(sk) if isinstance(sit.get(sk), dict) else {}
        norm_sit[sk] = {
            "intent": str(rv.get("intent") or "").strip(),
            "tone": str(rv.get("tone") or "neutral").strip(),
            "preferred_expression": str(rv.get("preferred_expression") or "").strip(),
            "preferred_tags": _split_list(rv.get("preferred_tags")),
            "sample_lines": _split_list(rv.get("sample_lines"))[:3],
        }
    prof["situational_reactions"] = norm_sit

    # Keep V2.5 `interaction_reactions` synchronized
    ir = prof.get("interaction_reactions") if isinstance(prof.get("interaction_reactions"), dict) else {}
    for rk, def_em in (("head_pat", "shy"), ("poke", "angry"), ("idle_long", "sleepy")):
        rv = ir.get(rk) if isinstance(ir.get(rk), dict) else {}
        samples = _split_list(rv.get("sample_lines")) or norm_sit[rk]["sample_lines"]
        ir[rk] = {
            "emotion": str(rv.get("emotion") or def_em).strip(),
            "preferred_expression": str(rv.get("preferred_expression") or norm_sit[rk]["preferred_expression"]).strip(),
            "sample_lines": samples[:3],
        }
    prof["interaction_reactions"] = ir

    energy_axis = _detect_energy_axis(user_facts)
    vp_default = infer_voice_profile_from_hints(user_facts, energy_axis)
    vp_raw = prof.get("voice_profile") if isinstance(prof.get("voice_profile"), dict) else {}
    vp = {**vp_default, **{k: v for k, v in vp_raw.items() if v not in (None, "")}}
    vp["user_specified"] = list(user_facts.get("voice") or vp_raw.get("user_specified") or [])
    if vp["user_specified"]:
        vp["source"] = "user_fact"
        # Ensure user-specified voice tags are never dropped
        vp["tags"] = list(dict.fromkeys(_split_list(vp_default.get("tags")) + _split_list(vp.get("tags"))))
        if vp_default.get("age_feel") == "young" and any(w in " ".join(vp["user_specified"]).lower() for w in ("萝莉", "loli", "幼", "童")):
            vp["age_feel"] = "young"
    vp["tags"] = _split_list(vp.get("tags"))
    vp["cloning_allowed"] = False
    prof["voice_profile"] = vp

    idle_raw = prof.get("idle_and_proactivity") if isinstance(prof.get("idle_and_proactivity"), dict) else {}
    def _clamp(v: Any, lo: float, hi: float, fb: float) -> float:
        try:
            return round(max(lo, min(hi, float(v))), 3)
        except Exception:
            return fb
    raw_energy = str(idle_raw.get("energy_level") or ("high" if energy_axis == "bright" else ("low" if energy_axis == "low" else "medium"))).strip().lower()
    if raw_energy not in ("low", "medium", "high"):
        raw_energy = "high" if energy_axis == "bright" else ("low" if energy_axis == "low" else "medium")
    eff_axis = "bright" if raw_energy == "high" else ("low" if raw_energy == "low" else "balanced")
    default_breath = 1.64 if eff_axis == "bright" else (1.16 if eff_axis == "low" else 1.42)
    default_amp = 1.08 if eff_axis == "bright" else (0.86 if eff_axis == "low" else 1.0)
    default_sway = 0.25 if eff_axis == "bright" else (0.10 if eff_axis == "low" else 0.17)
    default_bmin = 2.2 if eff_axis == "bright" else (3.7 if eff_axis == "low" else 2.8)
    # If an LLM echoed the neutral schema placeholder (1.4 / 1.0 / 0.18) verbatim for a high/low-energy character,
    # apply the energy-matched cadence so high- and low-energy personas visibly differ in idle motion.
    copied_placeholder = (
        eff_axis != "balanced"
        and abs(float(idle_raw.get("breath_speed") or 0) - 1.4) < 1e-3
        and abs(float(idle_raw.get("head_sway_amp") or 0) - 0.18) < 1e-3
    )
    b_min = default_bmin if copied_placeholder else _clamp(idle_raw.get("blink_interval_min"), 1.5, 5.5, default_bmin)
    b_max = round(b_min + (2.6 if eff_axis == "bright" else 3.2), 3) if copied_placeholder else _clamp(idle_raw.get("blink_interval_max"), b_min + 1.0, 9.5, b_min + 2.8)
    prof["idle_and_proactivity"] = {
        "energy_level": raw_energy,
        "breath_speed": default_breath if copied_placeholder else _clamp(idle_raw.get("breath_speed"), 0.7, 2.2, default_breath),
        "breath_amp": default_amp if copied_placeholder else _clamp(idle_raw.get("breath_amp"), 0.5, 1.6, default_amp),
        "head_sway_amp": default_sway if copied_placeholder else _clamp(idle_raw.get("head_sway_amp"), 0.05, 0.38, default_sway),
        "blink_interval_min": b_min,
        "blink_interval_max": b_max,
        "proactive_enabled": bool(idle_raw.get("proactive_enabled", False)),
        "proactive_interval_s": int(max(45, min(900, float(idle_raw.get("proactive_interval_s", 120) or 120)))),
        "proactive_style": str(idle_raw.get("proactive_style") or "").strip(),
        "proactive_topics": _split_list(idle_raw.get("proactive_topics"))[:5],
    }

    prof["expression_profile"] = normalize_expression_profile(prof.get("expression_profile"), axis=eff_axis)

    prof["expression_catalog"] = {
        "plan_file": expression_plan_ref,
        "semantic_decoupled": True,
    }

    ai_created_sections = [
        "personality.archetype", "personality.contrast", "personality.habits", "personality.flaws",
        "personality.speech_style", "emotional_speech_shifts", "situational_reactions",
        "user_relationship", "idle_and_proactivity", "expression_profile", "expression_plan",
    ]
    if not user_facts.get("likes"):
        ai_created_sections.append("personality.likes")
    if not user_facts.get("dislikes"):
        ai_created_sections.append("personality.dislikes")
    if not user_facts.get("voice"):
        ai_created_sections.append("voice_profile")

    dossiers = list(reference_dossiers or [])
    if dossiers:
        prof["reference_inspiration"] = {
            "policy": "abstract_traits_only_no_copying",
            "dossiers_file": "reference_research.json",
            "references": [
                {
                    "character": d.get("character"),
                    "work": d.get("work"),
                    "aspect": d.get("aspect"),
                    "research_status": d.get("research_status"),
                    "excluded_canon_elements": d.get("excluded_canon_elements", []),
                }
                for d in dossiers
            ],
            "fusion_priority": ["A_user_facts_and_constraints", "B_reference_abstract_traits", "C_visual_inspiration_and_ai_completion"],
        }
    else:
        prof.pop("reference_inspiration", None)

    prof["input_spec"] = {
        "personality_references": list(user_facts.get("personality_references") or []),
        "speech_references": list(user_facts.get("speech_references") or []),
        "expression_inspirations": list(user_facts.get("expression_inspirations") or []),
        "voice_preferences": list(user_facts.get("voice_preferences") or []),
        "interaction_preferences": list(user_facts.get("interaction_preferences") or []),
        "user_constraints": list(user_facts.get("user_constraints") or []),
        "locked_traits": list(user_facts.get("locked_traits") or []),
    }

    prof["provenance"] = {
        "source_a_user_facts": {k: v for k, v in user_facts.items() if v},
        "source_b_reference_inspirations": [
            {"character": d.get("character"), "work": d.get("work"), "aspect": d.get("aspect"), "research_status": d.get("research_status")}
            for d in dossiers
        ],
        "source_c_visual_inspirations": list(visual_observations),
        "user_facts": {k: v for k, v in user_facts.items() if v},
        "visual_observations": list(visual_observations),
        "ai_created_fields": list(dict.fromkeys(ai_created_sections + _split_list((prof.get("provenance") or {}).get("ai_created_fields")))),
        "conflict_resolutions": _split_list((prof.get("provenance") or {}).get("conflict_resolutions")),
        "note": "优先级：A（user_facts 与 user_constraints）> B（参考角色抽象特质）> C（视觉灵感与 AI 补全）；视觉特征仅作灵感，不作事实。",
    }

    # Preserve fields that were ALREADY locked in `existing_profile`, then record any newly added locks
    # (so `--import-json draft.json --lock personality.archetype` locks the newly imported value for future runs!).
    prev_locks = list((existing_profile or {}).get("locked_fields") or [])
    prof = merge_preserving_locks(existing_profile, prof, prev_locks)
    prof["locked_fields"] = list(dict.fromkeys(prev_locks + list(locked_fields or [])))
    return prof


def _offline_expression_specs(axis: str, target_count: int) -> list[dict[str, Any]]:
    """Generic, non-character-specific structural expression bank parameterized only by energy axis."""
    if axis == "bright":
        pool = [
            ("default_bright", "base", "base_live", "明朗日常", ["neutral", "daily"], "happy", "mouth_smile", "日常待机与轻松寒暄", "明朗微扬的眼睛与柔和浅笑，自然直视前方", "Bright relaxed eyes with gentle upturned smile looking straight ahead", 0.0, 0.0, None),
            ("warm_listen", "base", "overlay", "认真倾听", ["listen", "daily", "soft"], "soft", "mouth_closed", "听对方讲话或思考回应时", "眉眼柔和微弯，嘴角轻轻收拢，专注倾听神态", "Softly attentive eyes, relaxed brows, calm gently closed mouth", 0.04, 15, None),
            ("curious_tilt", "base", "overlay", "好奇眨眼", ["curious", "think"], "neutral", "mouth_small_o", "遇到新鲜话题或提问时", "一侧眉轻挑，双眸明亮微睁，嘴唇微呈小巧好奇弧度", "One brow slightly raised, bright curious eyes, small neat parted o-mouth", 0.14, 30, None),
            ("calm_focus", "base", "overlay", "认真定神", ["serious", "focus"], "neutral", "mouth_closed", "讨论正事或给出建议时", "收起玩笑感，眼神清澈坚定，双眉略平直，嘴唇自然轻闭", "Clear focused gaze, level steady eyebrows, composed closed mouth", -0.04, 0, None),
            ("sunny_grin", "personality", "overlay", "灿烂笑开", ["happy", "grin", "excited"], "happy", "mouth_open_happy", "开心、收到夸奖或分享好消息时", "弯月般上扬的明亮笑眼，舒展弯眉，灿烂自然的开心张口笑容，双颊淡粉", "Radiant upturned happy eyes, relaxed lifted brows, joyful open smile, soft pink blush", 0.12, 68, "sparkle"),
            ("sparkle_idea", "personality", "overlay", "灵光一闪", ["sparkle", "excited"], "happy", "mouth_open_soft", "突发奇想或发现好玩主意时", "双眼骤亮且瞳孔带精致星芒高光，双眉欢快上扬，兴奋微张嘴", "Wide sparkling eyes with crisp star catchlights, lifted eager brows, excited open smile", -0.10, 62, "sparkle"),
            ("playful_wink", "signature", "overlay", "俏皮单眨", ["wink", "tease", "playful"], "happy", "mouth_smile", "开善意玩笑或打趣对方时", "一侧眼睛利落闭合呈俏皮 Wink 弧线，另一侧眼含笑意，嘴角轻翘", "One eye playfully winked shut in a crisp arc, other eye sparkling warmly, playful upturned smile", 0.16, 45, "sparkle"),
            ("proud_beam", "signature", "overlay", "小得意", ["smug", "playful", "happy"], "happy", "mouth_smirk", "猜中对方心思或完成小事时", "半眯自信笑眼，一侧眉微扬，嘴角俏皮上扬的小得意神情", "Confident half-lidded smiling eyes, slightly raised brow, cheeky proud smile", 0.10, 42, None),
            ("puffy_pout", "signature", "overlay", "鼓腮抗议", ["poke", "pout", "annoyed"], "angry", "mouth_sulk", "被连续戳或被抢走功劳时", "双眉轻蹙，眼神微斜瞥，脸颊轻轻鼓起的小抗议撇嘴，带淡粉红晕", "Lightly furrowed brows, sidelong glance, softly puffed cheeks with tiny pout mouth, light blush", -0.18, 48, "angry"),
            ("startled_pop", "personality", "overlay", "吓一跳", ["surprised", "startled"], "flustered", "mouth_small_o", "被突然打断或听到离谱消息时", "双眉高扬，眼睛圆睁，小巧惊讶张口（无卡通汗滴）", "High arched eyebrows, wide startled eyes, neat small oval surprised mouth", 0.15, 78, None),
            ("soft_comfort", "personality", "overlay", "温柔安抚", ["comfort", "gentle", "soft"], "soft", "mouth_smile", "对方低落、自责或倾诉烦恼时", "微垂温柔弯眉，眼神柔软关切，克制而温暖的安抚浅笑", "Softly angled caring eyebrows, warm empathetic eyes, gentle reassuring smile", 0.06, 12, "soft"),
            ("shy_fluster", "personality", "overlay", "害羞躲闪", ["shy", "flustered"], "soft", "mouth_parted", "被直球夸奖或突然摸头时", "视线略向一侧躲闪，微蹙害羞弯眉，双颊泛起明显柔粉红晕，嘴唇微张", "Shy averted gaze, softly arched brows, warm rosy blush across cheeks, slightly parted mouth", -0.14, 34, "soft"),
            ("cozy_squint", "signature", "overlay", "眯眼惬意", ["headrub", "bliss", "cozy_happy"], "soft", "mouth_smile", "被摸头放松或享受安逸时刻时", "双眼惬意闭起呈柔和弯弧，眉眼完全舒展，安心微笑", "Eyes happily closed in gentle curved arcs, relaxed brows, warm contented smile", 0.10, 28, "headrub"),
            ("drowsy_blink", "personality", "overlay", "犯困打盹", ["tired", "sleepy", "yawn"], "soft", "mouth_parted", "深夜或陪伴对方加班犯困时", "眼皮略沉半眯，眉梢轻垂，带着困意微微打哈欠的小嘴", "Heavy half-lidded drowsy eyes, droopy relaxed brows, tiny softly parted yawn mouth", 0.05, 8, None),
            ("sad_droop", "personality", "overlay", "低落抿嘴", ["sad", "worried"], "soft", "mouth_pout", "遇到遗憾的事或担心对方时", "内侧微挑的关切八字眉，眼神微暗含淡淡湿润光泽，嘴角轻垂", "Softly worried brows, slightly glistening downcast eyes, gentle sad pout", -0.06, 10, None),
            ("cheer_boost", "signature", "overlay", "打气鼓励", ["happy", "sparkle", "comfort"], "happy", "mouth_open_happy", "给疲惫的对方鼓劲加油时", "神采奕奕的明亮双眸，双眉昂扬，充满干劲的爽朗微笑张口", "Spirited bright eyes, upbeat lifted brows, encouraging open smile", 0.12, 70, "sparkle"),
        ]
    elif axis == "low":
        pool = [
            ("default_calm", "base", "base_live", "淡静待机", ["neutral", "daily", "lazy"], "neutral", "mouth_closed", "日常安静待机与简短回应", "略微放松的半眯平静眼神，平缓细眉，自然淡然轻闭嘴", "Calm relaxed slightly heavy-lidded eyes, level brows, quiet neutral closed mouth", 0.0, 0.0, None),
            ("quiet_listen", "base", "overlay", "静静看着", ["listen", "daily"], "neutral", "mouth_closed", "安静听对方说话时不打断", "眼神清澈沉静地直视前方，眉眼平稳无多余情绪", "Steady quiet attentive gaze, neutral relaxed brows, closed mouth", 0.03, 0, None),
            ("slight_curious", "base", "overlay", "微偏好奇", ["curious", "think"], "neutral", "mouth_closed", "略微被话题勾起兴趣时", "一侧眉极轻抬起，眼神微微聚拢，嘴角保持克制平线", "One brow subtly raised, quietly focused eyes, restrained flat mouth line", 0.07, 10, None),
            ("cool_focus", "base", "overlay", "冷静认真", ["serious", "focus"], "neutral", "mouth_closed", "切入正题或认真分析问题时", "眼神锐利清醒，双眉平直微压，嘴唇抿直，克制可靠", "Sharp clear focused gaze, flat slightly lowered brows, steady closed mouth", -0.03, 0, None),
            ("dry_smirk", "signature", "overlay", "淡勾吐槽", ["smug", "tease", "dry"], "neutral", "mouth_smirk", "精准吐槽或调侃对方时", "半眯看透一切的眼神，单侧嘴角极轻地向上勾起一点弧度", "Half-lidded knowing eyes, subtle asymmetric dry smirk at one corner of mouth", 0.06, 12, None),
            ("lazy_stare", "signature", "overlay", "慵懒死鱼眼", ["deadpan", "lazy", "poke"], "neutral", "mouth_closed", "听到冷笑话、被戳或无语时", "平顶重眼皮半遮瞳孔的淡漠死鱼眼，眉线平直，极简短横嘴", "Flat-top heavy half-lidded deadpan stare, low level brows, minimal flat dash mouth", -0.06, 10, None),
            ("soft_yawn", "signature", "overlay", "困倦轻叹", ["tired", "sleepy", "yawn"], "soft", "mouth_parted", "犯困、深夜或懒得动弹时", "眼尾微垂、眼皮沉重微眯，眼下极淡倦意，轻叹微张小嘴", "Droopy drowsy half-closed eyes, faint tired undertone, small relaxed parting sigh mouth", 0.05, 6, None),
            ("rare_smile", "signature", "overlay", "难得浅笑", ["happy", "warm", "soft"], "soft", "mouth_smile", "真心开心或被戳中笑点时", "眼尾极温柔地弯起一点，眉眼松弛，克制却真诚的淡淡浅笑", "Gently softened eye corners, relaxed brows, rare subtle genuine closed-mouth smile", 0.05, 18, "soft"),
            ("mild_annoyed", "personality", "overlay", "微蹙嫌弃", ["annoyed", "sharp"], "angry", "mouth_closed", "被连续打扰或听到离谱借口时", "眉头微蹙，眼神冷淡斜瞥，嘴唇紧抿", "Slightly knitted brows, cool sidelong glance, neatly pressed closed mouth", -0.10, 22, None),
            ("quiet_comfort", "personality", "overlay", "克制安慰", ["comfort", "gentle", "soft"], "soft", "mouth_closed", "对方难过疲惫时安静陪伴", "收起锋芒的柔和眼神，眉梢微垂显出温和，极轻的安抚嘴角", "Softened unguarded eyes, gently eased eyebrows, quiet reassuring expression", 0.04, 8, "soft"),
            ("faint_blush", "personality", "overlay", "嘴硬微红", ["shy", "flustered"], "soft", "mouth_pout", "被突然直球夸奖或摸头时", "眼神克制地移向一侧，耳颊泛起淡淡粉红，嘴角微微抿紧", "Slightly averted eyes, subtle faint pink blush on cheeks, restrained tiny pout", -0.08, 20, "soft"),
            ("closed_rest", "personality", "overlay", "闭目养神", ["headrub", "rest", "lazy_closed"], "soft", "mouth_closed", "摸头安静享受或短暂闭眼休息", "双眼平静闭合呈柔和细弧，眉心完全舒展，安静轻闭嘴", "Calmly closed eyes with delicate relaxed lash arcs, peaceful resting closed mouth", 0.04, 8, "soft"),
            ("brief_surprise", "personality", "overlay", "愣了一拍", ["surprised", "huh"], "neutral", "mouth_small_o", "意料之外的消息打破淡定时", "双眉轻抬，眼睛比平时睁大一圈，嘴唇微微张开一点", "Lightly lifted brows, noticeably wider surprised eyes, small parted mouth", 0.09, 28, None),
            ("quiet_worry", "personality", "overlay", "暗自担心", ["sad", "worried"], "soft", "mouth_parted", "察觉对方强撑疲惫时", "眉心微收，眼神低沉关切，嘴唇轻启欲言又止", "Slightly drawn brows, quiet concerned downward gaze, softly parted mouth", -0.03, 6, None),
            ("skeptical_brow", "personality", "overlay", "挑眉质疑", ["skeptical", "dry"], "neutral", "mouth_closed", "怀疑对方又在熬夜或摸鱼时", "一侧眉清晰挑起，另一侧压平，眼神微眯审视", "One brow sharply arched, other flat, scrutinizing half-lidded gaze", -0.07, 10, None),
            ("tiny_chuckle", "signature", "overlay", "轻哼笑意", ["laugh", "tease", "happy"], "happy", "mouth_smile", "被对方的笨拙逗笑时", "双眼轻眯成弯弧，唇角扬起克制而带点得意的笑意", "Eyes lightly squinted in quiet amusement, restrained curved smile", 0.08, 20, None),
        ]
    else:
        pool = [
            ("default_neutral", "base", "base_live", "自然常态", ["neutral", "daily"], "neutral", "mouth_closed", "日常默认待机神态", "自然清澈的平视双眸，柔和细眉，平静微笑轻闭嘴", "Clear natural straight-ahead eyes, relaxed eyebrows, softly closed neutral mouth", 0.0, 0.0, None),
            ("gentle_smile", "base", "overlay", "柔和微笑", ["happy", "warm", "daily"], "happy", "mouth_smile", "打招呼、感谢或愉快交流时", "眉眼温和舒展，眼神明亮带笑，自然浅笑嘴角", "Warm relaxed eyebrows, bright smiling eyes, gentle natural smile", 0.07, 30, None),
            ("attentive_listen", "base", "overlay", "专注倾听", ["listen", "think"], "neutral", "mouth_closed", "认真听对方讲述或思考时", "微抬的专注目光，平缓细眉，平静轻闭嘴", "Attentive focused eyes, steady relaxed brows, calm closed mouth", 0.04, 10, None),
            ("steady_serious", "base", "overlay", "认真严肃", ["serious", "focus"], "neutral", "mouth_closed", "正经讨论或下决心时", "眼神清晰笃定，双眉微平直，嘴唇自然抿合", "Clear resolute gaze, slightly leveled brows, composed closed mouth", -0.03, 0, None),
            ("bright_laugh", "personality", "overlay", "眉眼弯笑", ["laugh", "happy"], "happy", "mouth_open_happy", "真正开心或听到有趣的事时", "双眼弯成柔和月牙笑眼，舒展弯眉，自然灿烂张口笑，淡粉腮红", "Softly curved crescent laughing eyes, lifted brows, open joyful smile, gentle blush", 0.10, 52, "sparkle"),
            ("curious_spark", "signature", "overlay", "好奇起兴", ["curious", "sparkle"], "happy", "mouth_parted", "发现新奇事物或好点子时", "双眸明亮闪光，一侧眉微扬，嘴唇轻启带着兴致", "Bright sparkling curious eyes, slightly raised brow, softly parted interested mouth", 0.11, 38, "sparkle"),
            ("playful_tease", "signature", "overlay", "轻巧打趣", ["tease", "smug", "playful"], "happy", "mouth_smirk", "轻松调侃或开小玩笑时", "半眯含笑眼神，嘴角微翘带一点狡黠笑意", "Half-lidded amused eyes, light playful upturned smirk", 0.09, 28, None),
            ("warm_comfort", "signature", "overlay", "温和安慰", ["comfort", "gentle", "soft"], "soft", "mouth_smile", "安慰低落或疲惫的对方时", "柔和微垂弯眉，眼含关切与温度，轻柔安抚浅笑", "Caring softly angled brows, warm empathetic eyes, gentle reassuring smile", 0.05, 14, "soft"),
            ("mild_surprise", "personality", "overlay", "意外微睁", ["surprised", "huh"], "soft", "mouth_small_o", "遇到突发情况或意外消息时", "双眉轻扬，双眼圆睁，精致小巧惊讶微张嘴", "Lifted arched brows, wide surprised eyes, small neat oval parted mouth", 0.11, 46, None),
            ("shy_glance", "personality", "overlay", "腼腆泛红", ["shy", "flustered"], "soft", "mouth_parted", "被夸奖或稍显不好意思时", "视线轻移，双颊柔和淡粉，微弯腼腆眉，轻启小嘴", "Softly averted gaze, warm pink cheek blush, slightly arched shy brows, parted mouth", -0.10, 26, "soft"),
            ("cozy_closed", "signature", "overlay", "安心闭眼", ["headrub", "bliss", "rest"], "soft", "mouth_smile", "被摸头放松或惬意休息时", "双眼安心轻闭，眉眼放松，带一丝浅浅笑意", "Peacefully closed eyes, relaxed brows, faint contented smile", 0.07, 20, "headrub"),
            ("light_pout", "personality", "overlay", "小声抗议", ["poke", "pout", "annoyed"], "angry", "mouth_pout", "被戳或轻微不满时", "双眉轻蹙，微瞥眼神，小小撇嘴表达轻微抗议", "Lightly furrowed brows, slight sidelong glance, small pout mouth", -0.12, 30, None),
            ("blank_pause", "personality", "overlay", "短暂停顿", ["deadpan", "think"], "neutral", "mouth_closed", "遇到离谱发言短暂放空时", "眼神平直放空，淡细平眉，极简短横嘴", "Blank neutral gaze, flat faint eyebrows, minimal horizontal mouth line", -0.04, 8, None),
            ("sleepy_drift", "personality", "overlay", "些许犯困", ["tired", "sleepy"], "soft", "mouth_parted", "夜深或感到些许疲倦时", "眼皮略微沉重半眯，眉梢微垂，轻轻呼气微张嘴", "Slightly heavy-lidded drowsy eyes, softly droopy brows, gently parted mouth", 0.05, 8, None),
            ("soft_worry", "personality", "overlay", "轻声担忧", ["sad", "worried"], "soft", "mouth_pout", "担心对方或遇到小遗憾时", "内侧微抬关切眉，眼神柔和略暗，嘴角微垂", "Worried slightly upturned inner brows, soft downcast eyes, gentle sad mouth", -0.05, 10, None),
            ("winking_nod", "signature", "overlay", "默契一眨", ["wink", "playful"], "happy", "mouth_smile", "达成默契或鼓励对方时", "一侧眼轻眨成弯弧，另一侧眼温和含笑，轻翘嘴角", "One eye lightly winked shut, other eye warmly smiling, slight upturned smile", 0.12, 32, None),
        ]

    tc = parse_expr_count(target_count, default=14)
    if tc <= 0:
        # Character-driven asymmetric offline default when `auto` / `0` is requested
        n = 10 if axis == "low" else (14 if axis == "bright" else 12)
    else:
        n = max(1, min(MAX_EXPRESSIONS_PER_PLAN, tc))
    chosen = pool[:n]
    specs = []
    for eid, cat, mode, lbl, tags, tone, mouth_id, trig, zh, en, irot, ibounce, part in chosen:
        specs.append({
            "id": eid,
            "label": lbl,
            "category": cat,
            "mode": mode,
            "semantic_tags": tags,
            "trigger_conditions": [trig],
            "desc": trig,
            "visual_features": {"zh": zh, "en": en},
            "mouth": {"mouth_id": mouth_id},
            "voice_style": {
                "speechTone": tone,
                "rate_delta": "+8%" if tone == "happy" and axis == "bright" else ("-8%" if "sleepy" in tags or "comfort" in tags else "+0%"),
                "pitch_delta": "+4Hz" if tone == "happy" and axis == "bright" else ("-3Hz" if "serious" in tags or "deadpan" in tags else "+0Hz"),
                "energy": "high" if tone in ("happy", "angry") and axis == "bright" else ("low" if tone == "soft" or axis == "low" else "medium"),
            },
            "motion": {
                "impulse_rot": irot,
                "impulse_bounce": ibounce,
                "particles": part,
            },
        })
    return specs


def build_offline_scaffold(
    *,
    char_id: str,
    name_zh: str,
    name_en: str,
    source_work: str,
    mode_info: dict[str, Any],
    user_facts: dict[str, Any],
    visual_identity: dict[str, Any],
    visual_observations: list[str],
    expr_count: int = 14,
    grid: Any = (2, 2),
) -> dict[str, Any]:
    """Build a structurally complete, honest offline Stage 0 bundle without fabricating canon or hardcoding a specific character."""
    axis = _detect_energy_axis(user_facts)
    u_pers = list(user_facts.get("personality") or [])
    if axis == "bright":
        archetype = f"以「{'、'.join(u_pers) if u_pers else '明朗积极'}」为底色的桌面日常伙伴"
        core_traits = u_pers or ["明朗外向", "行动力强", "善于发现日常小乐趣"]
        contrast = {"surface": "平时说话轻快直率、反应敏捷", "inner": "遇到认真或对方难过的时刻会立刻安静下来认真倾听"}
        habits = ["开心时语速会微微加快", "喜欢把零碎想法先脱口而出再整理"]
        flaws = ["偶尔容易兴冲冲接话太快", "专注时容易忘记看时间"]
        tone = "bright, natural, responsive, warm"
        habits_lines = [f"你好呀，今天有什么打算？", "等一下，这个听起来挺有意思的。"]
        proactive_style = "轻快简短地打招呼，不强行刷屏"
    elif axis == "low":
        archetype = f"以「{'、'.join(u_pers) if u_pers else '沉静克制'}」为底色的桌面日常伙伴"
        core_traits = u_pers or ["安静沉稳", "节奏偏慢", "观察细致"]
        contrast = {"surface": "平时语气平缓懒散、话不多，偶尔一针见血", "inner": "其实会悄悄记住对方的状态，在对方疲惫时收起锋芒"}
        habits = ["习惯先停半拍再给出简短结论", "能用一句说清的事绝不拖成三句"]
        flaws = ["容易犯困，对无聊寒暄兴致不高", "关心人时不太会说直白肉麻的话"]
        tone = "calm, concise, dry, understated"
        habits_lines = ["嗯，我在。", "今天也打算硬撑到很晚吗？"]
        proactive_style = "低频安静地提醒休息或吐一句简短槽"
    else:
        archetype = f"以「{'、'.join(u_pers) if u_pers else '温和自然'}」为底色的桌面日常伙伴"
        core_traits = u_pers or ["温和自然", "有好奇心", "分寸感清晰"]
        contrast = {"surface": "平日从容随和、好相处", "inner": "在自己在意的事情上有明确原则，也会偶尔开个小玩笑"}
        habits = ["回答前喜欢先接住对方的重点", "对新鲜话题会多追问一句"]
        flaws = ["偶尔在两个小选择之间犹豫片刻", "太替别人考虑时容易忽略自己"]
        tone = "natural, warm, balanced, thoughtful"
        habits_lines = [f"你好，我是{name_zh}，今天过得怎么样？", "嗯，我听着呢。"]
        proactive_style = "适度温和地关心近况或分享小观察"

    ep_default = normalize_expression_profile(None, axis=axis)
    expr_specs = _offline_expression_specs(axis, expr_count)
    plan = sanitize_expression_plan(
        expr_specs,
        char_id=char_id,
        name_zh=name_zh,
        name_en=name_en,
        style_summary=visual_identity.get("palette_and_style", ""),
        grid=grid,
        expression_profile=ep_default,
    )

    # Bind situational reactions to actual expression IDs from this plan
    def _find(tag: str) -> str:
        for it in plan["expressions"]:
            if tag in it["semantic_tags"]:
                return it["id"]
        return plan["default_preset"]

    sit = {
        "daily": {"intent": "自然接话、保持角色节奏", "tone": "neutral", "preferred_expression": plan["default_preset"], "preferred_tags": ["daily", "neutral"], "sample_lines": [habits_lines[0]]},
        "serious": {"intent": "收起玩笑、直接回应重点", "tone": "neutral", "preferred_expression": _find("serious"), "preferred_tags": ["serious", "focus"], "sample_lines": ["先把最关键的部分理清楚吧。"]},
        "comfort": {"intent": "稳定情绪、不过度说教也不敷衍", "tone": "soft", "preferred_expression": _find("comfort"), "preferred_tags": ["comfort", "gentle"], "sample_lines": ["先不用急着硬撑，缓一会儿再说也可以。"]},
        "tired": {"intent": "放慢节奏、提醒休息", "tone": "soft", "preferred_expression": _find("sleepy"), "preferred_tags": ["tired", "sleepy"], "sample_lines": ["听起来已经很累了，今天早点歇着吧。"]},
        "praise": {"intent": "自然接住夸奖，体现性格差异", "tone": "happy" if axis != "low" else "soft", "preferred_expression": _find("happy"), "preferred_tags": ["happy", "shy"], "sample_lines": ["你这么说的话，我就不客气收下了。"]},
        "tease": {"intent": "轻松应对打趣，不过度迎合", "tone": "happy" if axis == "bright" else "neutral", "preferred_expression": _find("tease"), "preferred_tags": ["tease", "smug"], "sample_lines": ["这话听着可不太像夸人啊。"]},
        "head_pat": {"intent": "按性格对摸头做出自然反应", "tone": "soft", "preferred_expression": plan["headrub_preset"], "preferred_tags": ["headrub", "shy"], "sample_lines": ["……手劲倒还算轻。"] if axis == "low" else ["嗯，突然摸头还有点舒服呢。"]},
        "poke": {"intent": "按性格对戳一戳做出自然反应", "tone": "angry" if axis == "bright" else "neutral", "preferred_expression": plan["poke_preset"], "preferred_tags": ["poke", "annoyed"], "sample_lines": ["干嘛一直戳，有事直接说。"] if axis == "low" else ["喂，别老戳我啦，有事直说嘛！"]},
        "idle_long": {"intent": "久未互动时的自然轻声招呼", "tone": "soft", "preferred_expression": _find("sleepy"), "preferred_tags": ["sleepy", "daily"], "sample_lines": [habits_lines[-1]]},
    }

    shifts = {
        "daily": "保持自然口语和角色固有节奏，不刻意端着。",
        "excited": "句子更紧凑有起伏，但仍保持克制，不堆砌感叹号。",
        "serious": "收敛玩笑与语气词，表达清晰直接、有条理。",
        "comfort": "放轻语气、放慢节奏，优先共情与陪伴，不强行灌鸡汤。",
        "tired": "句子更简短舒缓，减少冗余追问，提醒适当休息。",
        "annoyed": "明确表达轻微不满或反击吐槽，但保持友善边界。",
        "shy": "语速略微停顿或轻描淡写转移话题，不滥用夸张卖萌。",
    }

    raw_prof = {
        "display_name": {"zh": name_zh, "en": name_en, "ja": name_en},
        "lore_and_relationships": {
            "source_work": source_work if not mode_info["is_original"] else "原创角色（无官方原作）",
            "worldview": "日常桌面陪伴设定（离线结构化骨架，可在配置 LLM 后由 AI 深度展开或手动编辑）。",
        },
        "personality": {
            "archetype": archetype,
            "core_traits": core_traits,
            "contrast": contrast,
            "likes": user_facts.get("likes") or ["安静有序的桌面时刻", "有意思的新话题"],
            "dislikes": user_facts.get("dislikes") or ["敷衍重复的对话", "被强行贴标签"],
            "habits": habits,
            "flaws": flaws,
            "speech_style": {
                "tone": tone,
                "address_user_as": (user_facts.get("relationship") or ["你"])[0] if len((user_facts.get("relationship") or [""])[0]) <= 6 else "你",
                "verbal_habits": habits_lines,
            },
            "system_prompt_template": f"你是「{name_zh}」。严格贴合你的核心性格与反差进行自然对话；根据场景（日常/认真/安慰/疲惫）真实调整语气与句长；不要每句重复口癖，不要无意义卖萌。",
        },
        "user_relationship": {
            "role": "桌面日常陪伴同伴",
            "dynamic": "、".join(user_facts.get("relationship") or []) or "平等轻松的日常伙伴关系",
        },
        "emotional_speech_shifts": shifts,
        "situational_reactions": sit,
        "expression_profile": ep_default,
        "idle_and_proactivity": {
            "proactive_style": proactive_style,
            "proactive_topics": ["提醒短暂休息", "随口聊一句当前时段", "回应之前聊过的小事"],
        },
    }

    prof = sanitize_and_validate_profile(
        raw_prof,
        char_id=char_id,
        name_zh=name_zh,
        name_en=name_en,
        mode_info=mode_info,
        user_facts=user_facts,
        visual_identity=visual_identity,
        visual_observations=visual_observations,
        generator="offline_scaffold",
    )
    return {"character_profile": prof, "expression_plan": plan}


def build_stage0_v3_llm_prompts(
    *,
    char_id: str,
    name_zh: str,
    name_en: str,
    source_work: str,
    mode_info: dict[str, Any],
    user_facts: dict[str, Any],
    visual_identity: dict[str, Any],
    visual_observations: list[str],
    expr_count: int = 14,
    reference_dossiers: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """Build mode-aware system and user prompts for generating a complete V3 persona + decoupled expression plan."""
    mode = mode_info["mode"]
    is_orig = mode_info["is_original"]

    mode_rules = {
        "canon_reconstruction": (
            f"当前模式：Canon Reconstruction（已有原作角色还原，出处：{source_work}）。\n"
            "- 严格依据原作设定、人物关系、经典桥段与画风还原；不要篡改核心经历或捏造不存在的官配/剧情。\n"
            "- 表情必须取材于原作标志性神态与高人气名场面。"
        ),
        "assisted_creation": (
            "当前模式：Assisted Character Creation（原创角色辅助补全）。\n"
            "- 【铁律】本角色是原创角色！严禁虚构官方原作名称、发行年份、制作公司、声优或不存在的官方剧情。\n"
            "- 【铁律】用户明确给出的设定（user_facts）具有最高优先级，必须全面贯彻，禁止擅自覆盖或弱化。\n"
            "- 其余空白设定请围绕用户设定与视觉气质做自然、立体、有血有肉的原创补全，禁止直接抄袭任何现有知名动漫/游戏角色人设。"
        ),
        "reference_guided_creation": (
            "当前模式：Reference-Guided Character Creation（参考角色引导的原创人物构建）。\n"
            "- 【铁律1 · 原创独立性】本角色是**独立原创角色**！严禁继承参考角色的姓名、官方身份/职业、专属剧情、世界观、标志性服装/帽子/道具、原作固定口头禅/台词库，也严禁虚构官方原作或克隆声优。\n"
            "- 【铁律2 · 三源融合优先级】A. 用户明确设定与约束（最高优先级） > B. 参考角色的抽象人格/动机/情绪/语言节奏 > C. 原创插画的视觉灵感与 AI 补全。\n"
            "- 【铁律3 · 冲突化解】若 A/B/C 之间存在张力，优先保留用户要求，并通过「不同场景下的性格反差」自然融合，严禁把互相矛盾的标签生硬堆叠。\n"
            "- 【铁律4 · 表情零外貌污染】参考角色只提供情绪表达规律；所有表情的 `visual_features` 生图提示词**严禁出现参考角色名字或参考角色的服饰/帽子/道具/发色**，只能描述原创角色自身的眉眼嘴与情绪状态。\n"
            "- 【铁律5 · 区分不确定性】若参考档案标注 `unverified_placeholder`，不得编造其冷门设定，请只基于用户明确要求与视觉灵感创作并在 `provenance.conflict_resolutions` 注明。"
        ),
        "autonomous_creation": (
            "当前模式：Autonomous Character Creation（原创角色纯视觉自主创作）。\n"
            "- 【铁律】本角色是原创角色！严禁虚构官方原作名称、发行年份、制作公司、声优或不存在的官方剧情。\n"
            "- 【反刻板印象铁律】视觉线索只能作为审美气质与氛围灵感，禁止仅凭外貌臆断人物年龄数字、职业、出身悲剧或刻板标签。\n"
            "- 请创作一个鲜活、自然、有真实反差感与小缺点的独特原创人格，禁止直接套用或抄袭任何现有知名动漫/游戏角色。"
        ),
    }[mode]

    ref_block = ""
    if reference_dossiers:
        ref_block = f"\n【来源 B：参考角色抽象调研档案（仅提取抽象特质，严禁复制姓名/职业/服装/剧情/台词库）】\n{json.dumps(reference_dossiers, ensure_ascii=False, indent=2)}\n"

    tc = parse_expr_count(expr_count, default=14)
    if tc <= 0:
        count_header = "自由决定数量（1–24 套，宁缺毋滥，严禁为凑满 12/14/16 格硬编不合性格的表情！）"
        count_rule = (
            "   - **自由数量与非对称分布**：根据本角色真实的情绪丰富度与原作/人设习惯自主决定总套数（1–24 套，例如沉静寡言角色可只需 7–10 套，外放百变角色可到 15–22 套），"
            "严禁机械平均分配各情绪桶，也严禁为了凑 12 或 16 格强行塞入该角色绝不会露出的表情！"
        )
    else:
        count_header = f"建议约 {tc} 套（软目标，允许按角色实际需要上下浮动，范围 1–{MAX_EXPRESSIONS_PER_PLAN} 套）"
        count_rule = (
            f"   - **非对称分布（软目标约 {tc} 套）**：第 1 套必须为 `mode: \"base_live\"` 默认常态表情；其余按本角色真实的情绪占比自由归入 "
            "`base / personality / signature / canon / subtle / custom`，严禁机械套用「4 基础 + 6 性格 + 4 招牌」等对称配额，也严禁为凑数硬编 OOC 表情。"
        )

    sys_prompt = (
        "你是资深原创角色总监与 2.5D 桌宠交互设计师。你擅长塑造立体、自然、不落俗套、不靠堆砌口癖卖萌的鲜活角色，"
        "并能设计完全解耦、与人格高度绑定的语义化表情表。\n"
        "请严格输出**纯 JSON 对象**（严禁 Markdown 代码块、注释或多余解释文字）。"
    )

    user_prompt = f"""{mode_rules}

【角色标识】
- character_id: {char_id}
- 中文名: {name_zh}（英文名: {name_en}）
- 是否原创: {"是（原创，无官方原作）" if is_orig else f"否（原作：{source_work}）"}

【来源 A：用户明确指定的事实（user_facts · 最高优先级）】
{json.dumps(user_facts, ensure_ascii=False, indent=2)}
{ref_block}
【来源 C：客观视觉观察（visual_identity / visual_observations · 仅作审美氛围灵感，不得当作真实人格事实，未知项严禁脑补）】
{json.dumps({"visual_identity": visual_identity, "visual_observations": visual_observations}, ensure_ascii=False, indent=2)}

【创作质量要求】
1. 必须有真实**性格反差**（`contrast.surface` vs `contrast.inner`）、具体**喜好/厌恶**、生活化**习惯**与可爱但真实的**小缺点**。
2. 明确区分 `daily / excited / serious / comfort / tired / annoyed / shy` 七种情绪下的**语言变化**；`situational_reactions` 在日常、认真、安慰、疲惫下必须呈现出与人格一致的差异，禁止变成同一个“通用贴心客服”。
3. `verbal_habits` 必须是低频自然的表达习惯，严禁要求角色每句都带固定口癖、颜文字或无意义卖萌。
4. 声音描述 `voice_profile` 仅描述自然音色特征与候选标签，**严禁**指定克隆真人或原作声优声音。
5. **反模板化铁律与 `expression_profile`（核心！）**：
   - **严禁套用固定 `C02–C13` 情绪槽位模板**（严禁机械照搬「得意猫嘴 / 委屈泪目 / 夸张大哭 / 呆滞发懵 / 惊恐石化 / 闪亮兴奋 / 别扭鼓腮 / 犯困嗜睡」这套通用清单）！
   - **同情绪差异化表达（`expression_style_map`）**：同样是生气，有的角色鼓腮抗议，有的沉默半睁眼，有的冷笑，有的反而突然变得异常礼貌微笑发冷；同样是开心，有的弯月大笑，有的只是眼尾极轻放松。请先填写 `character_profile.expression_profile`，再据此设计具体表情！
   - **刻意省略的情绪（`omitted_emotions`）**：明确列出本角色**不会**被硬塞进表情表的情绪及原因（例如克制角色可省略「夸张大哭」「惊恐石化」，直率角色可省略「阴冷讥笑」）。
   - **反应速度与动效节奏（`reaction_speed`）**：在 `instant / snappy / measured / slow_deadpan / guarded_then_soft` 中选出最贴合本角色神经反应速度的档位，并可按需微调参数混合速率与淡入淡出时长。
6. **专属表情规划（{count_header}）**：
   - 彻底解除固定 `c01..c16` 编号语义绑定！为本角色起**有语义的英文 snake_case `id`**（例如 `polite_cold_smile`、`silent_avert`、`dry_smirk`、`puffy_protest`、`rare_warm_glance`），严禁套用千篇一律的通用模板名。
{count_rule}
   - 每套表情必须包含：独立的 `id`、`code`（如 B01/P01/S01/K01/U01/X01）、`label`（2-5字中文名）、`category`（`base|personality|signature|canon|subtle|custom`）、`mode`（除默认常态用 `base_live` 外其余用 `overlay`）、`semantic_tags`（英文标签数组，方便运行时识别如 `neutral`/`happy`/`comfort`/`tired`/`serious`/`tease`/`headrub`/`poke`/`shy`/`surprised`/`sad`/`sparkle`/`deadpan`/`wink`/`polite_cold`/`silent_angry`）、`trigger_conditions`（具体何时触发）、`desc`、`visual_features`（`zh` 给豆包/即梦的精准眉眼嘴中文描述 + `en` 对应英文描述，严禁蓝色卡通水滴汗珠 Emoji、文字或手部）、`mouth`（`mouth_id` 如 `mouth_closed`/`mouth_smile`/`mouth_parted`/`mouth_small_o`/`mouth_open_soft`/`mouth_open_happy`/`mouth_open_shout`/`mouth_grit`/`mouth_smirk`/`mouth_pout`/`mouth_sulk`/`mouth_cat`）、`voice_style`（`speechTone`: `neutral|happy|soft|angry|flustered|cry`，`rate_delta` 如 `"+6%"`/`"-8%"`/`"+0%"`，`pitch_delta` 如 `"+4Hz"`/`"-3Hz"`，`energy`: `low|medium|high`）、`motion`（`impulse_rot` -0.25..0.25，`impulse_bounce` 0..85，`particles`: `null|"headrub"|"angry"|"sparkle"|"soft"`）。
   - 可选高级字段：`transition`（单表情覆写 `blend_rate` / `overlay_fade_in_s` / `overlay_fade_out_s` / `hold_s`）、`viseme_chain`（该表情说话时偏好的口型序列，如克制角色可用 `["mouth_closed","mouth_parted","mouth_open_soft"]`）、`source_reference`（原作分镜/立绘差分出处说明）。

请严格返回以下 JSON 结构：
{{
  "character_profile": {{
    "display_name": {{"zh": "{name_zh}", "en": "{name_en}", "ja": "{name_en}"}},
    "lore_and_relationships": {{
      "source_work": "{'原创角色（无官方原作）' if is_orig else source_work}",
      "worldview": "1-2句日常背景或世界观（原创时不得虚构官方出处）",
      "signature_gags": ["生活化小趣事1", "生活化小趣事2"]
    }},
    "personality": {{
      "archetype": "一句话立体定位",
      "core_traits": ["特质1", "特质2", "特质3", "特质4"],
      "contrast": {{"surface": "外在给人的第一印象", "inner": "相处后显露的另一面"}},
      "likes": ["具体喜好1", "具体喜好2", "具体喜好3"],
      "dislikes": ["具体厌恶1", "具体厌恶2", "具体厌恶3"],
      "habits": ["日常习惯1", "日常习惯2"],
      "flaws": ["真实小缺点1", "真实小缺点2"],
      "boundaries": ["不可 OOC 底线1", "不可 OOC 底线2"],
      "speech_style": {{
        "tone": "英文语气关键词",
        "avg_sentence_length": "short | short_to_medium | medium",
        "sentence_rhythm": "中文描述句式节奏",
        "address_user_as": "对用户的自然称呼",
        "verbal_habits": ["自然表达习惯1（低频）", "自然表达习惯2（低频）"],
        "habit_frequency_rule": "低频自然点缀，严禁每句重复或无意义卖萌",
        "forbidden_cliches": ["本角色绝不会用的套路1", "套路2"]
      }},
      "system_prompt_template": "2-3句可直接给桌宠 AI 大脑的角色扮演核心指令（严禁括号动作描写）"
    }},
    "user_relationship": {{
      "role": "角色在用户身边的定位",
      "distance": "距离感描述",
      "address_user_as": "对用户的称呼",
      "dynamic": "日常互动张力与相处方式",
      "trust_progression": "随羁绊提升的细微变化"
    }},
    "emotional_speech_shifts": {{
      "daily": "...", "excited": "...", "serious": "...", "comfort": "...", "tired": "...", "annoyed": "...", "shy": "..."
    }},
    "situational_reactions": {{
      "daily": {{"intent": "...", "tone": "neutral", "preferred_expression": "expr_id", "preferred_tags": ["daily"], "sample_lines": ["1句示例"]}},
      "serious": {{"intent": "...", "tone": "neutral", "preferred_expression": "expr_id", "preferred_tags": ["serious"], "sample_lines": ["1句示例"]}},
      "comfort": {{"intent": "...", "tone": "soft", "preferred_expression": "expr_id", "preferred_tags": ["comfort"], "sample_lines": ["1句示例"]}},
      "tired": {{"intent": "...", "tone": "soft", "preferred_expression": "expr_id", "preferred_tags": ["tired"], "sample_lines": ["1句示例"]}},
      "praise": {{"intent": "...", "tone": "happy", "preferred_expression": "expr_id", "preferred_tags": ["happy"], "sample_lines": ["1句示例"]}},
      "tease": {{"intent": "...", "tone": "neutral", "preferred_expression": "expr_id", "preferred_tags": ["tease"], "sample_lines": ["1句示例"]}},
      "head_pat": {{"intent": "...", "tone": "soft", "preferred_expression": "expr_id", "preferred_tags": ["headrub"], "sample_lines": ["1句示例"]}},
      "poke": {{"intent": "...", "tone": "angry", "preferred_expression": "expr_id", "preferred_tags": ["poke"], "sample_lines": ["1句示例"]}},
      "idle_long": {{"intent": "...", "tone": "soft", "preferred_expression": "expr_id", "preferred_tags": ["sleepy"], "sample_lines": ["1句示例"]}}
    }},
    "voice_profile": {{
      "summary": "中文声音画像描述",
      "pitch": "low | medium_low | medium | medium_high | high",
      "timbre": "crisp | natural | soft | cool | warm | clear",
      "pace": "slow | medium | fast",
      "energy": "low | medium | high",
      "age_feel": "young | teen | adult | teen_male",
      "language": "zh-CN | ja-JP | en-US",
      "tags": ["英文音色标签列表"]
    }},
    "expression_profile": {{
      "emotional_distribution": {{"calm_daily": "占比(0-1)或频率说明", "dominant_mood_here": "按本角色真实重心命名"}},
      "expression_style_map": {{
        "when_angry": "本角色生气时的独特外显方式（如鼓腮/沉默/冷笑/异常礼貌）",
        "when_happy": "本角色开心时的独特外显方式",
        "when_sad": "本角色难过时的独特外显方式",
        "when_shy": "本角色害羞时的独特外显方式",
        "when_surprised": "本角色惊讶时的独特外显方式",
        "when_affectionate": "本角色表达好感时的独特外显方式",
        "when_tired": "本角色疲惫时的独特外显方式",
        "when_confused": "本角色困惑时的独特外显方式"
      }},
      "omitted_emotions": ["刻意不做的情绪及原因（如：夸张大哭：本角色性格克制）"],
      "reaction_speed": {{
        "preset": "instant | snappy | measured | slow_deadpan | guarded_then_soft（按角色真实反应速度选择）"
      }},
      "micro_habits": ["细微表情/行为习惯1", "习惯2"],
      "behavioral_notes": "一句话总结该角色的情绪幅度与克制原则"
    }},
    "idle_and_proactivity": {{
      "energy_level": "low | medium | high（请与性格能量严格一致）",
      "breath_speed": "数字：low约1.1-1.25 / medium约1.35-1.5 / high约1.55-1.8",
      "breath_amp": "数字：low约0.8-0.9 / medium约1.0 / high约1.05-1.2",
      "head_sway_amp": "数字：low约0.08-0.13 / medium约0.16-0.2 / high约0.22-0.3",
      "blink_interval_min": "数字：low约3.4-4.2 / medium约2.6-3.0 / high约1.9-2.4",
      "blink_interval_max": "数字：比 min 大 2.4-3.5",
      "proactive_enabled": false,
      "proactive_interval_s": 120,
      "proactive_style": "主动搭话的风格描述",
      "proactive_topics": ["话题1", "话题2", "话题3"]
    }}
  }},
  "expressions": [
    {{
      "id": "semantic_id_here",
      "code": "B01",
      "label": "中文名",
      "category": "base",
      "mode": "base_live",
      "intensity": 0.4,
      "semantic_tags": ["neutral", "daily"],
      "trigger_conditions": ["何时使用"],
      "desc": "简短说明",
      "facial_anatomy": {{"brows_and_lids": "眉眼变化", "pupils_and_gaze": "瞳孔与视线变化", "mouth_and_blush": "嘴型与腮红"}},
      "visual_features": {{"zh": "中文五官描述（严禁出现参考角色名/服饰）", "en": "English facial expression description (NO reference character name/outfit)"}},
      "mouth": {{"mouth_id": "mouth_closed"}},
      "voice_style": {{"speechTone": "neutral", "rate_delta": "+0%", "pitch_delta": "+0Hz", "energy": "medium"}},
      "motion": {{"impulse_rot": 0.0, "impulse_bounce": 0.0, "particles": null}}
    }}
  ]
}}"""
    return sys_prompt, user_prompt


def call_llm_stage0_v3(
    sys_prompt: str,
    user_prompt: str,
    *,
    api_key: str,
    base_url: str,
    model: str,
    temperature: float = 0.78,
    max_tokens: int = 8000,
    timeout_s: float = 120.0,
    max_attempts: int = 2,
) -> dict[str, Any]:
    """Call OpenAI-compatible / DeepSeek chat completions API and parse strict JSON (with truncation retry)."""
    last_err: Exception | None = None
    cur_user = user_prompt + "\n\n【重要】请确保输出紧凑精炼的完整单层闭合 JSON（每条表情描述简洁精准，15-35字内），严禁截断。"
    for attempt in range(max(1, int(max_attempts))):
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": cur_user},
            ],
            "temperature": temperature if attempt == 0 else max(0.4, temperature - 0.2),
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        req = urllib.request.Request(
            f"{base_url.rstrip('/')}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": "DEMON-Workflow-Stage0-V3/1.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            choice = body["choices"][0]
            raw = str(choice["message"]["content"]).strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", raw, flags=re.S).strip()
            try:
                return json.loads(raw)
            except json.JSONDecodeError as je:
                m = re.search(r"\{.*\}", raw, flags=re.S)
                if m:
                    return json.loads(m.group(0))
                raise RuntimeError(f"LLM returned invalid/truncated JSON (finish_reason={choice.get('finish_reason')}, chars={len(raw)}): {je}") from je
        except Exception as e:
            last_err = e
            if attempt + 1 < max_attempts:
                cur_user = user_prompt + "\n\n【重试提醒】上一次输出因过长被截断，请大幅精简每条文字（每项10-20字，不要换行缩进），输出紧凑合法 JSON！"
                continue
            raise
    assert last_err is not None
    raise last_err


def _write_json_lf(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def create_persona_bundle(
    *,
    char_id: str,
    name_zh: str,
    name_en: str,
    out_dir: Path,
    source_work: str = "",
    mode: str = "auto",
    user_hints: str | dict | None = None,
    voice_hints: str | None = None,
    traits: str | None = None,
    relationship: str | None = None,
    ref_chars: list[str] | str | None = None,
    speech_refs: list[str] | str | None = None,
    expression_refs: list[str] | str | None = None,
    interaction_prefs: str | list[str] | None = None,
    user_constraints: str | list[str] | None = None,
    locked_traits: str | list[str] | None = None,
    ref_research_json: Path | None = None,
    identity_json: Path | None = None,
    visual_json: Path | None = None,
    expr_count: int = 14,
    grid: Any = (2, 2),
    auto_llm: bool = False,
    import_bundle: Path | None = None,
    lock_fields: list[str] | None = None,
    work_root: Path | None = None,
) -> dict[str, Any]:
    """
    Create or regenerate a complete V3 Stage 0 bundle:
      - `character_profile.json` (schema 3.0.0)
      - `expression_plan.json` (schema 3.0.0)
      - `reference_research.json` (when reference characters are supplied)
      - `00_STAGE0_V3_LLM_PROMPT.md` (copy-paste prompt for web / agent relay)
      - `STAGE0_PREVIEW.md` (low-cost preview card before generating expression art)
    Preserves any previously locked dotted fields when regenerating in an existing `out_dir`.
    """
    cid = char_id.strip().lower()
    out_dir.mkdir(parents=True, exist_ok=True)

    user_facts = parse_user_hints(
        user_hints, voice_hints, traits, relationship,
        ref_chars=ref_chars, speech_refs=speech_refs, expression_refs=expression_refs,
        interaction_prefs=interaction_prefs, user_constraints=user_constraints, locked_traits=locked_traits,
    )
    all_refs = (
        list(user_facts.get("personality_references") or [])
        + list(user_facts.get("speech_references") or [])
        + list(user_facts.get("expression_inspirations") or [])
    )
    research_raw = None
    if ref_research_json and ref_research_json.is_file():
        research_raw = json.loads(ref_research_json.read_text(encoding="utf-8"))
    dossiers = normalize_reference_dossiers(all_refs, research_raw) if (all_refs or research_raw) else []
    if dossiers and not all_refs:
        user_facts["personality_references"] = [
            {"character": d["character"], "work": d.get("work", ""), "aspect": d.get("aspect", "personality"), "weight": 1.0, "notes": ""}
            for d in dossiers
        ]

    mode_info = detect_stage0_mode(source_work, user_hints=user_facts, requested_mode=mode)
    visual_identity, visual_observations = load_visual_identity(
        identity_json=identity_json, visual_json=visual_json, char_id=cid, work_root=work_root,
    )

    ref_research_path = ""
    if dossiers:
        rr_p = out_dir / "reference_research.json"
        _write_json_lf(rr_p, {"schema_version": "3.0.0", "generated_at_utc": utc_now_iso(), "dossiers": dossiers})
        ref_research_path = str(rr_p)
        if any(d.get("research_status") != "verified_external_research" for d in dossiers):
            unv = [f"{'《'+d['work']+'》' if d.get('work') else ''}{d['character']}" for d in dossiers if d.get("research_status") != "verified_external_research"]
            (out_dir / "00A_REFERENCE_RESEARCH_PROMPT.md").write_text(
                f"# Step 0A：参考角色 9 维度联网调研提示词（{'、'.join(unv)}）\n\n"
                "请先用支持联网搜索的 AI（DeepSeek / Gemini / ChatGPT）查阅上述角色的官方设定与原作剧情，"
                "返回包含 9 个维度（core_traits / motivations / emotional_expression / adversity_response / social_habits / "
                "contrast_and_flaws / speech_rhythm_and_style / situational_patterns / abstract_voice_impression）及 "
                "`confirmed_facts` / `behavioral_inferences` / `uncertainties` / `sources` / `forbidden_visual_terms` 的 JSON，"
                "严禁继承姓名、职业、服装、剧情、台词库或声优声音克隆。保存后传入 `--ref-research-json` 重新运行。\n",
                encoding="utf-8",
                newline="\n",
            )

    existing_profile: dict | None = None
    prof_path = out_dir / "character_profile.json"
    if prof_path.is_file():
        try:
            existing_profile = json.loads(prof_path.read_text(encoding="utf-8"))
        except Exception:
            existing_profile = None

    sys_prompt, user_prompt = build_stage0_v3_llm_prompts(
        char_id=cid,
        name_zh=name_zh,
        name_en=name_en,
        source_work=source_work,
        mode_info=mode_info,
        user_facts=user_facts,
        visual_identity=visual_identity,
        visual_observations=visual_observations,
        expr_count=expr_count,
        reference_dossiers=dossiers,
    )
    prompt_md = out_dir / "00_STAGE0_V3_LLM_PROMPT.md"
    prompt_md.write_text(
        f"# Stage 0 V3 · 角色人格与解耦表情规划提示词（模式：`{mode_info['mode']}`）\n\n"
        f"> 将下方提示词复制到 DeepSeek / 豆包 / Gemini / ChatGPT，保存返回的纯 JSON 后执行：\n"
        f"> ```bash\n"
        f"> python tools/demon_workflow.py create-persona --char {cid} --name-zh \"{name_zh}\" --name-en \"{name_en}\" --import-json ./draft.json\n"
        f"> ```\n\n"
        f"## System Prompt\n```text\n{sys_prompt}\n```\n\n"
        f"## User Prompt\n```text\n{user_prompt}\n```\n",
        encoding="utf-8",
        newline="\n",
    )

    generator = "offline_scaffold"
    llm_error = ""
    raw_bundle: dict[str, Any] | None = None

    if import_bundle is not None:
        if not import_bundle.is_file():
            raise FileNotFoundError(f"Import bundle JSON not found: {import_bundle}")
        raw_bundle = json.loads(import_bundle.read_text(encoding="utf-8"))
        generator = "imported_bundle"
    elif auto_llm:
        cfg = resolve_llm_config()
        if not cfg["api_key"]:
            raise RuntimeError("`--auto-llm` / `--auto-deepseek` requires DEEPSEEK_API_KEY, OPENAI_API_KEY, or LLM_API_KEY.")
        raw_bundle = call_llm_stage0_v3(
            sys_prompt, user_prompt,
            api_key=cfg["api_key"], base_url=cfg["base_url"], model=cfg["model"],
        )
        generator = f"{cfg['provider']}:{cfg['model']}"

    if raw_bundle and isinstance(raw_bundle, dict):
        raw_prof = raw_bundle.get("character_profile") if isinstance(raw_bundle.get("character_profile"), dict) else raw_bundle
        if "expression_profile" not in raw_prof and isinstance(raw_bundle.get("expression_profile"), dict):
            raw_prof = dict(raw_prof)
            raw_prof["expression_profile"] = raw_bundle["expression_profile"]
        prof = sanitize_and_validate_profile(
            raw_prof,
            char_id=cid,
            name_zh=name_zh,
            name_en=name_en,
            mode_info=mode_info,
            user_facts=user_facts,
            visual_identity=visual_identity,
            visual_observations=visual_observations,
            generator=generator,
            existing_profile=existing_profile,
            locked_fields=lock_fields,
            reference_dossiers=dossiers,
        )
        raw_ep_plan = raw_bundle.get("expression_plan") if isinstance(raw_bundle.get("expression_plan"), dict) else {}
        raw_exprs = raw_bundle.get("expressions")
        if not raw_exprs:
            raw_exprs = raw_ep_plan.get("expressions")
        raw_composites = raw_bundle.get("composites") or raw_ep_plan.get("composites")
        plan_grid = raw_ep_plan.get("grid") if (grid == (2, 2) and raw_ep_plan.get("grid")) else grid
        if isinstance(raw_exprs, list) and len(raw_exprs) >= 1:
            plan = sanitize_expression_plan(
                raw_exprs,
                char_id=cid,
                name_zh=name_zh,
                name_en=name_en,
                style_summary=visual_identity.get("palette_and_style", ""),
                grid=plan_grid,
                expression_profile=prof.get("expression_profile"),
                omitted_emotions=raw_bundle.get("omitted_emotions") or raw_ep_plan.get("omitted_emotions"),
                composites=raw_composites if isinstance(raw_composites, list) else None,
            )
        else:
            axis = _detect_energy_axis(user_facts)
            plan = sanitize_expression_plan(
                _offline_expression_specs(axis, expr_count),
                char_id=cid, name_zh=name_zh, name_en=name_en,
                style_summary=visual_identity.get("palette_and_style", ""),
                grid=plan_grid,
                expression_profile=prof.get("expression_profile"),
            )
    else:
        scaf = build_offline_scaffold(
            char_id=cid,
            name_zh=name_zh,
            name_en=name_en,
            source_work=source_work,
            mode_info=mode_info,
            user_facts=user_facts,
            visual_identity=visual_identity,
            visual_observations=visual_observations,
            expr_count=expr_count,
            grid=grid,
        )
        prof = sanitize_and_validate_profile(
            scaf["character_profile"],
            char_id=cid,
            name_zh=name_zh,
            name_en=name_en,
            mode_info=mode_info,
            user_facts=user_facts,
            visual_identity=visual_identity,
            visual_observations=visual_observations,
            generator="offline_scaffold",
            existing_profile=existing_profile,
            locked_fields=lock_fields,
            reference_dossiers=dossiers,
        )
        plan = scaf["expression_plan"]

    # Validate situational_reactions preferred_expression IDs against actual plan
    valid_eids = {it["id"] for it in plan["expressions"]}
    for sk, rv in (prof.get("situational_reactions") or {}).items():
        if rv.get("preferred_expression") not in valid_eids:
            tags = rv.get("preferred_tags") or [sk]
            matched = next((it["id"] for it in plan["expressions"] if set(tags) & set(it["semantic_tags"])), plan["default_preset"])
            rv["preferred_expression"] = matched
    for rk in ("head_pat", "poke", "idle_long"):
        if rk in prof["interaction_reactions"] and rk in prof["situational_reactions"]:
            prof["interaction_reactions"][rk]["preferred_expression"] = prof["situational_reactions"][rk]["preferred_expression"]

    plan_path = out_dir / "expression_plan.json"
    _write_json_lf(prof_path, prof)
    _write_json_lf(plan_path, plan)

    vcfg_existing = None
    vp_existing = out_dir / "voice_config.json"
    if vp_existing.is_file():
        try:
            vcfg_existing = json.loads(vp_existing.read_text(encoding="utf-8"))
        except Exception:
            vcfg_existing = None
    preview_md = out_dir / "STAGE0_PREVIEW.md"
    preview_md.write_text(
        render_persona_preview_markdown(prof, plan, voice_cfg=vcfg_existing, dossiers=dossiers),
        encoding="utf-8",
        newline="\n",
    )

    # Check visual_features prompts for accidental reference-character leakage
    vf_blob = "\n".join(
        f"{(it.get('visual_features') or {}).get('zh', '')}\n{(it.get('visual_features') or {}).get('en', '')}"
        for it in (plan.get("expressions") or [])
    )
    leakage_hits = check_reference_leakage(vf_blob, dossiers)

    return {
        "ok": True,
        "character_id": cid,
        "mode": mode_info["mode"],
        "is_original": mode_info["is_original"],
        "mode_reason": mode_info["reason"],
        "generator": generator,
        "llm_error": llm_error,
        "out_dir": str(out_dir),
        "character_profile": str(prof_path),
        "expression_plan": str(plan_path),
        "reference_research": ref_research_path,
        "preview_markdown": str(preview_md),
        "prompt_markdown": str(prompt_md),
        "expression_counts": plan["counts"],
        "locked_fields": prof.get("locked_fields", []),
        "visual_source": visual_identity.get("source", "unknown"),
        "user_facts": prof["provenance"]["user_facts"],
        "reference_leakage_hits": leakage_hits,
    }


def update_profile_locks(profile_path: Path, *, lock: list[str] | None = None, unlock: list[str] | None = None) -> dict[str, Any]:
    if not profile_path.is_file():
        raise FileNotFoundError(f"Profile not found: {profile_path}")
    prof = json.loads(profile_path.read_text(encoding="utf-8"))
    cur = list(prof.get("locked_fields") or [])
    for p in (lock or []):
        if p and p not in cur:
            cur.append(p)
    un_set = set(unlock or [])
    cur = [p for p in cur if p not in un_set]
    prof["locked_fields"] = cur
    _write_json_lf(profile_path, prof)
    return {"ok": True, "profile": str(profile_path), "locked_fields": cur}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Stage 0 V3 Persona Architect & Decoupled Expression Planner")
    ap.add_argument("--char", required=True)
    ap.add_argument("--name-zh", required=True)
    ap.add_argument("--name-en", required=True)
    ap.add_argument("--source-work", default="")
    ap.add_argument("--mode", choices=["auto", "canon", "assisted", "reference", "autonomous"], default="auto")
    ap.add_argument("--user-hints", default="", help="Free-form hints or natural language (e.g. '我喜欢XX的YY，希望有类似性格')")
    ap.add_argument("--hints-json", default="", help="Optional JSON file containing user hints")
    ap.add_argument("--traits", default="", help="Comma-separated user-specified personality traits")
    ap.add_argument("--voice-hints", default="", help="User-specified voice keywords")
    ap.add_argument("--relationship", default="", help="User-specified relationship to character")
    ap.add_argument("--ref-char", action="append", default=[], help="Reference character for personality (repeatable, e.g. '《作品》角色')")
    ap.add_argument("--speech-ref", action="append", default=[], help="Reference character for speech style (repeatable)")
    ap.add_argument("--expression-ref", action="append", default=[], help="Reference character for expression inspiration (repeatable)")
    ap.add_argument("--interaction-prefs", default="", help="Optional interaction preferences")
    ap.add_argument("--constraints", default="", help="Optional user constraints / prohibitions")
    ap.add_argument("--locked-traits", default="", help="Comma-separated locked core traits (highest priority)")
    ap.add_argument("--ref-research-json", default="", help="Optional verified 9-dimension reference research JSON")
    ap.add_argument("--identity-json", default="", help="Optional Stage -1 identity.json path")
    ap.add_argument("--visual-json", default="", help="Optional standalone visual identity JSON path")
    ap.add_argument("--expr-count", type=str, default="14", help="Target expression count (1-40, or '0'/'auto' for character-driven free count; default 14)")
    ap.add_argument("--grid", type=str, default="2x2", help="Contact sheet grid layout (e.g. 2x2, 3x2, 3x3, 4x2, 4x4, or single/1x1; default 2x2)")
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--auto-llm", "--auto-deepseek", dest="auto_llm", action="store_true")
    ap.add_argument("--import-json", default="", help="Import a JSON drafted by an Agent or web LLM")
    ap.add_argument("--lock", default="", help="Comma-separated dotted field paths to lock during regeneration")
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir) if args.out_dir else (REPO_ROOT / "work" / args.char / "stage0_kit")
    hints: str | dict | None = args.user_hints
    if args.hints_json:
        hints = json.loads(Path(args.hints_json).read_text(encoding="utf-8"))
    try:
        res = create_persona_bundle(
            char_id=args.char,
            name_zh=args.name_zh,
            name_en=args.name_en,
            out_dir=out_dir,
            source_work=args.source_work,
            mode=args.mode,
            user_hints=hints,
            voice_hints=args.voice_hints,
            traits=args.traits,
            relationship=args.relationship,
            ref_chars=args.ref_char,
            speech_refs=args.speech_ref,
            expression_refs=args.expression_ref,
            interaction_prefs=args.interaction_prefs,
            user_constraints=args.constraints,
            locked_traits=args.locked_traits,
            ref_research_json=Path(args.ref_research_json) if args.ref_research_json else None,
            identity_json=Path(args.identity_json) if args.identity_json else None,
            visual_json=Path(args.visual_json) if args.visual_json else None,
            expr_count=parse_expr_count(args.expr_count, default=14),
            grid=parse_grid_spec(args.grid),
            auto_llm=args.auto_llm,
            import_bundle=Path(args.import_json) if args.import_json else None,
            lock_fields=_split_list(args.lock),
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
