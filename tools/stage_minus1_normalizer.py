"""
DEMON-Workflow V3 · Stage -1: Illustration Normalization Engine
===============================================================
Converts an arbitrary anime/Galgame illustration (complex background, tilted head,
winking eye, crossing arms/props, tight margins, etc.) into a clean, See-through-ready
frontal base portrait — while keeping existing clean standing portraits untouched.

Design principles (100% generic — zero character-specific hardcoding):
  1. Three-tier reference hierarchy (anti-drift):
       - Tier 1 `identity_ref`: original illustration (`refs/01_original<ext>`) — always preserved untouched.
       - Tier 2 `structure_ref`: finalized frontal portrait (`standardized/standard_master.png`
         and `standardized/<id>_seethrough_ready.png`) — passed to BOTH See-through and `repair-psd --src`.
       - Tier 3 `expression_anchor_ref`: `runtime/characters/<id>/stage0/face_anchor_512.png` (from `compile-v2`).
  2. Minimal-change routing (`--mode auto | keep | rebuild`):
       - `pass_through`: already clean white/transparent portrait with safe margins.
       - `deterministic_pad`: clean background, only needs safe top/left/right white margins (no redraw!).
       - `local_inpaint`: mostly frontal upright clean portrait with localized occlusion/prop only.
       - `reference_rebuild`: complex scene, strong tilt/yaw, closed/winking eye, crossing props, or `--mode rebuild`.
       - `blocked_needs_user`: ambiguous multi-person, back-only, or insufficient facial visibility.
  3. White-garment & pale-hair protection:
       - Uses border-connected flood fill (never global brightness keying!) when inspecting margins
         and bounding boxes, protecting white dresses, sclera, pale hair, and anti-aliased line art.
  4. Honest execution channels (never mislabels prompt export or manual relay as automated API):
       - `deterministic`    : code-only EXIF/alpha/padding/resize (zero generative model)
       - `api_adapter`      : opt-in OpenAI-compatible Images Edit API (`--backend api`)
       - `agent_assisted`   : in-session Agent image editing imported via `--resume --candidate`
       - `web_manual_relay` : copy-paste ZH/EN prompt packs imported via `--resume --candidate`
  5. Safe retries, versioning & recovery:
       - Archives every round (`candidates/round_01/`, ...), supports locking a chosen version,
         defaults to `max_retries=2`, and always anchors retry prompts back to `01_original`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageOps

REPO_ROOT = Path(__file__).resolve().parent.parent
PROMPT_TEMPLATE_VERSION = "3.0.0"
SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VALID_MODES = ("auto", "keep", "rebuild")
VALID_ROUTES = ("pass_through", "deterministic_pad", "local_inpaint", "reference_rebuild", "blocked_needs_user")
VALID_CHANNELS = ("deterministic", "api_adapter", "agent_assisted", "web_manual_relay")
VALID_BACKENDS = ("auto", "relay", "api")

# Thresholds for deterministic margin & background heuristics
MIN_RECOMMENDED_SIDE = 512
WHITE_DIST_TOL = 22.0
SAFE_MARGIN_TOP = 0.045
SAFE_MARGIN_SIDE = 0.040
TARGET_PAD_TOP = 0.065
TARGET_PAD_SIDE = 0.060
TARGET_MAX_SIDE = 1600


class NormalizationError(RuntimeError):
    """Raised when Stage -1 input, candidate, or resume state is invalid."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_json_lf(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(path)


def _write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text.replace("\r\n", "\n").replace("\r", "\n"), encoding="utf-8", newline="\n")
    tmp.replace(path)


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


def _open_upright_image(path: Path) -> tuple[Image.Image, dict[str, Any]]:
    """Open an image, apply EXIF orientation safely, and return (image, meta)."""
    if not path.is_file():
        raise NormalizationError(f"Image file not found: {path}")
    try:
        with Image.open(path) as raw_im:
            raw_im.load()
            fmt = str(raw_im.format or path.suffix.lstrip(".")).upper()
            raw_size = list(raw_im.size)
            raw_mode = raw_im.mode
            has_alpha = "A" in raw_im.getbands()
            transposed = ImageOps.exif_transpose(raw_im)
            im = transposed.copy()
    except Exception as e:
        raise NormalizationError(f"Failed to decode image '{path}': {e}") from e
    return im, {
        "format": fmt,
        "raw_size": raw_size,
        "size": list(im.size),
        "raw_mode": raw_mode,
        "has_alpha": has_alpha,
        "exif_rotated": raw_size != list(im.size),
    }


def _border_connected_bg_mask(rgb_small: np.ndarray, tol: float = WHITE_DIST_TOL) -> np.ndarray:
    """
    Flood-fill pure-white-ish background strictly from outer image border pixels.
    NEVER uses global brightness thresholding, so interior white garments, sclera,
    and pale hair remain protected as foreground!
    """
    h, w, _ = rgb_small.shape
    dist = np.linalg.norm(255.0 - rgb_small.astype(np.float32), axis=2)
    near_white = dist <= tol
    bg = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    def seed(y: int, x: int) -> None:
        if near_white[y, x] and not bg[y, x]:
            bg[y, x] = True
            q.append((y, x))

    for x in range(w):
        seed(0, x)
        seed(h - 1, x)
    for y in range(h):
        seed(y, 0)
        seed(y, w - 1)

    while q:
        cy, cx = q.popleft()
        if cy > 0:
            seed(cy - 1, cx)
        if cy + 1 < h:
            seed(cy + 1, cx)
        if cx > 0:
            seed(cy, cx - 1)
        if cx + 1 < w:
            seed(cy, cx + 1)
    return bg


def compute_deterministic_metrics(path: Path) -> dict[str, Any]:
    """Compute honest, non-fabricated image-level metrics (resolution, alpha, border whiteness, margins)."""
    im, meta = _open_upright_image(path)
    w, h = im.size
    has_alpha = meta["has_alpha"]

    if has_alpha:
        rgba = im.convert("RGBA")
        arr_a = np.array(rgba)[:, :, 3]
        border_a = np.concatenate([arr_a[0, :], arr_a[-1, :], arr_a[:, 0], arr_a[:, -1]])
        border_clean_ratio = float((border_a < 20).mean())
        bg_type = "transparent" if border_clean_ratio >= 0.55 else "opaque_rgba"
    else:
        border_clean_ratio = 0.0
        bg_type = "complex_bg"

    rgb = Image.new("RGB", (w, h), (255, 255, 255))
    if has_alpha:
        rgba = im.convert("RGBA")
        rgb.paste(rgba, (0, 0), rgba)
    else:
        rgb = im.convert("RGB")

    if bg_type != "transparent":
        arr_rgb = np.array(rgb)
        border_rgb = np.concatenate([arr_rgb[0, :], arr_rgb[-1, :], arr_rgb[:, 0], arr_rgb[:, -1]], axis=0)
        dist_w = np.linalg.norm(255.0 - border_rgb.astype(np.float32), axis=1)
        border_clean_ratio = float((dist_w <= 25.0).mean())
        # For half-body portraits sitting on the bottom edge, also inspect top+left+right borders!
        tlr_rgb = np.concatenate([arr_rgb[0, :], arr_rgb[:, 0], arr_rgb[:, -1]], axis=0)
        tlr_white_ratio = float((np.linalg.norm(255.0 - tlr_rgb.astype(np.float32), axis=1) <= 25.0).mean())
        if border_clean_ratio >= 0.60 or (tlr_white_ratio >= 0.78 and border_clean_ratio >= 0.50):
            bg_type = "white_bg"
        else:
            bg_type = "complex_bg"
    else:
        rgba = im.convert("RGBA")
        arr_a = np.array(rgba)[:, :, 3]
        tlr_a = np.concatenate([arr_a[0, :], arr_a[:, 0], arr_a[:, -1]])
        tlr_white_ratio = float((tlr_a < 20).mean())

    # Estimate foreground bbox & margins ONLY when background is clean (transparent or white_bg)
    subject_bbox_norm = None
    margins = {"top": None, "bottom": None, "left": None, "right": None}
    tight_edges: list[str] = []
    if bg_type in ("transparent", "white_bg"):
        scale = min(1.0, 320.0 / max(1, max(w, h)))
        sw, sh = max(16, int(round(w * scale))), max(16, int(round(h * scale)))
        if bg_type == "transparent":
            a_small = np.array(im.convert("RGBA").resize((sw, sh), Image.Resampling.BILINEAR))[:, :, 3]
            fg = a_small >= 20
        else:
            rgb_small = np.array(rgb.resize((sw, sh), Image.Resampling.BILINEAR))
            bg_mask = _border_connected_bg_mask(rgb_small, tol=WHITE_DIST_TOL)
            fg = ~bg_mask
        ys, xs = np.where(fg)
        if len(xs) > 0:
            x0, x1 = int(xs.min()), int(xs.max())
            y0, y1 = int(ys.min()), int(ys.max())
            m_top = round(y0 / sh, 4)
            m_bot = round((sh - 1 - y1) / sh, 4)
            m_left = round(x0 / sw, 4)
            m_right = round((sw - 1 - x1) / sw, 4)
            subject_bbox_norm = [round(x0 / sw, 4), round(y0 / sh, 4), round((x1 + 1) / sw, 4), round((y1 + 1) / sh, 4)]
            margins = {"top": m_top, "bottom": m_bot, "left": m_left, "right": m_right}
            if m_top < SAFE_MARGIN_TOP:
                tight_edges.append("top")
            if m_left < SAFE_MARGIN_SIDE:
                tight_edges.append("left")
            if m_right < SAFE_MARGIN_SIDE:
                tight_edges.append("right")
            # Note: bottom touching is normal for waist-up/half-body portraits!

    return {
        **meta,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "aspect_ratio": round(w / max(1, h), 4),
        "low_resolution": min(w, h) < MIN_RECOMMENDED_SIDE,
        "background_type": bg_type,
        "border_clean_ratio": round(border_clean_ratio, 4),
        "top_left_right_clean_ratio": round(tlr_white_ratio, 4),
        "subject_bbox_norm": subject_bbox_norm,
        "margins_norm": margins,
        "tight_edges_tlr": tight_edges,
        "white_subject_protection": "border_flood_fill_only",
    }


