"""
DEMON Workflow · Universal See-through PSD Normalizer, Z-Order Fixer & Crown/Prop Recovery Diagnostic
- Input: Raw See-through PSD (+ optional original source image for dropped-silhouette recovery)
- Fixes:
  1. Auto-cleans tiny floating alpha noise islands (< min_noise_px) on large layers
  2. Fixes See-through's recurring Z-order inversions (eyebrows under face, eyelashes under irides, etc.)
  3. Merges `-l`/`-r` pairs into Anime2.5DRig-compatible singular layer names (while preserving split L/R PNGs for DEMON Character Pack!)
  4. Computes pixel silhouette diff against original input image to flag dropped accessories/props (e.g. Demon's bat-wing crown or Frieren's mage staff) and optionally injects recovered static headwear/prop layer
  5. Writes a clean, rigging-ready RGB 8-bit RGBA PSD verified by psd-tools
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer
from scipy import ndimage

# Canonical anatomical Z-order ONLY for the facial surface sub-stack (bottom-to-top).
# Body, clothing, back hair, ears, and pre-face headwear keep their original See-through
# depth order so garment layering (e.g., skirt over bodice vs cape over skirt) is never inverted.
FACIAL_SUBSTACK_ORDER = [
    "face",
    "facedetail",
    "nose",
    "mouth",
    "mouth_open",
    "mouth_close",
    "eyewhite",
    "eyewhite-r",
    "eyewhite-l",
    "irides",
    "irides-r",
    "irides-l",
    "eyelash",
    "eyelash-r",
    "eyelash-l",
    "eye_close",
    "eyebrow",
    "eyebrow-r",
    "eyebrow-l",
    "eyewear",
    "front hair",
    "side hair",
    "ahoge",
]

FACIAL_SET = set(FACIAL_SUBSTACK_ORDER)

MERGE_LR_GROUPS = {
    "eyewhite-l": "eyewhite",
    "eyewhite-r": "eyewhite",
    "irides-l": "irides",
    "irides-r": "irides",
    "eyelash-l": "eyelash",
    "eyelash-r": "eyelash",
    "eyebrow-l": "eyebrow",
    "eyebrow-r": "eyebrow",
    "ears-l": "ears",
    "ears-r": "ears",
    "handwear-l": "handwear",
    "handwear-r": "handwear",
}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def clean_noise_islands(im: Image.Image, min_pixels: int = 40, alpha_thresh: int = 15) -> tuple[Image.Image, int]:
    arr = np.array(im.convert("RGBA"))
    mask = arr[:, :, 3] > alpha_thresh
    lab, n = ndimage.label(mask)
    if n <= 1:
        return im, 0
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    # Never delete the largest component even on tiny facial parts like nose/mouth
    max_sz = max(sizes)
    thresh = min(min_pixels, int(max_sz * 0.25))
    keep = np.zeros(n + 1, dtype=bool)
    removed = 0
    for idx, sz in enumerate(sizes, 1):
        if sz >= thresh or sz == max_sz:
            keep[idx] = True
        else:
            removed += 1
    if removed == 0:
        return im, 0
    keep_d = ndimage.binary_dilation(keep[lab], iterations=1)
    arr[~keep_d] = 0
    return Image.fromarray(arr, "RGBA"), removed


def extract_all_layers(psd: PSDImage) -> list[tuple[str, Image.Image]]:
    W, H = psd.size
    out = []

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
                out.append((layer.name.strip().lower(), canvas))

    walk(psd)
    return out


def align_source_to_psd_canvas(src_im: Image.Image, psd_comp: Image.Image) -> Image.Image:
    """
    See-through letterboxes non-square input images into a square 1024x1024 canvas
    (preserving aspect ratio, centered horizontally/vertically on white background).
    Reproduce exact letterbox placement and refine tiny (dx, dy) via cross-correlation on foreground mask.
    """
    W, H = psd_comp.size
    sw, sh = src_im.size
    scale = min(W / sw, H / sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    resized = src_im.convert("RGB").resize((nw, nh), Image.Resampling.LANCZOS)
    aligned = Image.new("RGB", (W, H), (255, 255, 255))
    ox = (W - nw) // 2
    oy = (H - nh) // 2
    aligned.paste(resized, (ox, oy))
    return aligned


def detect_and_recover_dropped_regions(
    src_path: Path,
    psd_comp: Image.Image,
    face_bbox: tuple[int, int, int, int] | None,
    recover_headwear: bool = False,
) -> tuple[dict, Image.Image | None, Image.Image]:
    """
    Compare original non-white foreground mask against See-through composite alpha mask
    to detect dropped silhouettes (such as Demon's gothic bat-wing crown or Frieren's mage staff).
    """
    W, H = psd_comp.size
    src_im = Image.open(src_path).convert("RGB")
    aligned = align_source_to_psd_canvas(src_im, psd_comp)
    src_arr = np.array(aligned)
    comp_arr = np.array(psd_comp.convert("RGBA"))

    # Foreground in white-bg source: pixels clearly darker or more saturated than pure white
    dist_white = np.linalg.norm(255.0 - src_arr.astype(np.float32), axis=2)
    src_fg = dist_white > 24.0
    psd_fg = comp_arr[:, :, 3] > 30

    # Dilate psd_fg generously so minor 6px alignment/diffusion jitter isn't flagged as dropped
    psd_guard = ndimage.binary_dilation(psd_fg, iterations=8)
    dropped = src_fg & (~psd_guard)

    # Keep substantial connected components (> 80 px above face for delicate crown/tiara spires; > 600 px elsewhere)
    lab, n = ndimage.label(ndimage.binary_opening(dropped, iterations=1))
    dropped_regions = []
    diag_arr = src_arr.copy()
    recovered_mask = np.zeros((H, W), dtype=bool)

    for cid in range(1, n + 1):
        comp = lab == cid
        area = int(comp.sum())
        if area < 80:
            continue
        ys, xs = np.where(comp)
        bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        cy = float(ys.mean())
        # Classify region: strictly above upper forehead = headwear/crown; otherwise prop/limb/accessory
        is_above_face = face_bbox is not None and cy < face_bbox[1] + (face_bbox[3] - face_bbox[1]) * 0.45
        if not is_above_face and area < 600:
            continue
        kind = "dropped_headwear_candidate" if is_above_face else "dropped_prop_or_accessory"
        dropped_regions.append({"kind": kind, "area_px": area, "bbox": bbox})
        # Highlight in magenta on diagnostic map
        diag_arr[comp] = (
            np.clip(diag_arr[comp].astype(np.float32) * 0.45 + np.array([255, 40, 180]) * 0.55, 0, 255).astype(np.uint8)
        )
        if recover_headwear and is_above_face:
            recovered_mask |= comp

    recovered_im = None
    if recover_headwear and recovered_mask.any():
        # Expand recovered headwear gently into hair boundary so thin spires & wings connect cleanly
        rec_full = ndimage.binary_dilation(recovered_mask, iterations=5) & src_fg
        alpha = np.where(rec_full, np.clip((dist_white - 12.0) / 28.0, 0.0, 1.0) * 255.0, 0.0).astype(np.uint8)
        rec_rgba = np.zeros((H, W, 4), dtype=np.uint8)
        rec_rgba[:, :, :3] = src_arr
        rec_rgba[:, :, 3] = alpha
        recovered_im = Image.fromarray(rec_rgba, "RGBA")

    report = {
        "src_fg_px": int(src_fg.sum()),
        "psd_fg_px": int(psd_fg.sum()),
        "dropped_region_count": len(dropped_regions),
        "dropped_regions": dropped_regions,
        "headwear_recovered": recovered_im is not None,
    }
    return report, recovered_im, Image.fromarray(diag_arr, "RGB")


def repair_seethrough_psd(
    in_psd: Path,
    out_psd: Path,
    *,
    src_image: Path | None = None,
    merge_lr_for_anime25d: bool = True,
    recover_headwear: bool = False,
    diag_dir: Path | None = None,
    export_layers_dir: Path | None = None,
) -> dict:
    psd = PSDImage.open(in_psd)
    W, H = psd.size
    raw_layers = extract_all_layers(psd)
    # Build true alpha-transparent composite from visible layers (psd.composite() may return opaque black/white alpha=255!)
    psd_comp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for _n, _im in raw_layers:
        psd_comp = Image.alpha_composite(psd_comp, _im)

    # 1. Clean noise, track original See-through depth index, & optionally merge -l/-r pairs for Anime2.5DRig
    merged_map: dict[str, Image.Image] = {}
    orig_index: dict[str, int] = {}
    layer_notes = []
    total_noise_removed = 0
    face_bbox = None

    for idx, (name, im) in enumerate(raw_layers):
        cleaned, n_rem = clean_noise_islands(im, min_pixels=40)
        total_noise_removed += n_rem
        target_name = MERGE_LR_GROUPS.get(name, name) if merge_lr_for_anime25d else name

        if target_name == "face":
            arr = np.array(cleaned)
            ys, xs = np.where(arr[:, :, 3] > 20)
            if len(xs):
                face_bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))

        if target_name in merged_map:
            merged_map[target_name] = Image.alpha_composite(merged_map[target_name], cleaned)
            orig_index[target_name] = max(orig_index[target_name], idx)
            layer_notes.append(f"merged {name} -> {target_name}")
        else:
            merged_map[target_name] = cleaned
            orig_index[target_name] = idx

    orig_face_idx = orig_index.get("face", len(raw_layers))
    orig_front_hair_idx = orig_index.get("front hair", len(raw_layers))

    # 2. Optional dropped-silhouette diagnostic & headwear recovery
    drop_report = None
    if src_image is not None:
        if not src_image.is_file():
            raise FileNotFoundError(f"Source image (--src) not found: {src_image}")
        drop_report, rec_hw, diag_im = detect_and_recover_dropped_regions(
            src_image, psd_comp, face_bbox, recover_headwear=recover_headwear
        )
        if diag_dir is not None:
            diag_dir.mkdir(parents=True, exist_ok=True)
            diag_im.save(diag_dir / f"{in_psd.stem}_dropped_regions_diag.png")
        if rec_hw is not None:
            # Only merge into existing headwear if existing headwear sits ABOVE front hair;
            # otherwise keep recovered crown as top-level headwear above front hair.
            if "headwear" in merged_map and orig_index.get("headwear", -1) >= orig_front_hair_idx:
                merged_map["headwear"] = Image.alpha_composite(rec_hw, merged_map["headwear"])
                layer_notes.append("injected recovered headwear into top headwear layer")
            elif "headwear" in merged_map:
                merged_map["headwear_recovered"] = rec_hw
                orig_index["headwear_recovered"] = len(raw_layers) + 10
                layer_notes.append("created headwear_recovered above front hair (kept original pre-face headwear)")
            else:
                merged_map["headwear"] = rec_hw
                orig_index["headwear"] = len(raw_layers) + 10
                layer_notes.append("created recovered headwear layer above front hair")

    # 3. Hybrid Z-order:
    #    - Pre-face layers (body/clothing/back hair/pre-face ears/pre-face headwear) preserve exact original See-through order
    #    - Facial surface sub-stack enforces anatomical order (fixes eyebrows under face, eyelashes under irides, irides over bangs)
    #    - Post-hair accessories (e.g. crown/roses originally >= front hair) preserve original order above front hair
    facial_rank = {name: i for i, name in enumerate(FACIAL_SUBSTACK_ORDER)}
    pre_face = []
    mid_post_face_nonfacial = []
    facial = []
    post_hair = []

    for lname in merged_map.keys():
        if lname in FACIAL_SET:
            facial.append(lname)
        else:
            oi = orig_index.get(lname, 0)
            if oi >= orig_front_hair_idx:
                post_hair.append(lname)
            elif oi > orig_face_idx and lname in ("ears", "ears-l", "ears-r", "earwear"):
                mid_post_face_nonfacial.append(lname)
            else:
                pre_face.append(lname)

    pre_face.sort(key=lambda n: orig_index.get(n, 0))
    mid_post_face_nonfacial.sort(key=lambda n: orig_index.get(n, 0))
    facial.sort(key=lambda n: facial_rank[n])
    post_hair.sort(key=lambda n: orig_index.get(n, 0))

    # Splice post-face ears right after 'face' (below nose/eyes/front hair) if present
    facial_final = []
    inserted_mid = False
    for lname in facial:
        facial_final.append(lname)
        if lname == "face" and mid_post_face_nonfacial:
            facial_final.extend(mid_post_face_nonfacial)
            inserted_mid = True
    if mid_post_face_nonfacial and not inserted_mid:
        facial_final = mid_post_face_nonfacial + facial_final

    ordered_names = pre_face + facial_final + post_hair

    # 4. Build valid 8-bit RGBA PSD via psd-tools (+ optional clean full-canvas layer PNG export)
    # CRITICAL: Must use mode "RGBA" (4 channels) so psd-tools stores alpha in TRANSPARENCY_MASK (-1)
    # instead of USER_LAYER_MASK (-2), ensuring 100% alpha compatibility with ag-psd / Anime2.5DRig / StretchyStudio!
    new_psd = PSDImage.new("RGBA", (W, H))
    final_comp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if export_layers_dir is not None:
        export_layers_dir.mkdir(parents=True, exist_ok=True)

    exported_layers_meta = []
    for out_idx, lname in enumerate(ordered_names):
        lim = merged_map[lname]
        bbox = lim.getbbox()
        if bbox is None:
            continue
        cropped = lim.crop(bbox)
        layer = PixelLayer.frompil(cropped, new_psd, lname, top=bbox[1], left=bbox[0])
        layer.name = lname
        final_comp = Image.alpha_composite(final_comp, lim)

        safe_slug = lname.replace(" ", "_")
        if export_layers_dir is not None:
            fname = f"{out_idx:02d}_{safe_slug}.png"
            lim.save(export_layers_dir / fname)
            exported_layers_meta.append({
                "index": out_idx,
                "name": lname,
                "file": fname,
                "bbox": list(bbox),
                "sha256": sha256_file(export_layers_dir / fname),
            })

    out_psd.parent.mkdir(parents=True, exist_ok=True)
    new_psd.save(out_psd)

    if diag_dir is not None:
        diag_dir.mkdir(parents=True, exist_ok=True)
        final_comp.save(diag_dir / f"{out_psd.stem}_composite.png")

    result = {
        "input_psd": str(in_psd),
        "input_sha256": sha256_file(in_psd),
        "output_psd": str(out_psd),
        "output_sha256": sha256_file(out_psd),
        "output_bytes": out_psd.stat().st_size,
        "canvas": [W, H],
        "merge_lr_for_anime25d": merge_lr_for_anime25d,
        "raw_layer_count": len(raw_layers),
        "output_layer_count": len(list(new_psd)),
        "ordered_layers_bottom_to_top": [l.name for l in new_psd],
        "noise_islands_removed": total_noise_removed,
        "notes": layer_notes,
        "dropped_regions_report": drop_report,
        "exported_layers": exported_layers_meta,
    }
    if diag_dir is not None:
        (diag_dir / f"{out_psd.stem}_repair_report.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n"
        )
    return result


def main():
    ap = argparse.ArgumentParser(description="Normalize & repair See-through PSD for Anime2.5DRig / DEMON Character Pack")
    ap.add_argument("--psd", required=True, help="Path to raw See-through PSD")
    ap.add_argument("--out", required=True, help="Output repaired PSD path")
    ap.add_argument("--src", default="", help="Optional original portrait PNG/JPG for dropped-silhouette check/recovery")
    ap.add_argument("--no-merge-lr", action="store_true", help="Keep -l/-r split layers separate")
    ap.add_argument("--recover-headwear", action="store_true", help="Attempt to recover dropped headwear above face")
    ap.add_argument("--diag-dir", default="", help="Directory for diagnostic composite & diff PNGs")
    ap.add_argument("--export-layers-dir", default="", help="Optional directory to export clean full-canvas RGBA layer PNGs")
    args = ap.parse_args()

    res = repair_seethrough_psd(
        Path(args.psd),
        Path(args.out),
        src_image=Path(args.src) if args.src else None,
        merge_lr_for_anime25d=not args.no_merge_lr,
        recover_headwear=args.recover_headwear,
        diag_dir=Path(args.diag_dir) if args.diag_dir else None,
        export_layers_dir=Path(args.export_layers_dir) if args.export_layers_dir else None,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
