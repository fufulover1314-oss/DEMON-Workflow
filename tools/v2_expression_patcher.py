"""
DEMON-Workflow V2.5 · Stage 0 Authentic Expression Overlay & Transparent Mouth Extractor
--------------------------------------------------------------------------------------
Compiles 1 to 3 Stage-0 2x2 AI-edited expression contact sheets (`batch1_raw.png`,
`batch2_raw.png`, `batch3_raw.png`) anchored to `stage0/face_anchor_512.png` into:
  1. `assets/expressions/expr_upper_<id>.png` (mouth-feathered upper-face RGBA overlays)
  2. `assets/layers/mouth_<name>.png` (clean-skin unmixed transparent anime mouth visemes)
  3. Updated `assets/rig_manifest.json` (`mouth.visemes` pointing to all extracted mouths)
  4. Runtime-ready `expressions_rig.json` (matched `character_id`, real overlay & mouth links!)

Safety & integrity guarantees:
  - Rejects missing sheets (0 batches found), pure-white/blank tiles, near-identical duplicate
    neutral tiles, duplicate tiles within a grid, and failed edge registration (`ncc < 0.65`)
    with non-zero exit code BEFORE touching any target character file!
  - Full transactional staging + backup/rollback commit: if writing ANY target file
    (including the final `expressions_rig.json`) fails (e.g. locked file / PermissionError),
    ALL modified & newly created files are cleanly rolled back so the character is NEVER left
    half-updated!
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage, optimize

LAB_ROOT = Path(__file__).resolve().parent.parent
REALESRGAN_EXE = Path(os.environ.get("REALESRGAN_EXE", str(LAB_ROOT / "tools_bin" / "realesrgan" / "realesrgan-ncnn-vulkan.exe")))
V2_COMPANION = LAB_ROOT / "runtime"

DEFAULT_ANCHOR_X0, DEFAULT_ANCHOR_Y0, ANCHOR_SIZE = 380, 56, 512

# Legacy V2.5 expression metadata blueprint (kept strictly for backward compatibility when no V3 plan
# and no freeform semantic-ID portraits are provided; V3 characters should define their own expressions).
LEGACY_V25_EXPRESSION_META = {
    "c01": {"code": "C01", "label": "淡然本色", "desc": "默认平静神态（实时分眼视线追踪与自然眨眼）", "speechTone": "neutral", "mouth": "mouth_closed", "blinkable": True, "shiver": 0.0, "headTilt": 0.0, "headPitch": 0.0},
    "c02": {"code": "C02", "label": "得意微笑", "desc": "招牌得意/猫嘴表情", "speechTone": "happy", "mouth": "mouth_cat", "blinkable": True, "shiver": 0.0, "headTilt": 0.042, "headPitch": -0.08},
    "c03": {"code": "C03", "label": "委屈泪目", "desc": "泪眼汪汪委屈撇嘴", "speechTone": "soft", "mouth": "mouth_pout", "blinkable": True, "shiver": 0.18, "headTilt": -0.038, "headPitch": 0.14},
    "c04": {"code": "C04", "label": "夸张大哭", "desc": "紧闭 >< 委屈大哭", "speechTone": "cry", "mouth": "mouth_open_cry", "blinkable": False, "shiver": 0.85, "headTilt": -0.045, "headPitch": 0.10},
    "c05": {"code": "C05", "label": "呆滞发懵", "desc": "呆滞/豆豆眼放空", "speechTone": "neutral", "mouth": "mouth_closed", "blinkable": False, "shiver": 0.0, "headTilt": 0.022, "headPitch": 0.02},
    "c06": {"code": "C06", "label": "惊恐石化", "desc": "瞳孔收缩/额头压迫暗影", "speechTone": "flustered", "mouth": "mouth_dread", "blinkable": False, "shiver": 0.72, "headTilt": -0.020, "headPitch": -0.10},
    "c07": {"code": "C07", "label": "惊讶微张", "desc": "睁大眼睛小O嘴惊讶", "speechTone": "soft", "mouth": "mouth_small_o", "blinkable": True, "shiver": 0.0, "headTilt": 0.028, "headPitch": -0.10},
    "c08": {"code": "C08", "label": "闪亮兴奋", "desc": "眼含星光兴奋欣喜", "speechTone": "happy", "mouth": "mouth_open_soft", "blinkable": True, "shiver": 0.0, "headTilt": 0.045, "headPitch": -0.12},
    "c09": {"code": "C09", "label": "开心大笑", "desc": "弯月笑眼 ◠ ◠ 开心大笑", "speechTone": "happy", "mouth": "mouth_open_happy", "blinkable": False, "shiver": 0.0, "headTilt": 0.050, "headPitch": -0.06},
    "c10": {"code": "C10", "label": "无语盯视", "desc": "平顶死鱼眼无语盯视", "speechTone": "neutral", "mouth": "mouth_closed", "blinkable": True, "shiver": 0.0, "headTilt": -0.020, "headPitch": 0.05},
    "c11": {"code": "C11", "label": "别扭鼓腮", "desc": "微蹙眉侧瞥别扭鼓腮", "speechTone": "angry", "mouth": "mouth_sulk", "blinkable": True, "shiver": 0.0, "headTilt": -0.042, "headPitch": 0.08},
    "c12": {"code": "C12", "label": "俏皮眨眼", "desc": "单眼俏皮 Wink 微笑", "speechTone": "happy", "mouth": "mouth_smile", "blinkable": False, "shiver": 0.0, "headTilt": 0.056, "headPitch": -0.07},
    "c13": {"code": "C13", "label": "犯困嗜睡", "desc": "睡眼惺忪半梦半醒", "speechTone": "soft", "mouth": "mouth_parted", "blinkable": True, "shiver": 0.0, "headTilt": 0.048, "headPitch": 0.16},
    "c14": {"code": "C14", "label": "闭眼享受", "desc": "揉头/放松闭眼惬意享受", "speechTone": "soft", "mouth": "mouth_parted", "blinkable": False, "shiver": 0.0, "headTilt": 0.046, "headPitch": 0.10},
    "c15": {"code": "C15", "label": "温柔微笑", "desc": "克制真挚的温柔浅笑", "speechTone": "soft", "mouth": "mouth_smile", "blinkable": True, "shiver": 0.0, "headTilt": 0.036, "headPitch": -0.04},
    "c16": {"code": "C16", "label": "冷酷认真", "desc": "额顶暗影冷冽认真模式", "speechTone": "neutral", "mouth": "mouth_closed", "blinkable": True, "shiver": 0.0, "headTilt": -0.015, "headPitch": -0.14},
}
# Deprecated alias kept for V2.5 callers/tests
EXPRESSION_META = LEGACY_V25_EXPRESSION_META
LEGACY_C_IDS = frozenset(LEGACY_V25_EXPRESSION_META.keys()) | {f"f{i:02d}" for i in range(1, 17)}
RESERVED_STAGE0_STEM_RE = re.compile(
    r"^(face_anchor_512.*|batch\d+(_raw)?|qa_.*|preview.*|compare.*|orig.*|ref.*|sheet_.*|contact_.*)$",
    re.IGNORECASE,
)


class PatchValidationError(RuntimeError):
    """Raised when Stage-0 input sheets are missing, blank, unaligned, or identical to neutral."""


def run_realesrgan_clean(src: Path, dst: Path) -> Path:
    if not REALESRGAN_EXE.is_file():
        Image.open(src).convert("RGB").save(dst)
        return dst
    tmp_4x = dst.with_name(dst.stem + "_4x.png")
    cmd = [
        str(REALESRGAN_EXE),
        "-i", str(src),
        "-o", str(tmp_4x),
        "-n", "realesrgan-x4plus-anime",
        "-s", "4",
        "-f", "png",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REALESRGAN_EXE.parent))
    if res.returncode != 0 or not tmp_4x.is_file():
        Image.open(src).convert("RGB").save(dst)
        return dst
    im4 = Image.open(tmp_4x).convert("RGB")
    im2 = im4.resize((2048, 2048), Image.Resampling.LANCZOS)
    im2.save(dst)
    try:
        tmp_4x.unlink()
    except OSError:
        pass
    return dst


def compute_edge_map(rgb: np.ndarray) -> np.ndarray:
    gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    gx = ndimage.sobel(gray, axis=1)
    gy = ndimage.sobel(gray, axis=0)
    mag = np.hypot(gx, gy)
    mag = ndimage.gaussian_filter(mag, sigma=1.1)
    std = float(mag.std())
    if std < 1e-4:
        return np.zeros_like(mag)
    return mag / std


def build_invariant_mask(h: int = 512, w: int = 512) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    mask = np.ones((h, w), dtype=np.float32)
    mask[:16, :] = 0.0
    mask[-14:, :] = 0.0
    mask[:, :20] = 0.0
    mask[:, -20:] = 0.0
    # Ignore bottom corners so platform AI watermarks (e.g. Doubao / Jimeng / Gemini corner marks) never skew alignment!
    mask[(yy >= int(h * 0.84)) & (xx >= int(w * 0.66))] = 0.0
    mask[(yy >= int(h * 0.84)) & (xx <= int(w * 0.34))] = 0.0
    inner = (xx >= 132) & (xx <= 380) & (yy >= 130) & (yy <= 382)
    mask[inner] = 0.0
    jaw_neck = (xx >= 110) & (xx <= 402) & (yy >= 375) & (yy <= 496)
    mask[jaw_neck] = 2.5
    # Re-zero bottom corners after jaw_neck boost
    mask[(yy >= int(h * 0.84)) & (xx >= int(w * 0.66))] = 0.0
    mask[(yy >= int(h * 0.84)) & (xx <= int(w * 0.34))] = 0.0
    return mask


def warp_rgb(arr: np.ndarray, dx: float, dy: float, scale: float) -> np.ndarray:
    h, w = arr.shape[:2]
    cx, cy = w * 0.5, h * 0.5
    inv_s = 1.0 / max(0.5, scale)
    a = inv_s
    c = cx - cx * inv_s - dx * inv_s
    e = inv_s
    f = cy - cy * inv_s - dy * inv_s
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    warped = im.transform((w, h), Image.Transform.AFFINE, (a, 0.0, c, 0.0, e, f), resample=Image.Resampling.BICUBIC)
    return np.array(warped, dtype=np.float32)


def validate_raw_tile(tile_rgb: np.ndarray, label: str) -> None:
    """Reject blank, pure-white, pure-solid, or degenerate tiles before alignment."""
    if tile_rgb.ndim != 3 or tile_rgb.shape[0] < 128 or tile_rgb.shape[1] < 128:
        raise PatchValidationError(f"Tile '{label}' is too small ({tile_rgb.shape}); expected >= 128x128.")
    f = tile_rgb.astype(np.float32)
    if float(f.std()) < 4.5:
        raise PatchValidationError(f"Tile '{label}' appears flat/blank (RGB std={float(f.std()):.2f} < 4.5).")
    near_white_ratio = float(((f[:, :, 0] > 248) & (f[:, :, 1] > 248) & (f[:, :, 2] > 248)).mean())
    if near_white_ratio > 0.985:
        raise PatchValidationError(f"Tile '{label}' is virtually pure white ({near_white_ratio:.3%}).")


def align_tile_to_anchor(tile_rgb: np.ndarray, anchor_rgb: np.ndarray) -> tuple[np.ndarray, dict]:
    if tile_rgb.shape[0] != 512 or tile_rgb.shape[1] != 512:
        tile_512 = np.array(
            Image.fromarray(tile_rgb.astype(np.uint8)).resize((512, 512), Image.Resampling.LANCZOS),
            dtype=np.float32,
        )
    else:
        tile_512 = tile_rgb.astype(np.float32)

    ref_edge = compute_edge_map(anchor_rgb)
    mov_edge = compute_edge_map(tile_512)
    if float(mov_edge.max()) < 1e-3:
        raise PatchValidationError("Tile has zero edge detail; cannot align to anchor.")

    mask = build_invariant_mask(512, 512)
    ref_s = ref_edge[::2, ::2]
    mov_s = mov_edge[::2, ::2]
    msk_s = mask[::2, ::2]
    best_score = -1e9
    best_p = (0.0, 0.0, 1.0)
    cx_s, cy_s = 128.0, 128.0
    yy_s, xx_s = np.mgrid[0:256, 0:256].astype(np.float32)

    # Wide coarse search handles 15-40px AI-generated vertical/scale shifts automatically without manual pre-alignment!
    for sc in (0.86, 0.90, 0.94, 0.98, 1.00, 1.02, 1.06, 1.10, 1.14):
        inv_s = 1.0 / sc
        for dy_c in range(-20, 21, 4):
            for dx_c in range(-20, 21, 4):
                sx = (xx_s - cx_s) * inv_s + cx_s - dx_c * inv_s
                sy = (yy_s - cy_s) * inv_s + cy_s - dy_c * inv_s
                sampled = ndimage.map_coordinates(mov_s, [sy, sx], order=1, mode="nearest")
                score = float(np.sum(ref_s * sampled * msk_s))
                if score > best_score:
                    best_score = score
                    best_p = (dx_c * 2.0, dy_c * 2.0, sc)

    yy, xx = np.mgrid[0:512, 0:512].astype(np.float32)
    cx, cy = 256.0, 256.0
    valid = mask > 0.1
    vx, vy, vr, vm = xx[valid], yy[valid], ref_edge[valid], mask[valid]

    def loss(params):
        dx, dy, sc = float(params[0]), float(params[1]), float(params[2])
        if abs(dx) > 56 or abs(dy) > 56 or sc < 0.80 or sc > 1.22:
            return 1e6
        inv_s = 1.0 / sc
        sx = (vx - cx) * inv_s + cx - dx * inv_s
        sy = (vy - cy) * inv_s + cy - dy * inv_s
        sampled = ndimage.map_coordinates(mov_edge, [sy, sx], order=1, mode="nearest")
        denom = np.sqrt(float(np.sum(vr * vr * vm)) * float(np.sum(sampled * sampled * vm)) + 1e-8)
        return -float(np.sum(vr * sampled * vm)) / denom

    res = optimize.minimize(
        loss,
        x0=np.array(best_p, dtype=np.float64),
        method="Powell",
        options={"xtol": 0.08, "ftol": 1e-4, "maxiter": 120},
    )
    dx, dy, sc = float(res.x[0]), float(res.x[1]), float(res.x[2])
    ncc_final = -float(res.fun)

    if tile_rgb.shape[0] == 1024 and tile_rgb.shape[1] == 1024:
        hi = warp_rgb(tile_rgb.astype(np.float32), dx * 2.0, dy * 2.0, sc)
        aligned_512 = np.array(
            Image.fromarray(np.clip(hi, 0, 255).astype(np.uint8)).resize((512, 512), Image.Resampling.LANCZOS),
            dtype=np.float32,
        )
    else:
        aligned_512 = warp_rgb(tile_512, dx, dy, sc)

    return aligned_512, {"dx": round(dx, 2), "dy": round(dy, 2), "scale": round(sc, 4), "ncc": round(ncc_final, 4)}


def validate_expression_variation(
    aligned_face: np.ndarray,
    anchor_face: np.ndarray,
    head_alpha: np.ndarray,
    label: str,
    ncc: float,
    min_ncc: float = 0.65,
) -> float:
    """Verify alignment succeeded AND tile actually alters the facial expression relative to neutral anchor."""
    if ncc < min_ncc:
        raise PatchValidationError(f"Tile '{label}' failed anchor alignment (NCC={ncc:.4f} < {min_ncc}).")
    inner_mask = head_alpha > 200
    if inner_mask.sum() < 100:
        raise PatchValidationError(f"Character head_base alpha mask too small for '{label}'.")
    diff = np.abs(aligned_face[inner_mask] - anchor_face[inner_mask]).mean(axis=1)
    changed_ratio = float((diff > 10.0).mean())
    mean_diff = float(diff.mean())
    if changed_ratio < 0.008 and mean_diff < 1.2:
        raise PatchValidationError(
            f"Tile '{label}' is indistinguishable from the neutral anchor (changed_ratio={changed_ratio:.4f}, mean_diff={mean_diff:.2f}); "
            "refusing to accept unmodified neutral duplicate."
        )
    return mean_diff


def calibrate_skin_rgb(tile_face: np.ndarray, head_face_rgb: np.ndarray, head_alpha: np.ndarray) -> np.ndarray:
    fh, fw = head_alpha.shape
    yy, xx = np.mgrid[0:fh, 0:fw]
    sample_zone = (
        (head_alpha > 245)
        & (
            ((xx >= int(fw * 0.36)) & (xx <= int(fw * 0.64)) & (yy >= int(fh * 0.82)) & (yy <= int(fh * 0.90)))
            | ((xx >= int(fw * 0.24)) & (xx <= int(fw * 0.35)) & (yy >= int(fh * 0.72)) & (yy <= int(fh * 0.83)))
            | ((xx >= int(fw * 0.65)) & (xx <= int(fw * 0.76)) & (yy >= int(fh * 0.72)) & (yy <= int(fh * 0.83)))
        )
    )
    lum_t = 0.299 * tile_face[:, :, 0] + 0.587 * tile_face[:, :, 1] + 0.114 * tile_face[:, :, 2]
    lum_h = 0.299 * head_face_rgb[:, :, 0] + 0.587 * head_face_rgb[:, :, 1] + 0.114 * head_face_rgb[:, :, 2]
    valid = sample_zone & (lum_t > 210) & (lum_h > 210) & (np.abs(lum_t - lum_h) < 28)
    if valid.sum() < 30:
        return tile_face.copy()
    delta = np.median(head_face_rgb[valid], axis=0) - np.median(tile_face[valid], axis=0)
    delta = np.clip(delta, -14.0, 14.0)
    return np.clip(tile_face + delta[None, None, :], 0.0, 255.0)


def extract_upper_expression_rgba(
    tile_face: np.ndarray,
    head_alpha: np.ndarray,
    manifest: dict,
    mouth_rx: float = 48.0,
    mouth_ry: float = 34.0,
    mouth_cy_bias: float = 4.0,
) -> np.ndarray:
    fr = manifest["face_rect"]
    fh, fw = fr["h"], fr["w"]
    yy, xx = np.mgrid[0:fh, 0:fw].astype(np.float32)

    skin_bin = head_alpha > 240
    eroded_top = ndimage.binary_erosion(skin_bin, iterations=4)
    eroded_jaw = ndimage.binary_erosion(skin_bin, iterations=10)
    jaw_y = fh * 0.69
    base_mask = np.where(yy > jaw_y, eroded_jaw, eroded_top).astype(np.float32)
    chin_fade = 1.0 - np.clip((yy - fh * 0.85) / 18.0, 0.0, 1.0)
    mask = ndimage.gaussian_filter(base_mask * chin_fade, sigma=3.2) * (head_alpha.astype(np.float32) / 255.0)

    mx0, my0, mw, mh = manifest["mouth"]["box"]
    mcx = (mx0 + mw * 0.5) - fr["x0"]
    mcy = (my0 + mh * 0.44) - fr["y0"] + mouth_cy_bias
    dist = np.sqrt(((xx - mcx) / mouth_rx) ** 2 + ((yy - mcy) / mouth_ry) ** 2)
    mouth_keep = np.clip((dist - 0.80) / 0.35, 0.0, 1.0)
    mouth_keep = mouth_keep * mouth_keep * (3.0 - 2.0 * mouth_keep)
    mask = mask * mouth_keep

    rgba = np.zeros((fh, fw, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(np.round(tile_face), 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(np.round(mask * 255.0), 0, 255).astype(np.uint8)
    return rgba


def extract_transparent_mouth_from_tile(
    tile_face: np.ndarray,
    head_face_rgb: np.ndarray,
    manifest: dict,
    name: str,
    wide_cry: bool = False,
) -> np.ndarray:
    fr = manifest["face_rect"]
    mx0, my0, mw, mh = manifest["mouth"]["box"]
    lx0 = mx0 - fr["x0"]
    ly0 = my0 - fr["y0"]
    rgb = tile_face[ly0 : ly0 + mh, lx0 : lx0 + mw].copy()
    skin = head_face_rgb[ly0 : ly0 + mh, lx0 : lx0 + mw].copy()
    skin_smooth = np.stack([ndimage.gaussian_filter(skin[:, :, c], sigma=0.7) for c in range(3)], axis=2)

    diff_vec = rgb - skin_smooth
    diff_max = np.abs(diff_vec).max(axis=2)
    diff_l2 = np.linalg.norm(diff_vec, axis=2)

    h, w = mh, mw
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = w * 0.50, h * 0.45

    core_thresh = 13.0 if name not in ("mouth_closed", "mouth_pout", "mouth_dread") else 10.0
    core = diff_max > core_thresh

    rx_g = w * (0.49 if wide_cry else 0.38)
    ry_g = h * (0.48 if wide_cry else 0.37)
    guard = (((xx - cx) / rx_g) ** 2 + ((yy - cy) / ry_g) ** 2) <= 1.0
    core = core & guard

    labeled, n_comp = ndimage.label(ndimage.binary_dilation(core, iterations=2))
    keep = np.zeros_like(core, dtype=bool)
    for cid in range(1, n_comp + 1):
        comp = labeled == cid
        if comp.sum() < 8:
            continue
        cy_c = float(yy[comp].mean())
        cx_c = float(xx[comp].mean())
        if abs(cx_c - cx) < w * (0.42 if wide_cry else 0.28) and abs(cy_c - cy) < h * (0.42 if wide_cry else 0.30):
            keep |= comp

    closed_ring = ndimage.binary_closing(keep, iterations=2)
    filled = ndimage.binary_fill_holes(closed_ring)
    roi_guard = ndimage.binary_dilation(filled, iterations=3) & guard

    edge_alpha = np.clip((diff_l2 - 5.0) / 25.0, 0.0, 1.0)
    solid_inner = ndimage.binary_erosion(filled, iterations=1)
    alpha = np.where(solid_inner, 1.0, edge_alpha)
    alpha = np.where(roi_guard, alpha, 0.0)

    out_rgb = rgb.copy()
    semi = (alpha > 0.03) & (alpha < 0.97)
    for c in range(3):
        unmixed = (rgb[:, :, c] - (1.0 - alpha) * skin_smooth[:, :, c]) / np.maximum(alpha, 0.12)
        out_rgb[:, :, c] = np.where(semi, np.clip(unmixed, 0.0, 255.0), out_rgb[:, :, c])
    out_rgb[alpha < 0.015] = 0.0

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(np.round(out_rgb), 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8)
    return rgba


SUPPORTED_IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp")

LEGACY_V25_SLOT_SPECS = {
    "c02": ("mouth_cat", {"wide_cry": False}),
    "c03": ("mouth_pout", {"wide_cry": False}),
    "c04": ("mouth_open_cry", {"wide_cry": True, "mouth_rx": 58.0, "mouth_ry": 44.0}),
    "c05": (None, {"wide_cry": False}),
    "c06": ("mouth_dread", {"wide_cry": False}),
    "c07": ("mouth_small_o", {"wide_cry": False}),
    "c08": ("mouth_open_soft", {"wide_cry": False}),
    "c09": ("mouth_open_happy", {"wide_cry": False}),
    "c10": (None, {"wide_cry": False}),
    "c11": ("mouth_sulk", {"wide_cry": False, "mouth_rx": 40.0, "mouth_ry": 28.0}),
    "c12": ("mouth_smile", {"wide_cry": False}),
    "c13": ("mouth_parted", {"wide_cry": False}),
}
# Deprecated alias kept for V2.5 callers/tests
SLOT_SPECS = LEGACY_V25_SLOT_SPECS


def find_image_by_stems(folder: Path, stems: tuple[str, ...]) -> Path | None:
    for stem in stems:
        for ext in SUPPORTED_IMG_EXTS:
            cand = folder / f"{stem}{ext}"
            if cand.is_file():
                return cand
    return None


def split_grid(img_rgb: np.ndarray, cols: int = 2, rows: int = 2) -> list[np.ndarray]:
    """Split an arbitrary `cols x rows` contact sheet in row-major order, trimming thin interior divider seams."""
    c_n = max(1, int(cols))
    r_n = max(1, int(rows))
    h, w = img_rgb.shape[:2]
    if c_n == 1 and r_n == 1:
        return [img_rgb]
    y_edges = [int(round(r * h / r_n)) for r in range(r_n + 1)]
    x_edges = [int(round(c * w / c_n)) for c in range(c_n + 1)]
    cell_h = h / r_n
    cell_w = w / c_n

    # Detect thin uniform horizontal/vertical divider seams at each interior split line
    y_pad = [0] * (r_n + 1)
    for r in range(1, r_n):
        ym = y_edges[r]
        band = img_rgb[max(0, ym - 4) : min(h, ym + 4), :, :].astype(np.float32)
        if band.size > 0 and float(band.std()) < 18.0:
            y_pad[r] = max(2, int(round(cell_h * 0.016)))

    x_pad = [0] * (c_n + 1)
    for c in range(1, c_n):
        xm = x_edges[c]
        band = img_rgb[:, max(0, xm - 4) : min(w, xm + 4), :].astype(np.float32)
        if band.size > 0 and float(band.std()) < 18.0:
            x_pad[c] = max(2, int(round(cell_w * 0.016)))

    tiles: list[np.ndarray] = []
    for r in range(r_n):
        y0 = y_edges[r] + y_pad[r]
        y1 = max(y0 + 1, y_edges[r + 1] - y_pad[r + 1])
        for c in range(c_n):
            x0 = x_edges[c] + x_pad[c]
            x1 = max(x0 + 1, x_edges[c + 1] - x_pad[c + 1])
            tiles.append(img_rgb[y0:y1, x0:x1])
    return tiles


def split_2x2(img_rgb: np.ndarray) -> list[np.ndarray]:
    """Split a 2x2 grid into [TL, TR, BL, BR] and strip thin interior divider seams if present."""
    return split_grid(img_rgb, 2, 2)


def _slugify_freeform_stem(stem: str) -> str:
    s = stem.strip().lower()
    if s.endswith("_raw") and len(s) > 4:
        s = s[:-4]
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    if not s:
        return ""
    if s[0].isdigit():
        s = "expr_" + s
    return s[:48]


def _parse_grid_pair(raw: object, default: tuple[int, int] = (2, 2)) -> tuple[int, int]:
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            c, r = int(raw[0]), int(raw[1])
            if 1 <= c <= 6 and 1 <= r <= 6:
                return (c, r)
        except (TypeError, ValueError):
            pass
    if isinstance(raw, str):
        s = raw.strip().lower().replace("×", "x")
        if s in ("single", "none", "1"):
            return (1, 1)
        m = re.fullmatch(r"(\d+)\s*x\s*(\d+)", s)
        if m:
            c, r = int(m.group(1)), int(m.group(2))
            if 1 <= c <= 6 and 1 <= r <= 6:
                return (c, r)
    return default


def build_freeform_expressions_rig_json(
    char_id: str,
    manifest: dict,
    compiled_overlays: dict[str, str],
    available_mouths: set[str],
    auto_mouths: dict[str, str],
) -> dict:
    """Build schema v3 `expressions_rig.json` directly from arbitrary-named single PNG portraits (no plan needed)."""
    disp_zh = manifest.get("display_name", {}).get("zh", char_id)

    def _base_rig_fields() -> dict:
        return {
            "browLY": 0, "browRY": 0, "browLRot": 0, "browRRot": 0,
            "browLCurve": 0, "browRCurve": 0, "eyeSquint": 0, "happyEye": 0,
            "closedHappy": 0, "closedCalm": 0, "irisScale": 1.0, "eyeSparkle": 0.15,
            "blush": 0, "blushLines": 0, "tears": 0, "sweat": 0,
            "gazeAvertX": 0, "gazeAvertY": 0, "headTilt": 0.0, "headPitch": 0.0,
        }

    presets: dict[str, dict] = {
        "default_neutral": {
            "code": "B01",
            "label": "默认常态",
            "category": "base",
            "desc": "默认平静神态（实时分眼视线追踪与自然眨眼）",
            "semantic_tags": ["neutral", "daily"],
            "speechTone": "neutral",
            "mouth": "mouth_closed" if "mouth_closed" in available_mouths else next(iter(sorted(available_mouths)), "mouth_closed"),
            "overlay": None,
            "render_mode": "base_live",
            "blinkable": True,
            "shiver": 0.0,
            **_base_rig_fields(),
        }
    }
    for idx, (ekey, rel) in enumerate(sorted(compiled_overlays.items()), start=1):
        m_id = auto_mouths.get(ekey) or "mouth_closed"
        if m_id not in available_mouths:
            m_id = "mouth_closed"
        label = ekey.replace("_", " ").strip().title()[:12] or ekey
        low = ekey.lower()
        tone = "neutral"
        if any(k in low for k in ("cry", "sob", "tear")):
            tone = "cry"
        elif any(k in low for k in ("happy", "smile", "grin", "laugh", "joy", "warm")):
            tone = "happy"
        elif any(k in low for k in ("angry", "mad", "annoy", "pout", "sulk", "glare", "cold")):
            tone = "angry"
        elif any(k in low for k in ("shy", "soft", "sad", "sleep", "tired", "bliss", "cozy", "gentle")):
            tone = "soft"
        blinkable = not any(k in low for k in ("closed", "wink", "laugh", "cry", "sleep", "bliss", "cozy"))
        presets[ekey] = {
            "code": f"X{idx:02d}",
            "label": label,
            "category": "custom",
            "desc": f"自由命名原画表情：{ekey}",
            "semantic_tags": [t for t in low.split("_") if t],
            "speechTone": tone,
            "mouth": m_id,
            "overlay": rel,
            "render_mode": "overlay",
            "blinkable": blinkable,
            "shiver": 0.0,
            **{**_base_rig_fields(), "eyeSparkle": 0.0},
        }

    headrub_key = next((k for k in presets if k != "default_neutral" and any(w in k for w in ("headrub", "cozy", "bliss", "closed", "warm", "gentle", "smile"))), "default_neutral")
    poke_key = next((k for k in presets if k != "default_neutral" and any(w in k for w in ("poke", "pout", "annoy", "angry", "cold", "stare", "glare", "surprise"))), "default_neutral")
    mouth_ui = [{"id": mid, "label": mid.replace("mouth_", "")} for mid in sorted(available_mouths)]

    return {
        "schema_version": 3,
        "character_id": char_id,
        "asset_mode": "freeform_overlays",
        "default_preset": "default_neutral",
        "headrub_preset": headrub_key,
        "poke_preset": poke_key,
        "ui_title": f"{len(presets)} 套「{disp_zh}」自由命名原画表情",
        "mouth_ui": mouth_ui,
        "presets": presets,
    }


def build_expressions_rig_json(char_id: str, manifest: dict, compiled_overlays: dict[str, str], available_mouths: set[str]) -> dict:
    """Build complete runtime-ready `expressions_rig.json` referencing ONLY verified generated overlays & mouths."""
    disp_zh = manifest.get("display_name", {}).get("zh", char_id)
    presets: dict[str, dict] = {}

    def make_preset(key: str, overlay_rel: str | None) -> dict:
        m = EXPRESSION_META[key]
        mouth_id = m["mouth"] if m["mouth"] in available_mouths else "mouth_closed"
        return {
            "code": m["code"],
            "label": m["label"],
            "desc": m["desc"],
            "speechTone": m["speechTone"],
            "mouth": mouth_id,
            "overlay": overlay_rel,
            "blinkable": m["blinkable"],
            "shiver": m["shiver"],
            "browLY": -2.0 if key == "c15" else 0,
            "browRY": -2.0 if key == "c15" else 0,
            "browLRot": -0.05 if key == "c15" else 0,
            "browRRot": 0.05 if key == "c15" else 0,
            "browLCurve": 2.0 if key == "c15" else 0,
            "browRCurve": 2.0 if key == "c15" else 0,
            "eyeSquint": 0.04 if key == "c15" else 0,
            "happyEye": 0.14 if key == "c15" else 0,
            "closedHappy": 0,
            "closedCalm": 0,
            "irisScale": 1.03 if key == "c15" else 1.0,
            "eyeSparkle": 0.42 if key == "c15" else (0.18 if key == "c01" else 0),
            "blush": 0.16 if key == "c15" else 0,
            "blushLines": 0,
            "tears": 0,
            "sweat": 0,
            "gazeAvertX": 0,
            "gazeAvertY": 0,
            "headTilt": m["headTilt"],
            "headPitch": m["headPitch"],
        }

    # Always include C01 live split-eye neutral base
    presets["c01"] = make_preset("c01", None)
    for k in sorted(compiled_overlays.keys()):
        presets[k] = make_preset(k, compiled_overlays[k])
    if "c12" in compiled_overlays and "mouth_smile" in available_mouths:
        presets["c15"] = make_preset("c15", None)

    headrub_key = "c14" if "c14" in presets else ("c09" if "c09" in presets else ("c02" if "c02" in presets else "c01"))

    mouth_labels = [
        ("mouth_closed", "淡然闭嘴"), ("mouth_cat", "得意猫嘴"), ("mouth_smile", "温柔浅笑"),
        ("mouth_pout", "委屈撇嘴"), ("mouth_sulk", "别扭鼓腮"), ("mouth_dread", "惊恐抖嘴"),
        ("mouth_parted", "轻叹微张"), ("mouth_small_o", "惊讶小O"), ("mouth_open_soft", "自然说话"),
        ("mouth_open_happy", "开心大笑"), ("mouth_open_cry", "大哭张口"),
    ]
    mouth_ui = [{"id": mid, "label": lbl} for mid, lbl in mouth_labels if mid in available_mouths]

    return {
        "schema_version": 2,
        "character_id": char_id,
        "default_preset": "c01",
        "headrub_preset": headrub_key,
        "ui_title": f"{len(presets)} 套「{disp_zh}」Stage 0 原画专属表情（零 Emoji）",
        "mouth_ui": mouth_ui,
        "presets": presets,
    }


def atomic_commit_staged_files(char_dir: Path, staged_files: dict[str, bytes]) -> None:
    """
    Commit all staged relative file payloads into `char_dir` with FULL rollback on ANY error
    (including Windows file-lock PermissionError when writing the final `expressions_rig.json`!).
    """
    with tempfile.TemporaryDirectory(prefix="demon_expr_rollback_") as rb_td:
        backup_root = Path(rb_td)
        applied: list[tuple[Path, Path | None]] = []
        try:
            # Write non-JSON assets first and `expressions_rig.json` last to maximize transactional clarity
            ordered_rels = sorted(staged_files.keys(), key=lambda r: (r == "expressions_rig.json", r))
            for rel in ordered_rels:
                target = (char_dir / rel).resolve()
                if not target.is_relative_to(char_dir.resolve()):
                    raise ValueError(f"Unsafe target path outside character dir: {rel}")
                target.parent.mkdir(parents=True, exist_ok=True)
                backup_path: Path | None = None
                if target.exists():
                    backup_path = backup_root / rel
                    backup_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, backup_path)
                # Write directly via open("wb") so Windows mandatory file locks fail cleanly and trigger rollback
                with target.open("wb") as fh:
                    fh.write(staged_files[rel])
                applied.append((target, backup_path))
        except Exception:
            for target, backup_path in reversed(applied):
                try:
                    if backup_path is not None and backup_path.is_file():
                        with target.open("wb") as fh:
                            fh.write(backup_path.read_bytes())
                    elif target.exists():
                        target.unlink()
                except Exception:
                    pass
            raise


def _load_expression_plan(plan_path: Path | None, stage0_dir: Path, char_id: str) -> tuple[dict | None, Path | None]:
    """Load an explicit or auto-discovered V3 `expression_plan.json` (returns `(None, None)` for legacy V2.5 mode)."""
    cands: list[Path] = []
    if plan_path is not None:
        if not plan_path.is_file():
            raise PatchValidationError(f"Specified expression plan not found: {plan_path}")
        cands.append(plan_path)
    else:
        for rel in (
            stage0_dir / "expression_plan.json",
            stage0_dir.parent / "stage0_kit" / "expression_plan.json",
            LAB_ROOT / "work" / char_id / "stage0_kit" / "expression_plan.json",
        ):
            if rel.is_file():
                cands.append(rel)
    if not cands:
        return None, None
    p = cands[0]
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        raise PatchValidationError(f"Invalid expression_plan.json '{p}': {e}") from e
    if not isinstance(obj, dict) or not isinstance(obj.get("expressions"), list) or not obj["expressions"]:
        raise PatchValidationError(f"expression_plan.json '{p}' must contain a non-empty 'expressions' list.")
    return obj, p


def _slot_specs_from_plan(plan: dict) -> tuple[dict[str, tuple[str | None, dict]], list[tuple[tuple[str, ...], list[str], tuple[int, int]]]]:
    """Build dynamic slot extraction specs and arbitrary-grid batch definitions from a V3 `expression_plan.json`."""
    default_grid = _parse_grid_pair(plan.get("grid"), (2, 2))
    slot_specs: dict[str, tuple[str | None, dict]] = {}
    overlay_order: list[str] = []
    for it in plan.get("expressions") or []:
        eid = str(it.get("id", "")).strip()
        if not eid or it.get("mode") == "base_live":
            continue
        ms = it.get("mouth") if isinstance(it.get("mouth"), dict) else {}
        extract_m = bool(ms.get("extract_mouth", False))
        m_id = str(ms.get("mouth_id") or "").strip() if extract_m else None
        if m_id == "mouth_closed":
            m_id = None
        opts = {
            "wide_cry": bool(ms.get("wide_mouth", False)),
            "mouth_rx": float(ms.get("mouth_rx", 48.0)),
            "mouth_ry": float(ms.get("mouth_ry", 34.0)),
        }
        slot_specs[eid] = (m_id, opts)
        if it.get("mode", "overlay") == "overlay":
            overlay_order.append(eid)

    batch_defs: list[tuple[tuple[str, ...], list[str], tuple[int, int]]] = []
    has_explicit_batches = isinstance(plan.get("batches"), list)
    raw_batches = plan.get("batches") if has_explicit_batches else []
    for idx, b in enumerate(raw_batches, start=1):
        if not isinstance(b, dict):
            continue
        b_grid = _parse_grid_pair(b.get("grid"), default_grid)
        cap = max(1, b_grid[0] * b_grid[1])
        bname = str(b.get("name") or f"batch{idx}_raw").strip()
        short = bname[:-4] if bname.endswith("_raw") else bname
        slots = [str(s).strip() for s in (b.get("slots") or []) if str(s).strip() in slot_specs][:cap]
        if slots:
            stems = (bname, short) if short != bname else (bname,)
            batch_defs.append((stems, slots, b_grid))
    per_batch = default_grid[0] * default_grid[1]
    if not batch_defs and overlay_order and per_batch > 1 and not (has_explicit_batches and default_grid == (1, 1)):
        for i in range(0, len(overlay_order), per_batch):
            idx = i // per_batch + 1
            batch_defs.append(((f"batch{idx}_raw", f"batch{idx}"), overlay_order[i : i + per_batch], default_grid))
    return slot_specs, batch_defs


def compile_plan_procedural(
    char_id: str,
    plan_path: Path,
    *,
    char_dir: Path | None = None,
) -> dict:
    """
    Compile a V3 `expression_plan.json` directly into a procedural `expressions_rig.json`
    (honestly tagged `asset_mode: "procedural_plan"`) when Stage-0 overlay art has not been
    generated yet, enabling immediate runtime linkage & multi-expression choreography testing.
    """
    tools_dir = Path(__file__).resolve().parent
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))
    from persona_architect import compile_expression_plan_to_rig

    if not plan_path.is_file():
        raise PatchValidationError(f"expression_plan.json not found: {plan_path}")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    cdir = char_dir.resolve() if char_dir is not None else (V2_COMPANION / "characters" / char_id).resolve()
    cdir.mkdir(parents=True, exist_ok=True)
    man_path = cdir / "assets" / "rig_manifest.json"
    avail_mouths = None
    if man_path.is_file():
        man = json.loads(man_path.read_text(encoding="utf-8"))
        avail_mouths = set((man.get("mouth") or {}).get("visemes", {}).keys()) or None

    expr_rig = compile_expression_plan_to_rig(
        plan,
        char_id=char_id,
        compiled_overlays={},
        available_mouths=avail_mouths,
        include_uncompiled_as_procedural=True,
    )
    atomic_commit_staged_files(cdir, {
        "expressions_rig.json": (json.dumps(expr_rig, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    })
    return {
        "ok": True,
        "character_id": char_id,
        "char_dir": str(cdir),
        "asset_mode": expr_rig["asset_mode"],
        "presets_written": len(expr_rig["presets"]),
        "expressions_rig": str(cdir / "expressions_rig.json"),
    }


def patch_character_expressions(
    char_id: str,
    stage0_dir: Path,
    *,
    char_dir: Path | None = None,
    plan_path: Path | None = None,
    skip_esrgan: bool = False,
    min_ncc: float = 0.65,
    include_uncompiled_procedural: bool = False,
) -> dict:
    cdir = char_dir.resolve() if char_dir is not None else (V2_COMPANION / "characters" / char_id).resolve()
    layers_dir = cdir / "assets" / "layers"
    man_path = cdir / "assets" / "rig_manifest.json"
    if not man_path.is_file():
        raise PatchValidationError(f"Character rig_manifest.json not found: {man_path}")

    manifest = json.loads(man_path.read_text(encoding="utf-8"))
    fr = manifest["face_rect"]
    ax0, ay0, _ = manifest.get("stage0_anchor_box", [DEFAULT_ANCHOR_X0, DEFAULT_ANCHOR_Y0, ANCHOR_SIZE])
    fx0_a = fr["x0"] - ax0
    fy0_a = fr["y0"] - ay0

    anchor_path = stage0_dir / "face_anchor_512.png"
    if not anchor_path.is_file():
        anchor_path = cdir / "stage0" / "face_anchor_512.png"
    if not anchor_path.is_file():
        raise PatchValidationError(f"Missing neutral face_anchor_512.png in {stage0_dir} or {cdir / 'stage0'}")

    anchor_rgb = np.array(Image.open(anchor_path).convert("RGB"), dtype=np.float32)
    anchor_face_rgb = anchor_rgb[fy0_a : fy0_a + fr["h"], fx0_a : fx0_a + fr["w"]]

    head_full = np.array(Image.open(layers_dir / "head_base.png").convert("RGBA"))
    head_face = head_full[fr["y0"] : fr["y0"] + fr["h"], fr["x0"] : fr["x0"] + fr["w"]]
    head_face_rgb = head_face[:, :, :3].astype(np.float32)
    head_alpha = head_face[:, :, 3]

    plan, resolved_plan_path = _load_expression_plan(plan_path, stage0_dir, char_id)
    freeform_mode = False
    if plan is not None:
        slot_specs, batch_defs = _slot_specs_from_plan(plan)
    else:
        slot_specs = dict(LEGACY_V25_SLOT_SPECS)
        batch_defs = [
            (("batch1_raw", "batch1"), ["c02", "c03", "c04", "c05"], (2, 2)),
            (("batch2_raw", "batch2"), ["c06", "c07", "c08", "c09"], (2, 2)),
            (("batch3_raw", "batch3"), ["c10", "c11", "c12", "c13"], (2, 2)),
        ]

    found_batches: list[tuple[str, list[str], Path, tuple[int, int]]] = []
    for stems, keys, b_grid in batch_defs:
        p = find_image_by_stems(stage0_dir, stems)
        if p is not None:
            found_batches.append((p.name, keys, p, b_grid))

    # Discover individual single-expression files (`<expr_id>.png/.jpg/.webp` or `<expr_id>_raw.*`;
    # in legacy mode also accepts `f02.*` aliases). Works standalone OR as per-slot grid override!
    found_singles: dict[str, Path] = {}
    for ekey in slot_specs.keys():
        cand_stems: list[str] = [ekey, f"{ekey}_raw"]
        if plan is None and ekey.startswith("c") and len(ekey) == 3 and ekey[1:].isdigit():
            alias = "f" + ekey[1:]
            cand_stems.extend([alias, f"{alias}_raw"])
        p = find_image_by_stems(stage0_dir, tuple(cand_stems))
        if p is not None:
            found_singles[ekey] = p

    # When no `expression_plan.json` is provided, also accept arbitrary-named single portraits
    # (e.g. `polite_cold_smile.png`, `silent_stare.png`) without requiring fixed `c02..c13` slots!
    if plan is None and stage0_dir.is_dir():
        for entry in sorted(stage0_dir.iterdir()):
            if not entry.is_file() or entry.suffix.lower() not in SUPPORTED_IMG_EXTS:
                continue
            if RESERVED_STAGE0_STEM_RE.match(entry.stem):
                continue
            slug = _slugify_freeform_stem(entry.stem)
            if not slug or slug in LEGACY_C_IDS or slug == "default_neutral":
                continue
            if slug not in found_singles:
                found_singles[slug] = entry
                slot_specs[slug] = ("__auto__", {"wide_cry": False, "auto_mouth": True})
                freeform_mode = True

    if not found_batches and not found_singles:
        if plan is not None and include_uncompiled_procedural:
            return compile_plan_procedural(char_id, resolved_plan_path, char_dir=cdir)  # type: ignore[arg-type]
        expected_hint = (
            "expected grid sheets like batch1_raw.* OR individual semantic-ID images from expression_plan.json"
            if plan is not None
            else "expected grid sheets like batch1_raw.png/.jpg/.webp, arbitrary-named single portraits (e.g. polite_cold_smile.png), or legacy c02..c13"
        )
        raise PatchValidationError(f"No Stage-0 expression images found in {stage0_dir} ({expected_hint}).")

    staged_files: dict[str, bytes] = {}
    compiled_overlays: dict[str, str] = {}
    visemes_map = dict(manifest.get("mouth", {}).get("visemes", {}))
    auto_mouths: dict[str, str] = {}
    report: dict[str, dict] = {}
    cal_faces: dict[str, np.ndarray] = {}

    def png_bytes(arr_rgba: np.ndarray) -> bytes:
        from io import BytesIO
        buf = BytesIO()
        Image.fromarray(arr_rgba).save(buf, format="PNG")
        return buf.getvalue()

    def process_one_tile(ekey: str, tile_rgb: np.ndarray, src_label: str) -> None:
        mname, opts = slot_specs[ekey]
        validate_raw_tile(tile_rgb, src_label)
        aligned_512, stats = align_tile_to_anchor(tile_rgb, anchor_rgb)
        tile_face = aligned_512[fy0_a : fy0_a + fr["h"], fx0_a : fx0_a + fr["w"]]
        var_score = validate_expression_variation(tile_face, anchor_face_rgb, head_alpha, src_label, stats["ncc"], min_ncc=min_ncc)
        tile_face_cal = calibrate_skin_rgb(tile_face, head_face_rgb, head_alpha)
        cal_faces[ekey] = tile_face_cal

        upper_rgba = extract_upper_expression_rgba(
            tile_face_cal,
            head_alpha,
            manifest,
            mouth_rx=opts.get("mouth_rx", 48.0),
            mouth_ry=opts.get("mouth_ry", 34.0),
        )
        rel_up = f"assets/expressions/expr_upper_{ekey}.png"
        staged_files[rel_up] = png_bytes(upper_rgba)
        compiled_overlays[ekey] = rel_up

        extracted_mouth: str | None = None
        if opts.get("auto_mouth"):
            cand_m = f"mouth_{ekey}"
            m_rgba = extract_transparent_mouth_from_tile(
                tile_face_cal,
                head_face_rgb,
                manifest,
                cand_m,
                wide_cry=False,
            )
            if int((m_rgba[:, :, 3] > 20).sum()) >= 12:
                rel_m = f"assets/layers/{cand_m}.png"
                staged_files[rel_m] = png_bytes(m_rgba)
                visemes_map[cand_m] = rel_m
                auto_mouths[ekey] = cand_m
                extracted_mouth = cand_m
        elif mname:
            m_rgba = extract_transparent_mouth_from_tile(
                tile_face_cal,
                head_face_rgb,
                manifest,
                mname,
                wide_cry=bool(opts.get("wide_cry")),
            )
            m_bytes = png_bytes(m_rgba)
            rel_m = f"assets/layers/{mname}.png"
            staged_files[rel_m] = m_bytes
            visemes_map[mname] = rel_m
            extracted_mouth = mname
            if mname == "mouth_open_cry":
                staged_files["assets/layers/mouth_open_shout.png"] = m_bytes
                visemes_map["mouth_open_shout"] = "assets/layers/mouth_open_shout.png"
            elif mname == "mouth_pout":
                staged_files["assets/layers/mouth_grit.png"] = m_bytes
                visemes_map["mouth_grit"] = "assets/layers/mouth_grit.png"

        report[ekey] = {"source": src_label, "stats": stats, "variation_diff": round(var_score, 2), "mouth": extracted_mouth}

    with tempfile.TemporaryDirectory(prefix="demon_expr_stage_") as work_td:
        work = Path(work_td)
        for bfile, keys, src, (g_cols, g_rows) in found_batches:
            try:
                raw_im = Image.open(src).convert("RGB")
            except Exception as e:
                raise PatchValidationError(f"Cannot read expression sheet '{src}': {e}") from e
            if skip_esrgan or not REALESRGAN_EXE.is_file():
                grid_rgb = np.array(raw_im)
            else:
                clean_p = work / (src.stem + "_clean2k.png")
                run_realesrgan_clean(src, clean_p)
                grid_rgb = np.array(Image.open(clean_p).convert("RGB"))

            tiles = split_grid(grid_rgb, g_cols, g_rows)
            if len(keys) > len(tiles):
                raise PatchValidationError(f"Sheet '{bfile}' ({g_cols}x{g_rows}) has only {len(tiles)} cells for {len(keys)} planned slots.")
            for idx, ekey in enumerate(keys):
                validate_raw_tile(tiles[idx], f"{bfile}:{ekey}")

            # Reject degenerate sheets where all populated quadrants are copies of one identical tile
            active_count = len(keys)
            if active_count >= 2:
                t_small = [np.array(Image.fromarray(tiles[i]).resize((64, 64), Image.Resampling.BILINEAR), dtype=np.float32) for i in range(active_count)]
                pair_diffs = [float(np.abs(t_small[i] - t_small[j]).mean()) for i in range(active_count) for j in range(i + 1, active_count)]
                if max(pair_diffs) < 1.2:
                    raise PatchValidationError(f"Sheet '{bfile}' contains {active_count} identical tiles (max pairwise diff={max(pair_diffs):.2f}).")

            for idx, ekey in enumerate(keys):
                if ekey in found_singles:
                    # Single-image override will replace this slot right below
                    continue
                process_one_tile(ekey, tiles[idx], f"{bfile}:{ekey}")

        # Process standalone single-expression portraits (and single-slot overrides!)
        for ekey, src in sorted(found_singles.items()):
            try:
                raw_im = Image.open(src).convert("RGB")
            except Exception as e:
                raise PatchValidationError(f"Cannot read single expression image '{src}': {e}") from e
            if skip_esrgan or not REALESRGAN_EXE.is_file():
                tile_rgb = np.array(raw_im)
            else:
                clean_p = work / (src.stem + "_clean1k.png")
                run_realesrgan_clean(src, clean_p)
                # Downscale 2048 -> 1024 for single tile supersampling
                tile_rgb = np.array(Image.open(clean_p).convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS))
            process_one_tile(ekey, tile_rgb, src.name)

        # Execute declarative composite recipes when declared in `expression_plan.json` (zero hardcoded c14/c16!)
        fh, fw = fr["h"], fr["w"]
        yy, _ = np.mgrid[0:fh, 0:fw].astype(np.float32)
        synthesized_composites: list[dict] = []
        if plan is not None and isinstance(plan.get("composites"), list):
            for comp in plan["composites"]:
                if not isinstance(comp, dict):
                    continue
                comp_id = str(comp.get("id") or "").strip()
                recipe = str(comp.get("recipe") or "").strip().lower()
                srcs = [str(s).strip() for s in (comp.get("sources") or [])]
                c_params = comp.get("params") if isinstance(comp.get("params"), dict) else {}
                if not comp_id or len(srcs) < 2 or srcs[0] not in cal_faces or srcs[1] not in cal_faces:
                    continue
                if comp_id in compiled_overlays:
                    continue
                out_face: np.ndarray | None = None
                if recipe == "mirror_eye_blend":
                    # sources = [base_face_id, eye_mirror_source_id]
                    mid_x = int(round(manifest["head_center"][0] - fr["x0"]))
                    base_f = cal_faces[srcs[0]].copy()
                    eye_f = cal_faces[srcs[1]]
                    sym = eye_f.copy()
                    mirrored = eye_f[:, :mid_x][:, ::-1]
                    use_w = min(fw - mid_x, mirrored.shape[1])
                    sym[:, mid_x : mid_x + use_w] = mirrored[:, :use_w]
                    y_top = float(c_params.get("y_top_ratio", 0.34))
                    y_bot = float(c_params.get("y_bot_ratio", 0.64))
                    eye_blend = np.clip((fh * y_bot - yy) / 28.0, 0.0, 1.0) * np.clip((yy - fh * y_top) / 22.0, 0.0, 1.0)
                    out_face = base_f * (1.0 - eye_blend[:, :, None]) + sym * eye_blend[:, :, None]
                elif recipe == "forehead_shadow":
                    # sources = [base_face_id, shadow_source_id]
                    base_f = cal_faces[srcs[0]].copy()
                    strength = max(0.05, min(1.5, float(c_params.get("strength", 0.65))))
                    y_top = float(c_params.get("y_top_ratio", 0.16))
                    y_bot = float(c_params.get("y_bot_ratio", 0.56))
                    shadow_delta = np.minimum(0.0, cal_faces[srcs[1]] - head_face_rgb)
                    shadow_w = np.clip((fh * y_bot - yy) / 56.0, 0.0, 1.0) * np.clip((yy - fh * y_top) / 28.0, 0.0, 1.0)
                    out_face = np.clip(base_f + shadow_delta * (shadow_w[:, :, None] * strength), 0.0, 255.0)
                if out_face is not None:
                    rel_c = f"assets/expressions/expr_upper_{comp_id}.png"
                    staged_files[rel_c] = png_bytes(extract_upper_expression_rgba(out_face, head_alpha, manifest))
                    compiled_overlays[comp_id] = rel_c
                    report[comp_id] = {"source": f"composite:{recipe}({srcs[0]},{srcs[1]})", "stats": {}, "variation_diff": 0.0, "mouth": None}
                    synthesized_composites.append(comp)

        # Synthesize legacy C14 (cozy closed lids) & C16 (cold shadow) ONLY in pure legacy V2.5 mode
        if plan is None and not freeform_mode:
            if "c12" in cal_faces and "c09" in cal_faces:
                mid_x = int(round(manifest["head_center"][0] - fr["x0"]))
                f14_face = cal_faces["c09"].copy()
                f12_face = cal_faces["c12"]
                f12_sym = f12_face.copy()
                mirrored = f12_face[:, :mid_x][:, ::-1]
                use_w = min(fw - mid_x, mirrored.shape[1])
                f12_sym[:, mid_x : mid_x + use_w] = mirrored[:, :use_w]
                eye_blend = np.clip((fh * 0.64 - yy) / 28.0, 0.0, 1.0) * np.clip((yy - fh * 0.34) / 22.0, 0.0, 1.0)
                f14_face = f14_face * (1.0 - eye_blend[:, :, None]) + f12_sym * eye_blend[:, :, None]
                rel_14 = "assets/expressions/expr_upper_c14.png"
                staged_files[rel_14] = png_bytes(extract_upper_expression_rgba(f14_face, head_alpha, manifest))
                compiled_overlays["c14"] = rel_14

            if "c10" in cal_faces and "c06" in cal_faces:
                f10_face = cal_faces["c10"].copy()
                dread_delta = np.minimum(0.0, cal_faces["c06"] - head_face_rgb)
                shadow_w = np.clip((fh * 0.56 - yy) / 56.0, 0.0, 1.0) * np.clip((yy - fh * 0.16) / 28.0, 0.0, 1.0)
                f16_face = np.clip(f10_face + dread_delta * (shadow_w[:, :, None] * 0.65), 0.0, 255.0)
                rel_16 = "assets/expressions/expr_upper_c16.png"
                staged_files[rel_16] = png_bytes(extract_upper_expression_rgba(f16_face, head_alpha, manifest))
                compiled_overlays["c16"] = rel_16

    # Stage updated rig_manifest.json + brand-new runtime-ready expressions_rig.json
    new_manifest = json.loads(json.dumps(manifest))
    new_manifest.setdefault("mouth", {})["visemes"] = visemes_map
    staged_files["assets/rig_manifest.json"] = (json.dumps(new_manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    if plan is not None:
        tools_dir = Path(__file__).resolve().parent
        if str(tools_dir) not in sys.path:
            sys.path.insert(0, str(tools_dir))
        from persona_architect import compile_expression_plan_to_rig
        plan_for_rig = dict(plan)
        if synthesized_composites:
            existing_ids = {str(it.get("id", "")) for it in (plan.get("expressions") or [])}
            extra_exprs = list(plan.get("expressions") or [])
            for comp in synthesized_composites:
                cid_c = str(comp["id"])
                if cid_c not in existing_ids:
                    extra_exprs.append({
                        "id": cid_c,
                        "code": f"X{len(extra_exprs)+1:02d}",
                        "label": str(comp.get("label") or cid_c),
                        "category": str(comp.get("category") or "custom"),
                        "mode": "overlay",
                        "semantic_tags": list(comp.get("semantic_tags") or []),
                        "trigger_conditions": [str(comp.get("label") or cid_c)],
                        "desc": str(comp.get("desc") or f"Composite ({comp.get('recipe')})"),
                        "mouth": {"mouth_id": str(comp.get("mouth") or "mouth_closed")},
                        "voice_style": {"speechTone": str(comp.get("speechTone") or "neutral")},
                        "motion": {"blinkable": comp.get("recipe") != "mirror_eye_blend"},
                    })
                    existing_ids.add(cid_c)
            plan_for_rig["expressions"] = extra_exprs
        expr_rig = compile_expression_plan_to_rig(
            plan_for_rig,
            char_id=char_id,
            compiled_overlays=compiled_overlays,
            available_mouths=set(visemes_map.keys()),
            include_uncompiled_as_procedural=include_uncompiled_procedural,
        )
    elif freeform_mode:
        expr_rig = build_freeform_expressions_rig_json(char_id, new_manifest, compiled_overlays, set(visemes_map.keys()), auto_mouths)
    else:
        expr_rig = build_expressions_rig_json(char_id, new_manifest, compiled_overlays, set(visemes_map.keys()))
    staged_files["expressions_rig.json"] = (json.dumps(expr_rig, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    # Atomic commit with guaranteed full rollback on ANY write/lock failure!
    atomic_commit_staged_files(cdir, staged_files)

    summary = {
        "ok": True,
        "character_id": char_id,
        "char_dir": str(cdir),
        "plan_used": str(resolved_plan_path) if resolved_plan_path else "",
        "asset_mode": expr_rig.get("asset_mode", "stage0_overlays"),
        "overlays_compiled": len(compiled_overlays),
        "presets_written": len(expr_rig["presets"]),
        "expressions_rig": str(cdir / "expressions_rig.json"),
        "tiles": report,
    }
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Compile Stage-0 2x2 or single-image expressions into pixel-locked V2.5/V3 runtime assets")
    ap.add_argument("--char", required=True, help="Character ID under runtime/characters/<char>")
    ap.add_argument("--stage0-dir", required=True, help="Directory containing 2x2 grids or single-expression images")
    ap.add_argument("--char-dir", default="", help="Optional explicit path to compiled character folder")
    ap.add_argument("--plan", default="", help="Optional V3 expression_plan.json (auto-discovered if omitted)")
    ap.add_argument("--include-uncompiled-procedural", action="store_true", help="Also write uncompiled plan entries as procedural presets")
    ap.add_argument("--skip-esrgan", action="store_true")
    ap.add_argument("--min-ncc", type=float, default=0.65)
    args = ap.parse_args()

    try:
        res = patch_character_expressions(
            args.char,
            Path(args.stage0_dir).resolve(),
            char_dir=Path(args.char_dir).resolve() if args.char_dir else None,
            plan_path=Path(args.plan).resolve() if args.plan else None,
            skip_esrgan=args.skip_esrgan,
            min_ncc=args.min_ncc,
            include_uncompiled_procedural=bool(args.include_uncompiled_procedural),
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