def default_offline_vision_assessment(metrics: dict[str, Any]) -> dict[str, Any]:
    """Honest offline fallback assessment: semantic fields remain 'unknown', never fabricated."""
    bg_type = metrics.get("background_type", "complex_bg")
    bg_map = {
        "transparent": "transparent",
        "white_bg": "pure_white",
        "complex_bg": "complex_scene",
        "opaque_rgba": "complex_scene",
    }
    return {
        "schema_version": PROMPT_TEMPLATE_VERSION,
        "source": "offline_unknown",
        "person_count": "unknown",
        "head_yaw": "unknown",
        "head_tilt": "unknown",
        "eye_state": "unknown",
        "mouth_state": "unknown",
        "facial_occlusion": "unknown",
        "hair_boundary": "unknown",
        "hands_and_props": "unknown",
        "background_complexity": bg_map.get(bg_type, "unknown"),
        "framing": "unknown",
        "visibility_sufficient": "unknown",
        "evidence": [
            f"Deterministic inspection only: size={metrics.get('size')}, background_type={bg_type}, "
            f"border_clean_ratio={metrics.get('border_clean_ratio')}, tight_edges_tlr={metrics.get('tight_edges_tlr')}."
        ],
        "uncertainties": [
            "No vision model or human analysis JSON was supplied; person count, head pose, eye/mouth state, "
            "and occlusions are unverified ('unknown')."
        ],
        "recommended_route": "",
        "notes": "Provide --analysis-json (from an Agent or human review) or pass --analyze-vlm with a vision API for semantic assessment.",
    }


def decide_route(
    mode: str,
    metrics: dict[str, Any],
    vision: dict[str, Any],
    *,
    accept_inferred_rebuild: bool = False,
) -> dict[str, Any]:
    """Select the minimal-change normalization route from user mode, deterministic metrics, and vision assessment."""
    if mode not in VALID_MODES:
        raise NormalizationError(f"Unsupported mode '{mode}'. Choose from {VALID_MODES}.")

    bg_clean = metrics.get("background_type") in ("transparent", "white_bg")
    tight_tlr = list(metrics.get("tight_edges_tlr") or [])
    reasons: list[str] = []
    needs_review = vision.get("source") == "offline_unknown"
    blockers: list[str] = []

    person_count = vision.get("person_count")
    if isinstance(person_count, int) and person_count > 1:
        blockers.append(f"Multiple people detected (person_count={person_count}); crop or select a single target character.")
    if vision.get("head_yaw") == "back_only":
        blockers.append("Character is facing completely away (back_only); facial features are not visible.")
    if vision.get("visibility_sufficient") is False:
        blockers.append("Facial/identity visibility reported as insufficient (visibility_sufficient=false).")

    if mode == "keep":
        if tight_tlr and bg_clean:
            return {
                "route": "deterministic_pad",
                "reasons": [f"User requested --mode keep; applying non-destructive white padding on tight edges {tight_tlr}."],
                "needs_human_review": False,
                "blockers": [],
            }
        reasons.append("User requested --mode keep; preserving original pixels without generative redraw.")
        if not bg_clean:
            reasons.append("Note: background is not pure white/transparent; See-through quality may drop unless background is cleaned.")
        return {"route": "pass_through", "reasons": reasons, "needs_human_review": not bg_clean, "blockers": []}

    if blockers and not accept_inferred_rebuild:
        return {
            "route": "blocked_needs_user",
            "reasons": ["Input cannot be safely normalized without user selection, extra reference, or explicit inferred-rebuild consent."],
            "needs_human_review": True,
            "blockers": blockers,
        }

    if mode == "rebuild":
        reasons.append("User explicitly requested --mode rebuild.")
        if blockers and accept_inferred_rebuild:
            reasons.append("Proceeding with user-accepted inferred rebuild; inferred regions must be explicitly recorded.")
        return {"route": "reference_rebuild", "reasons": reasons, "needs_human_review": True, "blockers": []}

    # mode == "auto"
    if vision.get("recommended_route") in VALID_ROUTES and vision.get("recommended_route") != "blocked_needs_user":
        rec = str(vision["recommended_route"])
        if rec in ("pass_through", "deterministic_pad") and not bg_clean:
            rec = "reference_rebuild"
            reasons.append("Vision suggested pass-through, but border metrics show non-white background; upgrading to reference_rebuild.")
        elif rec == "pass_through" and tight_tlr:
            rec = "deterministic_pad"
            reasons.append(f"Clean background portrait needs safe margin padding on {tight_tlr}.")
        else:
            reasons.append(f"Following vision assessment recommendation '{rec}'.")
        return {"route": rec, "reasons": reasons, "needs_human_review": needs_review or rec != "pass_through", "blockers": []}

    # Check semantic severity triggers
    rebuild_triggers = []
    if not bg_clean:
        rebuild_triggers.append(f"non-white/complex background ({metrics.get('background_type')})")
    if vision.get("background_complexity") == "complex_scene":
        rebuild_triggers.append("complex scene background")
    if vision.get("head_yaw") in ("side_profile",):
        rebuild_triggers.append(f"head_yaw={vision.get('head_yaw')}")
    if vision.get("head_tilt") == "strong":
        rebuild_triggers.append("strong head tilt")
    if vision.get("eye_state") in ("winking", "both_closed", "occluded"):
        rebuild_triggers.append(f"eye_state={vision.get('eye_state')}")
    if vision.get("mouth_state") in ("wide_open", "occluded"):
        rebuild_triggers.append(f"mouth_state={vision.get('mouth_state')}")
    if vision.get("facial_occlusion") in ("hand_or_prop", "heavy"):
        rebuild_triggers.append(f"facial_occlusion={vision.get('facial_occlusion')}")
    if vision.get("hands_and_props") in ("crossing_torso", "covering_face"):
        rebuild_triggers.append(f"hands_and_props={vision.get('hands_and_props')}")

    if rebuild_triggers:
        if blockers and accept_inferred_rebuild:
            rebuild_triggers.append("accepted inferred rebuild despite visibility warnings")
        return {
            "route": "reference_rebuild",
            "reasons": ["Reference-guided frontal rebuild selected due to: " + ", ".join(rebuild_triggers) + "."],
            "needs_human_review": True,
            "blockers": [],
        }

    # Minor local occlusion on an otherwise clean frontal upright portrait
    if bg_clean and vision.get("hands_and_props") == "near_body" and vision.get("head_yaw") in ("frontal", "unknown"):
        return {
            "route": "local_inpaint",
            "reasons": ["Clean frontal portrait with minor hand/prop proximity; preferring localized cleanup over full rebuild."],
            "needs_human_review": True,
            "blockers": [],
        }

    # Clean white/transparent portrait with no rebuild triggers
    if bg_clean and tight_tlr:
        return {
            "route": "deterministic_pad",
            "reasons": [f"Clean background portrait; adding safe white margin padding on {tight_tlr} without generative redraw."],
            "needs_human_review": needs_review,
            "blockers": [],
        }

    return {
        "route": "pass_through",
        "reasons": ["Clean background and safe margins detected; skipping generative redraw."],
        "needs_human_review": needs_review,
        "blockers": [],
    }


