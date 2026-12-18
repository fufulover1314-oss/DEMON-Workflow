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

    def test_18_stage0_v3_modes_provenance_anti_fabrication_and_locks(self):
        import persona_architect as pa

        # 1. Mode auto-detection & override
        self.assertEqual(pa.detect_stage0_mode("某知名动画")["mode"], "canon_reconstruction")
        self.assertEqual(pa.detect_stage0_mode("", user_hints=pa.parse_user_hints("活泼开朗"))["mode"], "assisted_creation")
        self.assertEqual(pa.detect_stage0_mode("", user_hints=pa.parse_user_hints("我喜欢星海物语的露娜，希望有类似性格"))["mode"], "reference_guided_creation")
        self.assertEqual(pa.detect_stage0_mode("")["mode"], "autonomous_creation")
        ov = pa.detect_stage0_mode("某知名动画", requested_mode="assisted")
        self.assertEqual(ov["mode"], "assisted_creation")
        self.assertTrue(ov["mode_overridden"])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "kit"
            # 2. Without identity JSON, visual_identity stays honestly 'unknown'
            r_auto = pa.create_persona_bundle(char_id="oc_a", name_zh="小晴", name_en="Haru", out_dir=out_dir)
            self.assertTrue(r_auto["ok"])
            self.assertEqual(r_auto["mode"], "autonomous_creation")
            self.assertEqual(r_auto["visual_source"], "unknown")
            p1 = json.loads(Path(r_auto["character_profile"]).read_text(encoding="utf-8"))
            self.assertEqual(p1["schema_version"], "3.0.0")
            self.assertEqual(p1["lore_and_relationships"]["source_work"], "原创角色（无官方原作）")
            self.assertTrue(any("严禁虚构官方原作" in b for b in p1["personality"]["boundaries"]))
            self.assertEqual(p1["visual_identity"]["hair"], "unknown")

            # 3. Anti-fabrication guard on imported original bundle + field lock preservation
            draft = {
                "character_profile": {
                    "lore_and_relationships": {"source_work": "2024年虚假动画", "official_release": "2024"},
                    "personality": {"archetype": "用户编辑后的定位", "core_traits": ["自定义特质X", "认真"]},
                    "user_relationship": {"address_user_as": "前辈"},
                }
            }
            draft_p = root / "draft.json"
            draft_p.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8", newline="\n")
            id_p = root / "identity.json"
            id_p.write_text(json.dumps({"core_identity": {"hair": "浅银短发", "eyes": "琥珀眼"}, "visual_evidence": ["浅银短发"]}, ensure_ascii=False), encoding="utf-8", newline="\n")
            pa.create_persona_bundle(
                char_id="oc_a", name_zh="小晴", name_en="Haru", out_dir=out_dir,
                user_hints="性格：活泼开朗", import_bundle=draft_p, identity_json=id_p,
                lock_fields=["personality.archetype", "user_relationship.address_user_as"],
            )
            p2 = json.loads((out_dir / "character_profile.json").read_text(encoding="utf-8"))
            self.assertEqual(p2["lore_and_relationships"]["source_work"], "原创角色（无官方原作）")
            self.assertNotIn("official_release", p2["lore_and_relationships"])
            self.assertIn("活泼开朗", p2["personality"]["core_traits"])
            self.assertEqual(p2["visual_identity"]["hair"], "浅银短发")

            # Regenerate with different hints -> locked fields stay intact, unlocked traits update
            pa.create_persona_bundle(
                char_id="oc_a", name_zh="小晴", name_en="Haru", out_dir=out_dir,
                user_hints="性格：安静沉稳", identity_json=id_p,
            )
            p3 = json.loads((out_dir / "character_profile.json").read_text(encoding="utf-8"))
            self.assertEqual(p3["personality"]["archetype"], "用户编辑后的定位")
            self.assertEqual(p3["user_relationship"]["address_user_as"], "前辈")
            self.assertIn("安静沉稳", p3["personality"]["core_traits"])

    def test_19_reference_guided_nl_parser_dossiers_leakage_and_preview(self):
        import persona_architect as pa

        hints = pa.parse_user_hints(
            "性格：活泼开朗；声音偏好：自然可爱的童声风格；我喜欢星海物语的露娜，希望这个原创角色也有类似的性格。",
            speech_refs=["《云端手记》阿澄"],
        )
        self.assertEqual(len(hints["personality_references"]), 1)
        self.assertEqual(hints["personality_references"][0]["work"], "星海物语")
        self.assertEqual(hints["personality_references"][0]["character"], "露娜")
        self.assertEqual(len(hints["speech_references"]), 1)
        self.assertIn("自然可爱的童声风格", hints["voice_preferences"])

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_dir = root / "ref_kit"
            # Unverified placeholder dossier generates 00A_REFERENCE_RESEARCH_PROMPT.md honestly
            r_unv = pa.create_persona_bundle(
                char_id="oc_ref", name_zh="小沫", name_en="Momo", out_dir=out_dir,
                user_hints="性格：活泼开朗；我喜欢星海物语的露娜，希望有类似性格。",
            )
            self.assertEqual(r_unv["mode"], "reference_guided_creation")
            self.assertTrue((out_dir / "00A_REFERENCE_RESEARCH_PROMPT.md").is_file())
            self.assertTrue((out_dir / "STAGE0_PREVIEW.md").is_file())
            rr = json.loads((out_dir / "reference_research.json").read_text(encoding="utf-8"))
            self.assertEqual(rr["dossiers"][0]["research_status"], "unverified_placeholder")

            # Leakage detector catches forbidden reference name / visual term
            hits = pa.check_reference_leakage("戴着露娜的星海物语帽子微笑", rr["dossiers"])
            self.assertIn("露娜", hits)
            self.assertIn("星海物语", hits)

            # Verified dossier + preview contains all 4 required sections
            verified_p = root / "verified.json"
            verified_p.write_text(json.dumps({
                "dossiers": [{
                    "character": "露娜", "work": "星海物语", "aspect": "personality",
                    "dimensions": {"core_traits": "认真负责、好奇心强", "motivations": "帮大家把小事做好"},
                    "confirmed_facts": ["在团队中负责记录"],
                    "behavioral_inferences": ["遇到难题会先深呼吸"],
                    "uncertainties": ["未提及私下爱好"],
                    "forbidden_visual_terms": ["星纹披风"],
                }]
            }, ensure_ascii=False), encoding="utf-8", newline="\n")
            r_ver = pa.create_persona_bundle(
                char_id="oc_ref", name_zh="小沫", name_en="Momo", out_dir=out_dir,
                user_hints="性格：活泼开朗；声音偏好：自然可爱的童声风格",
                ref_chars=["《星海物语》露娜"],
                ref_research_json=verified_p,
            )
            self.assertEqual(r_ver["reference_leakage_hits"], [])
            prof = json.loads((out_dir / "character_profile.json").read_text(encoding="utf-8"))
            self.assertIn("source_a_user_facts", prof["provenance"])
            self.assertIn("source_b_reference_inspirations", prof["provenance"])
            self.assertEqual(prof["voice_profile"]["age_feel"], "young")
            prev_txt = (out_dir / "STAGE0_PREVIEW.md").read_text(encoding="utf-8")
            for heading in ("## 1. 简洁人格档案", "## 2. 典型场景模拟对话", "## 3. 专属表情规划清单", "## 4. 声音画像与候选音色"):
                self.assertIn(heading, prev_txt)

    def test_20_decoupled_expression_plan_and_custom_id_patching(self):
        import persona_architect as pa
        import v2_expression_patcher as ep

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            char_dir = root / "aria_custom"
            shutil.copytree(REPO_ROOT / "runtime" / "characters" / "aria", char_dir)
            mp = char_dir / "assets" / "rig_manifest.json"
            mdata = json.loads(mp.read_text(encoding="utf-8"))
            mdata["character_id"] = "aria_custom"
            mp.write_text(json.dumps(mdata, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
            head_before = (char_dir / "assets" / "layers" / "head_base.png").read_bytes()

            # Build a non-16 (6-entry) decoupled expression plan with arbitrary semantic IDs
            raw_specs = [
                {"id": "calm_base", "label": "自然常态", "category": "base", "mode": "base_live", "semantic_tags": ["neutral", "daily"]},
                {"id": "sunny_spark", "label": "闪亮大笑", "category": "signature", "mode": "overlay", "intensity": 0.9, "semantic_tags": ["happy", "sparkle"], "mouth": {"mouth_id": "mouth_open_happy", "extract_mouth": True}},
                {"id": "dry_smirk", "label": "淡勾吐槽", "category": "personality", "mode": "overlay", "semantic_tags": ["tease", "dry"]},
                {"id": "soft_listen", "label": "安静倾听", "category": "base", "mode": "overlay", "semantic_tags": ["listen", "comfort"]},
                {"id": "cozy_nap", "label": "惬意闭眼", "category": "signature", "mode": "overlay", "semantic_tags": ["headrub", "rest"]},
                {"id": "sharp_poke", "label": "轻蹙抗议", "category": "personality", "mode": "overlay", "semantic_tags": ["poke", "annoyed"]},
            ]
            plan = pa.sanitize_expression_plan(raw_specs, char_id="aria_custom", name_zh="测试", name_en="Test")
            self.assertEqual(plan["counts"]["total"], 6)
            self.assertEqual(len(plan["batches"]), 2)
            self.assertEqual(len(plan["batches"][1]["slots"]), 1)  # partial final batch!
            plan_p = root / "expression_plan.json"
            plan_p.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

            # 1. Procedural compile works pre-art without modifying base layers
            proc_res = ep.compile_plan_procedural("aria_custom", plan_p, char_dir=char_dir)
            self.assertTrue(proc_res["ok"])
            self.assertEqual(proc_res["asset_mode"], "procedural_plan")
            self.assertEqual(proc_res["presets_written"], 6)
            self.assertEqual((char_dir / "assets" / "layers" / "head_base.png").read_bytes(), head_before)

            # 2. Single-image semantic-ID overlay compile (`sunny_spark.png`) + hybrid fallback
            s0_dir = root / "s0"
            s0_dir.mkdir()
            anchor = Image.open(char_dir / "stage0" / "face_anchor_512.png").convert("RGB")
            mod = anchor.copy()
            d = ImageDraw.Draw(mod)
            # Modify interior facial expression region (inside 132..380 invariant cutout) so alignment NCC stays ~1.0
            d.ellipse([215, 220, 295, 285], fill=(255, 195, 210), outline=(90, 50, 70), width=4)
            mod.save(s0_dir / "sunny_spark.png")
            pat_res = ep.patch_character_expressions(
                "aria_custom", s0_dir, char_dir=char_dir, plan_path=plan_p,
                skip_esrgan=True, include_uncompiled_procedural=True,
            )
            self.assertTrue(pat_res["ok"])
            self.assertEqual(pat_res["asset_mode"], "hybrid")
            self.assertEqual(pat_res["overlays_compiled"], 1)
            self.assertTrue((char_dir / "assets" / "expressions" / "expr_upper_sunny_spark.png").is_file())
            rig = json.loads((char_dir / "expressions_rig.json").read_text(encoding="utf-8"))
            self.assertEqual(rig["schema_version"], 3)
            self.assertEqual(rig["default_preset"], "calm_base")
            self.assertEqual(rig["headrub_preset"], "cozy_nap")
            self.assertEqual(rig["poke_preset"], "sharp_poke")
            self.assertEqual(rig["presets"]["sunny_spark"]["overlay"], "assets/expressions/expr_upper_sunny_spark.png")
            self.assertIsNone(rig["presets"]["dry_smirk"]["overlay"])
            self.assertEqual(rig["presets"]["sunny_spark"]["intensity"], 0.9)

    def test_21_voice_matcher_cloning_guard_scoring_duration_and_api(self):
        import struct
        import wave
        import voice_matcher as vm

        # 1. No-cloning guard
        with self.assertRaises(ValueError):
            vm.reject_voice_cloning({"cloning_allowed": True})
        with self.assertRaises(ValueError):
            vm.reject_voice_cloning({"reference_audio": "seiyuu.wav"})

        # 2. Offline discovery + distinct scoring for bright young vs lazy dry
        disc = vm.discover_installed_voices(allow_network=False, probe_voicevox=False)
        prof_bright = {"voice_profile": {"language": "zh-CN", "age_feel": "young", "pitch": "high", "timbre": "crisp", "energy": "high", "tags": ["young", "lively", "crisp"], "user_specified": ["自然可爱的童声风格"]}}
        prof_lazy = {"voice_profile": {"language": "zh-CN", "age_feel": "adult", "pitch": "medium_low", "timbre": "cool", "energy": "low", "pace": "slow", "tags": ["calm", "lazy", "dry"]}}
        if vm.edge_tts is not None:
            mb = vm.match_voices_for_profile(prof_bright, disc)
            ml = vm.match_voices_for_profile(prof_lazy, disc)
            self.assertEqual(mb["recommended"]["voice"], "zh-CN-XiaoyiNeural")
            self.assertNotEqual(mb["recommended"]["id"], ml["recommended"]["id"])
            self.assertTrue(mb["recommended"]["recommended_prosody"]["pitch"].startswith("+"))
            self.assertTrue(ml["recommended"]["recommended_prosody"]["rate"].startswith("-"))

        # 3. Mute fallback when no TTS engine is installed
        empty_disc = {"engines": {"mute": {"installed": True, "available": True}}, "voices": [{"id": "mute:silent", "engine": "mute", "label": "静音", "language": "any", "tags": ["mute"], "ready": True}]}
        mm = vm.match_voices_for_profile(prof_bright, empty_disc)
        self.assertEqual(mm["recommended"]["engine"], "mute")
        vcfg_mute = vm.build_voice_config("test_c", prof_bright, mm)
        self.assertEqual(vcfg_mute["primary_engine"], "mute")
        self.assertFalse(vcfg_mute["cloning_allowed"])

        # 4. Prosody clamping + pure-Python WAV duration
        self.assertEqual(vm.combine_rate("+30%", "+20%"), "+35%")
        self.assertEqual(vm.combine_pitch("-15Hz", "-20Hz"), "-20Hz")
        with tempfile.TemporaryDirectory() as td:
            wav_p = Path(td) / "tone.wav"
            with wave.open(str(wav_p), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(struct.pack("<" + "h" * 16000, *([0] * 16000)))
            self.assertAlmostEqual(vm.get_audio_duration_s(wav_p), 1.0, places=2)

            # 5. Runtime voice endpoints stay offline in mock mode
            chars_dir = Path(td) / "chars"
            shutil.copytree(REPO_ROOT / "runtime" / "characters" / "aria", chars_dir / "aria")
            pool = rt_server.CharacterPool(mock=True, chars_dir=chars_dir, data_dir=Path(td) / "data")
            srv = rt_server.ThreadingHTTPServer(("127.0.0.1", 0), rt_server.make_handler(pool, rt_server.VoicevoxManager()))
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                port = srv.server_address[1]
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/brain/voices?char=aria", timeout=5) as r:
                    vdata = json.loads(r.read().decode("utf-8"))
                self.assertFalse(vdata["cloning_allowed"])
                self.assertTrue(any(c["engine"] == "mute" for c in vdata["candidates"]))

                req_aud = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/brain/voice_audition",
                    data=json.dumps({"character_id": "aria", "voice_id": "mute:silent"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"}, method="POST",
                )
                with urllib.request.urlopen(req_aud, timeout=5) as r:
                    adata = json.loads(r.read().decode("utf-8"))
                self.assertEqual(adata["status"], "skipped_mock_offline")

                req_sel = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/brain/voice_select",
                    data=json.dumps({"character_id": "aria", "voice_id": "mute:silent", "persist": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json"}, method="POST",
                )
                with urllib.request.urlopen(req_sel, timeout=5) as r:
                    sdata = json.loads(r.read().decode("utf-8"))
                self.assertEqual(sdata["selected_voice_id"], "mute:silent")
                self.assertTrue((chars_dir / "aria" / "voice_config.json").is_file())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_22_runtime_v3_linkage_multibeat_sync_and_action_guard(self):
        profile = {
            "schema_version": "3.0.0",
            "character_id": "oc_v3",
            "display_name": {"zh": "小澄", "en": "Sumi"},
            "creation_meta": {"mode": "reference_guided_creation", "is_original": True},
            "reference_inspiration": {"references": [{"character": "模板参考", "work": "示例"}]},
            "personality": {
                "archetype": "明朗又爱帮忙的伙伴",
                "core_traits": ["活泼开朗", "认真负责"],
                "contrast": {"surface": "平时笑嘻嘻", "inner": "遇事立刻专注"},
                "habits": ["说完重点会点点头"],
                "flaws": ["偶尔太想帮忙"],
                "speech_style": {"tone": "bright, earnest", "sentence_rhythm": "短句为主", "verbal_habits": ["交给我吧"]},
            },
            "user_relationship": {"role": "日常同伴", "distance": "亲近", "dynamic": "互相打气"},
            "emotional_speech_shifts": {"comfort": "放慢语气安静陪伴", "serious": "收起玩笑直接说重点"},
            "idle_and_proactivity": {"energy_level": "high", "breath_speed": 1.65, "head_sway_amp": 0.25},
        }
        expr_rig = {
            "schema_version": 3,
            "character_id": "oc_v3",
            "default_preset": "default_bright",
            "headrub_preset": "cozy_squint",
            "presets": {
                "default_bright": {"code": "B01", "label": "明朗日常", "speechTone": "happy", "semantic_tags": ["neutral"]},
                "sunny_grin": {"code": "P01", "label": "灿烂笑开", "speechTone": "happy", "semantic_tags": ["happy"], "motion": {"impulse_bounce": 65, "particles": "sparkle"}},
                "soft_comfort": {"code": "P02", "label": "温柔安抚", "speechTone": "soft", "semantic_tags": ["comfort"], "motion": {"impulse_rot": 0.05, "particles": "soft"}},
                "cozy_squint": {"code": "S01", "label": "眯眼惬意", "speechTone": "soft", "semantic_tags": ["headrub"]},
            },
        }
        env_patch = {"DEEPSEEK_API_KEY": "test_dummy_v3_key_99999", "OPENAI_API_KEY": "", "LLM_BASE_URL": ""}
        llm_reply = {
            "reply": "（眨眼）先别急着难过啦，我们一起慢慢想办法！",
            "reply_ja": "大丈夫、一緒に考えよう！",
            "action": "soft_comfort",
            "mood": "neutral",
            "beats": [
                {"text": "（眨眼）先别急着难过啦，", "action": "soft_comfort", "tone": "soft"},
                {"text": "我们一起慢慢想办法！", "action": "hallucinated_invalid_id", "tone": "happy"},
                {"text": "肯定没问题的！", "action": "sunny_grin", "tone": "happy"},
            ],
            "memory_to_save": "",
        }
        with mock.patch.dict("os.environ", env_patch):
            brain = rt_server.StandaloneCharacterBrain("oc_v3", profile, {"primary_engine": "mute"}, expr_rig, mock=False)
            for needle in ("严禁虚构官方原作", "严禁自称参考角色", "平时笑嘻嘻", "遇事立刻专注", "放慢语气安静陪伴", "sunny_grin", "soft_comfort"):
                self.assertIn(needle, brain.system_prompt)
            with mock.patch.object(brain, "_call_llm", return_value=json.dumps(llm_reply, ensure_ascii=False)), \
                 mock.patch.object(brain, "_synthesize", return_value=("fake.wav", "edge_tts", 3.6)):
                res = brain.chat("今天有点沮丧", skip_tts=False)
            self.assertNotIn("（眨眼）", res["reply"])
            self.assertEqual(res["action"], "soft_comfort")
            ch = res["choreography"]
            self.assertTrue(ch["audio_synced"])
            self.assertAlmostEqual(ch["speech_duration_s"], 3.6, places=2)
            self.assertEqual(len(ch["beats"]), 3)
            self.assertEqual(ch["beats"][0]["expression"], "soft_comfort")
            self.assertEqual(ch["beats"][1]["expression"], "default_bright")  # invalid ID clamped to fallback!
            self.assertEqual(ch["beats"][2]["expression"], "sunny_grin")
            self.assertEqual(ch["beats"][2]["particles"], "sparkle")
            self.assertEqual(ch["beats"][0]["start_s"], 0.0)
            self.assertAlmostEqual(ch["beats"][-1]["end_s"], 3.6, places=2)
            h = brain.health()
            self.assertEqual(h["creation_mode"], "reference_guided_creation")
            self.assertEqual(h["idle_config"]["breath_speed"], 1.65)
            self.assertEqual(h["expression_count"], 4)

    def test_23_expression_profile_freeform_count_and_grids(self):
        import persona_architect as pa

        # 1. parse_expr_count & parse_grid_spec
        self.assertEqual(pa.parse_expr_count("auto"), 0)
        self.assertEqual(pa.parse_expr_count("0"), 0)
        self.assertEqual(pa.parse_expr_count("1"), 1)
        self.assertEqual(pa.parse_expr_count("40"), 40)
        self.assertEqual(pa.parse_expr_count("99"), 40)
        self.assertEqual(pa.parse_grid_spec("3x3"), (3, 3))
        self.assertEqual(pa.parse_grid_spec("3×2"), (3, 2))
        self.assertEqual(pa.parse_grid_spec("single"), (1, 1))
        self.assertEqual(pa.parse_grid_spec([4, 2]), (4, 2))

        # 2. Reaction speed presets + echoed baseline guard
        rs_slow = pa.normalize_reaction_speed({"preset": "slow_deadpan", "param_blend_rate": 8.5, "overlay_fade_in_s": 0.154})
        self.assertEqual(rs_slow["preset"], "slow_deadpan")
        self.assertLess(rs_slow["param_blend_rate"], 6.0)
        self.assertGreater(rs_slow["return_to_base_delay_s"], 1.5)
        rs_snap = pa.normalize_reaction_speed({"preset": "snappy"})
        self.assertGreater(rs_snap["head_stiffness_scale"], 1.1)

        # 3. Single-expression (count=1) and large (count=28) plans + 3x3 & single grids + new categories
        one = pa.sanitize_expression_plan(
            [{"id": "only_base", "label": "极简常态", "category": "base", "mode": "base_live"}],
            char_id="min_c", name_zh="极简", name_en="Min", grid="1x1",
        )
        self.assertEqual(one["counts"]["total"], 1)
        self.assertEqual(one["batches"], [])

        many_specs = [{"id": "base_still", "label": "常态", "category": "base", "mode": "base_live"}] + [
            {
                "id": f"canon_expr_{i:02d}",
                "label": f"表情{i}",
                "category": "canon" if i % 2 == 0 else "subtle",
                "mode": "overlay",
                "transition": {"blend_rate": 5.2, "hold_s": 2.4} if i == 1 else {},
                "viseme_chain": ["mouth_closed", "mouth_parted", "mouth_open_soft"] if i == 1 else [],
                "source_reference": {"kind": "galgame_cg", "label": "ep03_diff_02"} if i == 1 else None,
            }
            for i in range(1, 28)
        ]
        ep_prof = pa.normalize_expression_profile({
            "expression_style_map": {"when_angry": "突然变得异常礼貌、微笑发冷"},
            "omitted_emotions": [{"emotion": "夸张大哭", "reason": "克制性格从不失控"}],
            "reaction_speed": {"preset": "guarded_then_soft"},
        })
        plan_3x3 = pa.sanitize_expression_plan(
            many_specs, char_id="rich_c", name_zh="丰富", name_en="Rich",
            grid="3x3", expression_profile=ep_prof,
        )
        self.assertEqual(plan_3x3["counts"]["total"], 28)
        self.assertEqual(plan_3x3["counts"]["canon"], 13)
        self.assertEqual(plan_3x3["counts"]["subtle"], 14)
        self.assertEqual(plan_3x3["grid"], [3, 3])
        self.assertEqual(len(plan_3x3["batches"]), 3)  # 27 overlays / 9 per 3x3 batch
        self.assertEqual(plan_3x3["batches"][0]["grid"], [3, 3])
        self.assertEqual(len(plan_3x3["batches"][0]["slots"]), 9)
        self.assertTrue(any("夸张大哭" in x for x in plan_3x3["omitted_emotions"]))

        plan_single = pa.sanitize_expression_plan(many_specs[:5], char_id="rich_c", name_zh="丰富", name_en="Rich", grid="single")
        self.assertEqual(plan_single["grid"], [1, 1])
        self.assertEqual(plan_single["batches"], [])

        rig = pa.compile_expression_plan_to_rig(plan_3x3, include_uncompiled_as_procedural=True)
        self.assertEqual(rig["reaction_speed"]["preset"], "guarded_then_soft")
        self.assertIn("异常礼貌", rig["expression_style_map"]["when_angry"])
        self.assertEqual(rig["presets"]["canon_expr_01"]["transition"]["hold_s"], 2.4)
        self.assertEqual(rig["presets"]["canon_expr_01"]["viseme_chain"], ["mouth_closed", "mouth_parted", "mouth_open_soft"])
        self.assertEqual(rig["presets"]["canon_expr_01"]["source_reference"]["label"], "ep03_diff_02")

        # 4. Offline expr_count=0 (auto) produces asymmetric counts (low < bright) and prompt enforces anti-template rule
        with tempfile.TemporaryDirectory() as td:
            r_low = pa.create_persona_bundle(char_id="auto_l", name_zh="静", name_en="Low", out_dir=Path(td) / "low", user_hints="安静、慵懒、寡言", expr_count=0)
            r_hi = pa.create_persona_bundle(char_id="auto_h", name_zh="晴", name_en="High", out_dir=Path(td) / "hi", user_hints="活泼开朗、精力充沛", expr_count=0)
            self.assertLess(r_low["expression_counts"]["total"], r_hi["expression_counts"]["total"])
            prompt_txt = Path(r_low["prompt_markdown"]).read_text(encoding="utf-8")
            self.assertIn("反模板化铁律", prompt_txt)
            self.assertIn("自由决定数量", prompt_txt)
            prev_txt = Path(r_low["preview_markdown"]).read_text(encoding="utf-8")
            self.assertIn("反应速度档位", prev_txt)
            self.assertIn("刻意省略的情绪", prev_txt)

    def test_24_freeform_filenames_arbitrary_3x2_grid_and_declarative_composites(self):
        import persona_architect as pa
        import v2_expression_patcher as ep

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            char_free = root / "char_free"
            shutil.copytree(REPO_ROOT / "runtime" / "characters" / "aria", char_free)
            anchor = Image.open(char_free / "stage0" / "face_anchor_512.png").convert("RGB")

            def _make_tile(color: tuple[int, int, int], box: list[int], forehead_dark: bool = False) -> Image.Image:
                im = anchor.copy()
                d = ImageDraw.Draw(im)
                if forehead_dark:
                    d.rectangle([165, 138, 345, 225], fill=(40, 48, 72))
                d.ellipse(box, fill=color, outline=(50, 40, 60), width=4)
                return im

            # 1. Freeform arbitrary PNG filenames with NO expression_plan.json
            s0_free = root / "s0_free"
            s0_free.mkdir()
            _make_tile((240, 170, 190), [195, 210, 295, 285]).save(s0_free / "polite_cold_smile.png")
            _make_tile((150, 175, 220), [210, 200, 315, 295]).save(s0_free / "silent_stare.png")
            _make_tile((255, 210, 165), [185, 225, 285, 305]).save(s0_free / "rare_warm.png")
            # Reserved helper image must be ignored!
            Image.new("RGB", (64, 64), (255, 255, 255)).save(s0_free / "qa_contact.png")

            res_free = ep.patch_character_expressions("aria", s0_free, char_dir=char_free, skip_esrgan=True)
            self.assertTrue(res_free["ok"])
            self.assertEqual(res_free["asset_mode"], "freeform_overlays")
            self.assertEqual(res_free["overlays_compiled"], 3)
            rig_free = json.loads((char_free / "expressions_rig.json").read_text(encoding="utf-8"))
            self.assertEqual(rig_free["schema_version"], 3)
            self.assertEqual(rig_free["default_preset"], "default_neutral")
            self.assertEqual(set(rig_free["presets"].keys()), {"default_neutral", "polite_cold_smile", "silent_stare", "rare_warm"})
            self.assertNotIn("c14", rig_free["presets"])
            self.assertNotIn("c16", rig_free["presets"])

            # 2. 3x2 grid (5 slots + 1 empty cell) + declarative forehead_shadow composite (no c10/c06/c16!)
            char_grid = root / "char_grid"
            shutil.copytree(REPO_ROOT / "runtime" / "characters" / "aria", char_grid)
            plan = pa.sanitize_expression_plan(
                [
                    {"id": "still_base", "label": "静默常态", "category": "base", "mode": "base_live"},
                    {"id": "flat_gaze", "label": "平视", "category": "subtle", "mode": "overlay"},
                    {"id": "gloom_source", "label": "阴沉", "category": "subtle", "mode": "overlay"},
                    {"id": "tiny_nod", "label": "微颔", "category": "subtle", "mode": "overlay"},
                    {"id": "dry_brow", "label": "挑眉", "category": "personality", "mode": "overlay"},
                    {"id": "faint_warm", "label": "微暖", "category": "signature", "mode": "overlay"},
                ],
                char_id="aria", name_zh="格测", name_en="GridTest",
                grid="3x2",
                composites=[{
                    "id": "cold_pressure",
                    "label": "冷压凝视",
                    "recipe": "forehead_shadow",
                    "sources": ["flat_gaze", "gloom_source"],
                    "params": {"strength": 0.75},
                    "semantic_tags": ["serious", "cold"],
                }],
            )
            plan_p = root / "grid_plan.json"
            plan_p.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

            s0_grid = root / "s0_grid"
            s0_grid.mkdir()
            sheet = Image.new("RGB", (512 * 3, 512 * 2), (255, 255, 255))
            tiles_5 = [
                _make_tile((170, 200, 230), [185, 210, 265, 280]),
                _make_tile((120, 125, 160), [245, 215, 330, 290], forehead_dark=True),
                _make_tile((230, 185, 150), [200, 240, 290, 320]),
                _make_tile((195, 230, 180), [180, 195, 255, 265]),
                _make_tile((245, 190, 225), [250, 240, 325, 315]),
            ]
            for idx, tim in enumerate(tiles_5):
                r, c = divmod(idx, 3)
                sheet.paste(tim, (c * 512, r * 512))
            sheet.save(s0_grid / "batch1_raw.png")

            res_g = ep.patch_character_expressions("aria", s0_grid, char_dir=char_grid, plan_path=plan_p, skip_esrgan=True)
            self.assertTrue(res_g["ok"])
            self.assertEqual(res_g["overlays_compiled"], 6)  # 5 from 3x2 grid + 1 declarative composite
            self.assertTrue((char_grid / "assets" / "expressions" / "expr_upper_cold_pressure.png").is_file())
            rig_g = json.loads((char_grid / "expressions_rig.json").read_text(encoding="utf-8"))
            self.assertIn("cold_pressure", rig_g["presets"])
            self.assertNotIn("c16", rig_g["presets"])

    def test_25_canon_stage0_kit_preserves_custom_semantic_ids(self):
        import inspect
        import stage0_prompt_kit as s0

        src_text = inspect.getsource(s0.call_deepseek_stage0_research)
        self.assertIn("反模板化", src_text)
        self.assertIn("expression_profile", src_text)

        custom_7 = [
            {"id": "polite_cold_smile", "label": "礼貌发冷", "zh_prompt": "笑意不达眼底", "en_prompt": "Cold polite smile"},
            {"id": "silent_avert", "label": "沉默移目", "zh_prompt": "眼神平静移开", "en_prompt": "Quiet averted gaze"},
            {"id": "measured_nod", "label": "克制点头", "zh_prompt": "眉眼平稳", "en_prompt": "Measured calm nod"},
            {"id": "thin_smirk", "label": "淡薄冷笑", "zh_prompt": "唇角极浅一勾", "en_prompt": "Thin cool smirk"},
            {"id": "quiet_fatigue", "label": "隐忍倦意", "zh_prompt": "眼皮略沉", "en_prompt": "Quiet restrained fatigue"},
            {"id": "guarded_blink", "label": "审视微眯", "zh_prompt": "一侧眉轻挑", "en_prompt": "Guarded squinting gaze"},
            {"id": "rare_softening", "label": "罕见松弛", "zh_prompt": "眼尾极轻柔化", "en_prompt": "Rare softened eyes"},
        ]
        fake_resp = {
            "character_profile": {
                "character_id": "canon_demo",
                "display_name": {"zh": "雾枝", "en": "Kirieda"},
                "expression_profile": {
                    "expression_style_map": {"when_angry": "变得异常礼貌、微笑发冷"},
                    "omitted_emotions": ["夸张大哭：极度克制"],
                    "reaction_speed": {"preset": "slow_deadpan"},
                },
            },
            "expressions": custom_7,
        }
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "kit"
            with mock.patch.dict("os.environ", {"DEEPSEEK_API_KEY": "test_dummy_canon_key_123"}), \
                 mock.patch.object(s0, "call_deepseek_stage0_research", return_value=fake_resp):
                res = s0.generate_stage0_kit(
                    "canon_demo", "雾枝", "Kirieda", "原创测试物语", out_dir,
                    auto_deepseek=True, install_to_runtime=False, grid="3x3",
                )
            self.assertTrue(res["ok"])
            self.assertTrue(Path(res["expression_plan"]).is_file())
            plan = json.loads(Path(res["expression_plan"]).read_text(encoding="utf-8"))
            ids = {it["id"] for it in plan["expressions"]}
            for item in custom_7:
                self.assertIn(item["id"], ids)
            self.assertEqual(plan["grid"], [3, 3])
            self.assertEqual(plan["reaction_speed"]["preset"], "slow_deadpan")
            p1_txt = (out_dir / "01_DEEPSEEK_CHARACTER_RESEARCH_PROMPT.md").read_text(encoding="utf-8")
            self.assertIn("严禁机械套用固定 C02-C13", p1_txt)
            p2_txt = (out_dir / "02_DOUBAO_IMAGE_PROMPTS_ZH.md").read_text(encoding="utf-8")
            self.assertIn("polite_cold_smile", p2_txt)
            self.assertIn("3×3", p2_txt)

    def test_26_server_expression_profile_injection_and_transition_hold(self):
        profile = {
            "schema_version": "3.0.0",
            "character_id": "arch_cold",
            "display_name": {"zh": "冷礼", "en": "Reirei"},
            "creation_meta": {"mode": "assisted_creation", "is_original": True},
            "personality": {"archetype": "越生气越礼貌的克制角色", "core_traits": ["克制", "礼貌发冷"]},
            "expression_profile": {
                "expression_style_map": {"when_angry": "突然变得异常礼貌、微笑发冷"},
                "omitted_emotions": ["夸张大哭：绝不失控"],
                "reaction_speed": {"preset": "slow_deadpan", "return_to_base_delay_s": 2.3},
                "micro_habits": ["生气前先停顿半拍"],
            },
        }
        expr_rig = {
            "schema_version": 3,
            "character_id": "arch_cold",
            "default_preset": "calm_base",
            "presets": {
                "calm_base": {"code": "B01", "label": "平静", "speechTone": "neutral"},
                "polite_cold": {
                    "code": "S01", "label": "礼貌发冷", "speechTone": "neutral",
                    "transition": {"blend_rate": 4.2, "overlay_fade_in_s": 0.32, "hold_s": 3.1},
                },
            },
        }
        brain = rt_server.StandaloneCharacterBrain("arch_cold", profile, {"primary_engine": "mute"}, expr_rig, mock=True)
        self.assertIn("突然变得异常礼貌、微笑发冷", brain.system_prompt)
        self.assertIn("夸张大哭：绝不失控", brain.system_prompt)
        self.assertIn("slow_deadpan", brain.system_prompt)
        h = brain.health()
        self.assertEqual(h["reaction_speed"]["preset"], "slow_deadpan")
        self.assertIn("when_angry", h["expression_profile"]["expression_style_map"])

        # Per-preset transition.hold_s overrides return_to_base_delay_s and attaches transition to beat
        ch_tr = brain._build_timed_choreography(
            {"reply": "没关系，您请便。", "action": "polite_cold", "mood": "angry", "emotion_intent": "礼貌发冷",
             "beats": [{"text": "没关系，您请便。", "action": "polite_cold", "tone": "neutral"}]},
            audio_duration_s=2.0,
        )
        self.assertAlmostEqual(ch_tr["duration_s"], 5.1, places=2)  # 2.0 + 3.1
        self.assertEqual(ch_tr["beats"][0]["transition"]["blend_rate"], 4.2)
        self.assertEqual(ch_tr["emotion_intent"], "礼貌发冷")

        # Without per-preset hold_s, uses reaction_speed.return_to_base_delay_s (2.3)
        ch_rs = brain._build_timed_choreography(
            {"reply": "嗯。", "action": "calm_base", "mood": "neutral",
             "beats": [{"text": "嗯。", "action": "calm_base", "tone": "neutral"}]},
            audio_duration_s=1.0,
        )
        self.assertAlmostEqual(ch_rs["duration_s"], 3.3, places=2)  # 1.0 + 2.3

    def test_27_runtime_motion_polish_and_shio_mascot_contracts(self):
        # 1. Generic runtime files use strict LF, stay character-agnostic, and keep legacy fallback
        for rel in ("runtime/index.html", "runtime/style.css", "runtime/v2_engine.js", "runtime/webgl_mesh.js"):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

        js = (REPO_ROOT / "runtime" / "v2_engine.js").read_text(encoding="utf-8")
        self.assertNotIn("shio", js.lower(), "v2_engine.js must not hardcode character id 'shio'")
        self.assertNotIn("小汐", js, "v2_engine.js must not hardcode character name '小汐'")
        for token in (
            "DEFAULT_MOTION_TUNING",
            "drawOverlayEyeRig(",
            "drawOverlayBlink(",
            "backdrop_css",
            'role === "ahoge"',
            'role === "rigid_accessory"',
            "rebuildExtrasUI(",
            "applyStageBackdropMode(",
        ):
            self.assertIn(token, js, f"Missing expected runtime token: {token}")
        beat_block = js[js.index("_applyBeat(beat, holdDur)"):js.index("stepChoreographyTimeline(dt)")]
        self.assertNotIn("triggerBlink", beat_block, "_applyBeat must not force a blink on beat switch")

        gl_js = (REPO_ROOT / "runtime" / "webgl_mesh.js").read_text(encoding="utf-8")
        self.assertIn("uMatType == 3", gl_js)
        html = (REPO_ROOT / "runtime" / "index.html").read_text(encoding="utf-8")
        for el_id in ('id="btn-autoblink"', 'id="btn-transparent"', 'id="extras-bar"'):
            self.assertIn(el_id, html)

        # 2. Official showcase mascot Shio is public-safe, clean, and all motion/extras assets exist
        shio = REPO_ROOT / "runtime" / "characters" / "shio"
        self.assertTrue((shio / "ASSET_LICENSE.md").is_file())
        self.assertEqual(list(shio.glob("qa_v2_*.png")), [], "Scratch compiler QA PNGs must not live in runtime/characters/shio/")
        prof = json.loads((shio / "character_profile.json").read_text(encoding="utf-8"))
        self.assertTrue(prof.get("redistributable") is True)
        self.assertEqual(prof.get("character_id"), "shio")
        self.assertEqual(prof.get("license"), "CC-BY-NC-4.0")
        self.assertFalse(prof.get("idle_and_proactivity", {}).get("proactive_enabled", True))

        man = json.loads((shio / "assets" / "rig_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(man.get("character_id"), "shio")
        self.assertIn("motion_tuning", man)
        self.assertIn("ahoge", man)
        self.assertIn("extras", man)
        for ex_key in ("halo", "sunglasses", "scene"):
            self.assertFalse(man["extras"][ex_key].get("default_enabled", True), f"Shio extra '{ex_key}' should default OFF")

        erig = json.loads((shio / "expressions_rig.json").read_text(encoding="utf-8"))
        self.assertEqual(erig.get("character_id"), "shio")
        rigged = [k for k, v in erig["presets"].items() if v.get("eye_rig")]
        self.assertGreaterEqual(len(rigged), 7)
        for pk in rigged:
            for side in ("L", "R"):
                self.assertTrue((shio / erig["presets"][pk]["eye_rig"][side]["skin"]).is_file())
        self.assertFalse(erig["presets"]["headrub_melt"].get("blinkable", True))

        # 3. Legacy Aria remains cleanly compatible (no extras, no eye_rig, no motion_tuning override)
        aria_man = json.loads((REPO_ROOT / "runtime" / "characters" / "aria" / "assets" / "rig_manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("extras", aria_man)
        self.assertNotIn("motion_tuning", aria_man)


if __name__ == "__main__":
    unittest.main(verbosity=2)
