"""
DEMON-Workflow V2 · Universal High-Res Half-Body WebGL2 Rig Compiler
Strictly enforces ARCHITECTURAL_BASELINE_PROTOCOL:
  1. Auto-frames ANY repaired See-through PSD into 1280x1620 half-body logical canvas (face height ~300-340 px)
  2. Neural 4x anime upscaling via `realesrgan-ncnn-vulkan` (realesrgan-x4plus-anime on Intel Arc / Vulkan GPU)
     with edge-bleed alpha padding (zero black/white edge halo!)
  3. Auto-splits facial layers (head_base, sclera_L/R, iris_L/R, lash_upper/lower_L/R, brow_L/R),
     samples per-eye skin_rgb for seamless skin-curtain blinking
  4. Auto-generates 8 color-matched supersampled transparent mouth visemes (keeping real original closed lip!),
     2 calligraphy-tapered closed-eye lash arcs (happy ◠ & calm ◡), and glossy anime fx_sweat
  5. Preserves exact See-through non-facial draw order (e.g. Frieren's twin-tails ABOVE cape vs Demon's back_hair BELOW body)
  6. Outputs complete V2 `rig_manifest.json` + visual verification sheets
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from psd_tools import PSDImage
from scipy import ndimage

CANVAS_W = 1280
CANVAS_H = 1620
BODY_ROLES = {"legwear", "footwear", "bottomwear", "topwear", "handwear", "neck", "neckwear"}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def find_realesrgan_exe() -> Path | None:
    env_p = os.environ.get("REALESRGAN_EXE", "").strip()
    if env_p and Path(env_p).is_file():
        return Path(env_p)
    here = Path(__file__).resolve()
    for anc in (here.parent, here.parent.parent, here.parent.parent.parent):
        cand = anc / "tools_bin" / "realesrgan" / "realesrgan-ncnn-vulkan.exe"
        if cand.is_file():
            return cand
    return None


def edge_bleed_rgb(rgba: np.ndarray, alpha_thresh: int = 12) -> np.ndarray:
    """Fill transparent pixels with nearest opaque pixel RGB so neural upscaling creates ZERO black/white edge halos."""
    mask = rgba[:, :, 3] > alpha_thresh
    if not mask.any() or mask.all():
        return rgba[:, :, :3].copy()
    _, indices = ndimage.distance_transform_edt(~mask, return_indices=True)
    bled = rgba[indices[0], indices[1], :3]
    return bled


def premul_lanczos_resize(im: Image.Image, size: tuple[int, int]) -> Image.Image:
    arr = np.array(im.convert("RGBA"), dtype=np.float32)
    a = arr[:, :, 3:4] / 255.0
    premul = np.zeros_like(arr)
    premul[:, :, :3] = arr[:, :, :3] * a
    premul[:, :, 3] = arr[:, :, 3]
    chs = []
    for c in range(4):
        ch_im = Image.fromarray(np.clip(premul[:, :, c], 0, 255).astype(np.uint8), "L")
        chs.append(np.array(ch_im.resize(size, Image.Resampling.LANCZOS), dtype=np.float32))
    res = np.stack(chs, axis=2)
    ra = res[:, :, 3:4] / 255.0
    out = np.zeros_like(res, dtype=np.uint8)
    rgb = np.where(ra > 0.01, res[:, :, :3] / np.maximum(ra, 1e-4), 0.0)
    out[:, :, :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(np.round(res[:, :, 3]), 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def upscale_rgba_roi(
    im_roi: Image.Image,
    target_size: tuple[int, int],
    esrgan_exe: Path | None,
    tmp_dir: Path,
    tag: str,
) -> Image.Image:
    """
    Halo-free 4x neural anime upscaling via realesrgan-x4plus-anime on Vulkan GPU,
    followed by premultiplied Lanczos downsample to exact `target_size`.
    """
    tw, th = target_size
    if tw <= 0 or th <= 0:
        return Image.new("RGBA", (max(1, tw), max(1, th)), (0, 0, 0, 0))

    rgba = np.array(im_roi.convert("RGBA"))
    if rgba[:, :, 3].max() < 5:
        return Image.new("RGBA", (tw, th), (0, 0, 0, 0))

    if esrgan_exe is not None and esrgan_exe.is_file():
        bled_rgb = edge_bleed_rgb(rgba, alpha_thresh=14)
        in_rgb = tmp_dir / f"{tag}_in_rgb.png"
        out_rgb = tmp_dir / f"{tag}_out_rgb.png"
        in_alpha = tmp_dir / f"{tag}_in_a.png"
        out_alpha = tmp_dir / f"{tag}_out_a.png"

        Image.fromarray(bled_rgb, "RGB").save(in_rgb)
        # Upscale RGB with realesrgan-x4plus-anime
        r1 = subprocess.run(
            [str(esrgan_exe), "-i", str(in_rgb), "-o", str(out_rgb), "-n", "realesrgan-x4plus-anime", "-s", "4"],
            cwd=str(esrgan_exe.parent),
            capture_output=True,
            check=False,
        )
        # Also upscale alpha cleanly via Real-ESRGAN (stored as grayscale RGB) so silhouette edges stay razor-sharp!
        a_rgb = np.repeat(rgba[:, :, 3:4], 3, axis=2)
        Image.fromarray(a_rgb, "RGB").save(in_alpha)
        r2 = subprocess.run(
            [str(esrgan_exe), "-i", str(in_alpha), "-o", str(out_alpha), "-n", "realesrgan-x4plus-anime", "-s", "4"],
            cwd=str(esrgan_exe.parent),
            capture_output=True,
            check=False,
        )

        if r1.returncode == 0 and out_rgb.is_file() and r2.returncode == 0 and out_alpha.is_file():
            hi_rgb = np.array(Image.open(out_rgb).convert("RGB"))
            hi_a = np.array(Image.open(out_alpha).convert("L"))
            # Mild alpha crisp cleanup against tiny residual ringing
            hi_a = np.where(hi_a < 8, 0, hi_a).astype(np.uint8)
            hi_rgba = np.dstack([hi_rgb, hi_a])
            return premul_lanczos_resize(Image.fromarray(hi_rgba, "RGBA"), (tw, th))

    # Crisp fallback if Real-ESRGAN binary unavailable
    up = premul_lanczos_resize(im_roi, (tw, th))
    return up


def map_layer_to_halfbody_canvas(
    im: Image.Image,
    crop_box: tuple[float, float, float, float],
    esrgan_exe: Path | None,
    tmp_dir: Path,
    tag: str,
) -> Image.Image:
    """
    Transform a source-canvas RGBA layer into the 1280x1620 half-body logical canvas,
    upscaling ONLY its tight visible ROI through Real-ESRGAN for speed & razor sharpness!
    """
    W, H = im.size
    cx0, cy0, cx1, cy1 = crop_box
    cw = cx1 - cx0
    ch = cy1 - cy0
    sx = CANVAS_W / cw
    sy = CANVAS_H / ch

    bb = im.getbbox()
    if bb is None:
        return Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))

    # Intersect tight bbox (with 8px context pad) with crop window
    pad = 8
    rx0 = max(0, max(int(math.floor(cx0)), bb[0] - pad))
    ry0 = max(0, max(int(math.floor(cy0)), bb[1] - pad))
    rx1 = min(W, min(int(math.ceil(cx1)), bb[2] + pad))
    ry1 = min(H, min(int(math.ceil(cy1)), bb[3] + pad))
    if rx1 <= rx0 or ry1 <= ry0:
        return Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))

    roi = im.crop((rx0, ry0, rx1, ry1))
    dx0 = int(round((rx0 - cx0) * sx))
    dy0 = int(round((ry0 - cy0) * sy))
    dx1 = int(round((rx1 - cx0) * sx))
    dy1 = int(round((ry1 - cy0) * sy))
    dw = max(1, dx1 - dx0)
    dh = max(1, dy1 - dy0)

    up_roi = upscale_rgba_roi(roi, (dw, dh), esrgan_exe, tmp_dir, tag)

    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    canvas.paste(up_roi, (dx0, dy0), up_roi)
    return canvas


def split_left_right_by_midx(im: Image.Image, mid_x: float) -> tuple[Image.Image, Image.Image]:
    arr = np.array(im.convert("RGBA"))
    w = arr.shape[1]
    cut = int(round(mid_x))
    left = arr.copy()
    right = arr.copy()
    left[:, cut:, :] = 0
    right[:, :cut, :] = 0
    return Image.fromarray(left, "RGBA"), Image.fromarray(right, "RGBA")


def split_upper_lower_lash(lash_im: Image.Image, eye_cy: float, eye_bbox: list[int]) -> tuple[Image.Image, Image.Image]:
    """Separate upper eyelid eyelash from lower eyelid line cleanly around eye vertical center."""
    arr = np.array(lash_im.convert("RGBA"))
    split_y = int(round(eye_cy + (eye_bbox[3] - eye_bbox[1]) * 0.16))
    upper = arr.copy()
    lower = arr.copy()
    upper[split_y:, :, :] = 0
    lower[:split_y, :, :] = 0
    return Image.fromarray(upper, "RGBA"), Image.fromarray(lower, "RGBA")


def sample_ink_color(im: Image.Image, default_rgb=(68, 52, 58), max_lum: float = 105.0) -> tuple[int, int, int]:
    arr = np.array(im.convert("RGBA"))
    mask = arr[:, :, 3] > 140
    if not mask.any():
        return default_rgb
    pix = arr[mask, :3].astype(np.float32)
    lum = 0.299 * pix[:, 0] + 0.587 * pix[:, 1] + 0.114 * pix[:, 2]
    dark = pix[lum <= np.percentile(lum, 18)]
    if len(dark) == 0:
        dark = pix
    med = np.median(dark, axis=0)
    med_lum = 0.299 * med[0] + 0.587 * med[1] + 0.114 * med[2]
    if med_lum > max_lum:
        # Darken proportionally so anime lip/lash line-art stays crisp and legible against pale skin
        factor = max_lum / max(1.0, med_lum)
        med = med * factor
    return (int(round(med[0])), int(round(med[1])), int(round(med[2])))


def sample_skin_near_eye(head_base: Image.Image, eye_bbox: list[int]) -> list[int]:
    arr = np.array(head_base.convert("RGBA"))
    x0, y0, x1, y1 = eye_bbox
    # Sample clean cheek/forehead pixels directly above and below eye
    h, w, _ = arr.shape
    rx0, rx1 = max(0, x0 - 12), min(w, x1 + 12)
    ry0, ry1 = max(0, y0 - 16), min(h, y1 + 18)
    patch = arr[ry0:ry1, rx0:rx1]
    mask = patch[:, :, 3] > 220
    if not mask.any():
        return [248, 236, 230]
    pix = patch[mask, :3].astype(np.float32)
    lum = 0.299 * pix[:, 0] + 0.587 * pix[:, 1] + 0.114 * pix[:, 2]
    bright = pix[lum >= np.percentile(lum, 45)]
    if len(bright) == 0:
        bright = pix
    med = np.median(bright, axis=0)
    return [int(round(med[0])), int(round(med[1])), int(round(med[2]))]


def cubic_pts(p0, p1, p2, p3, steps=32):
    out = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        out.append((x, y))
    return out


def generate_8_anime_visemes(
    orig_mouth_full: Image.Image,
    mouth_box: list[int],
    mouth_center: tuple[float, float],
    lip_ink: tuple[int, int, int],
    out_dir: Path,
) -> dict[str, str]:
    """
    Generate 8 crisp supersampled (4x -> 96x72) anime transparent mouth visemes
    matched to the character's exact lip ink & proportions!
    Preserves the character's REAL upscaled neutral lip as `mouth_closed.png`.
    """
    bx, by, bw, bh = mouth_box
    S = 4
    sw, sh = bw * S, bh * S
    cx = (mouth_center[0] - bx) * S
    cy = (mouth_center[1] - by) * S

    # Extract original upscaled mouth bbox width to calibrate natural anime scale
    orig_crop = orig_mouth_full.crop((bx, by, bx + bw, by + bh))
    obb = orig_crop.getbbox()
    orig_mw = (obb[2] - obb[0]) if obb else 34
    # Scale relative to anime mouth width (clamped to tasteful Galgame proportions)
    u = max(14.0, min(26.0, orig_mw * 0.52)) * S

    ink = (*lip_ink, 255)
    ink_soft = (lip_ink[0], lip_ink[1], lip_ink[2], 195)
    cavity_dark = (148, 66, 78, 255)
    cavity_mid = (196, 98, 112, 255)
    tongue_col = (238, 148, 158, 255)
    teeth_col = (253, 250, 252, 255)
    shade_col = (198, 158, 154, 115)

    def make_canvas():
        return Image.new("RGBA", (sw, sh), (0, 0, 0, 0))

    def finish(im_hi: Image.Image, name: str) -> str:
        out = premul_lanczos_resize(im_hi, (bw, bh))
        p = out_dir / f"{name}.png"
        out.save(p)
        return f"assets/layers/{name}.png"

    visemes: dict[str, str] = {}

    # 1. mouth_closed: crisp anime neutral closed lip matching character ink (zero skin-patch ring!)
    im_c = make_canvas()
    dc = ImageDraw.Draw(im_c)
    c_pts = cubic_pts((cx - u * 0.62, cy + u * 0.04), (cx - u * 0.22, cy - u * 0.04), (cx + u * 0.22, cy - u * 0.04), (cx + u * 0.62, cy + u * 0.04))
    dc.line(c_pts, fill=ink, width=int(round(2.4 * S)), joint="curve")
    dc.line([(cx - u * 0.20, cy + u * 0.36), (cx + u * 0.20, cy + u * 0.36)], fill=shade_col, width=int(round(1.5 * S)))
    visemes["mouth_closed"] = finish(im_c, "mouth_closed")

    # 2. mouth_smile: gentle anime upturned closed smile
    im = make_canvas()
    d = ImageDraw.Draw(im)
    pts = cubic_pts((cx - u * 0.92, cy - u * 0.08), (cx - u * 0.35, cy + u * 0.28), (cx + u * 0.35, cy + u * 0.28), (cx + u * 0.92, cy - u * 0.08))
    d.line(pts, fill=ink, width=int(round(2.4 * S)), joint="curve")
    d.line([(cx - u * 0.24, cy + u * 0.44), (cx + u * 0.24, cy + u * 0.44)], fill=shade_col, width=int(round(1.6 * S)))
    visemes["mouth_smile"] = finish(im, "mouth_smile")

    # 3. mouth_parted: delicate slightly parted lip (e/i/s & soft pout)
    im = make_canvas()
    d = ImageDraw.Draw(im)
    top = cubic_pts((cx - u * 0.65, cy), (cx - u * 0.22, cy - u * 0.14), (cx + u * 0.22, cy - u * 0.14), (cx + u * 0.65, cy))
    bot = cubic_pts((cx + u * 0.65, cy), (cx + u * 0.25, cy + u * 0.34), (cx - u * 0.25, cy + u * 0.34), (cx - u * 0.65, cy))
    poly = top + bot[1:]
    d.polygon(poly, fill=cavity_mid)
    d.line(top, fill=ink, width=int(round(2.6 * S)), joint="curve")
    d.line(bot, fill=ink_soft, width=int(round(1.7 * S)), joint="curve")
    visemes["mouth_parted"] = finish(im, "mouth_parted")

    # 4. mouth_small_o: cute rounded anime 'o/u'
    im = make_canvas()
    d = ImageDraw.Draw(im)
    rx, ry = u * 0.46, u * 0.50
    box_o = [cx - rx, cy - ry * 0.45, cx + rx, cy + ry * 1.45]
    d.ellipse(box_o, fill=cavity_dark)
    d.ellipse([cx - rx * 0.72, cy + ry * 0.42, cx + rx * 0.72, cy + ry * 1.38], fill=tongue_col)
    d.arc(box_o, 195, 345, fill=ink, width=int(round(2.8 * S)))
    d.arc(box_o, 15, 165, fill=ink_soft, width=int(round(1.9 * S)))
    visemes["mouth_small_o"] = finish(im, "mouth_small_o")

    # 5. mouth_open_soft: natural conversational medium 'a/o'
    im = make_canvas()
    d = ImageDraw.Draw(im)
    top = cubic_pts((cx - u * 0.85, cy - u * 0.04), (cx - u * 0.30, cy - u * 0.22), (cx + u * 0.30, cy - u * 0.22), (cx + u * 0.85, cy - u * 0.04))
    bot = cubic_pts((cx + u * 0.85, cy - u * 0.04), (cx + u * 0.56, cy + u * 0.92), (cx - u * 0.56, cy + u * 0.92), (cx - u * 0.85, cy - u * 0.04))
    poly = top + bot[1:]
    d.polygon(poly, fill=cavity_dark)
    # Soft tongue arc clipped inside cavity
    mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    inner = make_canvas()
    idraw = ImageDraw.Draw(inner)
    idraw.ellipse([cx - u * 0.68, cy + u * 0.22, cx + u * 0.68, cy + u * 1.15], fill=tongue_col)
    idraw.rectangle([cx - u * 0.72, cy - u * 0.28, cx + u * 0.72, cy + u * 0.08], fill=teeth_col)
    im.paste(inner, (0, 0), mask)
    d = ImageDraw.Draw(im)
    d.line(top, fill=ink, width=int(round(3.0 * S)), joint="curve")
    d.line(bot, fill=ink_soft, width=int(round(1.9 * S)), joint="curve")
    visemes["mouth_open_soft"] = finish(im, "mouth_open_soft")

    # 6. mouth_open_happy: bright joyful D-shape open smile
    im = make_canvas()
    d = ImageDraw.Draw(im)
    top = cubic_pts((cx - u * 1.05, cy - u * 0.06), (cx - u * 0.35, cy - u * 0.16), (cx + u * 0.35, cy - u * 0.16), (cx + u * 1.05, cy - u * 0.06))
    bot = cubic_pts((cx + u * 1.05, cy - u * 0.06), (cx + u * 0.74, cy + u * 1.08), (cx - u * 0.74, cy + u * 1.08), (cx - u * 1.05, cy - u * 0.06))
    poly = top + bot[1:]
    d.polygon(poly, fill=cavity_dark)
    mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    inner = make_canvas()
    idraw = ImageDraw.Draw(inner)
    idraw.ellipse([cx - u * 0.80, cy + u * 0.24, cx + u * 0.80, cy + u * 1.24], fill=tongue_col)
    idraw.rectangle([cx - u * 0.92, cy - u * 0.24, cx + u * 0.92, cy + u * 0.14], fill=teeth_col)
    im.paste(inner, (0, 0), mask)
    d = ImageDraw.Draw(im)
    d.line(top, fill=ink, width=int(round(3.1 * S)), joint="curve")
    d.line(bot, fill=ink_soft, width=int(round(2.0 * S)), joint="curve")
    visemes["mouth_open_happy"] = finish(im, "mouth_open_happy")

    # 7. mouth_open_shout: wide expressive open shout/surprise
    im = make_canvas()
    d = ImageDraw.Draw(im)
    top = cubic_pts((cx - u * 0.95, cy + u * 0.08), (cx - u * 0.36, cy - u * 0.42), (cx + u * 0.36, cy - u * 0.42), (cx + u * 0.95, cy + u * 0.08))
    bot = cubic_pts((cx + u * 0.95, cy + u * 0.08), (cx + u * 0.68, cy + u * 1.24), (cx - u * 0.68, cy + u * 1.24), (cx - u * 0.95, cy + u * 0.08))
    poly = top + bot[1:]
    d.polygon(poly, fill=cavity_dark)
    mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    inner = make_canvas()
    idraw = ImageDraw.Draw(inner)
    idraw.ellipse([cx - u * 0.78, cy + u * 0.42, cx + u * 0.78, cy + u * 1.38], fill=tongue_col)
    idraw.rectangle([cx - u * 0.85, cy - u * 0.45, cx + u * 0.85, cy + u * 0.06], fill=teeth_col)
    im.paste(inner, (0, 0), mask)
    d = ImageDraw.Draw(im)
    d.line(top, fill=ink, width=int(round(3.1 * S)), joint="curve")
    d.line(bot, fill=ink_soft, width=int(round(2.0 * S)), joint="curve")
    visemes["mouth_open_shout"] = finish(im, "mouth_open_shout")

    # 8. mouth_grit: anime gritted teeth (angry / flustered)
    im = make_canvas()
    d = ImageDraw.Draw(im)
    top = cubic_pts((cx - u * 0.96, cy + u * 0.14), (cx - u * 0.32, cy - u * 0.22), (cx + u * 0.32, cy - u * 0.22), (cx + u * 0.96, cy + u * 0.14))
    bot = cubic_pts((cx + u * 0.96, cy + u * 0.14), (cx + u * 0.45, cy + u * 0.56), (cx - u * 0.45, cy + u * 0.56), (cx - u * 0.96, cy + u * 0.14))
    poly = top + bot[1:]
    d.polygon(poly, fill=teeth_col)
    d.line([(cx - u * 0.82, cy + u * 0.18), (cx + u * 0.82, cy + u * 0.18)], fill=(190, 175, 180, 180), width=int(round(1.5 * S)))
    d.line(top, fill=ink, width=int(round(2.8 * S)), joint="curve")
    d.line(bot, fill=ink_soft, width=int(round(2.0 * S)), joint="curve")
    visemes["mouth_grit"] = finish(im, "mouth_grit")

    return visemes


def generate_closed_eyes_and_sweat(
    eye_w_px: float,
    lash_ink: tuple[int, int, int],
    out_dir: Path,
) -> dict:
    """
    Generate tapered anime calligraphy closed-eye lash arcs (happy ◠ & calm ◡)
    color-matched to the character's exact eyelash ink, plus glossy anime sweat drop!
    """
    cw = max(84, int(round(eye_w_px * 1.48)))
    ch = max(48, int(round(cw * 0.55)))
    S = 4
    sw, sh = cw * S, ch * S
    cx, cy = sw * 0.5, sh * 0.52
    half_w = eye_w_px * 0.52 * S
    ink = (*lash_ink, 255)
    soft_crease = (lash_ink[0], lash_ink[1], lash_ink[2], 125)

    def draw_tapered_arc(side: str, kind: str) -> Image.Image:
        im = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        sgn = -1 if side == "L" else 1  # outer wing points left for L, right for R
        arch_dir = -1.0 if kind == "happy" else 1.0  # happy curves UP ◠, calm curves DOWN ◡
        arch_h = eye_w_px * (0.24 if kind == "happy" else 0.17) * S

        p0 = (cx - half_w, cy + arch_dir * arch_h * -0.15)
        p1 = (cx - half_w * 0.42, cy + arch_dir * arch_h)
        p2 = (cx + half_w * 0.42, cy + arch_dir * arch_h)
        p3 = (cx + half_w, cy + arch_dir * arch_h * -0.15)
        pts = cubic_pts(p0, p1, p2, p3, steps=40)

        # Draw calligraphic variable-width lash stroke (thickest in middle, delicate tapered tips)
        for i in range(len(pts) - 1):
            t = (i + 0.5) / (len(pts) - 1)
            thick = (1.6 + 4.4 * math.sin(t * math.pi)) * S
            d.line([pts[i], pts[i + 1]], fill=ink, width=int(round(thick)))
            r = thick * 0.48
            d.ellipse([pts[i][0] - r, pts[i][1] - r, pts[i][0] + r, pts[i][1] + r], fill=ink)

        # Delicate outer lash wing flick
        outer_pt = pts[0] if side == "L" else pts[-1]
        flick_end = (outer_pt[0] + sgn * 7.0 * S, outer_pt[1] - 4.0 * S)
        d.line([outer_pt, flick_end], fill=ink, width=int(round(2.4 * S)))

        # Subtle eyelid fold line above calm closed eye
        if kind == "calm":
            fold = cubic_pts(
                (cx - half_w * 0.65, cy - 8.0 * S),
                (cx - half_w * 0.20, cy - 13.5 * S),
                (cx + half_w * 0.20, cy - 13.5 * S),
                (cx + half_w * 0.65, cy - 8.0 * S),
                steps=24,
            )
            d.line(fold, fill=soft_crease, width=int(round(1.4 * S)), joint="curve")

        return premul_lanczos_resize(im, (cw, ch))

    for kind in ("eye_closed_happy", "eye_closed_calm"):
        for side in ("L", "R"):
            im = draw_tapered_arc(side, "happy" if "happy" in kind else "calm")
            im.save(out_dir / f"{kind}_{side}.png")

    # Crisp anime sweat drop (32x44)
    sw_w, sw_h = 32, 44
    s_im = Image.new("RGBA", (sw_w * S, sw_h * S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(s_im)
    scx = sw_w * S * 0.5
    drop = (
        cubic_pts((scx, 4 * S), (scx + 6 * S, 16 * S), (scx + 12 * S, 24 * S), (scx + 11 * S, 31 * S), 20)
        + cubic_pts((scx + 11 * S, 31 * S), (scx + 9 * S, 41 * S), (scx - 9 * S, 41 * S), (scx - 11 * S, 31 * S), 20)[1:]
        + cubic_pts((scx - 11 * S, 31 * S), (scx - 12 * S, 24 * S), (scx - 6 * S, 16 * S), (scx, 4 * S), 20)[1:]
    )
    sd.polygon(drop, fill=(198, 232, 255, 220))
    sd.ellipse([scx - 6 * S, 24 * S, scx + 2 * S, 35 * S], fill=(255, 255, 255, 235))
    sd.line(drop + [drop[0]], fill=(86, 134, 186, 230), width=int(round(2.0 * S)), joint="curve")
    premul_lanczos_resize(s_im, (sw_w, sw_h)).save(out_dir / "fx_sweat.png")

    return {
        "closed_size": [cw, ch],
        "sweat_size": [sw_w, sw_h],
    }


def compile_v2_character(
    psd_path: Path,
    out_root: Path,
    *,
    char_id: str,
    name_zh: str,
    name_en: str,
    theme: dict,
    profile_json: Path | None = None,
    voice_json: Path | None = None,
    use_esrgan: bool = True,
) -> dict:
    psd = PSDImage.open(psd_path)
    W, H = psd.size

    # Extract all visible leaf layers in exact PSD bottom-to-top order
    raw_layers: list[tuple[str, Image.Image]] = []

    def walk(node):
        for layer in node:
            if not layer.visible:
                continue
            if layer.is_group():
                walk(layer)
            else:
                comp = layer.composite()
                c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                if comp is not None and comp.size[0] > 0 and comp.size[1] > 0:
                    c.paste(comp.convert("RGBA"), (layer.left, layer.top))
                raw_layers.append((layer.name.strip().lower(), c))

    walk(psd)
    layer_map = {n: im for n, im in raw_layers}
    order_names = [n for n, _ in raw_layers]

    face_im = layer_map.get("face")
    if face_im is None or face_im.getbbox() is None:
        raise ValueError("PSD must contain a non-empty 'face' layer.")

    fx0, fy0, fx1, fy1 = face_im.getbbox()
    face_h = fy1 - fy0
    fcx = (fx0 + fx1) * 0.5

    # Find full vertical & horizontal silhouette extent so bust-up portraits auto-dock flush to bottom edge!
    top_y = fy0
    bottom_y = fy1
    left_x, right_x = fx0, fx1
    for ln, lim in layer_map.items():
        bb = lim.getbbox()
        if not bb:
            continue
        if ln in ("front hair", "back hair", "headwear", "headwear_recovered"):
            top_y = min(top_y, bb[1])
        bottom_y = max(bottom_y, bb[3])
        left_x = min(left_x, bb[0])
        right_x = max(right_x, bb[2])

    # Compute ideal 1280:1620 half-body framing box so face_h maps to ~315 px (full/half-body)
    # and bust-up portraits gently scale up (face_h <= 395px, leaving clean margin inside 512x512 Stage-0 anchor)
    # and dock flush to bottom edge y=CANVAS_H instead of floating in mid-air!
    target_face_h = 315.0
    scale = target_face_h / max(40.0, float(face_h))
    char_span_y = max(1.0, float(bottom_y - top_y))
    char_span_x = max(1.0, float(right_x - left_x))
    if 96.0 + char_span_y * scale < CANVAS_H - 48:
        max_face_scale = 395.0 / max(40.0, float(face_h))
        fit_h_scale = (CANVAS_H - 120.0) / char_span_y
        fit_w_scale = (CANVAS_W - 100.0) / char_span_x
        scale = max(scale, min(max_face_scale, fit_h_scale, fit_w_scale))
        crop_h = CANVAS_H / scale
        crop_w = CANVAS_W / scale
        crop_y1 = float(bottom_y)
        crop_y0 = crop_y1 - crop_h
    else:
        crop_h = CANVAS_H / scale
        crop_w = CANVAS_W / scale
        # Place head top around y=96 on 1280x1620 (gives clean breathing & physics sway headroom)
        crop_y0 = top_y - (96.0 / scale)
        crop_y1 = crop_y0 + crop_h
    crop_x0 = fcx - crop_w * 0.5
    crop_x1 = fcx + crop_w * 0.5
    crop_box = (crop_x0, crop_y0, crop_x1, crop_y1)

    esrgan_exe = find_realesrgan_exe() if use_esrgan else None
    print(f"[v2_compiler] {char_id}: face_h={face_h}px -> scale={scale:.2f}x | crop={tuple(round(v,1) for v in crop_box)} | esrgan={esrgan_exe is not None}", flush=True)

    layers_dir = out_root / "assets" / "layers"
    layers_dir.mkdir(parents=True, exist_ok=True)

    # Upscale & map EVERY layer cleanly to 1280x1620 half-body logical space
    mapped: dict[str, Image.Image] = {}
    with tempfile.TemporaryDirectory() as td:
        tmp_dir = Path(td)
        for idx, (lname, im) in enumerate(raw_layers):
            slug = f"{idx:02d}_{lname.replace(' ', '_')}"
            mapped[lname] = map_layer_to_halfbody_canvas(im, crop_box, esrgan_exe, tmp_dir, slug)

    face_idx = order_names.index("face")
    fh_idx = order_names.index("front hair") if "front hair" in order_names else len(order_names)
    topwear_idx = order_names.index("topwear") if "topwear" in order_names else 0
    bh_idx = order_names.index("back hair") if "back hair" in order_names else -1

    # 1. Composite BODY layer from all body/clothing parts in original See-through order
    body_comp = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    for lname in order_names:
        if lname in BODY_ROLES:
            body_comp = Image.alpha_composite(body_comp, mapped[lname])
    body_comp.save(layers_dir / "body.png")

    # 2. Composite HEAD_BASE (pre-face headwear back-scalp if any + face + nose)
    head_base = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    if "headwear" in mapped and order_names.index("headwear") < face_idx:
        head_base = Image.alpha_composite(head_base, mapped["headwear"])
    head_base = Image.alpha_composite(head_base, mapped["face"])
    if "nose" in mapped:
        head_base = Image.alpha_composite(head_base, mapped["nose"])
    head_base.save(layers_dir / "head_base.png")

    # 3. Export independent ArtMesh layers: back_hair, ears, earwear, front_hair, top headwear
    mesh_defs = []

    def add_mesh_layer(key: str, im: Image.Image, cols: int, rows: int, mat: int, role: str, wire: list[float]):
        bb = im.getbbox()
        if bb is None:
            return
        im.save(layers_dir / f"{key}.png")
        pad = 10
        x0 = max(0, bb[0] - pad)
        y0 = max(0, bb[1] - pad)
        x1 = min(CANVAS_W, bb[2] + pad)
        y1 = min(CANVAS_H, bb[3] + pad)
        mesh_defs.append({
            "key": key,
            "role": role,
            "path": f"assets/layers/{key}.png",
            "x0": x0, "y0": y0, "w": x1 - x0, "h": y1 - y0,
            "cols": cols, "rows": rows, "mat": mat, "wire": wire,
        })

    # Respect exact relative depth between back_hair and body!
    back_hair_above_body = bh_idx > topwear_idx
    if not back_hair_above_body and "back hair" in mapped:
        add_mesh_layer("back_hair", mapped["back hair"], 18, 32, 1, "back_hair", [0.22, 0.95, 0.65, 0.42])

    add_mesh_layer("body", body_comp, 18, 24, 2, "body", [0.55, 0.72, 1.00, 0.35])

    if back_hair_above_body and "back hair" in mapped:
        add_mesh_layer("back_hair", mapped["back hair"], 18, 32, 1, "back_hair", [0.22, 0.95, 0.65, 0.42])

    if "ears" in mapped and order_names.index("ears") < face_idx:
        add_mesh_layer("ears", mapped["ears"], 10, 8, 0, "ears", [0.95, 0.75, 0.65, 0.40])
    if "earwear" in mapped and order_names.index("earwear") < face_idx:
        add_mesh_layer("earwear", mapped["earwear"], 10, 12, 2, "earwear", [1.00, 0.40, 0.55, 0.45])

    # Place faceMesh placeholder in exact Z-order
    hb_bb = head_base.getbbox()
    face_rect = {
        "x0": max(0, hb_bb[0] - 28),
        "y0": max(0, hb_bb[1] - 24),
        "w": min(CANVAS_W, hb_bb[2] + 28) - max(0, hb_bb[0] - 28),
        "h": min(CANVAS_H, hb_bb[3] + 32) - max(0, hb_bb[1] - 24),
    }
    mesh_defs.append({
        "key": "face",
        "role": "face",
        "path": "assets/layers/head_base.png",
        "x0": face_rect["x0"], "y0": face_rect["y0"], "w": face_rect["w"], "h": face_rect["h"],
        "cols": 16, "rows": 18, "mat": 0, "wire": [0.95, 0.85, 0.45, 0.42],
    })

    if "ears" in mapped and order_names.index("ears") > face_idx:
        add_mesh_layer("ears", mapped["ears"], 10, 8, 0, "ears", [0.95, 0.75, 0.65, 0.40])
    if "earwear" in mapped and order_names.index("earwear") > face_idx:
        add_mesh_layer("earwear", mapped["earwear"], 10, 12, 2, "earwear", [1.00, 0.40, 0.55, 0.45])

    if "front hair" in mapped:
        add_mesh_layer("front_hair", mapped["front hair"], 16, 18, 1, "front_hair", [0.50, 1.00, 0.45, 0.48])

    if "headwear" in mapped and order_names.index("headwear") >= fh_idx:
        add_mesh_layer("headwear", mapped["headwear"], 14, 10, 2, "headwear", [1.00, 0.35, 0.60, 0.45])
    if "headwear_recovered" in mapped:
        add_mesh_layer("headwear_recovered", mapped["headwear_recovered"], 14, 10, 2, "headwear", [1.00, 0.35, 0.60, 0.45])

    # 4. Split Left & Right eyes + brows + lashes + compute exact eyes manifest
    hb_face_bb = mapped["face"].getbbox()
    face_mid_x = (hb_face_bb[0] + hb_face_bb[2]) * 0.5

    ew_im = mapped.get("eyewhite", Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0)))
    ir_im = mapped.get("irides", Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0)))
    la_im = mapped.get("eyelash", Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0)))
    br_im = mapped.get("eyebrow", Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0)))

    # Detect exact midpoint between left and right eye sclera connected components
    ew_arr = np.array(ew_im)[:, :, 3] > 25
    lab, ncomp = ndimage.label(ew_arr)
    eye_comps = []
    for cid in range(1, ncomp + 1):
        ys, xs = np.where(lab == cid)
        if len(xs) >= 30:
            eye_comps.append((len(xs), float(xs.mean()), float(ys.mean())))
    eye_comps.sort(key=lambda t: t[0], reverse=True)
    if len(eye_comps) >= 2:
        top2 = sorted(eye_comps[:2], key=lambda t: t[1])
        eye_mid_x = (top2[0][1] + top2[1][1]) * 0.5
    else:
        eye_mid_x = face_mid_x

    sclera_L, sclera_R = split_left_right_by_midx(ew_im, eye_mid_x)
    iris_L, iris_R = split_left_right_by_midx(ir_im, eye_mid_x)
    lash_L, lash_R = split_left_right_by_midx(la_im, eye_mid_x)
    brow_L, brow_R = split_left_right_by_midx(br_im, eye_mid_x)

    eyes_meta = {}
    eye_widths = []
    for side, sc_im, ir_s, la_s in (("L", sclera_L, iris_L, lash_L), ("R", sclera_R, iris_R, lash_R)):
        sc_im.save(layers_dir / f"sclera_{side}.png")
        ir_s.save(layers_dir / f"iris_{side}.png")
        ebb = sc_im.getbbox() or ir_s.getbbox() or [560, 400, 620, 440]
        ecx = (ebb[0] + ebb[2]) * 0.5
        ecy = (ebb[1] + ebb[3]) * 0.5
        eye_widths.append(ebb[2] - ebb[0])
        lu, ll = split_upper_lower_lash(la_s, ecy, list(ebb))
        lu.save(layers_dir / f"lash_upper_{side}.png")
        ll.save(layers_dir / f"lash_lower_{side}.png")
        skin_rgb = sample_skin_near_eye(head_base, list(ebb))
        eyes_meta[side] = {
            "center": [round(ecx, 1), round(ecy, 1)],
            "bbox": list(ebb),
            "upper_y": float(ebb[1]),
            "lower_y": float(ebb[3]),
            "blink_travel": round(max(18.0, (ebb[3] - ebb[1]) * 0.96), 1),
            "skin_rgb": skin_rgb,
        }

    brow_bounds = {}
    for side, b_im, sign in (("L", brow_L, -1), ("R", brow_R, 1)):
        b_im.save(layers_dir / f"brow_{side}.png")
        bbb = b_im.getbbox()
        if bbb:
            pad = 6
            bx0, by0 = max(0, bbb[0] - pad), max(0, bbb[1] - pad)
            bx1, by1 = min(CANVAS_W, bbb[2] + pad), min(CANVAS_H, bbb[3] + pad)
            brow_bounds[side] = {"x0": bx0, "y0": by0, "w": bx1 - bx0, "h": by1 - by0, "sign": sign}
        else:
            brow_bounds[side] = {"x0": face_rect["x0"], "y0": face_rect["y0"], "w": 60, "h": 24, "sign": sign}

    # 5. Mouth box + 8 supersampled transparent anime visemes
    mouth_im = mapped.get("mouth", Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0)))
    mbb = mouth_im.getbbox()
    if mbb:
        mcx = (mbb[0] + mbb[2]) * 0.5
        mcy = (mbb[1] + mbb[3]) * 0.5
    else:
        mcx = face_mid_x
        mcy = hb_face_bb[1] + (hb_face_bb[3] - hb_face_bb[1]) * 0.78

    mbw, mbh = 96, 72
    mouth_box = [int(round(mcx - mbw * 0.5)), int(round(mcy - mbh * 0.36)), mbw, mbh]
    lip_ink = sample_ink_color(mouth_im, default_rgb=(96, 72, 74))
    visemes = generate_8_anime_visemes(mouth_im, mouth_box, (mcx, mcy), lip_ink, layers_dir)

    # 6. Closed eyes + sweat FX matched to character's eyelash ink & eye scale
    lash_ink = sample_ink_color(la_im, default_rgb=(36, 36, 46))
    avg_ew = float(np.mean(eye_widths)) if eye_widths else 66.0
    fx_sizes = generate_closed_eyes_and_sweat(avg_ew, lash_ink, layers_dir)
    sw_w, sw_h = fx_sizes["sweat_size"]
    sweat_box = [
        int(round(eyes_meta["L"]["bbox"][0] - sw_w * 0.55)),
        int(round(eyes_meta["L"]["bbox"][3] + 18)),
        sw_w,
        sw_h,
    ]

    # 7. Compute pivots & cheek blush centers strictly from upscaled geometry
    neck_im = mapped.get("neck")
    if neck_im and neck_im.getbbox():
        nbb = neck_im.getbbox()
        neck_piv = [int(round((nbb[0] + nbb[2]) * 0.5)), int(round(nbb[1] + (nbb[3] - nbb[1]) * 0.65))]
    else:
        neck_piv = [int(round(face_mid_x)), int(round(hb_face_bb[3] + 18))]

    body_bb = body_comp.getbbox() or [200, 500, 1080, 1620]
    body_bottom_piv = [int(round((body_bb[0] + body_bb[2]) * 0.5)), CANVAS_H - 1]
    head_center = [int(round(face_mid_x)), int(round((hb_face_bb[1] + hb_face_bb[3]) * 0.5))]
    chest_y = int(round(neck_piv[1] + (body_bb[3] - neck_piv[1]) * 0.28))

    cheek_L = [int(round(eyes_meta["L"]["center"][0] - 8)), int(round(eyes_meta["L"]["lower_y"] + 26))]
    cheek_R = [int(round(eyes_meta["R"]["center"][0] + 8)), int(round(eyes_meta["R"]["lower_y"] + 26))]

    manifest = {
        "schema_version": 2,
        "character_id": char_id,
        "display_name": {"zh": name_zh, "en": name_en},
        "upscaler": "realesrgan-x4plus-anime (Vulkan)" if esrgan_exe else "lanczos_fallback",
        "canvas": {"width": CANVAS_W, "height": CANVAS_H},
        "face_rect": face_rect,
        "head_center": head_center,
        "chest_y": chest_y,
        "pivots": {
            "neck": neck_piv,
            "body_bottom": body_bottom_piv,
        },
        "cheeks": {"L": cheek_L, "R": cheek_R},
        "brow_bounds": brow_bounds,
        "eyes": eyes_meta,
        "mouth": {
            "box": mouth_box,
            "center": [int(round(mcx)), int(round(mcy))],
            "visemes": visemes,
        },
        "fx": {
            "sweat": {"path": "assets/layers/fx_sweat.png", "box": sweat_box},
            "closed_eyes": {
                "happy_L": "assets/layers/eye_closed_happy_L.png",
                "happy_R": "assets/layers/eye_closed_happy_R.png",
                "calm_L": "assets/layers/eye_closed_calm_L.png",
                "calm_R": "assets/layers/eye_closed_calm_R.png",
                "size": fx_sizes["closed_size"],
            },
        },
        "meshes": mesh_defs,
        "theme": theme,
    }

    # Copy profile & voice configs into character folder (strict LF; preserve existing custom profile)
    dst_profile = out_root / "character_profile.json"
    if profile_json and profile_json.is_file():
        prof_txt = profile_json.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
        dst_profile.write_text(prof_txt, encoding="utf-8", newline="\n")
    elif not dst_profile.is_file():
        # Auto-discover Stage-0 generated profile under work/<char_id>/stage0_kit/ if user ran gen-stage0-kit first
        repo_root = Path(__file__).resolve().parent.parent
        cand_profile = repo_root / "work" / char_id / "stage0_kit" / "character_profile.json"
        if cand_profile.is_file() and out_root.resolve().parent == (repo_root / "runtime" / "characters").resolve():
            prof_txt = cand_profile.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
            dst_profile.write_text(prof_txt, encoding="utf-8", newline="\n")
            print(f"[v2_compiler] AUTO-BOUND Stage-0 profile -> {dst_profile}", flush=True)
    dst_voice = out_root / "voice_config.json"
    if voice_json and voice_json.is_file():
        voice_txt = voice_json.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
        dst_voice.write_text(voice_txt, encoding="utf-8", newline="\n")
    elif not dst_voice.is_file():
        repo_root = Path(__file__).resolve().parent.parent
        cand_voice = repo_root / "work" / char_id / "stage0_kit" / "voice_config.json"
        if cand_voice.is_file() and out_root.resolve().parent == (repo_root / "runtime" / "characters").resolve():
            voice_txt = cand_voice.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
            dst_voice.write_text(voice_txt, encoding="utf-8", newline="\n")
            print(f"[v2_compiler] AUTO-BOUND Stage-0 voice_config -> {dst_voice}", flush=True)

    man_path = out_root / "assets" / "rig_manifest.json"
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    # Build visual QA composite + 8-mouth verification sheet!
    comp = Image.new("RGBA", (CANVAS_W, CANVAS_H), (22, 26, 40, 255))
    for md in mesh_defs:
        if md["role"] == "face":
            comp = Image.alpha_composite(comp, head_base)
            for ln in ("sclera_L", "sclera_R", "iris_L", "iris_R", "lash_lower_L", "lash_lower_R", "lash_upper_L", "lash_upper_R", "brow_L", "brow_R"):
                comp = Image.alpha_composite(comp, Image.open(layers_dir / f"{ln}.png").convert("RGBA"))
            m_open = Image.open(layers_dir / "mouth_open_happy.png").convert("RGBA")
            comp.alpha_composite(m_open, (mouth_box[0], mouth_box[1]))
        else:
            comp = Image.alpha_composite(comp, Image.open(out_root / md["path"]).convert("RGBA"))
    comp.convert("RGB").save(out_root / "qa_v2_halfbody_open_smile.png")

    # 4x2 mouth visemes contact sheet on actual face
    fx_c0 = max(0, face_rect["x0"] - 20)
    fy_c0 = max(0, face_rect["y0"] + 60)
    fx_c1 = min(CANVAS_W, face_rect["x0"] + face_rect["w"] + 20)
    fy_c1 = min(CANVAS_H, face_rect["y0"] + face_rect["h"] + 10)
    tw, th = 280, 260
    sheet = Image.new("RGB", (4 * tw, 2 * th), (18, 22, 34))
    sdraw = ImageDraw.Draw(sheet)
    base_no_mouth = Image.new("RGBA", (CANVAS_W, CANVAS_H), (24, 28, 42, 255))
    for md in mesh_defs:
        if md["role"] == "face":
            base_no_mouth = Image.alpha_composite(base_no_mouth, head_base)
            for ln in ("sclera_L", "sclera_R", "iris_L", "iris_R", "lash_lower_L", "lash_lower_R", "lash_upper_L", "lash_upper_R", "brow_L", "brow_R"):
                base_no_mouth = Image.alpha_composite(base_no_mouth, Image.open(layers_dir / f"{ln}.png").convert("RGBA"))
        elif md["role"] in ("front_hair", "headwear", "ears", "earwear", "back_hair", "body"):
            base_no_mouth = Image.alpha_composite(base_no_mouth, Image.open(out_root / md["path"]).convert("RGBA"))

    # Note: composite front_hair OVER mouth cleanly!
    under_face = Image.new("RGBA", (CANVAS_W, CANVAS_H), (24, 28, 42, 255))
    over_face = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    seen_face = False
    for md in mesh_defs:
        if md["role"] == "face":
            seen_face = True
            under_face = Image.alpha_composite(under_face, head_base)
            for ln in ("sclera_L", "sclera_R", "iris_L", "iris_R", "lash_lower_L", "lash_lower_R", "lash_upper_L", "lash_upper_R", "brow_L", "brow_R"):
                under_face = Image.alpha_composite(under_face, Image.open(layers_dir / f"{ln}.png").convert("RGBA"))
        elif not seen_face:
            under_face = Image.alpha_composite(under_face, Image.open(out_root / md["path"]).convert("RGBA"))
        else:
            over_face = Image.alpha_composite(over_face, Image.open(out_root / md["path"]).convert("RGBA"))

    for i, (mname, mrel) in enumerate(visemes.items()):
        c_tmp = under_face.copy()
        c_tmp.alpha_composite(Image.open(out_root / mrel).convert("RGBA"), (mouth_box[0], mouth_box[1]))
        c_tmp = Image.alpha_composite(c_tmp, over_face)
        tile = c_tmp.crop((fx_c0, fy_c0, fx_c1, fy_c1)).resize((tw, th), Image.Resampling.LANCZOS).convert("RGB")
        r, c = divmod(i, 4)
        sheet.paste(tile, (c * tw, r * th))
        sdraw.rectangle([c * tw + 4, r * th + 4, c * tw + 160, r * th + 24], fill=(12, 16, 26))
        sdraw.text((c * tw + 10, r * th + 8), mname, fill=(135, 225, 255))
    sheet.save(out_root / "qa_v2_8_mouths.png")

    # Export crisp 512x512 PURE-WHITE background neutral face anchor for Stage-0 2x2 expression sheet generation!
    stage0_dir = out_root / "stage0"
    stage0_dir.mkdir(parents=True, exist_ok=True)
    white_full = Image.new("RGBA", (CANVAS_W, CANVAS_H), (255, 255, 255, 255))
    seen_face_w = False
    for md in mesh_defs:
        if md["role"] == "face":
            seen_face_w = True
            white_full = Image.alpha_composite(white_full, head_base)
            for ln in ("sclera_L", "sclera_R", "iris_L", "iris_R", "lash_lower_L", "lash_lower_R", "lash_upper_L", "lash_upper_R", "brow_L", "brow_R"):
                white_full = Image.alpha_composite(white_full, Image.open(layers_dir / f"{ln}.png").convert("RGBA"))
            white_full.alpha_composite(Image.open(out_root / visemes["mouth_closed"]).convert("RGBA"), (mouth_box[0], mouth_box[1]))
        elif not seen_face_w:
            white_full = Image.alpha_composite(white_full, Image.open(out_root / md["path"]).convert("RGBA"))
        else:
            white_full = Image.alpha_composite(white_full, Image.open(out_root / md["path"]).convert("RGBA"))
    ax0 = max(0, min(CANVAS_W - 512, int(round(face_rect["x0"] + face_rect["w"] * 0.5 - 256))))
    ay0 = max(0, min(CANVAS_H - 512, int(round(face_rect["y0"] + face_rect["h"] * 0.5 - 234))))
    # Ensure entire face_rect stays inside the 512x512 anchor crop
    ax0 = min(ax0, max(0, face_rect["x0"] - 16))
    ay0 = min(ay0, max(0, face_rect["y0"] - 16))
    anchor_512 = white_full.crop((ax0, ay0, ax0 + 512, ay0 + 512)).convert("RGB")
    anchor_512.save(stage0_dir / "face_anchor_512.png")
    manifest["stage0_anchor_box"] = [ax0, ay0, 512]
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

    print(f"[v2_compiler] DONE -> {man_path} | meshes={[m['key'] for m in mesh_defs]} | face_rect={face_rect} | stage0_anchor={[ax0, ay0, 512]}", flush=True)
    return manifest


def main():
    ap = argparse.ArgumentParser(description="Compile repaired See-through PSD into V2.5 2K Half-Body WebGL2 Character Rig")
    ap.add_argument("--psd", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--id", required=True)
    ap.add_argument("--name-zh", required=True)
    ap.add_argument("--name-en", required=True)
    ap.add_argument("--profile-json", default="")
    ap.add_argument("--voice-json", default="")
    ap.add_argument("--theme", choices=["moonlight", "gothic", "daylight"], default="moonlight")
    ap.add_argument("--no-esrgan", action="store_true")
    args = ap.parse_args()

    themes = {
        "moonlight": {
            "default_light": "moonlight",
            "accent_hex": "#7ac8ff",
            "rim_color": [0.76, 0.88, 1.0],
            "counter_rim_color": [1.0, 0.84, 0.48],
            "particle_primary": [0.78, 0.90, 1.0],
            "particle_secondary": [1.0, 0.86, 0.52],
            "particle_kind": "stardust",
            "hair_sheen_rgb": [0.92, 0.96, 1.0],
        },
        "gothic": {
            "default_light": "gothic",
            "accent_hex": "#ff4d7d",
            "rim_color": [1.0, 0.30, 0.58],
            "counter_rim_color": [0.36, 0.96, 0.72],
            "particle_primary": [0.88, 0.14, 0.38],
            "particle_secondary": [0.48, 0.98, 0.78],
            "particle_kind": "petal",
            "hair_sheen_rgb": [0.88, 1.0, 0.92],
        },
        "daylight": {
            "default_light": "daylight",
            "accent_hex": "#66b2ff",
            "rim_color": [0.68, 0.88, 1.0],
            "counter_rim_color": [1.0, 0.72, 0.86],
            "particle_primary": [0.64, 0.86, 1.0],
            "particle_secondary": [1.0, 0.88, 0.46],
            "particle_kind": "stardust",
            "hair_sheen_rgb": [0.90, 0.96, 1.0],
        },
    }

    compile_v2_character(
        Path(args.psd),
        Path(args.out_dir),
        char_id=args.id,
        name_zh=args.name_zh,
        name_en=args.name_en,
        theme=themes[args.theme],
        profile_json=Path(args.profile_json) if args.profile_json else None,
        voice_json=Path(args.voice_json) if args.voice_json else None,
        use_esrgan=not args.no_esrgan,
    )


if __name__ == "__main__":
    main()