def default_identity_sheet(char_id: str, metrics: dict[str, Any], vision: dict[str, Any]) -> dict[str, Any]:
    """Build an editable, generic Stage -1 identity sheet scaffold (zero character hardcoding)."""
    return {
        "schema_version": PROMPT_TEMPLATE_VERSION,
        "character_id": char_id,
        "redistributable": False,
        "orientation_convention": "screen_left_right",
        "visual_evidence": list(vision.get("evidence") or [f"Input image {metrics.get('size')} ({metrics.get('background_type')})."]),
        "core_identity": {
            "hair": "保持原画中的发色、发长、发型轮廓与刘海分束（请按原画核对）",
            "eyes": "保持原画中的眼型、瞳色渐变、高光与睫毛特征",
            "face_and_expression_vibe": "保持原画中的脸型、年龄感与原本气质",
            "outfit": "保持原画中可见的服装结构、色彩与层叠细节",
            "body_and_age_impression": "保持原画中的体型比例与肤色",
            "art_style_and_palette": "保持原画的笔触、线稿粗细、色彩与光影语言",
            "non_human_features": "",
        },
        "screen_left_right_asymmetry": [],
        "allowed_adjustments": [
            "将头部归正为平视直立正面、双肩自然平齐",
            "双臂自然下垂且不遮挡躯干",
            "双眼正常睁开视线向前，嘴巴自然轻闭并保留人物原本气质",
        ],
        "invisible_or_inferred": list(vision.get("uncertainties") or ["被遮挡或画面外区域依据可见证据做最小合理补全"]),
        "accessories": [],
        "do_not_change": [
            "禁止改变年龄感、体型、原本画风与色彩语言",
            "禁止镜像翻转画面左右非对称配饰位置",
        ],
    }


def _join_nonempty(items: list[str], sep: str = "；") -> str:
    return sep.join(s.strip() for s in items if isinstance(s, str) and s.strip())


def render_normalization_prompts(
    identity: dict[str, Any],
    route: str,
    *,
    retry_reason: str = "",
    failed_regions: list[str] | None = None,
    has_prior_candidate: bool = False,
) -> dict[str, str]:
    """Render dynamic ZH & EN normalization prompts strictly from `identity.json` fields."""
    ci = identity.get("core_identity") if isinstance(identity.get("core_identity"), dict) else {}
    id_parts = [
        str(ci.get("hair", "")).strip(),
        str(ci.get("eyes", "")).strip(),
        str(ci.get("face_and_expression_vibe", "")).strip(),
        str(ci.get("body_and_age_impression", "")).strip(),
        str(ci.get("non_human_features", "")).strip(),
    ]
    identity_summary = _join_nonempty(id_parts, "；") or "原画角色的全部面部与发型身份特征"
    style_summary = str(ci.get("art_style_and_palette", "")).strip() or "原画的笔触、线稿与色彩语言"
    outfit_summary = str(ci.get("outfit", "")).strip() or "原画中可见的服装结构与色彩"

    asym_list = [str(x).strip() for x in (identity.get("screen_left_right_asymmetry") or []) if str(x).strip()]
    asym_clause = f"、画面左右非对称特征（{_join_nonempty(asym_list, '；')}）" if asym_list else "和画面左右非对称特征（严格以观察者视角为准，禁止镜像）"

    adj_list = [str(x).strip() for x in (identity.get("allowed_adjustments") or []) if str(x).strip()]
    adj_summary = _join_nonempty(adj_list, "；") or "必须归正的姿势、歪头、视线与遮挡"

    inf_list = [str(x).strip() for x in (identity.get("invisible_or_inferred") or []) if str(x).strip()]
    inf_clause = f"对不可见或被遮挡部分（{_join_nonempty(inf_list, '；')}）依据可见证据做最小补全，避免擅自增加设计。" if inf_list else "对不可见或被遮挡部分依据可见证据做最小补全，避免擅自增加设计。"

    accs = identity.get("accessories") if isinstance(identity.get("accessories"), list) else []
    keep_accs = [a["name"] for a in accs if isinstance(a, dict) and a.get("action") == "keep_on_body" and a.get("name")]
    detach_accs = [
        f"{a['name']}（{a.get('location_screen', '')}）".replace("（）", "")
        for a in accs
        if isinstance(a, dict) and a.get("action") in ("detach_temporarily", "remove_scene_prop") and a.get("name")
    ]
    keep_acc_clause = f"保留主体身上的关键配饰：{_join_nonempty(keep_accs, '、')}（位置严格保持在原画对应画面左右）。" if keep_accs else ""
    detach_clause = f"暂时分离并移除场景元素与独立配件：{_join_nonempty(detach_accs, '、')}。" if detach_accs else "移除背景场景与与主体分离的干扰道具。"

    if route == "local_inpaint":
        mode_zh = "【局部清理与补绘模式】尽量逐像素保留原立绘的头部角度、五官、发型与服装主体，仅清理遮挡物/道具并补全其后方区域。"
        mode_en = "[LOCAL CLEANUP MODE] Keep the existing frontal portrait's head angle, facial features, hair, and outfit intact; only remove blocking props/occlusions and cleanly inpaint behind them."
    else:
        mode_zh = ""
        mode_en = ""

    prompt_zh = (
        f"请参照输入原画，将同一角色转换为便于 2.5D 自动拆层的正面基础立绘。{mode_zh}\n"
        f"保留：{identity_summary}；{style_summary}{asym_clause}；服装结构（{outfit_summary}）。\n"
        f"{keep_acc_clause}\n"
        f"只调整：{adj_summary}。\n"
        f"{inf_clause}\n"
        f"{detach_clause}\n"
        "构图与拆层硬约束：只输出一位角色、一张立绘。平视镜头，头部直立、双肩自然平齐，正面腰上半身（胸腰至大腿上沿皆可），双臂自然下垂，手不遮挡躯干。"
        "双眼正常睁开，视线向前，嘴巴自然闭合，保留人物本来的气质。眼白、虹膜、睫毛及嘴线可辨。"
        "保持刘海分束和长短变化，尽量让瞳孔和眼线可见。保留有辨识度的发束与细节。"
        "头顶、呆毛和两侧外轮廓留安全白边（底部可自然裁切）。竖幅约 4:5，干净纯白背景（#FFFFFF），无投影、文字、边框和额外场景。"
        "若服装或头发颜色较浅，衣装外缘必须与纯白背景以清晰柔和的轮廓线分开，禁止融化进背景。"
        "禁止改变年龄感、体型、原本画风和画面左右配饰位置。"
    ).replace("\n\n", "\n").strip()

    prompt_en = (
        f"Using the uploaded original illustration as the strict identity reference, convert the exact same character into a clean, frontal base standing portrait ready for 2.5D auto-layering (See-through). {mode_en}\n"
        f"PRESERVE: {identity_summary}; {style_summary}; exact screen-left/screen-right asymmetric details (viewer's perspective — DO NOT mirror: {_join_nonempty(asym_list, '; ') or 'match original exactly'}); outfit structure ({outfit_summary}).\n"
        + (f"Keep these character accessories attached in their exact screen-left/screen-right positions: {_join_nonempty(keep_accs, ', ')}.\n" if keep_accs else "")
        + f"ONLY ADJUST: {adj_summary}.\n"
        + (f"Minimally complete occluded/unseen regions based strictly on visible evidence without inventing extra designs: {_join_nonempty(inf_list, '; ')}.\n" if inf_list else "")
        + (f"Temporarily detach and remove background scene elements and floating/held props: {_join_nonempty(detach_accs, ', ')}.\n" if detach_accs else "Remove background scenery and obstructing props.\n")
        + "COMPOSITION & RIGGING CONSTRAINTS: Single character, single portrait only. Eye-level camera, upright head, level natural shoulders, frontal waist-up/half-body framing, both arms relaxed naturally at the sides (hands NOT covering the torso or face). "
        "Both eyes naturally open looking straight forward, mouth softly closed, preserving the character's original personality vibe. Clear sclera, irises, eyelashes, and mouth line. "
        "Keep bangs clumping and length variation while keeping pupils and eyelash lines clearly readable. Keep iconic hair strands and details. "
        "Leave generous clean white margin above the head/ahoge and on both left and right outer hair edges. Vertical ~4:5 aspect ratio, pure solid white #FFFFFF background, zero drop shadows, zero text, zero borders, zero scenery. "
        "If outfit or hair is light/white, keep crisp gentle outer contour line art cleanly separating the subject from the #FFFFFF background. "
        "DO NOT change apparent age, body proportions, original illustration line-art/coloring style, or screen-left/screen-right placement of accessories."
    ).strip()

    if retry_reason or failed_regions:
        regions_str = _join_nonempty(failed_regions or [], "、") or "指定问题区域"
        ref_note_zh = (
            "【定向返修（防漂移规则）】必须同时以「原始插画 01_original」作为唯一身份与画风依据"
            + ("，仅参考上一轮候选稿的正面构图位置，严禁脱离原画连续二次漂移！" if has_prior_candidate else "！")
        )
        prompt_zh += f"\n\n{ref_note_zh}\n本轮仅修复以下问题区域：{regions_str}。返修原因：{retry_reason or '提升身份还原与建模适配'}。其余已准确部位保持不变。"
        prompt_en += (
            "\n\n[TARGETED REPAIR — ANTI-DRIFT] You MUST use the original illustration as the primary identity & style reference"
            + (" (use the prior candidate only for frontal framing layout; do NOT drift away from the original!). " if has_prior_candidate else ". ")
            + f"Fix ONLY: {regions_str}. Reason: {retry_reason or 'improve identity fidelity and rigging readiness'}. Keep all already-accurate areas unchanged."
        )

    return {"zh": prompt_zh, "en": prompt_en}


