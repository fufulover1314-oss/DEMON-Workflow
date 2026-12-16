"""
DEMON Workflow · Unified Character Pack v1 Builder
Automatically converts a repaired See-through (or multi-layer standard) RGBA PSD into
a self-contained, SHA-256-verified Character Pack readable by any compatible 2.5D runtime
with ZERO per-character code changes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from scipy import ndimage

# Map canonical See-through / Anime2.5DRig layer names to semantic rig groups + default depth parallax
LAYER_RIG_MAP: dict[str, tuple[str, float]] = {
    "back hair": ("back_hair", 0.55),
    "tail": ("accessory", 0.60),
    "wings": ("accessory", 0.58),
    "legwear": ("body", 0.84),
    "footwear": ("body", 0.82),
    "bottomwear": ("body", 0.88),
    "topwear": ("body", 0.90),
    "handwear": ("body", 0.87),
    "neck": ("neck", 0.95),
    "neckwear": ("body", 0.97),
    "ears": ("ears", 0.96),
    "earwear": ("earwear", 1.00),
    "face": ("head", 1.00),
    "facedetail": ("face_detail", 1.04),
    "nose": ("face_detail", 1.14),
    "mouth": ("mouth", 1.08),
    "mouth_open": ("mouth", 1.08),
    "mouth_close": ("mouth", 1.08),
    "eyewhite": ("eyewhite", 1.06),
    "irides": ("irides", 1.09),
    "eyelash": ("eyelash", 1.12),
    "eye_close": ("eyelash", 1.12),
    "eyebrow": ("eyebrow", 1.14),
    "eyewear": ("headwear", 1.18),
    "front hair": ("front_hair", 1.26),
    "side hair": ("front_hair", 1.22),
    "ahoge": ("front_hair", 1.28),
    "headwear": ("headwear", 1.22),
    "headwear_recovered": ("headwear", 1.22),
}

DEFAULT_EXPRESSIONS = {
    "schema_version": "1.0.0",
    "presets": {
        "normal": {
            "label_zh": "通常",
            "eye_open_l": 1.0,
            "eye_open_r": 1.0,
            "brow_y": 0.0,
            "brow_tilt": 0.0,
            "mouth_open": 0.0,
            "mouth_smile": 0.1,
            "cheek_blush": 0.15,
            "head_tilt_deg": 0.0
        },
        "happy": {
            "label_zh": "开心",
            "eye_open_l": 0.85,
            "eye_open_r": 0.85,
            "brow_y": -0.25,
            "brow_tilt": -0.15,
            "mouth_open": 0.55,
            "mouth_smile": 0.95,
            "cheek_blush": 0.65,
            "head_tilt_deg": 4.0
        },
        "surprised": {
            "label_zh": "惊讶",
            "eye_open_l": 1.18,
            "eye_open_r": 1.18,
            "brow_y": -0.55,
            "brow_tilt": 0.10,
            "mouth_open": 0.85,
            "mouth_smile": -0.10,
            "cheek_blush": 0.25,
            "head_tilt_deg": -2.0
        },
        "sleepy": {
            "label_zh": "困倦",
            "eye_open_l": 0.42,
            "eye_open_r": 0.42,
            "brow_y": 0.25,
            "brow_tilt": -0.20,
            "mouth_open": 0.15,
            "mouth_smile": 0.0,
            "cheek_blush": 0.20,
            "head_tilt_deg": 6.0
        },
        "smug": {
            "label_zh": "半月眼/得意",
            "eye_open_l": 0.58,
            "eye_open_r": 0.58,
            "brow_y": 0.15,
            "brow_tilt": 0.35,
            "mouth_open": 0.20,
            "mouth_smile": 0.55,
            "cheek_blush": 0.20,
            "head_tilt_deg": -5.0
        },
        "wink": {
            "label_zh": "眨眼",
            "eye_open_l": 0.06,
            "eye_open_r": 1.0,
            "brow_y": -0.15,
            "brow_tilt": 0.10,
            "mouth_open": 0.30,
            "mouth_smile": 0.70,
            "cheek_blush": 0.50,
            "head_tilt_deg": 5.5
        },
        "shy": {
            "label_zh": "害羞",
            "eye_open_l": 0.75,
            "eye_open_r": 0.75,
            "brow_y": -0.10,
            "brow_tilt": -0.35,
            "mouth_open": 0.12,
            "mouth_smile": 0.25,
            "cheek_blush": 0.90,
            "head_tilt_deg": 7.0
        }
    }
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _bbox_center_norm(bbox: list[int], W: int, H: int) -> list[float]:
    return [round(((bbox[0] + bbox[2]) * 0.5) / W, 4), round(((bbox[1] + bbox[3]) * 0.5) / H, 4)]


def _rect_norm(bbox: list[int], W: int, H: int) -> list[float]:
    return [round(bbox[0] / W, 4), round(bbox[1] / H, 4), round(bbox[2] / W, 4), round(bbox[3] / H, 4)]


def detect_two_eye_centers(im: Image.Image, face_bbox: list[int], W: int, H: int) -> tuple[list[float], list[float]]:
    """Split merged eyewhite/irides mask by connected components to locate viewer-left and viewer-right eye centers."""
    arr = np.array(im.convert("RGBA"))
    mask = arr[:, :, 3] > 25
    lab, n = ndimage.label(mask)
    comps = []
    for cid in range(1, n + 1):
        ys, xs = np.where(lab == cid)
        if len(xs) >= 15:
            comps.append((len(xs), float(xs.mean()), float(ys.mean())))
    comps.sort(key=lambda t: t[0], reverse=True)
    if len(comps) >= 2:
        top2 = sorted(comps[:2], key=lambda t: t[1])  # left-to-right in image space
        return (
            [round(top2[0][1] / W, 4), round(top2[0][2] / H, 4)],
            [round(top2[1][1] / W, 4), round(top2[1][2] / H, 4)],
        )
    # Fallback estimate from face_bbox if one eye is occluded
    fw = face_bbox[2] - face_bbox[0]
    fh = face_bbox[3] - face_bbox[1]
    ey = (face_bbox[1] + fh * 0.52) / H
    return (
        [round((face_bbox[0] + fw * 0.30) / W, 4), round(ey, 4)],
        [round((face_bbox[0] + fw * 0.70) / W, 4), round(ey, 4)],
    )


def default_profile(character_id: str, name_zh: str, name_en: str, redistributable: bool) -> dict:
    return {
        "schema_version": "1.0.0",
        "character_id": character_id,
        "display_name": {"zh": name_zh, "en": name_en},
        "redistributable": redistributable,
        "personality": {
            "archetype": f"{name_zh} · 2.5D 桌面陪伴角色",
            "traits": ["温柔友善", "对桌宠互动有自然表情反馈", "支持接入自定义 LLM 人格"],
            "speech_style": {
                "tone": "friendly, natural, concise",
                "avg_sentence_length": "short",
                "verbal_habits": ["你好呀，今天也一起加油吧！", "嗯？找我有事吗？"]
            },
            "system_prompt_template": f"你是 2.5D 桌面陪伴角色「{name_zh}」。请用简短自然的 1-2 句中文回复用户，并附带情绪标签（normal / happy / surprised / sleepy / smug / wink / shy）。"
        },
        "interaction_reactions": {
            "head_pat": {
                "emotion": "happy",
                "sample_lines": [f"嘿嘿，摸头感觉很安心呢。", "继续摸一会也可以哦。"]
            },
            "poke": {
                "emotion": "surprised",
                "sample_lines": ["呀！别突然戳我啦～", "怎么了怎么了？"]
            },
            "idle_long": {
                "emotion": "sleepy",
                "sample_lines": ["稍微有点安静呢……我在等你回来哦。", "呼……休息一会儿吧。"]
            }
        }
    }


def default_voice_config(character_id: str) -> dict:
    return {
        "schema_version": "1.0.0",
        "character_id": character_id,
        "primary_engine": "voicevox",
        "fallback_engine": "web_speech_api",
        "voicevox": {
            "endpoint": "http://127.0.0.1:50021",
            "speaker_id": 14,
            "speed_scale": 1.0,
            "pitch_scale": 0.0,
            "intonation_scale": 1.0,
            "volume_scale": 1.0,
            "credit_required": "VOICEVOX:<选定音源名>"
        },
        "web_speech_fallback": {
            "lang": "zh-CN",
            "rate": 1.0,
            "pitch": 1.05
        },
        "lip_sync": {
            "mode": "audio_rms_envelope",
            "smoothing": 0.32,
            "min_threshold": 0.02,
            "max_open": 1.0
        }
    }


def build_character_pack(
    psd_path: Path,
    pack_dir: Path,
    *,
    character_id: str,
    name_zh: str,
    name_en: str,
    name_ja: str = "",
    redistributable: bool = False,
    asset_license: str = "Proprietary / Private Local Test Only",
    attribution: str = "Original rights holders",
    source_note: str = "",
    profile_json: Path | None = None,
    voice_json: Path | None = None,
    anime25d_rig_json: Path | None = None,
    include_psd_copy: bool = False,
) -> dict:
    psd = PSDImage.open(psd_path)
    W, H = psd.size

    # Prepare canonical folder layout
    layers_dir = pack_dir / "layers"
    expr_dir = pack_dir / "expressions"
    anim_dir = pack_dir / "animations"
    voice_dir = pack_dir / "voice"
    pers_dir = pack_dir / "personality"
    src_dir = pack_dir / "source"
    for d in (layers_dir, expr_dir, anim_dir, voice_dir, pers_dir, src_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Extract all visible leaf pixel layers (bottom-to-top)
    raw_layers: list[tuple[str, Image.Image]] = []

    def walk(node):
        for layer in node:
            if not layer.visible:
                continue
            if layer.is_group():
                walk(layer)
            else:
                comp = layer.composite()
                canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                if comp is not None and comp.size[0] > 0 and comp.size[1] > 0:
                    canvas.paste(comp.convert("RGBA"), (layer.left, layer.top))
                raw_layers.append((layer.name.strip().lower(), canvas))

    walk(psd)

    # Track face index so pre-face headwear (e.g. Frieren back-scalp shadow) stays attached to head depth
    layer_names = [n for n, _ in raw_layers]
    face_idx = layer_names.index("face") if "face" in layer_names else len(layer_names) // 2

    layer_entries = []
    bboxes_by_name: dict[str, list[int]] = {}
    images_by_name: dict[str, Image.Image] = {}
    composite = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    union_bbox = [W, H, 0, 0]

    for idx, (lname, im) in enumerate(raw_layers):
        bbox = im.getbbox()
        if bbox is None:
            continue
        slug = lname.replace(" ", "_").replace("/", "_")
        rel_file = f"layers/{idx:02d}_{slug}.png"
        out_path = pack_dir / rel_file
        im.save(out_path)
        composite = Image.alpha_composite(composite, im)

        union_bbox[0] = min(union_bbox[0], bbox[0])
        union_bbox[1] = min(union_bbox[1], bbox[1])
        union_bbox[2] = max(union_bbox[2], bbox[2])
        union_bbox[3] = max(union_bbox[3], bbox[3])

        rig_group, depth = LAYER_RIG_MAP.get(lname, ("accessory", 1.0))
        # Special anatomical rule: if headwear sits BELOW face (e.g. Frieren's back-scalp), give it pre-head depth
        if lname == "headwear" and idx < face_idx:
            rig_group = "head"
            depth = 0.94

        phys = {}
        if rig_group == "back_hair":
            phys = {"sway_amp": 1.0, "stiffness": 0.14, "damping": 0.86, "anchor_norm": [round((bbox[0] + bbox[2]) * 0.5 / W, 4), round(bbox[1] / H, 4)]}
        elif rig_group == "front_hair":
            phys = {"sway_amp": 0.65, "stiffness": 0.22, "damping": 0.84, "anchor_norm": [round((bbox[0] + bbox[2]) * 0.5 / W, 4), round(bbox[1] / H, 4)]}
        elif rig_group == "earwear":
            phys = {"sway_amp": 1.25, "stiffness": 0.18, "damping": 0.88, "anchor_norm": [round((bbox[0] + bbox[2]) * 0.5 / W, 4), round(bbox[1] / H, 4)]}

        entry = {
            "id": f"{idx}:{lname}",
            "role": lname,
            "file": rel_file,
            "z_index": idx,
            "depth": depth,
            "rig_group": rig_group,
            "bbox_px": list(bbox),
        }
        if phys:
            entry["physics"] = phys
        layer_entries.append(entry)
        bboxes_by_name[lname] = list(bbox)
        images_by_name[lname] = im

    # Save clean RGBA preview thumbnail inside source/
    preview_rel = "source/preview.png"
    composite.save(pack_dir / preview_rel)

    repaired_psd_rel = ""
    if include_psd_copy:
        repaired_psd_rel = f"source/{psd_path.name}"
        shutil.copy2(psd_path, pack_dir / repaired_psd_rel)

    # Auto-compute anatomical anchors strictly from layer pixel bboxes (ZERO hardcoded per-character coordinates!)
    face_bbox = bboxes_by_name.get("face", [int(W * 0.4), int(H * 0.15), int(W * 0.6), int(H * 0.35)])
    face_center = _bbox_center_norm(face_bbox, W, H)

    if "neck" in bboxes_by_name:
        nb = bboxes_by_name["neck"]
        neck_pivot = [round((nb[0] + nb[2]) * 0.5 / W, 4), round((nb[1] + (nb[3] - nb[1]) * 0.65) / H, 4)]
    else:
        neck_pivot = [face_center[0], round(min(0.95, face_bbox[3] / H + 0.02), 4)]

    if "topwear" in bboxes_by_name:
        tb = bboxes_by_name["topwear"]
        chest_center = [round((tb[0] + tb[2]) * 0.5 / W, 4), round((tb[1] + (tb[3] - tb[1]) * 0.35) / H, 4)]
    else:
        chest_center = [face_center[0], round(min(0.95, neck_pivot[1] + 0.15), 4)]

    mouth_bbox = bboxes_by_name.get("mouth", bboxes_by_name.get("mouth_open"))
    if mouth_bbox:
        mouth_center = _bbox_center_norm(mouth_bbox, W, H)
    else:
        mouth_center = [face_center[0], round((face_bbox[1] + (face_bbox[3] - face_bbox[1]) * 0.78) / H, 4)]

    eye_im = images_by_name.get("eyewhite") or images_by_name.get("irides")
    if eye_im is not None:
        eye_left, eye_right = detect_two_eye_centers(eye_im, face_bbox, W, H)
    else:
        fw = face_bbox[2] - face_bbox[0]
        fh = face_bbox[3] - face_bbox[1]
        ey = round((face_bbox[1] + fh * 0.52) / H, 4)
        eye_left = [round((face_bbox[0] + fw * 0.30) / W, 4), ey]
        eye_right = [round((face_bbox[0] + fw * 0.70) / W, 4), ey]

    eyebrow_bbox = bboxes_by_name.get("eyebrow", [face_bbox[0], face_bbox[1], face_bbox[2], int(face_bbox[1] + (face_bbox[3] - face_bbox[1]) * 0.5)])

    # Auto-compute framing (full_body vs half_body) from face height vs total body height!
    face_h_ratio = (face_bbox[3] - face_bbox[1]) / H
    has_footwear = "footwear" in bboxes_by_name
    if has_footwear or face_h_ratio < 0.15:
        framing_mode = "full_body"
        # Zoom nicely to upper body/head for companion desktop framing while preserving full-canvas toggle
        default_zoom = round(min(1.85, max(1.35, 0.24 / max(face_h_ratio, 0.08))), 2)
        focus_y = round(min(0.55, max(0.24, face_center[1] + 0.18)), 4)
        focus_center = [face_center[0], focus_y]
    else:
        framing_mode = "half_body"
        default_zoom = 1.05
        focus_center = [round((union_bbox[0] + union_bbox[2]) * 0.5 / W, 4), round(min(0.55, max(0.38, face_center[1] + 0.24)), 4)]

    # Write expressions.json (strict LF for cross-platform SHA-256 consistency)
    expr_rel = "expressions/expressions.json"
    (pack_dir / expr_rel).write_text(json.dumps(DEFAULT_EXPRESSIONS, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    # Write animations/rig_config.json (optionally merging Anime2.5DRig exported JSON)
    anime25d_ref = None
    if anime25d_rig_json is not None and anime25d_rig_json.is_file():
        anime25d_ref = json.loads(anime25d_rig_json.read_text(encoding="utf-8"))

    rig_cfg = {
        "schema_version": "1.0.0",
        "engine_compatibility": ["demon-pack-runtime-v1", "anime25drig-v2"],
        "idle": {
            "breath_bpm": 15.0,
            "breath_scale_y": 0.016,
            "breath_translate_y_px": 4.0,
            "head_sway_deg": 2.4,
            "hair_physics_amp": 1.0,
            "auto_blink_interval_sec": [2.8, 5.6],
            "blink_duration_sec": 0.16
        },
        "tracking": {
            "mouse_head_yaw_px": 18.0,
            "mouse_head_pitch_px": 12.0,
            "mouse_head_roll_deg": 5.5,
            "eye_gaze_max_px": 4.2,
            "parallax_strength": 1.0
        },
        "anime25drig_snapshot": anime25d_ref,
    }
    rig_rel = "animations/rig_config.json"
    (pack_dir / rig_rel).write_text(json.dumps(rig_cfg, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    # Write personality/character_profile.json (normalize to LF so manifest hashes stay cross-platform)
    pers_rel = "personality/character_profile.json"
    if profile_json is not None and profile_json.is_file():
        prof_text = profile_json.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
        (pack_dir / pers_rel).write_text(prof_text, encoding="utf-8", newline="\n")
    else:
        prof = default_profile(character_id, name_zh, name_en, redistributable)
        (pack_dir / pers_rel).write_text(json.dumps(prof, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    # Write voice/voice_config.json (normalize to LF)
    voice_rel = "voice/voice_config.json"
    if voice_json is not None and voice_json.is_file():
        voice_text = voice_json.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
        (pack_dir / voice_rel).write_text(voice_text, encoding="utf-8", newline="\n")
    else:
        vc = default_voice_config(character_id)
        (pack_dir / voice_rel).write_text(json.dumps(vc, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    # Write character.json
    display_name = {"zh": name_zh, "en": name_en}
    if name_ja:
        display_name["ja"] = name_ja

    paths_obj = {
        "manifest": "manifest.json",
        "rig_config": rig_rel,
        "expressions": expr_rel,
        "personality": pers_rel,
        "voice": voice_rel,
        "source_preview": preview_rel,
    }
    if repaired_psd_rel:
        paths_obj["repaired_psd"] = repaired_psd_rel

    character_doc = {
        "schema_version": "1.0.0",
        "character_id": character_id,
        "display_name": display_name,
        "license": {
            "redistributable": redistributable,
            "asset_license": asset_license,
            "attribution": attribution,
            "source_note": source_note,
        },
        "canvas": {"width": W, "height": H},
        "framing": {
            "mode": framing_mode,
            "default_zoom": default_zoom,
            "focus_center_norm": focus_center,
        },
        "anchors": {
            "face_center": face_center,
            "face_rect": _rect_norm(face_bbox, W, H),
            "neck_pivot": neck_pivot,
            "chest_center": chest_center,
            "mouth_center": mouth_center,
            "eye_left": eye_left,
            "eye_right": eye_right,
            "eyebrow_rect": _rect_norm(eyebrow_bbox, W, H),
        },
        "layers": layer_entries,
        "paths": paths_obj,
    }
    (pack_dir / "character.json").write_text(json.dumps(character_doc, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    # Build SHA-256 manifest.json covering EVERY file in the pack except manifest.json itself
    file_records = []
    for fpath in sorted(pack_dir.rglob("*")):
        if not fpath.is_file() or fpath.name == "manifest.json":
            continue
        rel = fpath.relative_to(pack_dir).as_posix()
        file_records.append({
            "path": rel,
            "bytes": fpath.stat().st_size,
            "sha256": sha256_file(fpath),
        })

    manifest_doc = {
        "schema_version": "1.0.0",
        "character_id": character_id,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_psd_sha256": sha256_file(psd_path),
        "file_count": len(file_records),
        "total_bytes": sum(r["bytes"] for r in file_records),
        "files": file_records,
    }
    (pack_dir / "manifest.json").write_text(json.dumps(manifest_doc, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    return {
        "pack_dir": str(pack_dir),
        "character_id": character_id,
        "layer_count": len(layer_entries),
        "framing": character_doc["framing"],
        "anchors": character_doc["anchors"],
        "file_count": manifest_doc["file_count"],
        "total_bytes": manifest_doc["total_bytes"],
    }


def main():
    ap = argparse.ArgumentParser(description="Build a DEMON Unified Character Pack v1 from a repaired RGBA PSD")
    ap.add_argument("--psd", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--id", required=True)
    ap.add_argument("--name-zh", required=True)
    ap.add_argument("--name-en", required=True)
    ap.add_argument("--name-ja", default="")
    ap.add_argument("--redistributable", action="store_true")
    ap.add_argument("--license", default="Proprietary / Private Local Test Only")
    ap.add_argument("--attribution", default="Original rights holders")
    ap.add_argument("--source-note", default="")
    ap.add_argument("--profile-json", default="")
    ap.add_argument("--voice-json", default="")
    ap.add_argument("--rig-json", default="")
    ap.add_argument("--include-psd", action="store_true")
    args = ap.parse_args()

    res = build_character_pack(
        Path(args.psd),
        Path(args.out_dir),
        character_id=args.id,
        name_zh=args.name_zh,
        name_en=args.name_en,
        name_ja=args.name_ja,
        redistributable=args.redistributable,
        asset_license=args.license,
        attribution=args.attribution,
        source_note=args.source_note,
        profile_json=Path(args.profile_json) if args.profile_json else None,
        voice_json=Path(args.voice_json) if args.voice_json else None,
        anime25d_rig_json=Path(args.rig_json) if args.rig_json else None,
        include_psd_copy=args.include_psd,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
