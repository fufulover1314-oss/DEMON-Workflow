"""
DEMON-Workflow · Public Release Privacy, Secret, Copyright & Provenance Scanner
Audits a candidate public repository directory to verify:
  1. Zero forbidden secret files (.env, *.key, *.pem, model weights) or hardcoded API keys
  2. Zero leaked personal host paths (e.g. C:\\Users\\...) or wrong character aliases
  3. Zero scattered private-marked JSON files (`"redistributable": false` or private-only license markers)
  4. Zero unauthorized characters in `runtime/characters/` (only approved official mascots `aria` & `shio`)
  5. Strict `character_id` consistency between `runtime/characters/<dir>/`, `rig_manifest.json`, and `expressions_rig.json`
  6. Every Character Pack passes strict `--require-public-safe` validation (non-empty SHA-256 manifest + open license)
  7. Every public image/PSD media file in the repository is registered in `schemas/public_media_manifest.json`
     with exact SHA-256 & byte-size match (empty manifest or unregistered/tampered media -> FAIL!)
  8. Optional `--verify-provenance`: deterministically rebuilds procedural CC0/MIT Aria assets from
     `tools/generate_open_sample_psd.py` and pixel-verifies every layer PNG (blocks manifest-rewrite spoofing!)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from pack_validator import validate_character_pack  # noqa: E402

TEXT_EXTS = {".md", ".py", ".js", ".html", ".css", ".json", ".txt", ".yml", ".yaml", ".toml", ".sh", ".bat"}
MEDIA_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".psd", ".gif", ".bmp", ".mp3", ".wav", ".ogg"}
APPROVED_PUBLIC_RUNTIME_CHARS = {"aria", "shio"}

FORBIDDEN_FILE_PATTERNS = [
    re.compile(r"^\.env(\.(?!example$|template$).+)?$", re.IGNORECASE),
    re.compile(r"\.(pem|key|safetensors|ckpt|pt|pth|onnx|bin)$", re.IGNORECASE),
    re.compile(r"(frieren|demon_seethrough|demon_private|frieren_private)", re.IGNORECASE),
]
FORBIDDEN_CONTENT_PATTERNS = [
    ("api_key_like", re.compile(r"\b(sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_-]{20,}|ghp_[A-Za-z0-9]{20,})\b")),
    ("personal_windows_path", re.compile(r"[A-Za-z]:[/\\]Users[/\\][^/\\\s\"']+", re.IGNORECASE)),
    ("wrong_character_alias", re.compile(r"乌尔蒂娜")),
]
PRIVATE_JSON_MARKERS = (
    "private local use only",
    "private local workflow reproduction test only",
    "do not publish",
    "non-redistributable",
)


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _scan_json_for_private_markers(obj, rel: str, errors: list[str]) -> None:
    if isinstance(obj, dict):
        if obj.get("redistributable") is False:
            errors.append(f"Private JSON marker (`redistributable: false`) found in {rel}")
        for k, v in obj.items():
            if k == "license" and isinstance(v, str) and any(m in v.lower() for m in PRIVATE_JSON_MARKERS):
                errors.append(f"Private license marker '{v}' found in {rel}")
            _scan_json_for_private_markers(v, rel, errors)
    elif isinstance(obj, list):
        for item in obj:
            _scan_json_for_private_markers(item, rel, errors)
    elif isinstance(obj, str):
        low = obj.lower()
        for m in PRIVATE_JSON_MARKERS:
            if m in low:
                errors.append(f"Private notice marker '{m}' found in {rel}")
                break


def verify_aria_procedural_provenance(repo_root: Path) -> list[str]:
    """
    Rebuild CC0/MIT Aria from `tools/generate_open_sample_psd.py` into a temp dir and pixel-verify
    both `examples/open_mascot_aria/layers/*.png` and `runtime/characters/aria/assets/layers/*.png`
    so replacing a texture AND rewriting `public_media_manifest.json` can NEVER bypass provenance!
    """
    errors: list[str] = []
    from generate_open_sample_psd import build_open_sample
    from pack_builder import build_character_pack
    from seethrough_psd_repair import repair_seethrough_psd

    with tempfile.TemporaryDirectory(prefix="demon_prov_") as td:
        tmp = Path(td)
        raw_psd = tmp / "aria_raw.psd"
        rep_psd = tmp / "aria_repaired.psd"
        rebuilt_v1 = tmp / "rebuilt_v1"
        rebuilt_v2 = tmp / "rebuilt_v2"

        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            build_open_sample(raw_psd)
            repair_seethrough_psd(raw_psd, rep_psd, merge_lr_for_anime25d=True)
            build_character_pack(
                rep_psd, rebuilt_v1,
                character_id="open_mascot_aria", name_zh="艾莉娅", name_en="Aria",
                redistributable=True, asset_license="CC0-1.0 / MIT",
            )

        # Verify examples/open_mascot_aria/layers/*.png
        ex_layers = repo_root / "examples" / "open_mascot_aria" / "layers"
        for lp in sorted(ex_layers.glob("*.png")):
            ref = rebuilt_v1 / "layers" / lp.name
            if not ref.is_file():
                errors.append(f"Provenance failure: unexpected example layer '{lp.name}'")
                continue
            a1 = np.array(Image.open(lp).convert("RGBA"), dtype=np.int16)
            a2 = np.array(Image.open(ref).convert("RGBA"), dtype=np.int16)
            if a1.shape != a2.shape or int(np.abs(a1[:, :, 3] - a2[:, :, 3]).max()) > 0 or int(np.abs(a1[:, :, :3] - a2[:, :, :3]).max()) > 1:
                errors.append(f"Provenance mismatch on examples/open_mascot_aria/layers/{lp.name}")

        # Rebuild runtime/characters/aria via v2_pack_compiler.py (--no-esrgan) and pixel-verify all layers + anchor
        r = subprocess.run(
            [
                sys.executable, "-B", str(TOOLS_DIR / "v2_pack_compiler.py"),
                "--psd", str(rep_psd), "--out-dir", str(rebuilt_v2),
                "--id", "aria", "--name-zh", "艾莉娅", "--name-en", "Aria",
                "--theme", "daylight", "--no-esrgan",
            ],
            capture_output=True, text=True, check=False,
        )
        if r.returncode != 0:
            errors.append(f"Provenance rebuild of runtime Aria failed: {r.stderr[:200]}")
            return errors

        rt_aria = repo_root / "runtime" / "characters" / "aria"
        for sub_rel in ("assets/layers", "stage0"):
            d_actual = rt_aria / sub_rel
            d_ref = rebuilt_v2 / sub_rel
            for fp in sorted(d_actual.glob("*.png")):
                ref = d_ref / fp.name
                if not ref.is_file():
                    errors.append(f"Provenance failure: unexpected runtime Aria PNG '{sub_rel}/{fp.name}'")
                    continue
                a1 = np.array(Image.open(fp).convert("RGBA"), dtype=np.int16)
                a2 = np.array(Image.open(ref).convert("RGBA"), dtype=np.int16)
                if a1.shape != a2.shape or int(np.abs(a1[:, :, 3] - a2[:, :, 3]).max()) > 0 or int(np.abs(a1[:, :, :3] - a2[:, :, :3]).max()) > 2:
                    errors.append(f"Provenance pixel tamper detected on runtime/characters/aria/{sub_rel}/{fp.name}")

    return errors


def audit_repo(repo_root: Path, *, verify_provenance: bool = False, check_lf: bool = False) -> dict:
    errors: list[str] = []
    checked_files = 0
    checked_packs = 0
    checked_media = 0

    # 1. Load & validate public_media_manifest.json (MUST exist and be non-empty!)
    media_man_path = repo_root / "schemas" / "public_media_manifest.json"
    approved_media: dict[str, dict] = {}
    if not media_man_path.is_file():
        errors.append("Missing schemas/public_media_manifest.json (required to verify all public media files)")
    else:
        try:
            m_obj = json.loads(media_man_path.read_text(encoding="utf-8"))
            files_dict = m_obj.get("files", {})
            if not isinstance(files_dict, dict) or len(files_dict) == 0:
                errors.append("schemas/public_media_manifest.json 'files' map is empty; refusing empty media manifest")
            else:
                approved_media = files_dict
        except Exception as e:
            errors.append(f"Invalid schemas/public_media_manifest.json: {e}")

    seen_media: set[str] = set()

    for fp in sorted(repo_root.rglob("*")):
        if not fp.is_file():
            continue
        if ".git" in fp.parts or "__pycache__" in fp.parts:
            continue
        rel = fp.relative_to(repo_root).as_posix()
        checked_files += 1

        if rel == "tools/audit_public_repo.py":
            continue

        for pat in FORBIDDEN_FILE_PATTERNS:
            if pat.search(fp.name) or pat.search(rel):
                errors.append(f"Forbidden file/path pattern matched: {rel}")

        # Optional strict LF line-ending check (prevents Windows CRLF breaking Linux/macOS SHA-256 manifests)
        if check_lf and (
            (fp.suffix.lower() in TEXT_EXTS and fp.suffix.lower() not in {".bat", ".cmd"})
            or fp.name in {"LICENSE", ".gitignore", ".gitattributes", ".env.example"}
        ):
            if b"\r\n" in fp.read_bytes():
                errors.append(f"CRLF line ending detected (expected LF): {rel}")

        # Scan text & JSON contents
        if fp.suffix.lower() in TEXT_EXTS:
            try:
                text = fp.read_text(encoding="utf-8", errors="ignore")
            except Exception as e:
                errors.append(f"Unreadable text file {rel}: {e}")
                continue
            for label, pat in FORBIDDEN_CONTENT_PATTERNS:
                m = pat.search(text)
                if m:
                    errors.append(f"[{label}] matched in {rel}: '{m.group(0)[:48]}'")

            if fp.suffix.lower() == ".json" and not rel.startswith("schemas/") and not (rel.startswith("templates/") and fp.name.endswith(".template.json")):
                try:
                    jobj = json.loads(text)
                    _scan_json_for_private_markers(jobj, rel, errors)
                except Exception as e:
                    errors.append(f"Malformed JSON in {rel}: {e}")

        # Verify every image/media file against public_media_manifest.json
        if fp.suffix.lower() in MEDIA_EXTS:
            checked_media += 1
            seen_media.add(rel)
            if rel not in approved_media:
                errors.append(f"Unregistered media file not in public_media_manifest.json: {rel}")
            else:
                rec = approved_media[rel]
                actual_bytes = fp.stat().st_size
                actual_sha = sha256_file(fp)
                if actual_bytes != rec.get("bytes") or actual_sha != rec.get("sha256"):
                    errors.append(f"Tampered or mismatched public media hash: {rel}")

        # Validate v1 Character Packs
        if fp.name == "character.json":
            pack_dir = fp.parent
            checked_packs += 1
            res = validate_character_pack(pack_dir, require_public_safe=True)
            if not res["ok"]:
                errors.append(f"Character Pack failed public-safe validation ({pack_dir.relative_to(repo_root).as_posix()}): {res['errors']}")

    # Ensure no missing files listed in public_media_manifest.json
    for rel_listed in sorted(approved_media.keys()):
        if rel_listed not in seen_media:
            errors.append(f"Missing media file listed in public_media_manifest.json: {rel_listed}")

    # Validate runtime/characters/* directories & expressions_rig.json consistency
    rt_chars = repo_root / "runtime" / "characters"
    if rt_chars.is_dir():
        for cdir in sorted(d for d in rt_chars.iterdir() if d.is_dir()):
            cname = cdir.name
            if cname not in APPROVED_PUBLIC_RUNTIME_CHARS:
                errors.append(f"Unapproved runtime character directory in public repo: runtime/characters/{cname}")
            elif cname != "aria" and not (cdir / "ASSET_LICENSE.md").is_file():
                errors.append(f"Missing ASSET_LICENSE.md in approved official mascot runtime/characters/{cname}")
            man_p = cdir / "assets" / "rig_manifest.json"
            if not man_p.is_file():
                errors.append(f"Missing rig_manifest.json in runtime/characters/{cname}")
            else:
                mdata = json.loads(man_p.read_text(encoding="utf-8"))
                if mdata.get("character_id") != cname:
                    errors.append(f"rig_manifest.json character_id '{mdata.get('character_id')}' != folder '{cname}'")
                extras = mdata.get("extras") or {}
                if isinstance(extras, dict):
                    for ex_rel in (
                        (extras.get("halo") or {}).get("back", {}).get("path"),
                        (extras.get("halo") or {}).get("front", {}).get("path"),
                        (extras.get("sunglasses") or {}).get("path"),
                        (extras.get("scene") or {}).get("background"),
                        (extras.get("scene") or {}).get("foreground"),
                    ):
                        if ex_rel and not (cdir / ex_rel).is_file():
                            errors.append(f"rig_manifest.json extras references missing file '{ex_rel}' in {cname}")
            erig_p = cdir / "expressions_rig.json"
            if erig_p.is_file():
                edata = json.loads(erig_p.read_text(encoding="utf-8"))
                if edata.get("character_id") != cname:
                    errors.append(f"expressions_rig.json character_id '{edata.get('character_id')}' != folder '{cname}'")
                for pk, pv in (edata.get("presets") or {}).items():
                    ov = pv.get("overlay")
                    if ov and not (cdir / ov).is_file():
                        errors.append(f"expressions_rig.json preset '{pk}' references missing overlay '{ov}'")
                    er = pv.get("eye_rig") or {}
                    if isinstance(er, dict):
                        for side in ("L", "R"):
                            sk = (er.get(side) or {}).get("skin")
                            if sk and not (cdir / sk).is_file():
                                errors.append(f"expressions_rig.json preset '{pk}' references missing eye_rig skin '{sk}'")

    # Optional runtime/data leftover check
    if (repo_root / "runtime" / "data").exists():
        errors.append("Runtime user memory directory runtime/data/ must not be committed to public repo")

    if verify_provenance:
        errors.extend(verify_aria_procedural_provenance(repo_root))

    return {
        "ok": len(errors) == 0,
        "repo_root": str(repo_root),
        "checked_files": checked_files,
        "checked_media_files": checked_media,
        "checked_character_packs": checked_packs,
        "provenance_verified": verify_provenance,
        "lf_checked": check_lf,
        "errors": errors,
    }


def main():
    ap = argparse.ArgumentParser(description="Audit public repository candidate for secrets, personal paths, copyright safety, and asset provenance")
    ap.add_argument("repo_root", nargs="?", default=".", help="Repository root directory")
    ap.add_argument("--verify-provenance", action="store_true", help="Deterministically rebuild CC0 Aria assets and pixel-verify against repo files")
    ap.add_argument("--check-lf", action="store_true", help="Fail if any tracked-style text/JSON file uses CRLF line endings instead of LF")
    args = ap.parse_args()
    res = audit_repo(Path(args.repo_root).resolve(), verify_provenance=args.verify_provenance, check_lf=args.check_lf)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