def export_standardized_png(
    src_path: Path,
    master_out: Path,
    ready_out: Path,
    *,
    apply_safe_padding: bool = True,
    max_side: int = TARGET_MAX_SIDE,
) -> dict[str, Any]:
    """
    Validate and export a candidate (or kept clean portrait) into:
      1. `master_out`: high-res pure-white-flattened PNG (with safe padding ONLY on tight top/left/right edges).
      2. `ready_out`: See-through-ready RGB PNG (<= max_side, NEVER repeatedly downscaled).
    Never performs global brightness keying (protects white garments & pale hair).
    """
    metrics = compute_deterministic_metrics(src_path)
    im, _ = _open_upright_image(src_path)
    w, h = im.size

    if "A" in im.getbands():
        rgba = im.convert("RGBA")
        rgb = Image.new("RGB", (w, h), (255, 255, 255))
        rgb.paste(rgba, (0, 0), rgba)
    else:
        rgb = im.convert("RGB")

    pad_px = {"top": 0, "left": 0, "right": 0, "bottom": 0}
    if apply_safe_padding and metrics["background_type"] in ("transparent", "white_bg") and metrics["tight_edges_tlr"]:
        m = metrics["margins_norm"]
        if m["top"] is not None and m["top"] < SAFE_MARGIN_TOP:
            pad_px["top"] = int(round(max(0.0, TARGET_PAD_TOP - m["top"]) * h))
        if m["left"] is not None and m["left"] < SAFE_MARGIN_SIDE:
            pad_px["left"] = int(round(max(0.0, TARGET_PAD_SIDE - m["left"]) * w))
        if m["right"] is not None and m["right"] < SAFE_MARGIN_SIDE:
            pad_px["right"] = int(round(max(0.0, TARGET_PAD_SIDE - m["right"]) * w))
        if any(v > 0 for v in pad_px.values()):
            nw = w + pad_px["left"] + pad_px["right"]
            nh = h + pad_px["top"] + pad_px["bottom"]
            padded = Image.new("RGB", (nw, nh), (255, 255, 255))
            padded.paste(rgb, (pad_px["left"], pad_px["top"]))
            rgb = padded

    master_out.parent.mkdir(parents=True, exist_ok=True)
    ready_out.parent.mkdir(parents=True, exist_ok=True)
    rgb.save(master_out, format="PNG")

    mw, mh = rgb.size
    if max(mw, mh) > max_side:
        scale = max_side / max(mw, mh)
        ready_im = rgb.resize((int(round(mw * scale)), int(round(mh * scale))), Image.Resampling.LANCZOS)
    else:
        ready_im = rgb
    ready_im.save(ready_out, format="PNG")

    after_metrics = compute_deterministic_metrics(ready_out)
    return {
        "master_path": str(master_out),
        "master_size": [mw, mh],
        "master_sha256": sha256_file(master_out),
        "ready_path": str(ready_out),
        "ready_size": list(ready_im.size),
        "ready_sha256": sha256_file(ready_out),
        "padding_added_px": pad_px,
        "metrics_before": metrics,
        "metrics_after": after_metrics,
    }


def evaluate_candidate_deterministic(ready_metrics: dict[str, Any]) -> dict[str, Any]:
    """
    Honest deterministic QA report separating verifiable pixel checks from visual/human checks.
    NEVER invents similarity percentages for cross-pose identity comparison!
    """
    passed: list[str] = []
    needs_review: list[str] = []
    failed: list[str] = []

    if ready_metrics.get("low_resolution"):
        failed.append(f"Low resolution: {ready_metrics.get('size')} (shorter side < {MIN_RECOMMENDED_SIDE}px).")
    else:
        passed.append(f"Resolution OK: {ready_metrics.get('size')}.")

    bg = ready_metrics.get("background_type")
    if bg in ("white_bg", "transparent"):
        passed.append(f"Clean background verified ({bg}, border_clean_ratio={ready_metrics.get('border_clean_ratio')}).")
    else:
        failed.append(f"Background is not clean pure white ({bg}, border_clean_ratio={ready_metrics.get('border_clean_ratio')}).")

    tight = ready_metrics.get("tight_edges_tlr") or []
    if not tight:
        passed.append("Top/left/right safe margins verified.")
    else:
        needs_review.append(f"Foreground still close to edge(s) after export: {tight}.")

    ar = float(ready_metrics.get("aspect_ratio") or 1.0)
    if 0.55 <= ar <= 1.05:
        passed.append(f"Vertical portrait aspect ratio OK ({ar:.2f}).")
    else:
        needs_review.append(f"Unusual portrait aspect ratio ({ar:.2f}); ~0.75-0.85 (4:5) recommended for half-body rigging.")

    # Always honestly list semantic checks requiring vision model or human eyes
    needs_review.extend([
        "Identity fidelity (face shape, eye style, hair silhouette, palette, age impression) — requires human/vision review against 01_original.",
        "Screen-left/screen-right asymmetry & accessories (no mirroring) — requires human/vision review.",
        "Both eyes open & level, mouth softly closed, clear sclera/iris/eyelashes/mouth line — requires human/vision review.",
        "Light/white garment contour clearly separated from pure white background — requires human/vision review.",
    ])

    return {
        "deterministic_ok": len(failed) == 0,
        "passed": passed,
        "needs_review": needs_review,
        "failed": failed,
        "note": "No cross-pose pixel-similarity score is computed because tilted/scene inputs cannot be fairly scored against frontal outputs via pixel NCC.",
    }


