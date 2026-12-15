"""
DEMON Workflow · Unified Character Pack v1 Integrity & Pre-Import Validator
Verifies:
  1. Required pack structure & JSON parseability (character.json, manifest.json, rig, expressions, personality, voice)
  2. Core Character Pack v1 schema constraints (character_id pattern, canvas bounds, framing, anchors, rig_group enum)
  3. Exact SHA-256 and byte-size match for EVERY file listed in manifest.json (detects corruption or tampering)
  4. Image format check: every layer PNG is readable RGBA matching canvas width x height
  5. Pre-flight copyright/privacy check when `--require-public-safe` is passed (blocks redistributable=false packs!)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from PIL import Image

VALID_RIG_GROUPS = {
    "back_hair", "body", "neck", "head", "ears", "earwear", "face_detail",
    "mouth", "eyewhite", "irides", "eyelash", "eyebrow", "front_hair",
    "headwear", "accessory",
}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_character_pack(pack_dir: Path, *, require_public_safe: bool = False) -> dict:
    errors: list[str] = []
    warnings: list[str] = []

    char_path = pack_dir / "character.json"
    man_path = pack_dir / "manifest.json"
    if not char_path.is_file():
        errors.append("Missing character.json")
    if not man_path.is_file():
        errors.append("Missing manifest.json")
    if errors:
        return {"ok": False, "pack_dir": str(pack_dir), "errors": errors, "warnings": warnings}

    try:
        char = json.loads(char_path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "pack_dir": str(pack_dir), "errors": [f"Invalid character.json: {e}"], "warnings": warnings}

    try:
        manifest = json.loads(man_path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "pack_dir": str(pack_dir), "errors": [f"Invalid manifest.json: {e}"], "warnings": warnings}

    # 1. Core schema validation
    if char.get("schema_version") != "1.0.0":
        errors.append(f"Unsupported schema_version: {char.get('schema_version')}")
    cid = char.get("character_id", "")
    if not isinstance(cid, str) or not ID_RE.match(cid):
        errors.append(f"Invalid character_id '{cid}' (must match ^[a-z0-9][a-z0-9_-]{{1,63}}$)")
    if manifest.get("character_id") != cid:
        errors.append(f"character_id mismatch between character.json ({cid}) and manifest.json ({manifest.get('character_id')})")

    disp = char.get("display_name", {})
    if not disp.get("zh") or not disp.get("en"):
        errors.append("display_name must include non-empty 'zh' and 'en'")

    lic = char.get("license", {})
    if "redistributable" not in lic:
        errors.append("license.redistributable boolean is required")
    elif require_public_safe:
        if not lic.get("redistributable"):
            errors.append("Pack is marked redistributable=false; blocked from public release/distribution")
        alic = str(lic.get("asset_license", "")).strip()
        alic_low = alic.lower()
        if not alic or any(bad in alic_low for bad in ("private", "non-redistributable", "do not publish", "all rights reserved", "proprietary")):
            errors.append(f"Pack license.asset_license '{alic}' is not an open redistributable license")

    canvas = char.get("canvas", {})
    cw, ch = canvas.get("width", 0), canvas.get("height", 0)
    if not (256 <= cw <= 8192 and 256 <= ch <= 8192):
        errors.append(f"Invalid canvas size: {cw}x{ch}")

    framing = char.get("framing", {})
    if framing.get("mode") not in ("half_body", "full_body", "bust"):
        errors.append(f"Invalid framing.mode: {framing.get('mode')}")

    anchors = char.get("anchors", {})
    for req_a in ("face_center", "neck_pivot", "chest_center", "mouth_center", "eye_left", "eye_right"):
        pt = anchors.get(req_a)
        if not (isinstance(pt, list) and len(pt) == 2 and all(0.0 <= float(v) <= 1.0 for v in pt)):
            errors.append(f"Invalid or missing normalized anchor '{req_a}': {pt}")

    # 2. Sub-config paths existence & JSON parseability
    paths = char.get("paths", {})
    for key in ("rig_config", "expressions", "personality", "voice"):
        rel = paths.get(key)
        if not rel:
            errors.append(f"Missing paths.{key}")
            continue
        fp = pack_dir / rel
        if not fp.is_file():
            errors.append(f"Missing referenced config file: {rel}")
        else:
            try:
                sub_obj = json.loads(fp.read_text(encoding="utf-8"))
                if require_public_safe and isinstance(sub_obj, dict) and sub_obj.get("redistributable") is False:
                    errors.append(f"Sub-config {rel} is marked redistributable=false")
            except Exception as e:
                errors.append(f"Invalid JSON in {rel}: {e}")

    # 3. Layers existence, RGBA format, and exact canvas match
    layers = char.get("layers", [])
    if len(layers) < 2:
        errors.append(f"Too few layers ({len(layers)}); minimum is 2")

    roles_seen = set()
    for lyr in layers:
        role = lyr.get("role", "")
        roles_seen.add(role)
        rg = lyr.get("rig_group", "")
        if rg not in VALID_RIG_GROUPS:
            errors.append(f"Invalid rig_group '{rg}' on layer '{lyr.get('id')}'")
        rel = lyr.get("file", "")
        lp = pack_dir / rel
        if not lp.is_file():
            errors.append(f"Missing layer PNG: {rel}")
            continue
        try:
            with Image.open(lp) as im:
                if im.mode != "RGBA":
                    errors.append(f"Layer '{rel}' is mode {im.mode}, expected RGBA")
                if im.size != (cw, ch):
                    errors.append(f"Layer '{rel}' size {im.size} != canvas {(cw, ch)}")
        except Exception as e:
            errors.append(f"Cannot read layer PNG '{rel}': {e}")

    for recommended in ("face", "front hair"):
        if recommended not in roles_seen:
            warnings.append(f"Recommended layer role '{recommended}' not present")

    # 4. SHA-256 & byte-size manifest verification + unlisted file detection
    manifest_files = manifest.get("files", [])
    if not isinstance(manifest_files, list) or len(manifest_files) == 0:
        errors.append("manifest.json 'files' array is missing or empty; integrity cannot be verified")
    listed_paths = set()
    verified_hashes = 0
    for rec in manifest_files:
        rel = rec.get("path", "")
        listed_paths.add(rel)
        fp = pack_dir / rel
        if not fp.is_file():
            errors.append(f"Manifest file missing on disk: {rel}")
            continue
        actual_bytes = fp.stat().st_size
        if actual_bytes != rec.get("bytes"):
            errors.append(f"Byte-size mismatch for {rel}: expected {rec.get('bytes')}, got {actual_bytes}")
            continue
        actual_sha = sha256_file(fp)
        if actual_sha != rec.get("sha256"):
            errors.append(f"SHA-256 mismatch for {rel}: expected {rec.get('sha256')}, got {actual_sha}")
            continue
        verified_hashes += 1

    # Detect untracked files inside pack_dir
    for fp in pack_dir.rglob("*"):
        if fp.is_file() and fp.name != "manifest.json":
            rel = fp.relative_to(pack_dir).as_posix()
            if rel not in listed_paths:
                warnings.append(f"Unlisted file in pack (not covered by manifest.json): {rel}")

    return {
        "ok": len(errors) == 0,
        "pack_dir": str(pack_dir),
        "character_id": cid,
        "redistributable": bool(lic.get("redistributable")),
        "layer_count": len(layers),
        "verified_files": verified_hashes,
        "errors": errors,
        "warnings": warnings,
    }


def main():
    ap = argparse.ArgumentParser(description="Validate a DEMON Unified Character Pack v1")
    ap.add_argument("pack_dir", help="Path to Character Pack directory")
    ap.add_argument("--require-public-safe", action="store_true", help="Fail if license.redistributable is false")
    args = ap.parse_args()

    res = validate_character_pack(Path(args.pack_dir), require_public_safe=args.require_public_safe)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
