"""
DEMON Workflow · Batch Source Portrait Inspector & Pure-White Pre-processor
Prepares single images or entire folders of anime/Galgame portraits for See-through:
  - Scans readable images (.png, .jpg, .jpeg, .webp)
  - Checks resolution, aspect ratio, transparency, and border-whiteness quality
  - Flattens RGBA cleanly onto pure white (255,255,255) and normalizes max dimension
  - Outputs deterministic PNG + JSON audit report with SHA-256 checksums
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_image(path: Path) -> dict:
    try:
        with Image.open(path) as raw_im:
            im = ImageOps.exif_transpose(raw_im)
            w, h = im.size
            mode = im.mode
            has_alpha = "A" in im.getbands()
            rgb = im.convert("RGBA") if has_alpha else im.convert("RGB")
            arr = np.array(rgb)

            # Estimate border cleanliness (See-through performs best on pure white or transparent backgrounds)
            if has_alpha:
                border_alpha = np.concatenate([
                    arr[0, :, 3], arr[-1, :, 3], arr[:, 0, 3], arr[:, -1, 3]
                ])
                bg_clean_ratio = float((border_alpha < 20).mean())
                bg_type = "transparent" if bg_clean_ratio > 0.5 else "opaque_rgba"
            else:
                border_rgb = np.concatenate([
                    arr[0, :, :3], arr[-1, :, :3], arr[:, 0, :3], arr[:, -1, :3]
                ], axis=0)
                dist_white = np.linalg.norm(255.0 - border_rgb.astype(np.float32), axis=1)
                bg_clean_ratio = float((dist_white < 25.0).mean())
                bg_type = "white_bg" if bg_clean_ratio > 0.6 else "complex_bg"

        issues = []
        if min(w, h) < 512:
            issues.append(f"Low resolution ({w}x{h}); recommend >= 768px on shorter side for clear facial layers")
        if max(w, h) / max(1, min(w, h)) > 2.2:
            issues.append(f"Extreme aspect ratio ({w}:{h}); recommend cropping closer to bust/half-body or standard standing portrait")
        if bg_type == "complex_bg":
            issues.append(f"Non-white background detected (border white ratio={bg_clean_ratio:.2f}); recommend removing background before See-through")

        return {
            "file": str(path),
            "ok": True,
            "size": [w, h],
            "mode": mode,
            "has_alpha": has_alpha,
            "background_type": bg_type,
            "border_clean_ratio": round(bg_clean_ratio, 3),
            "sha256": sha256_file(path),
            "warnings": issues,
        }
    except Exception as e:
        return {"file": str(path), "ok": False, "error": str(e), "warnings": []}


def prepare_source_image(src_path: Path, out_path: Path, max_side: int = 1600) -> dict:
    info = inspect_image(src_path)
    if not info.get("ok"):
        return info

    with Image.open(src_path) as raw_im:
        im = ImageOps.exif_transpose(raw_im)
        if "A" in im.getbands():
            rgba = im.convert("RGBA")
            white = Image.new("RGB", rgba.size, (255, 255, 255))
            white.paste(rgba, (0, 0), rgba)
            out_im = white
        else:
            out_im = im.convert("RGB")

        w, h = out_im.size
        if max(w, h) > max_side:
            scale = max_side / max(w, h)
            out_im = out_im.resize((int(round(w * scale)), int(round(h * scale))), Image.Resampling.LANCZOS)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_im.save(out_path, format="PNG")

    info["prepared_file"] = str(out_path)
    info["prepared_size"] = list(out_im.size)
    info["prepared_sha256"] = sha256_file(out_path)
    return info


def collect_images(target: Path) -> list[Path]:
    if target.is_file():
        return [target] if target.suffix.lower() in SUPPORTED_EXTS else []
    if target.is_dir():
        return sorted(p for p in target.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)
    return []


def batch_prepare(input_path: Path, out_dir: Path, max_side: int = 1600) -> dict:
    imgs = collect_images(input_path)
    results = []
    for p in imgs:
        out_file = out_dir / f"{p.stem}_seethrough_ready.png"
        results.append(prepare_source_image(p, out_file, max_side=max_side))
    summary = {
        "input": str(input_path),
        "count": len(results),
        "ok_count": sum(1 for r in results if r.get("ok")),
        "items": results,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "source_prep_report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return summary