def _fit_panel(im: Image.Image, target_w: int, target_h: int, bg=(244, 244, 246)) -> Image.Image:
    canvas = Image.new("RGB", (target_w, target_h), bg)
    rgb = im.convert("RGB")
    scale = min(target_w / max(1, rgb.width), target_h / max(1, rgb.height))
    nw, nh = max(1, int(round(rgb.width * scale))), max(1, int(round(rgb.height * scale)))
    resized = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas.paste(resized, ((target_w - nw) // 2, (target_h - nh) // 2))
    return canvas


def _heuristic_face_crop(im: Image.Image, bbox_norm: list[float] | None) -> Image.Image:
    rgb = im.convert("RGB")
    w, h = rgb.size
    if bbox_norm and len(bbox_norm) == 4:
        bx0, by0, bx1, by1 = bbox_norm[0] * w, bbox_norm[1] * h, bbox_norm[2] * w, bbox_norm[3] * h
        bw, bh = max(32.0, bx1 - bx0), max(32.0, by1 - by0)
        cx = (bx0 + bx1) * 0.5
        cy = by0 + bh * 0.24
        side = min(max(bw, bh) * 0.42, min(w, h) * 0.55)
    else:
        cx, cy = w * 0.5, h * 0.28
        side = min(w, h) * 0.42
    x0 = int(max(0, min(w - side, cx - side * 0.5)))
    y0 = int(max(0, min(h - side, cy - side * 0.5)))
    return rgb.crop((x0, y0, int(min(w, x0 + side)), int(min(h, y0 + side))))


def build_comparison_sheet(
    panels: list[tuple[str, Path]],
    out_path: Path,
    *,
    face_crop_path: Path | None = None,
    face_bbox_norm: list[float] | None = None,
    footer_lines: list[str] | None = None,
) -> Path:
    """Create a clean side-by-side comparison PNG (ASCII-safe header labels for cross-OS default font)."""
    pw, ph = 560, 700
    header_h = 38
    gap = 18
    pad = 24
    extra_crop = 1 if (face_crop_path and face_crop_path.is_file()) else 0
    n_cols = len(panels) + extra_crop
    footer_h = 26 * len(footer_lines or []) + (24 if footer_lines else 0)
    total_w = pad * 2 + n_cols * pw + max(0, n_cols - 1) * gap
    total_h = pad * 2 + header_h + ph + footer_h

    sheet = Image.new("RGB", (total_w, total_h), (24, 27, 36))
    draw = ImageDraw.Draw(sheet)

    col_idx = 0
    for title, p in panels:
        if not p.is_file():
            continue
        im, _ = _open_upright_image(p)
        x = pad + col_idx * (pw + gap)
        draw.rectangle([x, pad, x + pw, pad + header_h], fill=(38, 43, 58))
        draw.text((x + 12, pad + 11), title.encode("ascii", "replace").decode("ascii"), fill=(240, 244, 252))
        sheet.paste(_fit_panel(im, pw, ph), (x, pad + header_h))
        col_idx += 1

    if extra_crop and face_crop_path is not None:
        fim, _ = _open_upright_image(face_crop_path)
        crop = _heuristic_face_crop(fim, face_bbox_norm)
        x = pad + col_idx * (pw + gap)
        draw.rectangle([x, pad, x + pw, pad + header_h], fill=(46, 52, 74))
        draw.text((x + 12, pad + 11), "FACE CROP (HEURISTIC)", fill=(165, 210, 255))
        sheet.paste(_fit_panel(crop, pw, ph, bg=(255, 255, 255)), (x, pad + header_h))

    if footer_lines:
        fy = pad + header_h + ph + 16
        for line in footer_lines:
            draw.text((pad, fy), line.encode("ascii", "replace").decode("ascii")[:180], fill=(200, 208, 224))
            fy += 24

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    return out_path


def call_openai_compat_image_edit(
    src_image: Path,
    prompt_en: str,
    out_png: Path,
    *,
    api_key: str,
    base_url: str,
    model: str,
    size: str = "1024x1536",
    extra_ref: Path | None = None,
) -> dict[str, Any]:
    """
    Opt-in programmable OpenAI-compatible `/images/edits` adapter (multipart/form-data).
    Only invoked when the user explicitly requests `--backend api` and supplies credentials.
    """
    import base64

    boundary = f"----DemonStageM1{uuid.uuid4().hex}"
    parts: list[bytes] = []

    def add_field(name: str, val: str) -> None:
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode("utf-8"))

    def add_file(field_name: str, fpath: Path) -> None:
        ctype = mimetypes.guess_type(fpath.name)[0] or "application/octet-stream"
        data = fpath.read_bytes()
        header = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field_name}\"; "
            f"filename=\"{fpath.name}\"\r\nContent-Type: {ctype}\r\n\r\n"
        ).encode("utf-8")
        parts.append(header + data + b"\r\n")

    add_field("model", model)
    add_field("prompt", prompt_en)
    add_field("size", size)
    if extra_ref and extra_ref.is_file():
        add_file("image[]", src_image)
        add_file("image[]", extra_ref)
    else:
        add_file("image", src_image)
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)

    url = f"{base_url.rstrip('/')}/images/edits"
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "User-Agent": "DEMON-Workflow-StageM1/3.0",
        },
        method="POST",
    )
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=180) as resp:
        resp_obj = json.loads(resp.read().decode("utf-8"))
    elapsed = round(time.monotonic() - t0, 2)

    data_list = resp_obj.get("data") or []
    if not data_list:
        raise NormalizationError("Image edit API returned empty 'data' array.")
    first = data_list[0]
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if first.get("b64_json"):
        out_png.write_bytes(base64.b64decode(first["b64_json"]))
    elif first.get("url"):
        with urllib.request.urlopen(first["url"], timeout=60) as img_r:
            out_png.write_bytes(img_r.read())
    else:
        raise NormalizationError("Image edit API response contained neither 'b64_json' nor 'url'.")

    return {"model": model, "base_url": base_url, "elapsed_s": elapsed, "cost": "unknown", "output": str(out_png)}


def _resolve_work_dir(char_id: str, work_root: Path | None) -> Path:
    root = Path(work_root) if work_root is not None else (REPO_ROOT / "work")
    return root / char_id / "stage_minus1"


def _append_log(sm1_dir: Path, entry: dict[str, Any]) -> None:
    log_p = sm1_dir / "run_log.json"
    items: list[dict[str, Any]] = []
    if log_p.is_file():
        try:
            items = json.loads(log_p.read_text(encoding="utf-8"))
            if not isinstance(items, list):
                items = []
        except Exception:
            items = []
    items.append({"timestamp_utc": _utc_now(), **entry})
    _write_json_lf(log_p, items)


