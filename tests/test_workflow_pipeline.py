"""
Comprehensive automated test suite for DEMON-Workflow V2.5 production pipeline & release safety.
Uses ONLY synthetic / original procedural CC0/MIT test assets — zero copyrighted files required!
Covers:
  01. Source portrait inspection & pure-white See-through preparation
  02. PSD repair (garment Z-order preservation, facial fix, RGBA TRANSPARENCY_MASK, missing --src fail)
  03. End-to-end CLI build/validate, SHA-256 tamper detection, empty manifest rejection
  04. Public-safety gate (redistributable=false & private-only license blocking)
  05. V2.5 WebGL2 compiler + pure-white 512x512 Stage-0 anchor export
  06. Provider credential isolation (OpenAI vs DeepSeek) & offline mock zero-network guarantee
  07. CharacterMemory deadlock-free concurrency (RLock) + full `/api/brain/reset` clearing
  08. Stage-0 expression patcher: rejects missing/blank/duplicate-neutral, writes `expressions_rig.json`,
      and rolls back 100% atomically on bad sheet or locked final `expressions_rig.json`
  09. Public repo compliance & anti-tamper provenance scanner (real repo PASS + adversarial counterexamples FAIL)
  10. Universal Stage-0 prompt kit generator (Doubao/Jimeng + Gemini Web/GPT + mocked --auto-deepseek)
  11. Expression patcher Doubao compatibility (.jpg/.webp, dividers, corner watermarks, single-slot overrides, shift)
  12. Cross-platform LF line endings (.gitattributes + CI workflow + Aria manifest LF hashes + CRLF pack-input normalization)
  13. Upgraded cross-session Memory Bank (v1 migration, restart recall injected into outbound LLM payload, question guard, CRUD & reset)
  14. Stage-0 profile auto-install, rich personality prompt compilation, pending-profile detection, CLI install-profile & hot reload
  15. Stage -1 normalization routing (auto/keep/rebuild), EXIF transpose, white-garment border flood-fill, blocked multi-person/back-only
  16. Stage -1 resume/import, corrupt-file rejection, API missing-key fallback, mocked API adapter, retry budget, anti-drift & lock
  17. See-through dual entrypoint (`inference/scripts/inference_psd.py` & legacy) with spaces in path + `repair-psd` raw-original guard
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

REPO_ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO_ROOT / "tools"
RUNTIME_DIR = REPO_ROOT / "runtime"
for d in (TOOLS_DIR, RUNTIME_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

from audit_public_repo import audit_repo  # noqa: E402
from generate_open_sample_psd import build_open_sample  # noqa: E402
from pack_builder import build_character_pack  # noqa: E402
from pack_validator import validate_character_pack  # noqa: E402
from seethrough_psd_repair import repair_seethrough_psd  # noqa: E402
from source_prep import batch_prepare, inspect_image  # noqa: E402
import server as rt_server  # noqa: E402
import v2_expression_patcher as patcher  # noqa: E402


def _dir_fingerprint(root: Path) -> dict[str, str]:
    out = {}
    for fp in sorted(root.rglob("*")):
        if fp.is_file() and "__pycache__" not in fp.parts:
            out[fp.relative_to(root).as_posix()] = hashlib.sha256(fp.read_bytes()).hexdigest()
    return out


class TestDemonWorkflowPipeline(unittest.TestCase):
    def test_01_source_inspect_and_white_prep(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rgba_src = root / "portrait.png"
            im = Image.new("RGBA", (900, 1200), (0, 0, 0, 0))
            for y in range(200, 1000):
                for x in range(300, 600):
                    im.putpixel((x, y), (120, 180, 240, 255))
            im.save(rgba_src)

            info = inspect_image(rgba_src)
            self.assertTrue(info["ok"])
            self.assertEqual(info["background_type"], "transparent")

            out_dir = root / "prepped"
            res = batch_prepare(root, out_dir, max_side=800)
            self.assertEqual(res["count"], 1)
            self.assertEqual(res["ok_count"], 1)
            prep_png = Path(res["items"][0]["prepared_file"])
            self.assertTrue(prep_png.is_file())
            self.assertEqual(prep_png.name, "portrait_seethrough_ready.png")
            with Image.open(prep_png) as out_im:
                self.assertEqual(out_im.mode, "RGB")
                self.assertEqual(out_im.size, (600, 800))
                self.assertEqual(out_im.getpixel((0, 0)), (255, 255, 255))

    def test_02_psd_repair_preserves_garment_order_fixes_facial_and_rejects_missing_src(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw_psd = PSDImage.new("RGBA", (512, 512))

            def add_box(name: str, box: tuple[int, int, int, int], rgba: tuple[int, int, int, int], noise_pt=None):
                im = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
                for y in range(box[1], box[3]):
                    for x in range(box[0], box[2]):
                        im.putpixel((x, y), rgba)
                if noise_pt:
                    im.putpixel(noise_pt, (255, 0, 0, 255))
                bb = im.getbbox()
                pl = PixelLayer.frompil(im.crop(bb), raw_psd, name, top=bb[1], left=bb[0])
                pl.name = name

            add_box("back hair", (140, 80, 370, 480), (80, 120, 200, 255), noise_pt=(10, 10))
            add_box("topwear", (180, 250, 330, 440), (60, 60, 80, 255))
            add_box("bottomwear", (160, 340, 350, 490), (40, 30, 50, 255))
            add_box("eyebrow-l", (270, 140, 305, 146), (50, 50, 90, 255))
            add_box("eyebrow-r", (205, 140, 240, 146), (50, 50, 90, 255))
            add_box("face", (190, 100, 320, 240), (255, 230, 220, 255))
            add_box("eyewhite-r", (208, 160, 238, 180), (255, 255, 255, 255))
            add_box("eyewhite-l", (272, 160, 302, 180), (255, 255, 255, 255))
            add_box("eyelash-r", (205, 158, 240, 166), (20, 20, 40, 255))
            add_box("eyelash-l", (270, 158, 305, 166), (20, 20, 40, 255))
            add_box("front hair", (175, 80, 335, 190), (100, 150, 235, 255))
            add_box("irides-r", (216, 162, 230, 178), (40, 90, 200, 255))
            add_box("irides-l", (280, 162, 294, 178), (40, 90, 200, 255))

            raw_path = root / "raw.psd"
            out_path = root / "repaired.psd"
            raw_psd.save(raw_path)

            # Missing --src MUST fail loudly instead of silently returning success!
            with self.assertRaises(FileNotFoundError):
                repair_seethrough_psd(raw_path, out_path, src_image=root / "does_not_exist.png")

            proc_bad = subprocess.run(
                [sys.executable, "-B", str(TOOLS_DIR / "demon_workflow.py"), "repair-psd", "--psd", str(raw_path), "--out", str(out_path), "--src", str(root / "missing.png")],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(proc_bad.returncode, 0)

            res = repair_seethrough_psd(raw_path, out_path, merge_lr_for_anime25d=True)
            order = res["ordered_layers_bottom_to_top"]
            self.assertLess(order.index("topwear"), order.index("bottomwear"))
            self.assertLess(order.index("face"), order.index("eyewhite"))
            self.assertLess(order.index("eyewhite"), order.index("irides"))
            self.assertLess(order.index("irides"), order.index("eyelash"))
            self.assertLess(order.index("eyelash"), order.index("eyebrow"))
            self.assertLess(order.index("eyebrow"), order.index("front hair"))
            self.assertGreaterEqual(res["noise_islands_removed"], 1)

            rep = PSDImage.open(out_path)
            self.assertEqual(rep.channels, 4)
            for lyr in rep:
                ch_ids = [ci.id.value for ci in lyr._record.channel_info]
                self.assertIn(-1, ch_ids)
                self.assertNotIn(-2, ch_ids)

    def test_03_end_to_end_cli_pack_build_validate_tamper_and_empty_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sample_psd = root / "aria.psd"
            sample_png = root / "aria.png"
            build_open_sample(sample_psd, preview_png=sample_png)

            pack_dir = root / "pack_aria"
            work_dir = root / "work"
            cli = TOOLS_DIR / "demon_workflow.py"
            proc = subprocess.run(
                [
                    sys.executable, "-B", str(cli), "run-from-psd",
                    "--psd", str(sample_psd),
                    "--src", str(sample_png),
                    "--out-dir", str(pack_dir),
                    "--work-dir", str(work_dir),
                    "--id", "open_mascot_aria",
                    "--name-zh", "艾莉娅",
                    "--name-en", "Aria",
                    "--redistributable",
                    "--license", "CC0-1.0 / MIT",
                    "--require-public-safe",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, f"CLI failed:\n{proc.stdout}\n{proc.stderr}")
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["validation"]["errors"], [])

            # Empty manifest.files MUST fail validation!
            man_file = pack_dir / "manifest.json"
            orig_man = man_file.read_text(encoding="utf-8")
            m_obj = json.loads(orig_man)
            m_obj["files"] = []
            man_file.write_text(json.dumps(m_obj), encoding="utf-8")
            empty_res = validate_character_pack(pack_dir, require_public_safe=True)
            self.assertFalse(empty_res["ok"])
            self.assertTrue(any("empty" in e.lower() for e in empty_res["errors"]))
            man_file.write_text(orig_man, encoding="utf-8")

            # Tamper a single byte in character.json and verify SHA-256 validator catches it!
            char_file = pack_dir / "character.json"
            char_file.write_text(char_file.read_text(encoding="utf-8") + " ", encoding="utf-8")
            tampered = validate_character_pack(pack_dir)
            self.assertFalse(tampered["ok"])
            self.assertTrue(any("mismatch" in e.lower() for e in tampered["errors"]))

    def test_04_public_safety_gate_blocks_private_pack_and_private_license(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            psd = root / "priv.psd"
            build_open_sample(psd)
            pack_dir = root / "pack_priv"
            build_character_pack(
                psd, pack_dir,
                character_id="private_test_char",
                name_zh="测试角色",
                name_en="PrivateTest",
                redistributable=False,
            )
            self.assertTrue(validate_character_pack(pack_dir, require_public_safe=False)["ok"])
            pub_res = validate_character_pack(pack_dir, require_public_safe=True)
            self.assertFalse(pub_res["ok"])
            self.assertTrue(any("redistributable=false" in e for e in pub_res["errors"]))

            # Even if redistributable=True, a "Private Local Use Only" asset_license MUST fail public-safe gate!
            pack_bad_lic = root / "pack_bad_lic"
            build_character_pack(
                psd, pack_bad_lic,
                character_id="private_lic_char",
                name_zh="私用许可",
                name_en="PrivLic",
                redistributable=True,
                asset_license="Private Local Use Only",
            )
            bad_lic_res = validate_character_pack(pack_bad_lic, require_public_safe=True)
            self.assertFalse(bad_lic_res["ok"])
            self.assertTrue(any("asset_license" in e for e in bad_lic_res["errors"]))

    def test_05_v25_webgl2_compiler_exports_rig_and_pure_white_stage0_anchor(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw_psd = root / "sample.psd"
            rep_psd = root / "repaired.psd"
            out_char = root / "compiled_aria"
            build_open_sample(raw_psd)
            repair_seethrough_psd(raw_psd, rep_psd, merge_lr_for_anime25d=True)

            proc = subprocess.run(
                [
                    sys.executable, "-B", str(TOOLS_DIR / "v2_pack_compiler.py"),
                    "--psd", str(rep_psd),
                    "--out-dir", str(out_char),
                    "--id", "sample_aria",
                    "--name-zh", "测试艾莉娅",
                    "--name-en", "SampleAria",
                    "--theme", "daylight",
                    "--no-esrgan",
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, f"v2_pack_compiler failed:\n{proc.stdout}\n{proc.stderr}")
            man_path = out_char / "assets" / "rig_manifest.json"
            self.assertTrue(man_path.is_file())
            man = json.loads(man_path.read_text(encoding="utf-8"))
            self.assertEqual(man["schema_version"], 2)
            self.assertGreaterEqual(man["face_rect"]["h"], 240)
            self.assertIn("stage0_anchor_box", man)

            anchor_path = out_char / "stage0" / "face_anchor_512.png"
            self.assertTrue(anchor_path.is_file())
            with Image.open(anchor_path) as aim:
                self.assertEqual(aim.size, (512, 512))
                self.assertEqual(aim.getpixel((0, 0)), (255, 255, 255))

    def test_06_provider_credential_isolation_and_offline_mock_no_network(self):
        # 1. OpenAI key alone -> OpenAI endpoint (NEVER DeepSeek!)
        oa = rt_server.resolve_llm_provider({"OPENAI_API_KEY": "test_openai_dummy_token_value"})
        self.assertEqual(oa["provider"], "openai")
        self.assertEqual(oa["base_url"], "https://api.openai.com/v1")
        self.assertEqual(oa["api_key"], "test_openai_dummy_token_value")
        self.assertFalse(oa["mock"])

        # 2. DeepSeek key alone -> DeepSeek endpoint (NEVER OpenAI!)
        ds = rt_server.resolve_llm_provider({"DEEPSEEK_API_KEY": "test_deepseek_dummy_token_value"})
        self.assertEqual(ds["provider"], "deepseek")
        self.assertEqual(ds["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(ds["api_key"], "test_deepseek_dummy_token_value")
        self.assertFalse(ds["mock"])

        # 3. DeepSeek explicit URL + ONLY OpenAI key -> MUST NOT leak OpenAI key to DeepSeek!
        cross = rt_server.resolve_llm_provider({
            "LLM_BASE_URL": "https://api.deepseek.com/v1",
            "OPENAI_API_KEY": "test_openai_dummy_token_value",
        })
        self.assertTrue(cross["mock"])
        self.assertEqual(cross["api_key"], "")

        # 4. Placeholder or missing keys -> offline mock + default mute with zero TTS network calls!
        off = rt_server.resolve_llm_provider({"DEEPSEEK_API_KEY": "your_deepseek_api_key_here"})
        self.assertTrue(off["mock"])
        brain = rt_server.StandaloneCharacterBrain("aria", {"display_name": {"zh": "艾莉娅"}}, {}, {}, mock=True)
        self.assertEqual(brain.voice_mode, "mute")
        with mock.patch.object(brain, "_synth_edge_tts", side_effect=AssertionError("Offline mock must not call Edge-TTS")), \
             mock.patch.object(brain, "_synth_voicevox", side_effect=AssertionError("Offline mock must not call VOICEVOX")):
            res = brain.chat("你好", skip_tts=False)
            self.assertEqual(res["audio_path"], "")
            self.assertEqual(res["tts_engine"], "")

    def test_07_memory_no_deadlock_concurrency_and_full_reset(self):
        with tempfile.TemporaryDirectory() as td:
            mem = rt_server.CharacterMemory(Path(td) / "mem_aria.json")

            def worker(idx: int):
                mem.record_note(f"记住测试笔记编号_{idx}")
                mem.add_bond(2, "chat")
                _ = mem.snapshot()

            t0 = time.monotonic()
            with ThreadPoolExecutor(max_workers=6) as ex:
                futs = [ex.submit(worker, i) for i in range(18)]
                for f in futs:
                    f.result(timeout=5.0)
            self.assertLess(time.monotonic() - t0, 5.0)
            snap = mem.snapshot()
            self.assertGreater(snap["bond"], 20)
            self.assertGreater(len(snap["notes"]), 0)
            self.assertEqual(snap["total_chats"], 18)

            # Reset MUST wipe notes, bond, and counters both in memory AND persisted on disk!
            fresh = mem.reset()
            self.assertEqual(fresh["bond"], 20)
            self.assertEqual(fresh["notes"], [])
            self.assertEqual(fresh["total_chats"], 0)
            reloaded = rt_server.CharacterMemory(Path(td) / "mem_aria.json").snapshot()
            self.assertEqual(reloaded["notes"], [])
            self.assertEqual(reloaded["bond"], 20)

    def test_08_stage0_expression_patcher_validation_generation_and_atomic_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            char_copy = root / "aria_custom"
            shutil.copytree(REPO_ROOT / "runtime" / "characters" / "aria", char_copy)
            # Update character_id in manifest so it acts as a custom character
            mp = char_copy / "assets" / "rig_manifest.json"
            mdata = json.loads(mp.read_text(encoding="utf-8"))
            mdata["character_id"] = "aria_custom"
            mp.write_text(json.dumps(mdata, ensure_ascii=False, indent=2), encoding="utf-8")
            (char_copy / "expressions_rig.json").unlink()

            anchor_im = Image.open(char_copy / "stage0" / "face_anchor_512.png").convert("RGB")

            # Case A: Missing sheets -> MUST fail cleanly!
            empty_dir = root / "s0_empty"
            empty_dir.mkdir()
            with self.assertRaises(patcher.PatchValidationError):
                patcher.patch_character_expressions("aria_custom", empty_dir, char_dir=char_copy, skip_esrgan=True)

            # Case B: Pure-white blank sheet -> MUST fail cleanly!
            blank_dir = root / "s0_blank"
            blank_dir.mkdir()
            Image.new("RGB", (1024, 1024), (255, 255, 255)).save(blank_dir / "batch1_raw.png")
            with self.assertRaises(patcher.PatchValidationError):
                patcher.patch_character_expressions("aria_custom", blank_dir, char_dir=char_copy, skip_esrgan=True)

            # Case C: 4x unmodified duplicate neutral face -> MUST fail cleanly!
            dup_dir = root / "s0_dup"
            dup_dir.mkdir()
            grid_dup = Image.new("RGB", (1024, 1024), (255, 255, 255))
            for idx in range(4):
                grid_dup.paste(anchor_im, ((idx % 2) * 512, (idx // 2) * 512))
            grid_dup.save(dup_dir / "batch1_raw.png")
            with self.assertRaises(patcher.PatchValidationError):
                patcher.patch_character_expressions("aria_custom", dup_dir, char_dir=char_copy, skip_esrgan=True)

            # Case D: Valid 4 distinct synthetic expressions -> succeeds & writes expressions_rig.json!
            good_dir = root / "s0_good"
            good_dir.mkdir()
            grid_good = Image.new("RGB", (1024, 1024), (255, 255, 255))
            for idx, color in enumerate([(235, 110, 145), (90, 165, 235), (80, 75, 130), (240, 165, 95)]):
                t = anchor_im.copy()
                d = ImageDraw.Draw(t)
                # Paint distinct expression marks inside inner face (blush / forehead shadow / mouth variation)
                if idx == 0:
                    d.ellipse([175, 265, 225, 295], fill=color)
                    d.ellipse([285, 265, 335, 295], fill=color)
                    d.arc([230, 325, 282, 355], 10, 170, fill=(50, 30, 40), width=4)
                elif idx == 1:
                    d.ellipse([180, 260, 225, 290], fill=color)
                    d.ellipse([285, 260, 330, 290], fill=color)
                    d.arc([230, 335, 282, 365], 190, 350, fill=(50, 30, 40), width=4)
                elif idx == 2:
                    d.rectangle([165, 155, 345, 225], fill=color)
                    d.ellipse([226, 322, 286, 365], fill=(175, 85, 100), outline=(40, 25, 35), width=3)
                else:
                    d.ellipse([185, 225, 215, 255], fill=(35, 35, 45))
                    d.ellipse([295, 225, 325, 255], fill=(35, 35, 45))
                grid_good.paste(t, ((idx % 2) * 512, (idx // 2) * 512))
            grid_good.save(good_dir / "batch1_raw.png")

            res = patcher.patch_character_expressions("aria_custom", good_dir, char_dir=char_copy, skip_esrgan=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["overlays_compiled"], 4)
            erig_p = char_copy / "expressions_rig.json"
            self.assertTrue(erig_p.is_file())
            erig = json.loads(erig_p.read_text(encoding="utf-8"))
            self.assertEqual(erig["character_id"], "aria_custom")
            for k in ("c02", "c03", "c04", "c05"):
                self.assertIn(k, erig["presets"])
                ov_rel = erig["presets"][k]["overlay"]
                self.assertTrue((char_copy / ov_rel).is_file())

            fp_before = _dir_fingerprint(char_copy)

            # Case E: Submitting bad sheet afterward MUST leave existing valid files bit-for-bit untouched!
            with self.assertRaises(patcher.PatchValidationError):
                patcher.patch_character_expressions("aria_custom", blank_dir, char_dir=char_copy, skip_esrgan=True)
            self.assertEqual(_dir_fingerprint(char_copy), fp_before)

            # Case F: Simulate locked/PermissionError on final `expressions_rig.json` write -> FULL atomic rollback!
            orig_open = Path.open

            def failing_open(self_p: Path, mode: str = "r", *a, **kw):
                if "w" in mode and self_p.name == "expressions_rig.json":
                    raise PermissionError("Simulated OS file lock on expressions_rig.json")
                return orig_open(self_p, mode, *a, **kw)

            # Modify grid slightly so staged overlays differ from fp_before; lock failure MUST roll them ALL back!
            grid_alt = grid_good.copy()
            ImageDraw.Draw(grid_alt).ellipse([175, 265, 230, 300], fill=(250, 90, 120))
            alt_dir = root / "s0_alt"
            alt_dir.mkdir()
            grid_alt.save(alt_dir / "batch1_raw.png")

            with mock.patch.object(Path, "open", new=failing_open):
                with self.assertRaises(PermissionError):
                    patcher.patch_character_expressions("aria_custom", alt_dir, char_dir=char_copy, skip_esrgan=True)
            self.assertEqual(_dir_fingerprint(char_copy), fp_before)

    def test_09_public_repo_audit_and_anti_tamper_provenance(self):
        # 1. Real release candidate passes BOTH regular audit AND full procedural provenance rebuild!
        real_res = audit_repo(REPO_ROOT, verify_provenance=True)
        self.assertTrue(real_res["ok"], f"Public repo audit failed: {real_res['errors']}")
        self.assertGreaterEqual(real_res["checked_media_files"], 40)

        # 2. Adversarial counterexamples in an isolated temp copy MUST all be rejected!
        with tempfile.TemporaryDirectory() as td:
            copy_rc = Path(td) / "rc_copy"
            shutil.copytree(REPO_ROOT, copy_rc, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))

            # Counterexample 1: Stray scattered JSON with redistributable=false
            stray = copy_rc / "templates" / "stray_private.json"
            stray.write_text(json.dumps({"character_id": "secret", "redistributable": False}), encoding="utf-8")
            r1 = audit_repo(copy_rc)
            self.assertFalse(r1["ok"])
            self.assertTrue(any("redistributable: false" in e for e in r1["errors"]))
            stray.unlink()

            # Counterexample 2: Mismatched character_id inside runtime/characters/aria/expressions_rig.json
            erig_p = copy_rc / "runtime" / "characters" / "aria" / "expressions_rig.json"
            orig_erig = erig_p.read_text(encoding="utf-8")
            bad_erig = json.loads(orig_erig)
            bad_erig["character_id"] = "wrong_char_id"
            erig_p.write_text(json.dumps(bad_erig), encoding="utf-8")
            r2 = audit_repo(copy_rc)
            self.assertFalse(r2["ok"])
            self.assertTrue(any("wrong_char_id" in e for e in r2["errors"]))
            erig_p.write_text(orig_erig, encoding="utf-8")

            # Counterexample 3: Empty public_media_manifest.json
            mm_p = copy_rc / "schemas" / "public_media_manifest.json"
            orig_mm = mm_p.read_text(encoding="utf-8")
            mm_p.write_text(json.dumps({"schema_version": 1, "files": {}}), encoding="utf-8")
            r3 = audit_repo(copy_rc)
            self.assertFalse(r3["ok"])
            self.assertTrue(any("empty" in e.lower() for e in r3["errors"]))
            mm_p.write_text(orig_mm, encoding="utf-8")

            # Counterexample 4: Tamper Aria body.png AND spoof public_media_manifest.json -> provenance STILL catches it!
            body_p = copy_rc / "runtime" / "characters" / "aria" / "assets" / "layers" / "body.png"
            im = Image.open(body_p).convert("RGBA")
            ImageDraw.Draw(im).rectangle([580, 650, 700, 780], fill=(255, 0, 0, 255))
            im.save(body_p)
            # First direct audit catches hash mismatch
            self.assertFalse(audit_repo(copy_rc)["ok"])
            # Now spoof public_media_manifest.json with the tampered body hash
            spoof_mm = json.loads(orig_mm)
            spoof_mm["files"]["runtime/characters/aria/assets/layers/body.png"] = {
                "sha256": hashlib.sha256(body_p.read_bytes()).hexdigest(),
                "bytes": body_p.stat().st_size,
                "origin": "spoofed",
            }
            mm_p.write_text(json.dumps(spoof_mm), encoding="utf-8")
            # Provenance audit STILL catches the pixel tamper!
            r4 = audit_repo(copy_rc, verify_provenance=True)
            self.assertFalse(r4["ok"])
            self.assertTrue(any("Provenance pixel tamper" in e for e in r4["errors"]))

    def test_10_stage0_prompt_kit_generates_doubao_gemini_deepseek_packs(self):
        import stage0_prompt_kit as s0kit

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "kit_offline"
            res = s0kit.generate_stage0_kit(
                "heroine_x", "星野", "Hoshino", "原创物语", out_dir, auto_deepseek=False
            )
            self.assertTrue(res["ok"])
            self.assertFalse(res["deepseek_auto_used"])
            self.assertTrue((out_dir / "01_DEEPSEEK_CHARACTER_RESEARCH_PROMPT.md").is_file())
            zh_txt = (out_dir / "02_DOUBAO_IMAGE_PROMPTS_ZH.md").read_text(encoding="utf-8")
            en_txt = (out_dir / "03_GEMINI_GPT_IMAGE_PROMPTS_EN.md").read_text(encoding="utf-8")
            self.assertIn("豆包", zh_txt)
            self.assertIn("c02.png", zh_txt)
            self.assertIn("Gemini Web", en_txt)

            # Verify --auto-deepseek path with mocked API response (zero real network calls)
            mock_payload = {
                "character_profile": {
                    "schema_version": "2.0.0",
                    "character_id": "heroine_x",
                    "display_name": {"zh": "星野", "en": "Hoshino"},
                    "redistributable": False,
                    "personality": {"archetype": "星象馆守望少女"},
                },
                "expressions": [
                    {"id": "c02", "label": "星光得意", "zh_prompt": "星光半眯得意猫嘴", "en_prompt": "Starry smug cat smile"},
                    {"id": "c03", "label": "星屑委屈", "zh_prompt": "含泪委屈撇嘴", "en_prompt": "Teary pout"},
                    {"id": "c04", "label": "急眼大哭", "zh_prompt": "紧闭双眼哭喊", "en_prompt": "Wailing cry"},
                    {"id": "c05", "label": "宇宙放空", "zh_prompt": "极简豆豆眼", "en_prompt": "Blank dot eyes"},
                ],
            }
            out_ds = Path(td) / "kit_ds"
            with mock.patch.dict("os.environ", {"DEEPSEEK_API_KEY": "test_dummy_ds_token_123456"}), \
                 mock.patch.object(s0kit, "call_deepseek_stage0_research", return_value=mock_payload):
                res_ds = s0kit.generate_stage0_kit(
                    "heroine_x", "星野", "Hoshino", "原创物语", out_ds, auto_deepseek=True
                )
            self.assertTrue(res_ds["deepseek_auto_used"])
            self.assertTrue((out_ds / "character_profile.json").is_file())
            self.assertIn("星光半眯得意猫嘴", (out_ds / "02_DOUBAO_IMAGE_PROMPTS_ZH.md").read_text(encoding="utf-8"))

    def test_11_expression_patcher_handles_doubao_jpg_webp_singles_dividers_watermarks_and_shift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            char_copy = root / "aria_doubao"
            shutil.copytree(REPO_ROOT / "runtime" / "characters" / "aria", char_copy)
            mp = char_copy / "assets" / "rig_manifest.json"
            mdata = json.loads(mp.read_text(encoding="utf-8"))
            mdata["character_id"] = "aria_doubao"
            mp.write_text(json.dumps(mdata, ensure_ascii=False, indent=2), encoding="utf-8")
            (char_copy / "expressions_rig.json").unlink()

            anchor_im = Image.open(char_copy / "stage0" / "face_anchor_512.png").convert("RGB")
            s0_dir = root / "stage0_doubao"
            s0_dir.mkdir()

            # 1. Build a JPG 2x2 grid WITH grey divider lines AND simulated Doubao corner watermark!
            grid = Image.new("RGB", (1024, 1024), (255, 255, 255))
            for idx, col in enumerate([(235, 110, 145), (90, 165, 235), (80, 75, 130), (240, 165, 95)]):
                t = anchor_im.copy()
                d = ImageDraw.Draw(t)
                d.ellipse([180, 260, 225, 290], fill=col)
                d.ellipse([285, 260, 330, 290], fill=col)
                if idx == 2:
                    d.rectangle([165, 155, 345, 225], fill=col)
                    d.ellipse([226, 322, 286, 365], fill=(175, 85, 100), outline=(40, 25, 35), width=3)
                else:
                    d.arc([230, 325 + idx * 3, 282, 355 + idx * 3], 10, 170, fill=(45, 30, 40), width=4)
                # Stamp simulated corner watermark on bottom-right of quadrant
                d.rectangle([390, 465, 505, 505], fill=(120, 120, 120))
                grid.paste(t, ((idx % 2) * 512, (idx // 2) * 512))
            # Draw grey 4px center divider lines like ChatGPT/Doubao sometimes adds
            gd = ImageDraw.Draw(grid)
            gd.line([(512, 0), (512, 1024)], fill=(200, 200, 200), width=4)
            gd.line([(0, 512), (1024, 512)], fill=(200, 200, 200), width=4)
            grid.save(s0_dir / "batch1_raw.jpg", format="JPEG", quality=92)

            # 2. Add a single-image WEBP override for c03 AND a standalone JPG for c08 with +14px vertical shift!
            t_c03 = anchor_im.copy()
            ImageDraw.Draw(t_c03).ellipse([175, 255, 230, 295], fill=(255, 140, 170))
            ImageDraw.Draw(t_c03).arc([232, 338, 280, 362], 190, 350, fill=(55, 30, 45), width=4)
            t_c03.save(s0_dir / "c03.webp", format="WEBP", quality=92)

            t_c08_base = anchor_im.copy()
            ImageDraw.Draw(t_c08_base).ellipse([185, 220, 215, 250], fill=(255, 245, 120))
            ImageDraw.Draw(t_c08_base).ellipse([295, 220, 325, 250], fill=(255, 245, 120))
            ImageDraw.Draw(t_c08_base).ellipse([232, 328, 280, 360], fill=(205, 110, 125), outline=(45, 25, 35), width=3)
            # Apply +14px downward shift & 0.94x scale (simulating real AI framing drift!)
            t_c08_shifted = Image.new("RGB", (512, 512), (255, 255, 255))
            scaled = t_c08_base.resize((482, 482), Image.Resampling.LANCZOS)
            t_c08_shifted.paste(scaled, (15, 29))
            ImageDraw.Draw(t_c08_shifted).rectangle([380, 460, 505, 505], fill=(90, 90, 90))
            t_c08_shifted.save(s0_dir / "c08.jpg", format="JPEG", quality=92)

            res = patcher.patch_character_expressions("aria_doubao", s0_dir, char_dir=char_copy, skip_esrgan=True)
            self.assertTrue(res["ok"])
            self.assertEqual(res["overlays_compiled"], 5)  # c02, c03 (override), c04, c05, c08 (standalone shifted!)
            self.assertEqual(res["tiles"]["c03"]["source"], "c03.webp")
            self.assertEqual(res["tiles"]["c08"]["source"], "c08.jpg")
            erig = json.loads((char_copy / "expressions_rig.json").read_text(encoding="utf-8"))
            self.assertEqual(erig["character_id"], "aria_doubao")
            for k in ("c01", "c02", "c03", "c04", "c05", "c08"):
                self.assertIn(k, erig["presets"])

    def test_12_lf_line_endings_and_cross_platform_pack_hashes(self):
        # 1. Entire repo passes strict LF check & carries .gitattributes + cross-platform CI
        res = audit_repo(REPO_ROOT, check_lf=True)
        self.assertTrue(res["ok"], f"LF/audit check failed: {res['errors']}")
        self.assertTrue((REPO_ROOT / ".gitattributes").is_file())
        self.assertIn("eol=lf", (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8"))
        ci_p = REPO_ROOT / ".github" / "workflows" / "ci.yml"
        self.assertTrue(ci_p.is_file())
        ci_txt = ci_p.read_text(encoding="utf-8")
        self.assertIn("ubuntu-latest", ci_txt)
        self.assertIn("windows-latest", ci_txt)

        # 2. Aria example pack uses exact LF JSON files matching manifest.json SHA-256 & byte lengths
        aria_pack = REPO_ROOT / "examples" / "open_mascot_aria"
        for rel in (
            "animations/rig_config.json",
            "character.json",
            "expressions/expressions.json",
            "voice/voice_config.json",
            "personality/character_profile.json",
            "manifest.json",
        ):
            self.assertNotIn(b"\r\n", (aria_pack / rel).read_bytes(), f"CRLF leaked in {rel}")
        val = validate_character_pack(aria_pack, require_public_safe=True)
        self.assertTrue(val["ok"], f"Aria pack failed validation: {val['errors']}")

        # 3. Building a pack from a CRLF-encoded profile_json normalizes outputs to strict LF
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            raw_psd = root / "sample.psd"
            rep_psd = root / "rep.psd"
            build_open_sample(raw_psd)
            repair_seethrough_psd(raw_psd, rep_psd, merge_lr_for_anime25d=True)
            crlf_prof = root / "prof_crlf.json"
            crlf_prof.write_bytes(b'{\r\n  "character_id": "lf_check",\r\n  "display_name": {"zh": "LF"}\r\n}\r\n')
            out_pack = root / "pack_out"
            build_character_pack(
                rep_psd, out_pack,
                character_id="lf_check", name_zh="LF", name_en="LF",
                profile_json=crlf_prof,
            )
            for jp in out_pack.rglob("*.json"):
                self.assertNotIn(b"\r\n", jp.read_bytes(), f"build_character_pack wrote CRLF in {jp.name}")
            self.assertTrue(validate_character_pack(out_pack)["ok"])

    def test_13_memory_bank_cross_session_recall_and_llm_prompt_injection(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_dir = root / "data"
            chars_dir = root / "chars"
            shutil.copytree(REPO_ROOT / "runtime" / "characters" / "aria", chars_dir / "aria")

            captured_payloads: list[dict] = []

            class _FakeResp:
                def __init__(self, body_dict: dict):
                    self._raw = json.dumps(body_dict, ensure_ascii=False).encode("utf-8")
                    self.status = 200
                def read(self):
                    return self._raw
                def __enter__(self):
                    return self
                def __exit__(self, *a):
                    return False

            orig_urlopen = urllib.request.urlopen

            def fake_urlopen(req, timeout=25):
                url_str = req.full_url if hasattr(req, "full_url") else str(req)
                if url_str.startswith("http://127.0.0.1:"):
                    return orig_urlopen(req, timeout=timeout)
                payload = json.loads(req.data.decode("utf-8"))
                captured_payloads.append(payload)
                if len(captured_payloads) == 1:
                    reply_obj = {
                        "reply": "好呀，我记住啦！",
                        "reply_ja": "うん、覚えたよ！",
                        "action": "e03",
                        "mood": "neutral",
                        "memory_to_save": "养了一只叫团子的橘猫",
                    }
                else:
                    reply_obj = {
                        "reply": "你喜欢蓝莓酸奶呀，阿明！",
                        "reply_ja": "ブルーベリーヨーグルトが好きだよね！",
                        "action": "e03",
                        "mood": "neutral",
                        "memory_to_save": "",
                    }
                return _FakeResp({"choices": [{"message": {"content": json.dumps(reply_obj, ensure_ascii=False)}}]})

            def http_json(port: int, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
                data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
                headers = {"Content-Type": "application/json"} if data is not None else {}
                req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers, method=method)
                try:
                    with urllib.request.urlopen(req, timeout=5) as r:
                        return r.status, json.loads(r.read().decode("utf-8"))
                except urllib.error.HTTPError as e:
                    return e.code, json.loads(e.read().decode("utf-8"))

            env_patch = {"DEEPSEEK_API_KEY": "test_dummy_ds_key_for_memory_recall", "OPENAI_API_KEY": "", "LLM_BASE_URL": ""}
            with mock.patch.dict("os.environ", env_patch), \
                 mock.patch.object(rt_server.urllib.request, "urlopen", side_effect=fake_urlopen):
                # Session 1: save blueberry yogurt preference, nickname, dislike, plus LLM memory_to_save
                pool1 = rt_server.CharacterPool(mock=False, default_voice_mode="mute", chars_dir=chars_dir, data_dir=data_dir)
                srv1 = rt_server.ThreadingHTTPServer(("127.0.0.1", 0), rt_server.make_handler(pool1, rt_server.VoicevoxManager()))
                t1 = threading.Thread(target=srv1.serve_forever, daemon=True)
                t1.start()
                try:
                    port1 = srv1.server_address[1]
                    code, r1 = http_json(port1, "POST", "/api/brain/chat", {"character_id": "aria", "message": "记住，我喜欢蓝莓酸奶。", "skip_tts": True})
                    self.assertEqual(code, 200)
                    code, _ = http_json(port1, "POST", "/api/brain/chat", {"character_id": "aria", "message": "以后叫我阿明，我不喜欢香菜。", "skip_tts": True})
                    self.assertEqual(code, 200)
                finally:
                    srv1.shutdown()
                    srv1.server_close()

                # Session 2 (brand new server & pool simulating full restart!): ask "我喜欢什么？"
                captured_payloads.clear()
                pool2 = rt_server.CharacterPool(mock=False, default_voice_mode="mute", chars_dir=chars_dir, data_dir=data_dir)
                srv2 = rt_server.ThreadingHTTPServer(("127.0.0.1", 0), rt_server.make_handler(pool2, rt_server.VoicevoxManager()))
                t2 = threading.Thread(target=srv2.serve_forever, daemon=True)
                t2.start()
                try:
                    port2 = srv2.server_address[1]
                    code, r2 = http_json(port2, "POST", "/api/brain/chat", {"character_id": "aria", "message": "我喜欢什么？", "skip_tts": True})
                    self.assertEqual(code, 200)
                    self.assertEqual(len(captured_payloads), 1)
                    sys_msg = captured_payloads[0]["messages"][0]["content"]
                    self.assertIn("蓝莓酸奶", sys_msg, f"Recalled preference missing from LLM system prompt:\n{sys_msg}")
                    self.assertIn("阿明", sys_msg)
                    self.assertIn("香菜", sys_msg)
                    # Question "我喜欢什么？" MUST NOT be stored as a preference!
                    prefs = r2["memory"]["user_profile"]["preferences"]
                    self.assertFalse(any("什么" in p for p in prefs), f"Question polluted preferences: {prefs}")
                    self.assertTrue(any("蓝莓酸奶" in m["content"] for m in r2["recalled_memories"]))

                    # Verify LLM-returned memory_to_save was persisted too
                    code, mlist = http_json(port2, "GET", "/api/brain/memories?char=aria&q=" + urllib.parse.quote("橘猫"))
                    self.assertEqual(code, 200)
                    self.assertTrue(any("团子" in m["content"] for m in mlist["memories"]))

                    # Manual POST + single DELETE + full RESET
                    code, added = http_json(port2, "POST", "/api/brain/memories", {"character_id": "aria", "content": "周末想去海边", "category": "promise", "importance": 5})
                    self.assertEqual(code, 200)
                    mem_id = added["entry"]["id"]
                    code, deleted = http_json(port2, "DELETE", f"/api/brain/memories/{mem_id}?char=aria")
                    self.assertEqual(code, 200)
                    self.assertFalse(any(m["id"] == mem_id for m in deleted["memory"]["memories"]))

                    code, wiped = http_json(port2, "POST", "/api/brain/reset", {"character_id": "aria"})
                    self.assertEqual(code, 200)
                    self.assertEqual(wiped["memory"]["memories"], [])
                    self.assertEqual(wiped["memory"]["notes"], [])
                    self.assertEqual(wiped["memory"]["user_profile"]["preferences"], [])
                finally:
                    srv2.shutdown()
                    srv2.server_close()

            # Legacy v1 flat notes auto-migration
            v1_path = root / "legacy_v1.json"
            v1_path.write_text(json.dumps({
                "nickname": "伙伴",
                "bond": 35,
                "visits": 3,
                "last_visit_date": "2026-12-01",
                "notes": ["[2026-12-01] 记住，我喜欢抹茶拿铁。"],
            }, ensure_ascii=False), encoding="utf-8", newline="\n")
            migrated = rt_server.CharacterMemory(v1_path)
            ctx, rec = migrated.build_memory_context("我喜欢喝什么？")
            self.assertIn("抹茶拿铁", ctx)
            self.assertTrue(any("抹茶拿铁" in m["content"] for m in rec))

    def test_14_stage0_profile_auto_install_binding_and_rich_prompt(self):
        import stage0_prompt_kit as s0kit

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rt_chars = root / "runtime_chars"
            work_dir = root / "work"
            char_dir = rt_chars / "heroine_z"
            shutil.copytree(REPO_ROOT / "runtime" / "characters" / "aria", char_dir)
            (char_dir / "character_profile.json").unlink()
            mp = char_dir / "assets" / "rig_manifest.json"
            mdata = json.loads(mp.read_text(encoding="utf-8"))
            mdata["character_id"] = "heroine_z"
            mp.write_text(json.dumps(mdata, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
            ep = char_dir / "expressions_rig.json"
            edata = json.loads(ep.read_text(encoding="utf-8"))
            edata["character_id"] = "heroine_z"
            ep.write_text(json.dumps(edata, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")

            mock_payload = {
                "character_profile": {
                    "schema_version": "2.0.0",
                    "character_id": "heroine_z",
                    "display_name": {"zh": "星野凌", "en": "Rin"},
                    "redistributable": False,
                    "lore_and_relationships": {
                        "source_work": "星空物语",
                        "worldview": "悬浮于云海之上的百年天文台",
                        "former_party": "启蒙导师白泽教授",
                        "current_party": "同住天文台的记录员",
                        "signature_gags": ["看星星看到忘记关望远镜"],
                    },
                    "personality": {
                        "archetype": "嘴硬心软的天文台守望者",
                        "traits": ["严谨克制", "面对流星雨会破防"],
                        "likes": ["热可可", "流星雨"],
                        "dislikes": ["阴雨天"],
                        "boundaries": ["绝不主动辱骂用户"],
                        "speech_style": {
                            "tone": "calm, poetic, slightly tsundere",
                            "address_user_as": "观测员",
                            "verbal_habits": ["今夜的星象很安静呢。"],
                        },
                        "system_prompt_template": "用克制而温柔的语气回复。",
                    },
                    "interaction_reactions": {
                        "head_pat": {"emotion": "shy", "sample_lines": ["别、别趁观测时摸我的头。"]},
                    },
                },
                "expressions": [
                    {"id": "c02", "label": "星光得意", "zh_prompt": "半眯得意", "en_prompt": "smug"},
                    {"id": "c03", "label": "星屑委屈", "zh_prompt": "含泪委屈", "en_prompt": "teary"},
                    {"id": "c04", "label": "急眼大哭", "zh_prompt": "紧闭大哭", "en_prompt": "cry"},
                    {"id": "c05", "label": "放空呆滞", "zh_prompt": "豆豆眼", "en_prompt": "dot eyes"},
                ],
            }

            kit_dir = work_dir / "heroine_z" / "stage0_kit"
            # 1. With install_to_runtime=False, runtime stays missing and pool flags pending_stage0_profile=True
            with mock.patch.dict("os.environ", {"DEEPSEEK_API_KEY": "test_dummy_ds_token_123456"}), \
                 mock.patch.object(s0kit, "call_deepseek_stage0_research", return_value=mock_payload):
                res_no = s0kit.generate_stage0_kit(
                    "heroine_z", "星野凌", "Rin", "星空物语", kit_dir,
                    auto_deepseek=True, install_to_runtime=False, runtime_chars_dir=rt_chars,
                )
            self.assertFalse(res_no["runtime_profile_installed"])
            self.assertFalse((char_dir / "character_profile.json").is_file())

            pool = rt_server.CharacterPool(mock=True, chars_dir=rt_chars, data_dir=root / "data", work_dir=work_dir)
            pool.get("heroine_z")
            meta_before = pool.profile_meta("heroine_z")
            self.assertEqual(meta_before["profile_status"], "missing")
            self.assertTrue(meta_before["pending_stage0_profile"])

            # 2. With default install_to_runtime=True, gen-stage0-kit auto-installs straight into runtime (LF!)
            with mock.patch.dict("os.environ", {"DEEPSEEK_API_KEY": "test_dummy_ds_token_123456"}), \
                 mock.patch.object(s0kit, "call_deepseek_stage0_research", return_value=mock_payload):
                res_yes = s0kit.generate_stage0_kit(
                    "heroine_z", "星野凌", "Rin", "星空物语", kit_dir,
                    auto_deepseek=True, runtime_chars_dir=rt_chars,
                )
            self.assertTrue(res_yes["runtime_profile_installed"])
            installed_p = char_dir / "character_profile.json"
            self.assertTrue(installed_p.is_file())
            self.assertNotIn(b"\r\n", installed_p.read_bytes())

            # 3. Hot reload & verify rich Stage-0 fields are actually compiled into the LLM system prompt!
            rel_res = pool.reload("heroine_z")
            self.assertEqual(rel_res["profile_status"], "custom")
            self.assertFalse(rel_res["pending_stage0_profile"])
            brain, _, _, _ = pool.get("heroine_z")
            for needle in ("嘴硬心软的天文台守望者", "悬浮于云海之上的百年天文台", "热可可", "阴雨天", "绝不主动辱骂用户", "观测员", "别趁观测时摸我的头"):
                self.assertIn(needle, brain.system_prompt)

            # 4. CLI install-profile subcommand also works cleanly
            installed_p.unlink()
            proc = subprocess.run(
                [
                    sys.executable, "-B", str(TOOLS_DIR / "demon_workflow.py"),
                    "install-profile", "--char", "heroine_z",
                    "--profile", str(kit_dir / "character_profile.json"),
                    "--runtime-dir", str(rt_chars),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(installed_p.is_file())

    def test_15_stage_minus1_routing_keep_rebuild_and_blocked_inputs(self):
        import stage_minus1_normalizer as sm1

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work_root = root / "work"

            # 1. Clean public Aria portrait -> pass_through or deterministic_pad (NEVER triggers redraw!)
            aria_preview = REPO_ROOT / "examples" / "open_mascot_aria" / "source" / "preview.png"
            res_aria = sm1.run_normalize_source(char_id="aria_check", src_path=aria_preview, work_root=work_root, mode="auto")
            self.assertTrue(res_aria["ok"], res_aria)
            self.assertIn(res_aria["route"], ("pass_through", "deterministic_pad"))
            self.assertEqual(res_aria["channel"], "deterministic")
            self.assertFalse(res_aria["redraw_triggered"])
            self.assertTrue(Path(res_aria["seethrough_ready_png"]).is_file())

            # 2. Clean portrait with tight top/left edges & pure-white interior dress enclosed by dark outline
            tight_p = root / "tight_white_dress.png"
            im = Image.new("RGB", (600, 800), (255, 255, 255))
            d = ImageDraw.Draw(im)
            # Head touches top edge (y=2), white dress spans x=4..420, y=300..790 with crisp dark contour
            d.ellipse([220, 2, 380, 170], fill=(255, 232, 222), outline=(90, 75, 95), width=4)
            d.rectangle([4, 300, 420, 790], fill=(255, 255, 255), outline=(95, 90, 115), width=5)
            im.save(tight_p)

            res_keep = sm1.run_normalize_source(char_id="keep_tight", src_path=tight_p, work_root=work_root, mode="keep")
            self.assertTrue(res_keep["ok"])
            self.assertEqual(res_keep["route"], "deterministic_pad")
            self.assertFalse(res_keep["redraw_triggered"])
            self.assertGreater(res_keep["padding_added_px"]["top"], 0)
            self.assertGreater(res_keep["padding_added_px"]["left"], 0)
            # Verify white dress bbox was protected (border flood-fill did not eat interior white dress!)
            bbox = res_keep["qa"]["passed"]
            self.assertTrue(any("Clean background" in s for s in bbox))
            ready_m = sm1.compute_deterministic_metrics(Path(res_keep["seethrough_ready_png"]))
            self.assertGreater(ready_m["subject_bbox_norm"][2] - ready_m["subject_bbox_norm"][0], 0.5)

            # 3. Complex non-white background -> reference_rebuild + dynamic prompts exported (offline, zero network)
            scene_p = root / "scene.png"
            sim = Image.new("RGB", (800, 1000), (70, 155, 235))
            ImageDraw.Draw(sim).ellipse([250, 180, 550, 620], fill=(255, 220, 210))
            sim.save(scene_p)
            res_scene = sm1.run_normalize_source(char_id="scene_char", src_path=scene_p, work_root=work_root, mode="auto")
            self.assertTrue(res_scene["ok"])
            self.assertEqual(res_scene["route"], "reference_rebuild")
            self.assertEqual(res_scene["status"], "awaiting_candidate")
            self.assertEqual(res_scene["channel"], "web_manual_relay")
            self.assertTrue(Path(res_scene["prompts"]["zh"]).is_file())
            self.assertTrue(Path(res_scene["prompts"]["en"]).is_file())
            # Offline assessment must honestly mark pose as 'unknown'
            ana = json.loads(Path(res_scene["analysis_file"]).read_text(encoding="utf-8"))
            self.assertEqual(ana["vision_assessment"]["head_yaw"], "unknown")
            self.assertEqual(ana["vision_assessment"]["eye_state"], "unknown")

            # 4. Multi-person & back_only inputs block cleanly unless --accept-inferred-rebuild
            multi_ana = root / "multi.json"
            multi_ana.write_text(json.dumps({"source": "agent_vision", "person_count": 2, "visibility_sufficient": True}), encoding="utf-8", newline="\n")
            res_blk = sm1.run_normalize_source(char_id="multi_c", src_path=scene_p, work_root=work_root, analysis_json=multi_ana)
            self.assertFalse(res_blk["ok"])
            self.assertEqual(res_blk["status"], "blocked_needs_user")

            back_ana = root / "back.json"
            back_ana.write_text(json.dumps({"source": "agent_vision", "person_count": 1, "head_yaw": "back_only", "visibility_sufficient": False}), encoding="utf-8", newline="\n")
            res_back_blk = sm1.run_normalize_source(char_id="back_c", src_path=scene_p, work_root=work_root, analysis_json=back_ana)
            self.assertFalse(res_back_blk["ok"])
            self.assertEqual(res_back_blk["status"], "blocked_needs_user")
            res_back_ok = sm1.run_normalize_source(char_id="back_c", src_path=scene_p, work_root=work_root, analysis_json=back_ana, accept_inferred_rebuild=True)
            self.assertTrue(res_back_ok["ok"])
            self.assertEqual(res_back_ok["route"], "reference_rebuild")

            # 5. EXIF-rotated JPEG (orientation=6: 90 deg CW needed) is reported upright
            rot_p = root / "rot.jpg"
            rim = Image.new("RGB", (800, 600), (255, 255, 255))
            exif = rim.getexif()
            exif[274] = 6  # Orientation = Rotate 90 CW
            rim.save(rot_p, format="JPEG", exif=exif)
            rm = sm1.compute_deterministic_metrics(rot_p)
            self.assertEqual(rm["size"], [600, 800])
            self.assertTrue(rm["exif_rotated"])

    def test_16_stage_minus1_resume_corrupt_reject_retry_budget_lock_and_api_fallback(self):
        import base64
        import io
        import stage_minus1_normalizer as sm1

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work_root = root / "work"
            scene_p = root / "scene.png"
            Image.new("RGB", (768, 960), (80, 140, 220)).save(scene_p)

            # 1. Missing API key on --backend api -> clean failure + relay prompts exported
            with mock.patch.dict("os.environ", {"IMAGE_EDIT_API_KEY": "", "OPENAI_API_KEY": "", "LLM_API_KEY": ""}):
                res_nokey = sm1.run_normalize_source(char_id="api_demo", src_path=scene_p, work_root=work_root, backend="api")
            self.assertFalse(res_nokey["ok"])
            self.assertEqual(res_nokey["status"], "api_key_missing")
            self.assertEqual(res_nokey["channel"], "web_manual_relay")
            self.assertTrue(Path(res_nokey["prompts"]["zh"]).is_file())

            # 2. Importing a corrupt file MUST fail cleanly without mutating state.json!
            state_p = work_root / "api_demo" / "stage_minus1" / "state.json"
            before_state = state_p.read_bytes()
            bad_file = root / "corrupt.png"
            bad_file.write_bytes(b"not-a-valid-png-image")
            with self.assertRaises(sm1.NormalizationError):
                sm1.run_normalize_source(char_id="api_demo", work_root=work_root, resume=True, candidate_path=bad_file)
            self.assertEqual(state_p.read_bytes(), before_state)

            # 3. Resume with valid round 01 candidate (agent_assisted) -> comparison sheet + ready PNG
            def make_cand(path: Path, color: tuple[int, int, int]):
                c = Image.new("RGB", (800, 1000), (255, 255, 255))
                d = ImageDraw.Draw(c)
                d.ellipse([260, 120, 540, 420], fill=(255, 232, 220), outline=color, width=5)
                d.rectangle([240, 420, 560, 960], fill=(240, 240, 248), outline=color, width=5)
                c.save(path)

            c1 = root / "c1.png"
            make_cand(c1, (80, 90, 140))
            r1 = sm1.run_normalize_source(
                char_id="api_demo", work_root=work_root, resume=True,
                candidate_path=c1, channel="agent_assisted", model_label="test-agent-img",
            )
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["round_id"], "round_01")
            self.assertEqual(r1["channel"], "agent_assisted")
            self.assertTrue(Path(r1["comparison_sheet"]).is_file())
            self.assertTrue(Path(r1["seethrough_ready_png"]).is_file())

            # 4. Prepare targeted retry prompt -> MUST anchor back to 01_original (anti-drift)
            retry_res = sm1.run_normalize_source(
                char_id="api_demo", work_root=work_root, resume=True,
                retry_reason="left clip drifted", failed_regions=["screen-left hair clip"], max_retries=1,
            )
            self.assertTrue(retry_res["ok"])
            self.assertEqual(retry_res["round"], 2)
            zh_retry = Path(retry_res["prompts"]["zh"]).read_text(encoding="utf-8")
            self.assertIn("01_original", zh_retry)
            self.assertIn("screen-left hair clip", zh_retry)

            # Import round 02 -> max_retries=1 exhausted on next retry request
            c2 = root / "c2.png"
            make_cand(c2, (140, 70, 110))
            r2 = sm1.run_normalize_source(char_id="api_demo", work_root=work_root, resume=True, candidate_path=c2, channel="web_manual_relay")
            self.assertEqual(r2["round_id"], "round_02")
            r_exhaust = sm1.run_normalize_source(char_id="api_demo", work_root=work_root, resume=True, retry_reason="another try", max_retries=1)
            self.assertFalse(r_exhaust["ok"])
            self.assertEqual(r_exhaust["status"], "retry_budget_exhausted")

            # 5. Lock round_01 restores round_01 as locked active structure_ref
            locked = sm1.run_normalize_source(char_id="api_demo", work_root=work_root, lock_candidate="round_01")
            self.assertTrue(locked["ok"])
            self.assertEqual(locked["locked_round"], "round_01")
            st = json.loads(state_p.read_text(encoding="utf-8"))
            self.assertEqual(st["status"], "locked")
            self.assertEqual(st["downstream_wiring"]["seethrough_input"], st["downstream_wiring"]["repair_psd_src"])
            self.assertNotEqual(st["downstream_wiring"]["repair_psd_src"], st["references"]["identity_ref"])

            # 6. Mocked --backend api returns b64_json -> recorded as api_adapter
            buf = io.BytesIO()
            Image.open(c1).save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")

            class _FakeApiResp:
                def read(self):
                    return json.dumps({"data": [{"b64_json": b64}]}).encode("utf-8")
                def __enter__(self):
                    return self
                def __exit__(self, *a):
                    return False

            with mock.patch.dict("os.environ", {"IMAGE_EDIT_API_KEY": "test_dummy_img_key_123", "IMAGE_EDIT_BASE_URL": "https://example.invalid/v1"}), \
                 mock.patch.object(sm1.urllib.request, "urlopen", return_value=_FakeApiResp()):
                res_api = sm1.run_normalize_source(char_id="api_ok", src_path=scene_p, work_root=work_root, backend="api")
            self.assertTrue(res_api["ok"])
            self.assertEqual(res_api["channel"], "api_adapter")

    def test_17_seethrough_dual_entrypoint_spaces_in_path_and_repair_raw_src_guard(self):
        import demon_workflow as dw

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. Dual entrypoint resolution + paths containing spaces
            for label, rel_script in (
                ("upstream", Path("inference") / "scripts" / "inference_psd.py"),
                ("legacy", Path("inference_psd.py")),
            ):
                st_dir = root / f"see through {label} dir"
                script = st_dir / rel_script
                script.parent.mkdir(parents=True, exist_ok=True)
                script.write_text("# stub\n", encoding="utf-8", newline="\n")
                self.assertEqual(dw.resolve_seethrough_entrypoint(st_dir), script.resolve())

                src_img = root / "my input folder" / "char portrait.png"
                src_img.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (64, 64), (255, 255, 255)).save(src_img)
                out_dir = root / "my output folder"

                captured: dict = {}

                def fake_call(cmd, cwd=None):
                    captured["cmd"] = cmd
                    captured["cwd"] = cwd
                    return 0

                with mock.patch.object(dw.subprocess, "call", side_effect=fake_call):
                    rc = dw.main([
                        "auto-layer", "--mode", "local",
                        "--seethrough-dir", str(st_dir),
                        "--src", str(src_img),
                        "--out-dir", str(out_dir),
                        "--resolution", "1024",
                        "--resolution-depth", "768",
                        "--group-offload",
                    ])
                self.assertEqual(rc, 0)
                self.assertEqual(captured["cwd"], str(st_dir.resolve()))
                self.assertEqual(captured["cmd"][1], str(script.resolve()))
                self.assertEqual(captured["cmd"][captured["cmd"].index("--srcp") + 1], str(src_img.resolve()))
                self.assertEqual(captured["cmd"][captured["cmd"].index("--save_dir") + 1], str(out_dir.resolve()))
                self.assertIn("--resolution_depth", captured["cmd"])
                self.assertIn("--group_offload", captured["cmd"])

            # 2. repair-psd refuses Stage -1 raw refs/01_original.* when standardized/ exists (unless --allow-raw-src)
            sm1_dir = root / "work" / "hero" / "stage_minus1"
            (sm1_dir / "refs").mkdir(parents=True)
            (sm1_dir / "standardized").mkdir(parents=True)
            raw_orig = sm1_dir / "refs" / "01_original.png"
            Image.new("RGB", (128, 128), (50, 120, 200)).save(raw_orig)
            fake_psd = root / "raw.psd"
            build_open_sample(fake_psd)
            proc = subprocess.run(
                [
                    sys.executable, "-B", str(TOOLS_DIR / "demon_workflow.py"),
                    "repair-psd", "--psd", str(fake_psd),
                    "--src", str(raw_orig),
                    "--out", str(root / "out.psd"),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Refusing to use raw Stage -1 original", proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
