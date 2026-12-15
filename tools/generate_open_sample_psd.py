"""
Generate a 100% original, legally redistributable (CC0 / MIT) multi-layer anime-style
mascot PSD ("Aria / 艾莉娅") for DEMON-Workflow public examples, CI tests, and tutorials.

- Zero copyrighted IP, zero external network/API dependencies, 100% deterministic.
- Supersampled 2x (2048 -> 1024) smooth Bezier cel-shaded illustration.
- Writes 4-channel RGBA PSD (TRANSPARENCY_MASK -1) compatible with Anime2.5DRig, Photoshop,
  GIMP, and DEMON Character Pack v1.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

S = 2  # 2x supersampling factor (2048x2048 -> 1024x1024)
W = 1024
H = 1024
SW = W * S
SH = H * S


def pt(x: float, y: float) -> tuple[float, float]:
    return (x * S, y * S)


def cubic_bezier(p0, p1, p2, p3, steps=36):
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x * S, y * S))
    return pts


def smooth_closed(segments, steps=28):
    out = []
    for seg in segments:
        out.extend(cubic_bezier(*seg, steps=steps)[:-1])
    return out


def new_canvas():
    return Image.new("RGBA", (SW, SH), (0, 0, 0, 0))


def downscale(im: Image.Image) -> Image.Image:
    return im.resize((W, H), Image.Resampling.LANCZOS)


def apply_vertical_gradient(im: Image.Image, top_rgb, bot_rgb, y0_norm=0.0, y1_norm=1.0):
    arr = np.array(im, dtype=np.float32)
    alpha = arr[:, :, 3]
    ys = np.linspace(0.0, 1.0, SH, dtype=np.float32)[:, None]
    t = np.clip((ys - y0_norm) / max(1e-5, y1_norm - y0_norm), 0.0, 1.0)
    grad = np.zeros((SH, 1, 3), dtype=np.float32)
    for c in range(3):
        grad[:, 0, c] = top_rgb[c] * (1.0 - t[:, 0]) + bot_rgb[c] * t[:, 0]
    mask = alpha > 0
    arr[mask, :3] = np.clip(arr[mask, :3] * 0.35 + np.broadcast_to(grad, (SH, SW, 3))[mask] * 0.65, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def draw_back_hair():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    base = (88, 126, 208, 255)
    shadow = (56, 84, 158, 255)
    outline = (36, 52, 102, 255)

    # Flowing symmetrical pastel-sapphire anime back hair with 5 wavy tips
    poly = smooth_closed([
        ((512, 118), (370, 122), (298, 255), (275, 445)),
        ((275, 445), (252, 620), (228, 790), (272, 910)),
        ((272, 910), (308, 845), (336, 785), (362, 875)),
        ((362, 875), (412, 825), (446, 805), (512, 865)),
        ((512, 865), (578, 805), (612, 825), (662, 875)),
        ((662, 875), (688, 785), (716, 845), (752, 910)),
        ((752, 910), (796, 790), (772, 620), (749, 445)),
        ((749, 445), (726, 255), (654, 122), (512, 118)),
    ])
    d.polygon(poly, fill=base)
    # Inner hair shadow behind neck/shoulders
    inner = smooth_closed([
        ((512, 260), (410, 280), (355, 420), (345, 760)),
        ((345, 760), (430, 790), (594, 790), (679, 760)),
        ((679, 760), (669, 420), (614, 280), (512, 260)),
    ])
    d.polygon(inner, fill=shadow)
    d.line(poly + [poly[0]], fill=outline, width=6, joint="curve")
    im = apply_vertical_gradient(im, (132, 174, 245), (64, 92, 178), 0.12, 0.90)
    return downscale(im)


def draw_topwear():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    # Sailor/academy jacket in crisp ivory & midnight blue with gold trim
    outline = (38, 46, 78, 255)
    body = smooth_closed([
        ((430, 502), (358, 526), (318, 608), (294, 835)),
        ((294, 835), (308, 920), (355, 965), (376, 972)),
        ((376, 972), (392, 840), (402, 745), (412, 738)),
        ((412, 738), (406, 855), (398, 955), (394, 1020)),
        ((394, 1020), (470, 1020), (554, 1020), (630, 1020)),
        ((630, 1020), (626, 955), (618, 855), (612, 738)),
        ((612, 738), (622, 745), (632, 840), (648, 972)),
        ((648, 972), (669, 965), (716, 920), (730, 835)),
        ((730, 835), (706, 608), (666, 526), (594, 502)),
        ((594, 502), (558, 526), (466, 526), (430, 502)),
    ])
    d.polygon(body, fill=(246, 248, 255, 255))

    # Navy pleated vest panel
    vest = [pt(418, 525), pt(606, 525), pt(618, 1020), pt(406, 1020)]
    d.polygon(vest, fill=(52, 68, 126, 255))

    # Sailor collar V-flaps
    collar_l = [pt(430, 504), pt(360, 534), pt(386, 666), pt(512, 622), pt(472, 522)]
    collar_r = [pt(594, 504), pt(664, 534), pt(638, 666), pt(512, 622), pt(552, 522)]
    d.polygon(collar_l, fill=(44, 62, 122, 255), outline=outline)
    d.polygon(collar_r, fill=(44, 62, 122, 255), outline=outline)
    # Gold sailor stripe
    d.line([pt(374, 548), pt(396, 648), pt(512, 608), pt(628, 648), pt(650, 548)], fill=(242, 206, 118, 255), width=9)

    # Sleeve cuffs
    d.polygon([pt(296, 865), pt(376, 865), pt(372, 922), pt(306, 922)], fill=(44, 62, 122, 255))
    d.polygon([pt(648, 865), pt(728, 865), pt(718, 922), pt(652, 922)], fill=(44, 62, 122, 255))

    # Crisp outline
    d.line(body + [body[0]], fill=outline, width=6, joint="curve")
    # Gold buttons
    for by in (715, 795, 875):
        d.ellipse([pt(503, by - 9), pt(521, by + 9)], fill=(248, 212, 116, 255), outline=outline, width=4)
    return downscale(im)


def draw_neck():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    skin = (255, 233, 222, 255)
    shade = (234, 198, 186, 255)
    outline = (112, 78, 72, 255)
    poly = smooth_closed([
        ((470, 420), (470, 470), (464, 508), (432, 522)),
        ((432, 522), (478, 560), (546, 560), (592, 522)),
        ((592, 522), (560, 508), (554, 470), (554, 420)),
        ((554, 420), (528, 412), (496, 412), (470, 420)),
    ])
    d.polygon(poly, fill=skin)
    # Soft chin cast shadow
    sh = [pt(470, 425), pt(554, 425), pt(550, 480), pt(512, 496), pt(474, 480)]
    d.polygon(sh, fill=shade)
    d.line([pt(470, 430), pt(467, 506)], fill=outline, width=5)
    d.line([pt(554, 430), pt(557, 506)], fill=outline, width=5)
    return downscale(im)


def draw_neckwear():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    ribbon = (224, 82, 118, 255)
    ribbon_dark = (176, 52, 86, 255)
    outline = (92, 28, 50, 255)
    # Crimson bow + twin tails
    d.polygon([pt(512, 606), pt(454, 706), pt(486, 718), pt(512, 634)], fill=ribbon_dark, outline=outline)
    d.polygon([pt(512, 606), pt(570, 706), pt(538, 718), pt(512, 634)], fill=ribbon_dark, outline=outline)
    d.polygon([pt(512, 600), pt(438, 568), pt(432, 628), pt(512, 616)], fill=ribbon, outline=outline)
    d.polygon([pt(512, 600), pt(586, 568), pt(592, 628), pt(512, 616)], fill=ribbon, outline=outline)
    d.ellipse([pt(494, 588), pt(530, 624)], fill=(246, 114, 146, 255), outline=outline, width=5)
    # Gold star charm at knot
    d.ellipse([pt(504, 598), pt(520, 614)], fill=(255, 224, 128, 255))
    return downscale(im)


def draw_ears():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    skin = (255, 232, 221, 255)
    inner = (238, 194, 184, 255)
    outline = (112, 78, 72, 255)
    for sx in (-1, 1):
        cx = 512 + sx * 124
        pts = [pt(cx, 326), pt(cx + sx * 30, 342), pt(cx + sx * 24, 386), pt(cx - sx * 4, 396)]
        d.polygon(pts, fill=skin)
        d.line(pts + [pts[0]], fill=outline, width=5, joint="curve")
        d.line([pt(cx + sx * 8, 350), pt(cx + sx * 14, 376)], fill=inner, width=5)
    return downscale(im)


def draw_earwear():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    outline = (120, 82, 24, 255)
    gold = (255, 218, 108, 255)
    gem = (108, 198, 255, 255)
    for sx in (-1, 1):
        ex = 512 + sx * 148
        d.line([pt(ex, 390), pt(ex, 422)], fill=gold, width=6)
        # 4-point star drop earring
        star = [
            pt(ex, 414), pt(ex + 6, 428), pt(ex + 17, 433), pt(ex + 6, 438),
            pt(ex, 454), pt(ex - 6, 438), pt(ex - 17, 433), pt(ex - 6, 428),
        ]
        d.polygon(star, fill=gold)
        d.line(star + [star[0]], fill=outline, width=4)
        d.ellipse([pt(ex - 5, 428), pt(ex + 5, 438)], fill=gem)
    return downscale(im)


def draw_face():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    skin = (255, 238, 228, 255)
    outline = (112, 78, 72, 255)

    # Clean anime head contour (bald forehead included so bangs can sway freely!)
    head = smooth_closed([
        ((512, 168), (416, 168), (382, 248), (386, 342)),
        ((386, 342), (392, 410), (452, 464), (512, 474)),
        ((512, 474), (572, 464), (632, 410), (638, 342)),
        ((638, 342), (642, 248), (608, 168), (512, 168)),
    ])
    d.polygon(head, fill=skin)

    # Soft rosy anime cheek blush on separate blurred overlay
    blush = new_canvas()
    bd = ImageDraw.Draw(blush)
    bd.ellipse([pt(404, 366), pt(462, 396)], fill=(255, 152, 168, 96))
    bd.ellipse([pt(562, 366), pt(620, 396)], fill=(255, 152, 168, 96))
    blush = blush.filter(ImageFilter.GaussianBlur(radius=14))
    im = Image.alpha_composite(im, blush)

    d = ImageDraw.Draw(im)
    # Soft blush hatch marks
    for bx in (424, 436, 588, 600):
        d.line([pt(bx, 378), pt(bx - 4, 386)], fill=(242, 134, 152, 140), width=3)
    d.line(head + [head[0]], fill=outline, width=5, joint="curve")
    return downscale(im)


def draw_nose():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    d.line([pt(512, 360), pt(508, 372), pt(514, 375)], fill=(154, 110, 102, 220), width=4, joint="curve")
    return downscale(im)


def draw_mouth():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    # Cute open smiling anime mouth (Anime2.5DRig auto-generates mouth_close!)
    lip = (166, 78, 88, 255)
    inside = (224, 114, 128, 255)
    tongue = (248, 156, 168, 255)
    pts = smooth_closed([
        ((492, 408), (504, 412), (520, 412), (532, 408)),
        ((532, 408), (529, 428), (495, 428), (492, 408)),
    ])
    d.polygon(pts, fill=inside)
    d.ellipse([pt(500, 416), pt(524, 426)], fill=tongue)
    d.line(pts + [pts[0]], fill=lip, width=5, joint="curve")
    return downscale(im)


def draw_eyewhite():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    for cx in (454, 570):
        pts = smooth_closed([
            ((cx - 32, 336), (cx - 18, 314), (cx + 18, 314), (cx + 32, 336)),
            ((cx + 32, 336), (cx + 22, 360), (cx - 22, 360), (cx - 32, 336)),
        ])
        d.polygon(pts, fill=(252, 253, 255, 255))
        # Subtle upper eyelid shadow on sclera
        d.pieslice([pt(cx - 32, 312), pt(cx + 32, 342)], 180, 360, fill=(224, 232, 248, 255))
    return downscale(im)


def draw_irides():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    for cx in (454, 570):
        cy = 338
        # Rich sapphire-to-cyan anime iris
        d.ellipse([pt(cx - 21, cy - 22), pt(cx + 21, cy + 22)], fill=(54, 108, 212, 255), outline=(28, 48, 108, 255), width=4)
        # Lower cyan glow crescent
        d.pieslice([pt(cx - 17, cy - 14), pt(cx + 17, cy + 19)], 15, 165, fill=(116, 216, 255, 255))
        # Deep pupil center
        d.ellipse([pt(cx - 9, cy - 9), pt(cx + 9, cy + 9)], fill=(24, 38, 86, 255))
        # Sparkling specular highlights
        d.ellipse([pt(cx - 12, cy - 13), pt(cx - 2, cy - 3)], fill=(255, 255, 255, 255))
        d.ellipse([pt(cx + 5, cy + 6), pt(cx + 11, cy + 12)], fill=(255, 255, 255, 230))
    return downscale(im)


def draw_eyelash():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    ink = (34, 42, 74, 255)
    for sx, cx in ((-1, 454), (1, 570)):
        # Sweeping upper anime eyelash arch
        upper = cubic_bezier((cx - 34, 338), (cx - 18, 308), (cx + 18, 308), (cx + 34, 338))
        d.line(upper, fill=ink, width=11, joint="curve")
        # Outer lash flick
        d.line([pt(cx + sx * 32, 334), pt(cx + sx * 42, 326)], fill=ink, width=7)
        # Delicate lower lash line
        lower = cubic_bezier((cx - 20, 358), (cx - 6, 363), (cx + 6, 363), (cx + 20, 358))
        d.line(lower, fill=(96, 86, 110, 220), width=4)
        # Subtle eyelid crease
        crease = cubic_bezier((cx - 24, 306), (cx - 6, 297), (cx + 6, 297), (cx + 24, 306))
        d.line(crease, fill=(138, 102, 98, 180), width=3)
    return downscale(im)


def draw_eyebrow():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    col = (52, 74, 134, 255)
    l_brow = cubic_bezier((424, 294), (446, 284), (468, 285), (484, 292))
    r_brow = cubic_bezier((540, 292), (556, 285), (578, 284), (600, 294))
    d.line(l_brow, fill=col, width=7, joint="curve")
    d.line(r_brow, fill=col, width=7, joint="curve")
    return downscale(im)


def draw_front_hair():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    base = (118, 162, 240, 255)
    hi = (196, 226, 255, 210)
    outline = (36, 52, 102, 255)

    # Crown cap + 5 distinct anime bang strands + twin side locks framing cheeks
    bangs = smooth_closed([
        ((512, 126), (402, 128), (344, 206), (344, 332)),
        ((344, 332), (342, 430), (360, 495), (384, 525)),
        ((384, 525), (392, 445), (388, 360), (394, 295)),
        ((394, 295), (408, 326), (424, 338), (432, 315)),
        ((432, 315), (438, 265), (448, 250), (456, 296)),
        ((456, 296), (470, 322), (486, 328), (496, 300)),
        ((496, 300), (506, 258), (518, 258), (528, 300)),
        ((528, 300), (538, 328), (554, 322), (568, 296)),
        ((568, 296), (576, 250), (586, 265), (592, 315)),
        ((592, 315), (600, 338), (616, 326), (630, 295)),
        ((630, 295), (636, 360), (632, 445), (640, 525)),
        ((640, 525), (664, 495), (682, 430), (680, 332)),
        ((680, 332), (680, 206), (622, 128), (512, 126)),
    ])
    d.polygon(bangs, fill=base)
    # Anime halo hair highlight band
    halo = cubic_bezier((392, 224), (455, 198), (569, 198), (632, 224))
    d.line(halo, fill=hi, width=16, joint="curve")
    d.line(bangs + [bangs[0]], fill=outline, width=6, joint="curve")
    im = apply_vertical_gradient(im, (148, 192, 252), (82, 122, 208), 0.12, 0.54)
    return downscale(im)


def draw_headwear():
    im = new_canvas()
    d = ImageDraw.Draw(im)
    outline = (92, 28, 50, 255)
    ribbon = (232, 88, 126, 255)
    gold = (255, 222, 120, 255)
    # Side star-ribbon hairpin on viewer-left temple
    cx, cy = 408, 194
    d.polygon([pt(cx - 40, cy - 22), pt(cx - 8, cy - 4), pt(cx - 32, cy + 20)], fill=ribbon, outline=outline)
    d.polygon([pt(cx + 36, cy - 26), pt(cx + 6, cy - 4), pt(cx + 30, cy + 18)], fill=ribbon, outline=outline)
    # 5-point star badge
    star = []
    for k in range(10):
        ang = -math.pi / 2 + k * math.pi / 5
        r = 18 if k % 2 == 0 else 8
        star.append(pt(cx + r * math.cos(ang), cy - 4 + r * math.sin(ang)))
    d.polygon(star, fill=gold)
    d.line(star + [star[0]], fill=(120, 82, 24, 255), width=4)
    return downscale(im)


def build_open_sample(out_psd: Path, layers_dir: Path | None = None, preview_png: Path | None = None):
    layers = [
        ("back hair", draw_back_hair()),
        ("topwear", draw_topwear()),
        ("neck", draw_neck()),
        ("neckwear", draw_neckwear()),
        ("ears", draw_ears()),
        ("earwear", draw_earwear()),
        ("face", draw_face()),
        ("nose", draw_nose()),
        ("mouth", draw_mouth()),
        ("eyewhite", draw_eyewhite()),
        ("irides", draw_irides()),
        ("eyelash", draw_eyelash()),
        ("eyebrow", draw_eyebrow()),
        ("front hair", draw_front_hair()),
        ("headwear", draw_headwear()),
    ]

    psd = PSDImage.new("RGBA", (W, H))
    comp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if layers_dir is not None:
        layers_dir.mkdir(parents=True, exist_ok=True)

    for idx, (name, im) in enumerate(layers):
        bbox = im.getbbox()
        if bbox is None:
            continue
        cropped = im.crop(bbox)
        pl = PixelLayer.frompil(cropped, psd, name, top=bbox[1], left=bbox[0])
        pl.name = name
        comp = Image.alpha_composite(comp, im)
        if layers_dir is not None:
            im.save(layers_dir / f"{idx:02d}_{name.replace(' ', '_')}.png")

    out_psd.parent.mkdir(parents=True, exist_ok=True)
    psd.save(out_psd)
    if preview_png is not None:
        preview_png.parent.mkdir(parents=True, exist_ok=True)
        # Save clean white-bg portrait source + transparent composite
        white = Image.new("RGB", (W, H), (255, 255, 255))
        white.paste(comp, (0, 0), comp)
        white.save(preview_png)
        comp.save(preview_png.with_name(preview_png.stem + "_rgba.png"))
    print(f"Generated {out_psd} ({out_psd.stat().st_size} bytes, {len(layers)} layers)")


def main():
    ap = argparse.ArgumentParser(description="Generate original CC0/MIT multi-layer anime mascot PSD (Aria)")
    ap.add_argument("--out-psd", required=True)
    ap.add_argument("--layers-dir", default="")
    ap.add_argument("--preview-png", default="")
    args = ap.parse_args()
    build_open_sample(
        Path(args.out_psd),
        Path(args.layers_dir) if args.layers_dir else None,
        Path(args.preview_png) if args.preview_png else None,
    )


if __name__ == "__main__":
    main()