def _write_prompt_files(sm1_dir: Path, prompts: dict[str, str], identity_sha: str, char_id: str, orig_rel: str, route: str, round_num: int) -> dict[str, str]:
    pdir = sm1_dir / "prompts"
    zh_p = pdir / f"round_{round_num:02d}_prompt_zh.md"
    en_p = pdir / f"round_{round_num:02d}_prompt_en.md"
    latest_zh = pdir / "normalize_prompt_zh.md"
    latest_en = pdir / "normalize_prompt_en.md"

    resume_cmd = f'python tools/demon_workflow.py normalize-source --id {char_id} --resume --candidate "<下载的图片路径>" --channel web_manual_relay'
    zh_doc = (
        f"# Stage -1 立绘标准化提示词（中文 · Round {round_num:02d} · route={route}）\n\n"
        f"- **必传身份参考图（Tier 1）**：`{orig_rel}`\n"
        "- **推荐画幅**：`4:5`（或 `3:4`）竖幅 · **仅生成 1 张候选图**\n"
        f"- **生成后回填命令**：\n```bash\n{resume_cmd}\n```\n\n"
        f"```text\n{prompts['zh']}\n```\n"
    )
    en_doc = (
        f"# Stage -1 Illustration Normalization Prompt (English · Round {round_num:02d} · route={route})\n\n"
        f"- **Required Identity Reference (Tier 1)**: `{orig_rel}`\n"
        "- **Recommended Aspect Ratio**: `4:5` (or `3:4`) vertical · **Generate 1 candidate only**\n"
        f"- **Resume command after saving output**:\n```bash\n{resume_cmd}\n```\n\n"
        f"```text\n{prompts['en']}\n```\n"
    )
    _write_text_lf(zh_p, zh_doc)
    _write_text_lf(en_p, en_doc)
    _write_text_lf(latest_zh, zh_doc)
    _write_text_lf(latest_en, en_doc)

    meta = {
        "prompt_template_version": PROMPT_TEMPLATE_VERSION,
        "round": round_num,
        "route": route,
        "identity_sha256": identity_sha,
        "prompt_zh_sha256": sha256_text(prompts["zh"]),
        "prompt_en_sha256": sha256_text(prompts["en"]),
        "zh_file": str(zh_p),
        "en_file": str(en_p),
    }
    _write_json_lf(pdir / f"round_{round_num:02d}_meta.json", meta)
    return {"zh": str(zh_p), "en": str(en_p), "latest_zh": str(latest_zh), "latest_en": str(latest_en)}


def run_normalize_source(
    *,
    char_id: str,
    src_path: Path | None = None,
    work_root: Path | None = None,
    mode: str = "auto",
    backend: str = "auto",
    analysis_json: Path | None = None,
    identity_json: Path | None = None,
    resume: bool = False,
    candidate_path: Path | None = None,
    channel: str = "web_manual_relay",
    model_label: str = "",
    cost_label: str = "unknown",
    retry_reason: str = "",
    failed_regions: list[str] | None = None,
    max_retries: int = 2,
    lock_candidate: str = "",
    accept_inferred_rebuild: bool = False,
    max_side: int = TARGET_MAX_SIDE,
) -> dict[str, Any]:
    """Main Stage -1 orchestration entrypoint supporting initial run, resume/import, retry, and lock."""
    cid = (char_id or "").strip().lower()
    if not cid or not all(ch.isalnum() or ch in "_-" for ch in cid):
        raise NormalizationError(f"Invalid character ID '{char_id}'. Use lowercase letters, digits, '_' or '-'.")
    if backend not in VALID_BACKENDS:
        raise NormalizationError(f"Unsupported backend '{backend}'. Choose from {VALID_BACKENDS}.")

    t_start = time.monotonic()
    sm1_dir = _resolve_work_dir(cid, work_root)
    state_p = sm1_dir / "state.json"

    # Case 1: Lock an existing archived candidate round
    if lock_candidate:
        if not state_p.is_file():
            raise NormalizationError(f"No Stage -1 state found for '{cid}' at {state_p}")
        state = json.loads(state_p.read_text(encoding="utf-8"))
        cands = state.get("candidates", [])
        match = next((c for c in cands if c.get("round_id") == lock_candidate), None)
        if not match:
            raise NormalizationError(f"Candidate '{lock_candidate}' not found in {state_p}")
        for c in cands:
            c["status"] = "locked" if c.get("round_id") == lock_candidate else ("rejected" if c.get("status") == "active" else c.get("status"))
        src_cand = Path(match["raw_candidate_path"])
        exp = export_standardized_png(
            src_cand,
            sm1_dir / "standardized" / "standard_master.png",
            sm1_dir / "standardized" / f"{cid}_seethrough_ready.png",
            max_side=max_side,
        )
        state["status"] = "locked"
        state["active_round"] = lock_candidate
        state["locked_round"] = lock_candidate
        state["references"]["structure_ref_master"] = exp["master_path"]
        state["references"]["structure_ref_ready"] = exp["ready_path"]
        state["downstream_wiring"] = {
            "seethrough_input": exp["ready_path"],
            "repair_psd_src": exp["ready_path"],
            "do_not_use_as_repair_src": state["references"]["identity_ref"],
        }
        state["updated_at_utc"] = _utc_now()
        _write_json_lf(state_p, state)
        _append_log(sm1_dir, {"event": "lock_candidate", "round_id": lock_candidate, "ready_sha256": exp["ready_sha256"]})
        return {"ok": True, "character_id": cid, "status": "locked", "locked_round": lock_candidate, "state_file": str(state_p), **exp}

    # Case 2: Resume with an imported candidate OR prepare a targeted retry prompt
    if resume:
        if not state_p.is_file():
            raise NormalizationError(f"Cannot resume: no Stage -1 state found for '{cid}' at {state_p}")
        state = json.loads(state_p.read_text(encoding="utf-8"))
        orig_ref = Path(state["references"]["identity_ref"])
        ident_p = Path(state["identity_file"])
        identity = json.loads(ident_p.read_text(encoding="utf-8"))
        if identity_json and identity_json.is_file():
            identity = json.loads(identity_json.read_text(encoding="utf-8"))
            _write_json_lf(ident_p, identity)

        if candidate_path is not None:
            if channel not in VALID_CHANNELS:
                raise NormalizationError(f"Invalid channel '{channel}'. Choose from {VALID_CHANNELS}.")
            # Validate candidate is decodable before mutating state
            cand_metrics = compute_deterministic_metrics(candidate_path)
            cands = state.setdefault("candidates", [])
            round_num = len(cands) + 1
            round_id = f"round_{round_num:02d}"
            rdir = sm1_dir / "candidates" / round_id
            rdir.mkdir(parents=True, exist_ok=True)
            ext = candidate_path.suffix.lower() if candidate_path.suffix.lower() in SUPPORTED_EXTS else ".png"
            raw_copy = rdir / f"candidate_raw{ext}"
            shutil.copy2(candidate_path, raw_copy)

            exp = export_standardized_png(
                raw_copy,
                rdir / "standard_master.png",
                rdir / f"{cid}_seethrough_ready.png",
                max_side=max_side,
            )
            # Also update latest standardized pointers
            std_dir = sm1_dir / "standardized"
            std_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(exp["master_path"], std_dir / "standard_master.png")
            latest_ready = std_dir / f"{cid}_seethrough_ready.png"
            shutil.copy2(exp["ready_path"], latest_ready)

            qa = evaluate_candidate_deterministic(exp["metrics_after"])
            panels = [("01 ORIGINAL (IDENTITY REF)", orig_ref)]
            if cands and Path(cands[0]["raw_candidate_path"]).is_file():
                panels.append(("ROUND 01 (FIRST)", Path(cands[0]["raw_candidate_path"])))
            panels.append((f"{round_id.upper()} ({channel})", Path(exp["ready_path"])))
            cmp_png = build_comparison_sheet(
                panels,
                sm1_dir / "qa" / f"compare_{round_id}.png",
                face_crop_path=Path(exp["ready_path"]),
                face_bbox_norm=exp["metrics_after"].get("subject_bbox_norm"),
                footer_lines=[
                    f"id={cid} | round={round_id} | channel={channel} | model={model_label or 'unspecified'} | det_ok={qa['deterministic_ok']}",
                    f"size={exp['ready_size']} | pad_px={exp['padding_added_px']} | bg={exp['metrics_after'].get('background_type')}",
                ],
            )

            for prev in cands:
                if prev.get("status") == "active":
                    prev["status"] = "superseded"
            rec = {
                "round_id": round_id,
                "round": round_num,
                "created_at_utc": _utc_now(),
                "channel": channel,
                "model_label": model_label or "unspecified",
                "cost": cost_label or "unknown",
                "status": "active",
                "raw_candidate_path": str(raw_copy),
                "raw_sha256": cand_metrics["sha256"],
                "master_path": exp["master_path"],
                "ready_path": exp["ready_path"],
                "ready_sha256": exp["ready_sha256"],
                "padding_added_px": exp["padding_added_px"],
                "qa": qa,
                "comparison_sheet": str(cmp_png),
            }
            cands.append(rec)
            state["status"] = "candidate_ready" if qa["deterministic_ok"] else "candidate_needs_repair"
            state["active_round"] = round_id
            state["references"]["structure_ref_master"] = str(sm1_dir / "standardized" / "standard_master.png")
            state["references"]["structure_ref_ready"] = str(latest_ready)
            state["downstream_wiring"] = {
                "seethrough_input": str(latest_ready),
                "repair_psd_src": str(latest_ready),
                "do_not_use_as_repair_src": str(orig_ref),
            }
            state["updated_at_utc"] = _utc_now()
            _write_json_lf(state_p, state)
            elapsed = round(time.monotonic() - t_start, 2)
            _append_log(sm1_dir, {
                "event": "import_candidate",
                "round_id": round_id,
                "channel": channel,
                "model_label": rec["model_label"],
                "cost": rec["cost"],
                "deterministic_ok": qa["deterministic_ok"],
                "elapsed_s": elapsed,
            })
            return {
                "ok": True,
                "character_id": cid,
                "status": state["status"],
                "round_id": round_id,
                "channel": channel,
                "qa": qa,
                "comparison_sheet": str(cmp_png),
                "seethrough_ready_png": str(latest_ready),
                "state_file": str(state_p),
                "next_steps": [
                    f"1. Inspect comparison sheet: {cmp_png}",
                    f"2. If satisfied, lock it: python tools/demon_workflow.py normalize-source --id {cid} --lock-candidate {round_id}",
                    f"3. Run See-through using ONLY: {latest_ready} (and pass this SAME file to `repair-psd --src`, NEVER 01_original!).",
                ],
            }

        # Targeted retry without candidate yet -> generate next-round prompt (respecting max_retries)
        cands = state.get("candidates", [])
        retries_used = max(0, len(cands) - 1) if cands else 0
        if retry_reason and len(cands) >= (1 + max_retries):
            return {
                "ok": False,
                "character_id": cid,
                "status": "retry_budget_exhausted",
                "message": f"Reached max_retries={max_retries} (total candidates={len(cands)}). Review archived candidates and lock the best one or raise --max-retries.",
                "active_round": state.get("active_round"),
                "state_file": str(state_p),
            }
        next_round = len(cands) + 1
        prompts = render_normalization_prompts(
            identity,
            state.get("route", "reference_rebuild"),
            retry_reason=retry_reason,
            failed_regions=failed_regions,
            has_prior_candidate=len(cands) > 0,
        )
        pfiles = _write_prompt_files(sm1_dir, prompts, sha256_file(ident_p), cid, str(orig_ref), state.get("route", "reference_rebuild"), next_round)
        state["status"] = "awaiting_candidate"
        state["latest_prompts"] = pfiles
        state["retries_used"] = retries_used + (1 if cands else 0)
        state["updated_at_utc"] = _utc_now()
        _write_json_lf(state_p, state)
        _append_log(sm1_dir, {"event": "prepare_retry_prompt", "round": next_round, "retry_reason": retry_reason, "failed_regions": failed_regions or []})
        return {
            "ok": True,
            "character_id": cid,
            "status": "awaiting_candidate",
            "round": next_round,
            "identity_ref": str(orig_ref),
            "prompts": pfiles,
            "state_file": str(state_p),
            "next_steps": [
                f"Generate 1 image referencing 01_original ({orig_ref}) using {pfiles['zh']}",
                f"Import with: python tools/demon_workflow.py normalize-source --id {cid} --resume --candidate \"<path>\"",
            ],
        }

    # Case 3: Fresh (or re-evaluated) Stage -1 run from `--src`
    if src_path is None:
        raise NormalizationError("`--src <image>` is required when starting Stage -1 (or pass `--resume` / `--lock-candidate`).")
    src_resolved = src_path.resolve()
    metrics = compute_deterministic_metrics(src_resolved)

    # Preserve original untouched as Tier 1 identity reference
    refs_dir = sm1_dir / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    ext = src_resolved.suffix.lower() if src_resolved.suffix.lower() in SUPPORTED_EXTS else ".png"
    orig_ref = refs_dir / f"01_original{ext}"
    if not orig_ref.is_file() or sha256_file(orig_ref) != metrics["sha256"]:
        shutil.copy2(src_resolved, orig_ref)

    # Vision assessment
    if analysis_json is not None:
        if not analysis_json.is_file():
            raise NormalizationError(f"Analysis JSON not found: {analysis_json}")
        vision = json.loads(analysis_json.read_text(encoding="utf-8"))
        if not isinstance(vision, dict):
            raise NormalizationError("Analysis JSON must be a JSON object.")
    else:
        vision = default_offline_vision_assessment(metrics)

    decision = decide_route(mode, metrics, vision, accept_inferred_rebuild=accept_inferred_rebuild)
    route = decision["route"]

    analysis_doc = {
        "schema_version": PROMPT_TEMPLATE_VERSION,
        "character_id": cid,
        "generated_at_utc": _utc_now(),
        "original_source_name": src_resolved.name,
        "identity_ref": str(orig_ref),
        "metrics": metrics,
        "vision_assessment": vision,
        "route_decision": decision,
    }
    analysis_p = sm1_dir / "analysis.json"
    _write_json_lf(analysis_p, analysis_doc)

    # Identity sheet (preserve existing user edits if already present & no explicit override)
    ident_p = sm1_dir / "identity.json"
    if identity_json is not None:
        if not identity_json.is_file():
            raise NormalizationError(f"Identity JSON not found: {identity_json}")
        identity = json.loads(identity_json.read_text(encoding="utf-8"))
        if not isinstance(identity, dict):
            raise NormalizationError("Identity JSON must be a JSON object.")
        identity.setdefault("character_id", cid)
        _write_json_lf(ident_p, identity)
    elif ident_p.is_file():
        identity = json.loads(ident_p.read_text(encoding="utf-8"))
    else:
        identity = default_identity_sheet(cid, metrics, vision)
        _write_json_lf(ident_p, identity)

    ident_sha = sha256_file(ident_p)
    state: dict[str, Any] = {
        "schema_version": PROMPT_TEMPLATE_VERSION,
        "character_id": cid,
        "mode": mode,
        "route": route,
        "status": "initialized",
        "created_at_utc": _utc_now(),
        "updated_at_utc": _utc_now(),
        "input_sha256": metrics["sha256"],
        "identity_sha256": ident_sha,
        "analysis_file": str(analysis_p),
        "identity_file": str(ident_p),
        "route_decision": decision,
        "references": {
            "identity_ref": str(orig_ref),
            "structure_ref_master": "",
            "structure_ref_ready": "",
            "expression_anchor_ref": f"runtime/characters/{cid}/stage0/face_anchor_512.png",
        },
        "candidates": [],
        "active_round": "",
        "locked_round": "",
        "retries_used": 0,
        "max_retries": max_retries,
        "downstream_wiring": {},
    }

    # Blocked inputs pause cleanly before any generation
    if route == "blocked_needs_user":
        state["status"] = "blocked_needs_user"
        _write_json_lf(state_p, state)
        _append_log(sm1_dir, {"event": "blocked", "route": route, "blockers": decision["blockers"]})
        return {
            "ok": False,
            "character_id": cid,
            "status": "blocked_needs_user",
            "route": route,
            "blockers": decision["blockers"],
            "state_file": str(state_p),
            "next_steps": [
                "Crop to a single character or supply a clearer frontal view, OR re-run with `--accept-inferred-rebuild` to explicitly accept inferred reconstruction."
            ],
        }

    # Deterministic paths (`pass_through` / `deterministic_pad`): zero generative redraw!
    if route in ("pass_through", "deterministic_pad"):
        exp = export_standardized_png(
            orig_ref,
            sm1_dir / "standardized" / "standard_master.png",
            sm1_dir / "standardized" / f"{cid}_seethrough_ready.png",
            apply_safe_padding=(route == "deterministic_pad"),
            max_side=max_side,
        )
        qa = evaluate_candidate_deterministic(exp["metrics_after"])
        cmp_png = build_comparison_sheet(
            [("01 ORIGINAL", orig_ref), (f"STANDARDIZED ({route})", Path(exp["ready_path"]))],
            sm1_dir / "qa" / "compare_deterministic.png",
            face_crop_path=Path(exp["ready_path"]),
            face_bbox_norm=exp["metrics_after"].get("subject_bbox_norm"),
            footer_lines=[
                f"id={cid} | route={route} | channel=deterministic | redraw=FALSE | pad_px={exp['padding_added_px']}",
            ],
        )
        state["status"] = "locked" if qa["deterministic_ok"] else "candidate_ready"
        state["execution_channel"] = "deterministic"
        state["references"]["structure_ref_master"] = exp["master_path"]
        state["references"]["structure_ref_ready"] = exp["ready_path"]
        state["downstream_wiring"] = {
            "seethrough_input": exp["ready_path"],
            "repair_psd_src": exp["ready_path"],
            "do_not_use_as_repair_src": str(orig_ref),
        }
        _write_json_lf(state_p, state)
        elapsed = round(time.monotonic() - t_start, 2)
        _append_log(sm1_dir, {
            "event": "deterministic_complete",
            "route": route,
            "channel": "deterministic",
            "padding_added_px": exp["padding_added_px"],
            "ready_sha256": exp["ready_sha256"],
            "elapsed_s": elapsed,
            "cost": "0",
        })
        return {
            "ok": True,
            "character_id": cid,
            "status": state["status"],
            "route": route,
            "channel": "deterministic",
            "redraw_triggered": False,
            "padding_added_px": exp["padding_added_px"],
            "seethrough_ready_png": exp["ready_path"],
            "standard_master_png": exp["master_path"],
            "comparison_sheet": str(cmp_png),
            "qa": qa,
            "state_file": str(state_p),
            "next_steps": [
                f"1. Proceed directly to See-through with: {exp['ready_path']}",
                f"2. Run repair-psd with `--src \"{exp['ready_path']}\"` (same file as See-through input).",
            ],
        }

    # Generative routes (`local_inpaint` / `reference_rebuild`) -> render prompts first
    prompts = render_normalization_prompts(identity, route, retry_reason=retry_reason, failed_regions=failed_regions)
    pfiles = _write_prompt_files(sm1_dir, prompts, ident_sha, cid, str(orig_ref), route, round_num=1)
    state["latest_prompts"] = pfiles
    _write_json_lf(state_p, state)

    # Optional programmable API execution (STRICTLY opt-in via --backend api)
    if backend == "api":
        _load_dotenv_if_present()
        api_key = _clean_secret(os.environ.get("IMAGE_EDIT_API_KEY")) or _clean_secret(os.environ.get("OPENAI_API_KEY")) or _clean_secret(os.environ.get("LLM_API_KEY"))
        base_url = (os.environ.get("IMAGE_EDIT_BASE_URL") or os.environ.get("LLM_BASE_URL") or "https://api.openai.com/v1").strip()
        model = (os.environ.get("IMAGE_EDIT_MODEL") or "gpt-image-1").strip()
        if not api_key:
            state["status"] = "awaiting_candidate"
            state["execution_channel"] = "web_manual_relay"
            _write_json_lf(state_p, state)
            _append_log(sm1_dir, {"event": "api_unavailable_fallback_relay", "route": route, "reason": "missing API key"})
            return {
                "ok": False,
                "character_id": cid,
                "status": "api_key_missing",
                "route": route,
                "channel": "web_manual_relay",
                "error": "No IMAGE_EDIT_API_KEY / OPENAI_API_KEY configured; prompt packs were exported for Agent or web manual relay.",
                "prompts": pfiles,
                "state_file": str(state_p),
            }
        tmp_out = sm1_dir / "candidates" / "api_round_01_raw.png"
        api_res = call_openai_compat_image_edit(orig_ref, prompts["en"], tmp_out, api_key=api_key, base_url=base_url, model=model)
        return run_normalize_source(
            char_id=cid,
            work_root=work_root,
            resume=True,
            candidate_path=tmp_out,
            channel="api_adapter",
            model_label=api_res["model"],
            cost_label=api_res["cost"],
            max_side=max_side,
        )

    # Default honest relay state (`agent_assisted` or `web_manual_relay`)
    state["status"] = "awaiting_candidate"
    state["execution_channel"] = "web_manual_relay"
    _write_json_lf(state_p, state)
    elapsed = round(time.monotonic() - t_start, 2)
    _append_log(sm1_dir, {
        "event": "prompts_exported",
        "route": route,
        "channel": "web_manual_relay",
        "prompts": pfiles,
        "elapsed_s": elapsed,
        "cost": "0",
    })
    return {
        "ok": True,
        "character_id": cid,
        "status": "awaiting_candidate",
        "route": route,
        "channel": "web_manual_relay",
        "redraw_triggered": False,
        "identity_ref": str(orig_ref),
        "analysis_file": str(analysis_p),
        "identity_file": str(ident_p),
        "prompts": pfiles,
        "state_file": str(state_p),
        "next_steps": [
            f"1. Review/edit identity sheet if needed: {ident_p}",
            f"2. Generate 1 frontal candidate using Tier-1 reference `{orig_ref}` and prompt `{pfiles['zh']}` (or EN `{pfiles['en']}`).",
            f"3. Import via: python tools/demon_workflow.py normalize-source --id {cid} --resume --candidate \"<path>\" --channel <agent_assisted|web_manual_relay>",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="DEMON-Workflow V3 Stage -1: Illustration Normalization")
    ap.add_argument("--id", required=True, help="Character ID (lowercase letters/digits/_/-)")
    ap.add_argument("--src", default="", help="Input illustration image (.png/.jpg/.jpeg/.webp)")
    ap.add_argument("--work-root", default="", help="Override work root directory (default: ./work)")
    ap.add_argument("--mode", choices=list(VALID_MODES), default="auto")
    ap.add_argument("--backend", choices=list(VALID_BACKENDS), default="auto", help="auto/relay exports prompts; api calls OpenAI-compatible /images/edits")
    ap.add_argument("--analysis-json", default="", help="Optional structured vision assessment JSON")
    ap.add_argument("--identity-json", default="", help="Optional structured character identity JSON")
    ap.add_argument("--resume", action="store_true", help="Resume an existing Stage -1 run")
    ap.add_argument("--candidate", default="", help="Path to returned candidate image when resuming")
    ap.add_argument("--channel", choices=list(VALID_CHANNELS), default="web_manual_relay")
    ap.add_argument("--model-label", default="", help="Model/tool label recorded in run_log.json")
    ap.add_argument("--cost-label", default="unknown", help="Cost note recorded in run_log.json (default: unknown)")
    ap.add_argument("--retry-reason", default="", help="Targeted repair reason when preparing a retry prompt")
    ap.add_argument("--failed-regions", default="", help="Comma-separated failed regions for targeted repair")
    ap.add_argument("--max-retries", type=int, default=2, help="Default max retry rounds (default: 2)")
    ap.add_argument("--lock-candidate", default="", help="Lock a specific candidate round (e.g. round_01)")
    ap.add_argument("--accept-inferred-rebuild", action="store_true", help="Explicitly accept inferred rebuild for low-visibility inputs")
    ap.add_argument("--max-side", type=int, default=TARGET_MAX_SIDE, help="Max side for See-through ready PNG (default: 1600)")
    args = ap.parse_args(argv)

    try:
        regions = [r.strip() for r in args.failed_regions.split(",") if r.strip()] if args.failed_regions else None
        res = run_normalize_source(
            char_id=args.id,
            src_path=Path(args.src) if args.src else None,
            work_root=Path(args.work_root) if args.work_root else None,
            mode=args.mode,
            backend=args.backend,
            analysis_json=Path(args.analysis_json) if args.analysis_json else None,
            identity_json=Path(args.identity_json) if args.identity_json else None,
            resume=args.resume,
            candidate_path=Path(args.candidate) if args.candidate else None,
            channel=args.channel,
            model_label=args.model_label,
            cost_label=args.cost_label,
            retry_reason=args.retry_reason,
            failed_regions=regions,
            max_retries=args.max_retries,
            lock_candidate=args.lock_candidate,
            accept_inferred_rebuild=args.accept_inferred_rebuild,
            max_side=args.max_side,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
