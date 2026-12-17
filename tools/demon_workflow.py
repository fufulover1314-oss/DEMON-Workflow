"""
DEMON Workflow · Unified End-to-End 2.5D Character Production CLI & Beginner Wizard

Subcommands:
  normalize-source Stage -1: analyze arbitrary illustration, extract identity, route (auto/keep/rebuild), resume/lock
  compare-ref      Build side-by-side comparison sheet between Stage -1 candidate and an optional reference image
  inspect-source   Batch-check portrait resolution, background whiteness, and format
  prep-source      Normalize single image or folder to pure-white RGB PNGs for See-through
  auto-layer       Invoke local NVIDIA See-through inference OR print guided online Space instructions
  repair-psd       Clean noise, fix facial Z-order, normalize L/R layers, detect/recover dropped headwear
  build-pack       Build Unified Character Pack v1 (auto anchors, auto framing, SHA-256 manifest)
  validate-pack    Verify schema, PNG RGBA format, SHA-256 integrity, and optional public-safety gate
  run-from-psd     One-shot pipeline: repair-psd -> build-pack -> validate-pack
  compile-v2       Compile repaired PSD into V2.5 2K WebGL2 ArtMesh character + Stage-0 anchor
  create-persona   Stage 0 V3: build persona + decoupled expression plan (canon/assisted/reference/autonomous) + preview
  lock-persona     Lock or unlock dotted profile fields so regeneration preserves user edits
  preview-persona  Render or print low-cost Stage 0 preview card (persona, dialogues, expressions, voices)
  match-voice      Discover installed TTS engines, rank public voices, emit voice_config.json & optional auditions
  install-voice    Validate (no cloning) and bind voice_config.json into runtime/characters/<char>/
  gen-stage0-kit   Generate copy-paste Stage-0 prompts for DeepSeek, Doubao/Jimeng, Gemini Web & GPT
  install-profile  Validate and bind a Stage-0 character_profile.json into runtime/characters/<char>/
  compile-expression-plan  Compile expression_plan.json into procedural expressions_rig.json (pre-art preview)
  patch-expressions Align Stage-0 2x2 or single-image expressions (.png/.jpg/.webp) into overlays & mouths
  serve            Launch standalone V2.5 WebGL2 + AI Companion server on 127.0.0.1
  preview          Alias for `serve` (auto-compiles v1 PSD packs if needed)
  wizard           Beginner-friendly interactive Chinese CLI walkthrough (Domestic & Global Web routes)
"""

from __future__ import annotations

import argparse
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import webbrowser
from pathlib import Path

# Ensure sibling modules resolve cleanly regardless of CWD
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from pack_builder import build_character_pack  # noqa: E402
from pack_validator import validate_character_pack  # noqa: E402
from seethrough_psd_repair import repair_seethrough_psd  # noqa: E402
from source_prep import batch_prepare, collect_images, inspect_image  # noqa: E402


def cmd_inspect_source(args: argparse.Namespace) -> int:
    imgs = collect_images(Path(args.input))
    if not imgs:
        print(json.dumps({"ok": False, "error": f"No supported images found at {args.input}"}, ensure_ascii=False, indent=2))
        return 1
    items = [inspect_image(p) for p in imgs]
    ok_all = all(i.get("ok") for i in items)
    print(json.dumps({"ok": ok_all, "count": len(items), "items": items}, ensure_ascii=False, indent=2))
    return 0 if ok_all else 1


def cmd_prep_source(args: argparse.Namespace) -> int:
    res = batch_prepare(Path(args.input), Path(args.out_dir), max_side=args.max_side)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["count"] > 0 and res["ok_count"] == res["count"] else 1


def resolve_seethrough_entrypoint(seethrough_dir: Path) -> Path | None:
    """Resolve upstream `inference/scripts/inference_psd.py` or legacy root `inference_psd.py`."""
    for rel in (Path("inference") / "scripts" / "inference_psd.py", Path("inference_psd.py")):
        cand = (seethrough_dir / rel).resolve()
        if cand.is_file():
            return cand
    return None


def cmd_normalize_source(args: argparse.Namespace) -> int:
    from stage_minus1_normalizer import main as sm1_main

    argv = ["--id", args.id, "--mode", args.mode, "--backend", args.backend, "--channel", args.channel, "--max-retries", str(args.max_retries), "--max-side", str(args.max_side)]
    if args.src:
        argv.extend(["--src", str(args.src)])
    if args.work_root:
        argv.extend(["--work-root", str(args.work_root)])
    if args.analysis_json:
        argv.extend(["--analysis-json", str(args.analysis_json)])
    if args.identity_json:
        argv.extend(["--identity-json", str(args.identity_json)])
    if args.resume:
        argv.append("--resume")
    if args.candidate:
        argv.extend(["--candidate", str(args.candidate)])
    if args.model_label:
        argv.extend(["--model-label", args.model_label])
    if args.cost_label:
        argv.extend(["--cost-label", args.cost_label])
    if args.retry_reason:
        argv.extend(["--retry-reason", args.retry_reason])
    if args.failed_regions:
        argv.extend(["--failed-regions", args.failed_regions])
    if args.lock_candidate:
        argv.extend(["--lock-candidate", args.lock_candidate])
    if args.accept_inferred_rebuild:
        argv.append("--accept-inferred-rebuild")
    return sm1_main(argv)


def cmd_compare_ref(args: argparse.Namespace) -> int:
    from stage_minus1_normalizer import build_comparison_sheet, compute_deterministic_metrics

    work_root = Path(args.work_root) if args.work_root else (TOOLS_DIR.parent / "work")
    sm1_dir = work_root / args.id.strip().lower() / "stage_minus1"
    state_p = sm1_dir / "state.json"
    if not state_p.is_file():
        print(json.dumps({"ok": False, "error": f"Stage -1 state not found: {state_p}"}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    state = json.loads(state_p.read_text(encoding="utf-8"))
    orig_p = Path(state["references"]["identity_ref"])
    cand_p = Path(args.candidate) if args.candidate else Path(state["references"].get("structure_ref_ready") or "")
    ref_p = Path(args.ref)
    if not cand_p.is_file() or not ref_p.is_file():
        print(json.dumps({"ok": False, "error": f"Missing candidate ({cand_p}) or ref ({ref_p})"}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    out_p = Path(args.out) if args.out else (sm1_dir / "qa" / "compare_with_reference.png")
    c_metrics = compute_deterministic_metrics(cand_p)
    build_comparison_sheet(
        [
            ("01 ORIGINAL", orig_p),
            ("INDEPENDENT CANDIDATE", cand_p),
            ("REFERENCE (REVIEW ONLY)", ref_p),
        ],
        out_p,
        face_crop_path=cand_p,
        face_bbox_norm=c_metrics.get("subject_bbox_norm"),
        footer_lines=[f"id={args.id} | Post-generation review comparison only (reference was NOT used as generation input)"],
    )
    print(json.dumps({"ok": True, "comparison_sheet": str(out_p)}, ensure_ascii=False, indent=2))
    return 0


def cmd_auto_layer(args: argparse.Namespace) -> int:
    src = Path(args.src).resolve()
    out_dir = Path(args.out_dir).resolve()
    if not src.exists():
        print(f"[ERROR] Source path does not exist: {src}", file=sys.stderr)
        return 1

    if args.mode == "local":
        st_dir = Path(args.seethrough_dir).resolve() if args.seethrough_dir else None
        script = resolve_seethrough_entrypoint(st_dir) if st_dir else None
        if not script or not st_dir:
            print(
                "[ERROR] --mode local requires --seethrough-dir pointing to a cloned shitagaki-lab/see-through repo "
                "(containing `inference/scripts/inference_psd.py` or legacy `inference_psd.py`) with CUDA-enabled PyTorch.",
                file=sys.stderr,
            )
            return 2
        out_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            sys.executable,
            str(script),
            "--srcp", str(src),
            "--save_dir", str(out_dir),
            "--resolution", str(args.resolution),
            "--save_to_psd",
            "--tblr_split",
        ]
        if getattr(args, "resolution_depth", 0):
            cmd.extend(["--resolution_depth", str(args.resolution_depth)])
        if getattr(args, "group_offload", False):
            cmd.append("--group_offload")
        print("[INFO] Launching local See-through inference:", subprocess.list2cmdline(cmd) if os.name == "nt" else " ".join(cmd))
        return subprocess.call(cmd, cwd=str(st_dir))

    # Guided online mode (honest manual bridge for non-CUDA GPUs such as Intel Arc / CPU-only laptops)
    prep_res = batch_prepare(src, out_dir / "prepared_inputs", max_side=1600)
    guide = {
        "mode": "online-guide",
        "reason": "See-through local inference requires an NVIDIA CUDA GPU (>=16 GB VRAM). On Intel Arc / AMD / CPU machines, use the official online demo.",
        "prepared_inputs": [i.get("prepared_file") for i in prep_res.get("items", []) if i.get("ok")],
        "online_demos": [
            "https://www.modelscope.cn/studios/ljsabc/See-Through  (推荐：国内访问稳定，登录免费使用)",
            "https://huggingface.co/spaces/24yearsold/see-through-demo  (官方 HuggingFace ZeroGPU，建议登录账号)"
        ],
        "manual_steps": [
            "1. 确认你拥有该立绘的合法使用权限（切勿上传涉密或禁止外传的素材）。",
            "2. 打开上述在线演示页，上传 prepared_inputs/ 中的纯白底 PNG，勾选左右拆分（L/R split），运行约 2-3 分钟。",
            "3. 下载生成的 .psd 文件后，执行：python tools/demon_workflow.py run-from-psd --psd <下载的PSD> --src <原图PNG> --out-dir <输出目录> --id <角色ID> --name-zh <中文名> --name-en <英文名>"
        ],
    }
    print(json.dumps(guide, ensure_ascii=False, indent=2))
    return 0


def cmd_repair_psd(args: argparse.Namespace) -> int:
    try:
        src_path = Path(args.src).resolve() if args.src else None
        # Safety guard: prevent accidentally passing a Stage -1 raw original illustration (01_original.*)
        # as `--src` to repair-psd when a standardized PNG exists (would falsely mark removed scene props as missing!).
        if src_path and src_path.is_file() and not getattr(args, "allow_raw_src", False):
            if src_path.stem == "01_original" and src_path.parent.name == "refs":
                std_dir = src_path.parent.parent / "standardized"
                if std_dir.is_dir():
                    raise ValueError(
                        f"Refusing to use raw Stage -1 original '{src_path}' as `repair-psd --src`. "
                        f"Pass the SAME standardized PNG under '{std_dir}' that was given to See-through "
                        "(or pass --allow-raw-src to override explicitly)."
                    )
        res = repair_seethrough_psd(
            Path(args.psd),
            Path(args.out),
            src_image=src_path,
            merge_lr_for_anime25d=not args.no_merge_lr,
            recover_headwear=args.recover_headwear,
            diag_dir=Path(args.diag_dir) if args.diag_dir else None,
            export_layers_dir=Path(args.export_layers_dir) if args.export_layers_dir else None,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


def cmd_build_pack(args: argparse.Namespace) -> int:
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
    return 0


def cmd_validate_pack(args: argparse.Namespace) -> int:
    res = validate_character_pack(Path(args.pack_dir), require_public_safe=args.require_public_safe)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_run_from_psd(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    pack_dir = Path(args.out_dir)
    repaired_psd = work_dir / f"{args.id}_repaired.psd"
    diag_dir = work_dir / "diagnostics"

    repair_res = repair_seethrough_psd(
        Path(args.psd),
        repaired_psd,
        src_image=Path(args.src) if args.src else None,
        merge_lr_for_anime25d=True,
        recover_headwear=args.recover_headwear,
        diag_dir=diag_dir,
    )
    pack_res = build_character_pack(
        repaired_psd,
        pack_dir,
        character_id=args.id,
        name_zh=args.name_zh,
        name_en=args.name_en,
        name_ja=args.name_ja,
        redistributable=args.redistributable,
        asset_license=args.license,
        attribution=args.attribution,
        source_note=args.source_note or f"Built via demon_workflow run-from-psd from {Path(args.psd).name}",
        profile_json=Path(args.profile_json) if args.profile_json else None,
        voice_json=Path(args.voice_json) if args.voice_json else None,
        anime25d_rig_json=Path(args.rig_json) if args.rig_json else None,
        include_psd_copy=args.include_psd,
    )
    val_res = validate_character_pack(pack_dir, require_public_safe=args.require_public_safe)

    summary = {
        "ok": val_res["ok"],
        "repaired_psd": str(repaired_psd),
        "repair_summary": {
            "raw_layers": repair_res["raw_layer_count"],
            "output_layers": repair_res["output_layer_count"],
            "noise_islands_removed": repair_res["noise_islands_removed"],
            "dropped_regions_count": (repair_res.get("dropped_regions_report") or {}).get("dropped_region_count", 0),
            "headwear_recovered": (repair_res.get("dropped_regions_report") or {}).get("headwear_recovered", False),
        },
        "pack_summary": pack_res,
        "validation": val_res,
        "next_steps": [
            f"1. 可将 {repaired_psd} 直接拖入 https://852wa.github.io/Anime2.5DRig/ 进行 10 秒实时物理绑定与录制。",
            f"2. 执行 `python tools/demon_workflow.py preview \"{pack_dir}\"` 即可在本地通用运行时预览角色包。"
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if val_res["ok"] else 1


def cmd_compile_v2(args: argparse.Namespace) -> int:
    cmd = [
        sys.executable, str(TOOLS_DIR / "v2_pack_compiler.py"),
        "--psd", str(args.psd),
        "--out-dir", str(args.out_dir),
        "--id", args.id,
        "--name-zh", args.name_zh,
        "--name-en", args.name_en,
        "--theme", args.theme,
    ]
    if args.profile_json:
        cmd.extend(["--profile-json", str(args.profile_json)])
    if args.voice_json:
        cmd.extend(["--voice-json", str(args.voice_json)])
    if args.no_esrgan:
        cmd.append("--no-esrgan")
    return subprocess.call(cmd)


def cmd_gen_stage0_kit(args: argparse.Namespace) -> int:
    cmd = [
        sys.executable, str(TOOLS_DIR / "stage0_prompt_kit.py"),
        "--char", args.char,
        "--name-zh", args.name_zh,
        "--name-en", args.name_en,
    ]
    if args.source_work:
        cmd.extend(["--source-work", args.source_work])
    if args.out_dir:
        cmd.extend(["--out-dir", str(args.out_dir)])
    if args.anchor_hint:
        cmd.extend(["--anchor-hint", args.anchor_hint])
    if args.auto_deepseek:
        cmd.append("--auto-deepseek")
    if getattr(args, "no_install", False):
        cmd.append("--no-install")
    if getattr(args, "runtime_dir", ""):
        cmd.extend(["--runtime-dir", str(args.runtime_dir)])
    if getattr(args, "create_runtime_dir", False):
        cmd.append("--create-runtime-dir")
    if getattr(args, "mode", "") and args.mode != "auto":
        cmd.extend(["--mode", args.mode])
    if getattr(args, "user_hints", ""):
        cmd.extend(["--user-hints", args.user_hints])
    if getattr(args, "voice_hints", ""):
        cmd.extend(["--voice-hints", args.voice_hints])
    if getattr(args, "identity_json", ""):
        cmd.extend(["--identity-json", str(args.identity_json)])
    if str(getattr(args, "expr_count", "14")) != "14":
        cmd.extend(["--expr-count", str(args.expr_count)])
    if str(getattr(args, "grid", "2x2")) != "2x2":
        cmd.extend(["--grid", str(args.grid)])
    if getattr(args, "lock", ""):
        cmd.extend(["--lock", args.lock])
    if getattr(args, "import_json", ""):
        cmd.extend(["--import-json", str(args.import_json)])
    if getattr(args, "plan", ""):
        cmd.extend(["--plan", str(args.plan)])
    for rc_item in (getattr(args, "ref_char", None) or []):
        cmd.extend(["--ref-char", rc_item])
    if getattr(args, "ref_research_json", ""):
        cmd.extend(["--ref-research-json", str(args.ref_research_json)])
    return subprocess.call(cmd)


def cmd_create_persona(args: argparse.Namespace) -> int:
    from persona_architect import _split_list, create_persona_bundle, parse_expr_count, parse_grid_spec
    from stage0_prompt_kit import install_character_profile, render_image_prompts_from_plan

    repo_root = TOOLS_DIR.parent
    out_dir = Path(args.out_dir) if args.out_dir else (repo_root / "work" / args.char / "stage0_kit")
    hints = json.loads(Path(args.hints_json).read_text(encoding="utf-8")) if args.hints_json else args.user_hints
    try:
        res = create_persona_bundle(
            char_id=args.char,
            name_zh=args.name_zh,
            name_en=args.name_en,
            out_dir=out_dir,
            source_work=args.source_work,
            mode=args.mode,
            user_hints=hints,
            voice_hints=args.voice_hints,
            traits=args.traits,
            relationship=args.relationship,
            ref_chars=args.ref_char,
            speech_refs=args.speech_ref,
            expression_refs=args.expression_ref,
            interaction_prefs=args.interaction_prefs,
            user_constraints=args.constraints,
            locked_traits=args.locked_traits,
            ref_research_json=Path(args.ref_research_json) if args.ref_research_json else None,
            identity_json=Path(args.identity_json) if args.identity_json else None,
            visual_json=Path(args.visual_json) if args.visual_json else None,
            expr_count=parse_expr_count(args.expr_count, default=14),
            grid=parse_grid_spec(getattr(args, "grid", "2x2")),
            auto_llm=bool(args.auto_llm),
            import_bundle=Path(args.import_json) if args.import_json else None,
            lock_fields=_split_list(args.lock),
        )
        plan = json.loads(Path(res["expression_plan"]).read_text(encoding="utf-8"))
        p2, p3 = render_image_prompts_from_plan(plan, out_dir)
        res["image_prompts"] = {"zh": str(p2), "en": str(p3)}
        if not args.no_install:
            rt_dir = Path(args.runtime_dir) if args.runtime_dir else None
            inst = install_character_profile(
                Path(res["character_profile"]),
                args.char,
                runtime_chars_dir=rt_dir,
                create_dir=bool(args.create_runtime_dir),
                only_if_missing_or_template=(res["generator"] == "offline_scaffold"),
            )
            res["runtime_profile_installed"] = bool(inst.get("installed"))
            res["runtime_profile_target"] = inst.get("target", "")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


def cmd_lock_persona(args: argparse.Namespace) -> int:
    from persona_architect import _split_list, update_profile_locks

    repo_root = TOOLS_DIR.parent
    prof_p = Path(args.profile) if args.profile else (repo_root / "work" / args.char / "stage0_kit" / "character_profile.json")
    try:
        res = update_profile_locks(prof_p, lock=_split_list(args.lock), unlock=_split_list(args.unlock))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


def cmd_preview_persona(args: argparse.Namespace) -> int:
    from persona_architect import render_persona_preview_markdown

    repo_root = TOOLS_DIR.parent
    kit_dir = Path(args.kit_dir) if args.kit_dir else (repo_root / "work" / args.char / "stage0_kit")
    prof_p = kit_dir / "character_profile.json"
    plan_p = kit_dir / "expression_plan.json"
    if not prof_p.is_file() or not plan_p.is_file():
        print(json.dumps({"ok": False, "error": f"Missing character_profile.json or expression_plan.json in {kit_dir}"}, ensure_ascii=False), file=sys.stderr)
        return 1
    prof = json.loads(prof_p.read_text(encoding="utf-8"))
    plan = json.loads(plan_p.read_text(encoding="utf-8"))
    vcfg = json.loads((kit_dir / "voice_config.json").read_text(encoding="utf-8")) if (kit_dir / "voice_config.json").is_file() else None
    rr = json.loads((kit_dir / "reference_research.json").read_text(encoding="utf-8")) if (kit_dir / "reference_research.json").is_file() else {}
    md = render_persona_preview_markdown(prof, plan, voice_cfg=vcfg, dossiers=rr.get("dossiers"))
    out_p = kit_dir / "STAGE0_PREVIEW.md"
    out_p.write_text(md, encoding="utf-8", newline="\n")
    print(md)
    return 0


def cmd_match_voice(args: argparse.Namespace) -> int:
    from voice_matcher import main as vm_main

    argv = ["--char", args.char, "--top-k", str(args.top_k), "--audition-count", str(args.audition_count)]
    if args.profile:
        argv.extend(["--profile", str(args.profile)])
    if args.out_dir:
        argv.extend(["--out-dir", str(args.out_dir)])
    if args.select:
        argv.extend(["--select", args.select])
    if args.audition:
        argv.append("--audition")
    if args.audition_text:
        argv.extend(["--audition-text", args.audition_text])
    if args.offline:
        argv.append("--offline")
    if args.no_install:
        argv.append("--no-install")
    if args.runtime_dir:
        argv.extend(["--runtime-dir", str(args.runtime_dir)])
    return vm_main(argv)


def cmd_install_voice(args: argparse.Namespace) -> int:
    from voice_matcher import install_voice_config

    repo_root = TOOLS_DIR.parent
    src = Path(args.voice_config) if args.voice_config else (repo_root / "work" / args.char / "stage0_kit" / "voice_config.json")
    rt_dir = Path(args.runtime_dir) if args.runtime_dir else None
    try:
        res = install_voice_config(src, args.char, runtime_chars_dir=rt_dir, create_dir=bool(args.create_dir))
        print(json.dumps({"ok": bool(res.get("installed")), **res}, ensure_ascii=False, indent=2))
        return 0 if res.get("installed") else 1
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


def cmd_compile_expression_plan(args: argparse.Namespace) -> int:
    from v2_expression_patcher import compile_plan_procedural

    repo_root = TOOLS_DIR.parent
    plan_p = Path(args.plan) if args.plan else (repo_root / "work" / args.char / "stage0_kit" / "expression_plan.json")
    cdir = Path(args.char_dir).resolve() if args.char_dir else None
    try:
        res = compile_plan_procedural(args.char, plan_p, char_dir=cdir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


def cmd_install_profile(args: argparse.Namespace) -> int:
    from stage0_prompt_kit import install_character_profile

    repo_root = TOOLS_DIR.parent
    prof_src = Path(args.profile) if args.profile else (repo_root / "work" / args.char / "stage0_kit" / "character_profile.json")
    rt_dir = Path(args.runtime_dir) if args.runtime_dir else None
    try:
        res = install_character_profile(
            prof_src,
            args.char,
            runtime_chars_dir=rt_dir,
            create_dir=bool(args.create_dir),
            backup=not bool(args.no_backup),
        )
        print(json.dumps({"ok": bool(res.get("installed")), **res}, ensure_ascii=False, indent=2))
        return 0 if res.get("installed") else 1
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


def cmd_patch_expressions(args: argparse.Namespace) -> int:
    cmd = [
        sys.executable, str(TOOLS_DIR / "v2_expression_patcher.py"),
        "--char", args.char,
        "--stage0-dir", str(args.stage0_dir),
    ]
    if args.char_dir:
        cmd.extend(["--char-dir", str(args.char_dir)])
    if getattr(args, "plan", ""):
        cmd.extend(["--plan", str(args.plan)])
    if getattr(args, "include_uncompiled_procedural", False):
        cmd.append("--include-uncompiled-procedural")
    if args.skip_esrgan:
        cmd.append("--skip-esrgan")
    rc = subprocess.call(cmd)
    if rc == 0:
        # Auto-sync pending Stage-0 character_profile.json if runtime still lacks a custom profile
        repo_root = TOOLS_DIR.parent
        cand_prof = repo_root / "work" / args.char / "stage0_kit" / "character_profile.json"
        if cand_prof.is_file():
            from stage0_prompt_kit import install_character_profile
            rt_dir = Path(args.char_dir).resolve().parent if args.char_dir else None
            try:
                inst = install_character_profile(
                    cand_prof, args.char, runtime_chars_dir=rt_dir, only_if_missing_or_template=True
                )
                if inst.get("installed") and not inst.get("unchanged"):
                    print(f"[demon_workflow] AUTO-BOUND Stage-0 profile -> {inst['target']}", flush=True)
            except Exception as e:
                print(f"[demon_workflow] WARN: could not auto-bind {cand_prof}: {e}", file=sys.stderr)
    return rc


def cmd_serve(args: argparse.Namespace) -> int:
    srv = TOOLS_DIR.parent / "runtime" / "server.py"
    if not srv.is_file():
        print("[ERROR] runtime/server.py not found next to tools/.", file=sys.stderr)
        return 1
    port = args.port
    url = f"http://{args.host}:{port}/" + (f"?char={args.char}" if args.char else "")
    if args.open_browser:
        webbrowser.open(url)
    cmd = [sys.executable, str(srv), "--host", args.host, "--port", str(port)]
    if args.voice_mode:
        cmd.extend(["--voice-mode", args.voice_mode])
    if args.mock:
        cmd.append("--mock")
    return subprocess.call(cmd)


def cmd_preview(args: argparse.Namespace) -> int:
    pack_dir = Path(args.pack_dir).resolve()
    target_char = args.char or ""
    if (pack_dir / "character.json").is_file():
        val = validate_character_pack(pack_dir)
        if not val["ok"]:
            print("[ERROR] Character Pack failed pre-import validation:", file=sys.stderr)
            print(json.dumps(val, ensure_ascii=False, indent=2), file=sys.stderr)
            return 1
        char_meta = json.loads((pack_dir / "character.json").read_text(encoding="utf-8"))
        cid = char_meta["character_id"]
        rt_char_dir = TOOLS_DIR.parent / "runtime" / "characters" / cid
        if cid == "open_mascot_aria" and (TOOLS_DIR.parent / "runtime" / "characters" / "aria" / "assets" / "rig_manifest.json").is_file():
            target_char = target_char or "aria"
        elif (rt_char_dir / "assets" / "rig_manifest.json").is_file():
            target_char = target_char or cid
        else:
            # If the v1 pack bundles a PSD under source/*.psd, auto-compile it into a V2.5 WebGL2 preview character!
            psds = sorted((pack_dir / "source").glob("*.psd")) if (pack_dir / "source").is_dir() else []
            if psds:
                disp = char_meta.get("display_name", {})
                comp_cmd = [
                    sys.executable, str(TOOLS_DIR / "v2_pack_compiler.py"),
                    "--psd", str(psds[0]),
                    "--out-dir", str(rt_char_dir),
                    "--id", cid,
                    "--name-zh", disp.get("zh", cid),
                    "--name-en", disp.get("en", cid),
                    "--no-esrgan",
                ]
                prof_p = pack_dir / char_meta.get("paths", {}).get("personality", "personality/character_profile.json")
                voice_p = pack_dir / char_meta.get("paths", {}).get("voice", "voice/voice_config.json")
                if prof_p.is_file():
                    comp_cmd.extend(["--profile-json", str(prof_p)])
                if voice_p.is_file():
                    comp_cmd.extend(["--voice-json", str(voice_p)])
                rc_comp = subprocess.call(comp_cmd)
                if rc_comp != 0:
                    return rc_comp
                target_char = target_char or cid
            else:
                print(
                    f"[ERROR] Pack '{cid}' has no compiled V2.5 WebGL2 rig and no source/*.psd to auto-compile. "
                    "Run `python tools/demon_workflow.py compile-v2 --psd <repaired.psd> --out-dir runtime/characters/<id> ...` first.",
                    file=sys.stderr,
                )
                return 1
    elif (pack_dir / "assets" / "rig_manifest.json").is_file():
        target_char = target_char or pack_dir.name

    ns = argparse.Namespace(
        host="127.0.0.1",
        port=args.port,
        char=target_char,
        voice_mode=None,
        mock=False,
        open_browser=args.open_browser,
    )
    return cmd_serve(ns)


def cmd_wizard(_args: argparse.Namespace) -> int:
    print("=" * 68)
    print("  DEMON-Workflow V2.5 · 2.5D 角色生产交互式向导（国内/海外通用版）")
    print("=" * 68)
    print("支持路线：")
    print("  · 国内零翻墙：DeepSeek（网页/API）+ 豆包/即梦生图 + ModelScope 魔搭拆层")
    print("  · 纯网页零 IDE：Gemini 网页版（Task/Nano Banana）或 ChatGPT + HF/魔搭")
    print("  · 完整端到端：预处理 → PSD 修复 → V2.5 WebGL2 编译 → 原画表情注入 → 本地预览\n")

    print("请选择当前进度：")
    print("  [0] 只有一张带背景/歪头/动作的任意插画（Stage -1 立绘标准化：分析、提取身份、生成标准正面立绘提示词或导入候选）")
    print("  [1] 只有一张标准纯白/透明底立绘（跳过 Stage -1，直接纯白底预处理 + 拆层指引 + 生成 Stage 0 提示词包）")
    print("  [2] 已拿到 See-through 导出的 .psd（一键修复 + 编译 V2.5 WebGL2 骨架 + 生成 Stage 0 锚点与提示词包）")
    print("  [3] 已用豆包/即梦/Gemini/GPT 生成表情图（自动对齐编译并写入 expressions_rig.json）")
    print("  [4] 直接启动本地 V2.5 WebGL2 运行时预览角色")
    mode = input("请输入选项 (0/1/2/3/4): ").strip()

    if mode == "0":
        src = input("请输入任意插画路径: ").strip().strip('"')
        cid = input("请输入英文角色 ID（小写字母/数字/下划线，如 my_char）: ").strip()
        nmode = input("处理模式 [auto=自动判断 / keep=保留原立绘不重画 / rebuild=强制重建]（默认 auto）: ").strip() or "auto"
        return cmd_normalize_source(argparse.Namespace(
            id=cid, src=src, work_root="", mode=nmode, backend="auto",
            analysis_json="", identity_json="", resume=False, candidate="",
            channel="web_manual_relay", model_label="", cost_label="unknown",
            retry_reason="", failed_regions="", max_retries=2, lock_candidate="",
            accept_inferred_rebuild=False, max_side=1600,
        ))

    if mode == "1":
        src = input("请输入原始立绘图片路径: ").strip().strip('"')
        cid = input("请输入英文角色 ID（小写字母/数字/下划线，如 my_char）: ").strip()
        nzh = input("请输入角色中文名: ").strip()
        nen = input("请输入角色英文名: ").strip()
        work_title = input("（可选）作品名称（如 葬送的芙莉莲，直接回车跳过）: ").strip()
        work_root = Path("./work") / cid
        cmd_auto_layer(argparse.Namespace(src=src, out_dir=str(work_root / "seethrough"), mode="online-guide", seethrough_dir="", resolution=1280))
        auto_ds = input("是否直接调用 .env 中的 DEEPSEEK_API_KEY 自动定制角色档案与表情提示词？(y/N): ").strip().lower() == "y"
        return cmd_gen_stage0_kit(argparse.Namespace(
            char=cid, name_zh=nzh, name_en=nen, source_work=work_title,
            out_dir=str(work_root / "stage0_kit"), anchor_hint="", auto_deepseek=auto_ds,
        ))

    if mode == "2":
        psd = input("请输入 See-through 导出的 raw.psd 路径: ").strip().strip('"')
        src = input("（可选）请输入纯白底预处理原图路径（直接回车跳过）: ").strip().strip('"')
        cid = input("请输入英文角色 ID（小写字母/数字/下划线，如 my_char）: ").strip()
        nzh = input("请输入角色中文名: ").strip()
        nen = input("请输入角色英文名: ").strip()
        work_title = input("（可选）作品名称: ").strip()
        rec = input("是否尝试自动找回面部上方丢失的皇冠/头饰？(y/N): ").strip().lower() == "y"
        theme = input("光影主题 [moonlight / gothic / daylight]（默认 moonlight）: ").strip() or "moonlight"
        work_root = Path("./work") / cid
        rep_psd = work_root / f"{cid}_repaired.psd"
        rc1 = cmd_repair_psd(argparse.Namespace(
            psd=psd, out=str(rep_psd), src=src, no_merge_lr=False,
            recover_headwear=rec, diag_dir=str(work_root / "diagnostics"), export_layers_dir="",
        ))
        if rc1 != 0:
            return rc1
        rt_out = TOOLS_DIR.parent / "runtime" / "characters" / cid
        rc2 = cmd_compile_v2(argparse.Namespace(
            psd=str(rep_psd), out_dir=str(rt_out), id=cid, name_zh=nzh, name_en=nen,
            profile_json="", voice_json="", theme=theme, no_esrgan=False,
        ))
        if rc2 != 0:
            return rc2
        auto_ds = input("是否调用 .env 中的 DEEPSEEK_API_KEY 自动定制人设与豆包/Gemini 生图提示词？(y/N): ").strip().lower() == "y"
        return cmd_gen_stage0_kit(argparse.Namespace(
            char=cid, name_zh=nzh, name_en=nen, source_work=work_title,
            out_dir=str(work_root / "stage0_kit"),
            anchor_hint=str(rt_out / "stage0" / "face_anchor_512.png"),
            auto_deepseek=auto_ds,
        ))

    if mode == "3":
        cid = input("请输入已编译的角色 ID（如 my_char）: ").strip()
        s0 = input(f"请输入存放豆包/Gemini/GPT 表情图的目录（默认 ./work/{cid}/stage0_expressions）: ").strip().strip('"') or f"./work/{cid}/stage0_expressions"
        rc = cmd_patch_expressions(argparse.Namespace(char=cid, stage0_dir=s0, char_dir="", skip_esrgan=False))
        if rc == 0 and input("表情已注入成功！是否立即启动浏览器预览？(Y/n): ").strip().lower() != "n":
            return cmd_serve(argparse.Namespace(host="127.0.0.1", port=8766, char=cid, voice_mode=None, mock=False, open_browser=True))
        return rc

    cid = input("请输入要预览的角色 ID（默认 aria，直接回车）: ").strip() or "aria"
    return cmd_serve(argparse.Namespace(host="127.0.0.1", port=8766, char=cid, voice_mode=None, mock=False, open_browser=True))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="demon_workflow", description="DEMON 2.5D Open Character Production Workflow CLI")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("normalize-source", help="Stage -1: analyze arbitrary illustration, route (auto/keep/rebuild), export prompts or resume with candidate")
    p.add_argument("--id", required=True, help="Character ID")
    p.add_argument("--src", default="", help="Input illustration path")
    p.add_argument("--work-root", default="", help="Override work root directory (default: ./work)")
    p.add_argument("--mode", choices=["auto", "keep", "rebuild"], default="auto")
    p.add_argument("--backend", choices=["auto", "relay", "api"], default="auto")
    p.add_argument("--analysis-json", default="")
    p.add_argument("--identity-json", default="")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--candidate", default="")
    p.add_argument("--channel", choices=["deterministic", "api_adapter", "agent_assisted", "web_manual_relay"], default="web_manual_relay")
    p.add_argument("--model-label", default="")
    p.add_argument("--cost-label", default="unknown")
    p.add_argument("--retry-reason", default="")
    p.add_argument("--failed-regions", default="")
    p.add_argument("--max-retries", type=int, default=2)
    p.add_argument("--lock-candidate", default="")
    p.add_argument("--accept-inferred-rebuild", action="store_true")
    p.add_argument("--max-side", type=int, default=1600)
    p.set_defaults(func=cmd_normalize_source)

    p = sub.add_parser("compare-ref", help="Build side-by-side comparison sheet against a post-generation reference portrait")
    p.add_argument("--id", required=True)
    p.add_argument("--ref", required=True)
    p.add_argument("--candidate", default="")
    p.add_argument("--work-root", default="")
    p.add_argument("--out", default="")
    p.set_defaults(func=cmd_compare_ref)

    p = sub.add_parser("inspect-source", help="Inspect single portrait or directory before auto-layering")
    p.add_argument("input", help="Image file or directory")
    p.set_defaults(func=cmd_inspect_source)

    p = sub.add_parser("prep-source", help="Normalize portrait(s) to pure-white RGB PNGs for See-through")
    p.add_argument("input", help="Image file or directory")
    p.add_argument("--out-dir", required=True, help="Output directory")
    p.add_argument("--max-side", type=int, default=1600, help="Max width/height in px (default 1600)")
    p.set_defaults(func=cmd_prep_source)

    p = sub.add_parser("auto-layer", help="Run local NVIDIA See-through OR prepare guided online Space input")
    p.add_argument("--src", required=True, help="Source portrait image or folder")
    p.add_argument("--out-dir", required=True, help="Output directory")
    p.add_argument("--mode", choices=["online-guide", "local"], default="online-guide")
    p.add_argument("--seethrough-dir", default="", help="Path to local cloned shitagaki-lab/see-through repo (--mode local)")
    p.add_argument("--resolution", type=int, default=1280)
    p.add_argument("--resolution-depth", type=int, default=0, help="Optional --resolution_depth for See-through (e.g. 768 on 12GB VRAM)")
    p.add_argument("--group-offload", action="store_true", help="Pass --group_offload to See-through on lower-VRAM GPUs")
    p.set_defaults(func=cmd_auto_layer)

    p = sub.add_parser("repair-psd", help="Clean noise, fix facial Z-order, normalize L/R layers & recover headwear")
    p.add_argument("--psd", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--src", default="")
    p.add_argument("--no-merge-lr", action="store_true")
    p.add_argument("--recover-headwear", action="store_true")
    p.add_argument("--diag-dir", default="")
    p.add_argument("--export-layers-dir", default="")
    p.add_argument("--allow-raw-src", action="store_true", help="Override guard blocking Stage -1 raw 01_original.* as --src")
    p.set_defaults(func=cmd_repair_psd)

    p = sub.add_parser("build-pack", help="Build Unified Character Pack v1 from a repaired RGBA PSD")
    p.add_argument("--psd", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--name-zh", required=True)
    p.add_argument("--name-en", required=True)
    p.add_argument("--name-ja", default="")
    p.add_argument("--redistributable", action="store_true")
    p.add_argument("--license", default="Private Local Use Only")
    p.add_argument("--attribution", default="Original rights holders")
    p.add_argument("--source-note", default="")
    p.add_argument("--profile-json", default="")
    p.add_argument("--voice-json", default="")
    p.add_argument("--rig-json", default="")
    p.add_argument("--include-psd", action="store_true")
    p.set_defaults(func=cmd_build_pack)

    p = sub.add_parser("validate-pack", help="Validate Character Pack schema, PNG RGBA format, and SHA-256 hashes")
    p.add_argument("pack_dir")
    p.add_argument("--require-public-safe", action="store_true")
    p.set_defaults(func=cmd_validate_pack)

    p = sub.add_parser("run-from-psd", help="One-shot pipeline: repair-psd -> build-pack -> validate-pack")
    p.add_argument("--psd", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--work-dir", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--name-zh", required=True)
    p.add_argument("--name-en", required=True)
    p.add_argument("--name-ja", default="")
    p.add_argument("--src", default="")
    p.add_argument("--recover-headwear", action="store_true")
    p.add_argument("--redistributable", action="store_true")
    p.add_argument("--license", default="Private Local Use Only")
    p.add_argument("--attribution", default="Original rights holders")
    p.add_argument("--source-note", default="")
    p.add_argument("--profile-json", default="")
    p.add_argument("--voice-json", default="")
    p.add_argument("--rig-json", default="")
    p.add_argument("--include-psd", action="store_true")
    p.add_argument("--require-public-safe", action="store_true")
    p.set_defaults(func=cmd_run_from_psd)

    p = sub.add_parser("compile-v2", help="Compile repaired PSD into V2.5 2K WebGL2 ArtMesh character + Stage-0 anchor")
    p.add_argument("--psd", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--name-zh", required=True)
    p.add_argument("--name-en", required=True)
    p.add_argument("--profile-json", default="")
    p.add_argument("--voice-json", default="")
    p.add_argument("--theme", choices=["moonlight", "gothic", "daylight"], default="moonlight")
    p.add_argument("--no-esrgan", action="store_true")
    p.set_defaults(func=cmd_compile_v2)

    p = sub.add_parser("gen-stage0-kit", help="Generate copy-paste Stage-0 prompts for DeepSeek, Doubao/Jimeng, Gemini Web & GPT")
    p.add_argument("--char", required=True)
    p.add_argument("--name-zh", required=True)
    p.add_argument("--name-en", required=True)
    p.add_argument("--source-work", default="")
    p.add_argument("--out-dir", default="")
    p.add_argument("--anchor-hint", default="")
    p.add_argument("--auto-deepseek", action="store_true")
    p.add_argument("--no-install", action="store_true", help="Do not auto-copy generated character_profile.json into runtime/characters/<char>/")
    p.add_argument("--runtime-dir", default="", help="Override runtime characters root directory")
    p.add_argument("--create-runtime-dir", action="store_true", help="Create runtime character directory if missing")
    p.add_argument("--mode", choices=["auto", "canon", "assisted", "reference", "autonomous"], default="auto")
    p.add_argument("--user-hints", default="")
    p.add_argument("--voice-hints", default="")
    p.add_argument("--identity-json", default="")
    p.add_argument("--expr-count", type=str, default="14", help="Target expression count (1-40, or '0'/'auto')")
    p.add_argument("--grid", type=str, default="2x2", help="Contact sheet grid (e.g. 2x2, 3x2, 3x3, or single)")
    p.add_argument("--lock", default="")
    p.add_argument("--import-json", default="")
    p.add_argument("--plan", default="")
    p.add_argument("--ref-char", action="append", default=[])
    p.add_argument("--ref-research-json", default="")
    p.set_defaults(func=cmd_gen_stage0_kit)

    p = sub.add_parser("create-persona", help="Stage 0 V3: build persona + decoupled expression plan + low-cost preview + image prompts")
    p.add_argument("--char", required=True)
    p.add_argument("--name-zh", required=True)
    p.add_argument("--name-en", required=True)
    p.add_argument("--source-work", default="")
    p.add_argument("--mode", choices=["auto", "canon", "assisted", "reference", "autonomous"], default="auto")
    p.add_argument("--user-hints", default="")
    p.add_argument("--hints-json", default="")
    p.add_argument("--traits", default="")
    p.add_argument("--voice-hints", default="")
    p.add_argument("--relationship", default="")
    p.add_argument("--ref-char", action="append", default=[])
    p.add_argument("--speech-ref", action="append", default=[])
    p.add_argument("--expression-ref", action="append", default=[])
    p.add_argument("--interaction-prefs", default="")
    p.add_argument("--constraints", default="")
    p.add_argument("--locked-traits", default="")
    p.add_argument("--ref-research-json", default="")
    p.add_argument("--identity-json", default="")
    p.add_argument("--visual-json", default="")
    p.add_argument("--expr-count", type=str, default="14", help="Target expression count (1-40, or '0'/'auto')")
    p.add_argument("--grid", type=str, default="2x2", help="Contact sheet grid (e.g. 2x2, 3x2, 3x3, or single)")
    p.add_argument("--out-dir", default="")
    p.add_argument("--auto-llm", "--auto-deepseek", dest="auto_llm", action="store_true")
    p.add_argument("--import-json", default="")
    p.add_argument("--lock", default="")
    p.add_argument("--no-install", action="store_true")
    p.add_argument("--runtime-dir", default="")
    p.add_argument("--create-runtime-dir", action="store_true")
    p.set_defaults(func=cmd_create_persona)

    p = sub.add_parser("lock-persona", help="Lock or unlock dotted profile fields for incremental regeneration")
    p.add_argument("--char", required=True)
    p.add_argument("--profile", default="")
    p.add_argument("--lock", default="")
    p.add_argument("--unlock", default="")
    p.set_defaults(func=cmd_lock_persona)

    p = sub.add_parser("preview-persona", help="Render & print low-cost Stage 0 preview report")
    p.add_argument("--char", required=True)
    p.add_argument("--kit-dir", default="")
    p.set_defaults(func=cmd_preview_persona)

    p = sub.add_parser("match-voice", help="Discover installed TTS engines, match public voices & optionally synthesize auditions")
    p.add_argument("--char", required=True)
    p.add_argument("--profile", default="")
    p.add_argument("--out-dir", default="")
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--select", default="")
    p.add_argument("--audition", action="store_true")
    p.add_argument("--audition-count", type=int, default=3)
    p.add_argument("--audition-text", default="")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--no-install", action="store_true")
    p.add_argument("--runtime-dir", default="")
    p.set_defaults(func=cmd_match_voice)

    p = sub.add_parser("install-voice", help="Validate (no cloning) and bind voice_config.json into runtime/characters/<char>/")
    p.add_argument("--char", required=True)
    p.add_argument("--voice-config", default="")
    p.add_argument("--runtime-dir", default="")
    p.add_argument("--create-dir", action="store_true")
    p.set_defaults(func=cmd_install_voice)

    p = sub.add_parser("compile-expression-plan", help="Compile V3 expression_plan.json into procedural expressions_rig.json (pre-art preview)")
    p.add_argument("--char", required=True)
    p.add_argument("--plan", default="")
    p.add_argument("--char-dir", default="")
    p.set_defaults(func=cmd_compile_expression_plan)

    p = sub.add_parser("install-profile", help="Validate and bind a Stage-0 character_profile.json into runtime/characters/<char>/")
    p.add_argument("--char", required=True)
    p.add_argument("--profile", default="", help="Path to character_profile.json (default: ./work/<char>/stage0_kit/character_profile.json)")
    p.add_argument("--runtime-dir", default="", help="Override runtime characters root directory")
    p.add_argument("--create-dir", action="store_true", help="Create runtime/characters/<char>/ if missing")
    p.add_argument("--no-backup", action="store_true", help="Do not create .bak when overwriting an existing custom profile")
    p.set_defaults(func=cmd_install_profile)

    p = sub.add_parser("patch-expressions", help="Sub-pixel align Stage-0 2x2 or single-image expressions into upper-face overlays & mouths")
    p.add_argument("--char", required=True)
    p.add_argument("--stage0-dir", required=True)
    p.add_argument("--char-dir", default="")
    p.add_argument("--plan", default="", help="Optional V3 expression_plan.json (auto-discovered if omitted)")
    p.add_argument("--include-uncompiled-procedural", action="store_true", help="Also emit uncompiled plan entries as procedural presets")
    p.add_argument("--skip-esrgan", action="store_true")
    p.set_defaults(func=cmd_patch_expressions)

    p = sub.add_parser("serve", help="Launch standalone V2.5 WebGL2 + AI Companion server")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--char", default="")
    p.add_argument("--voice-mode", choices=["edge_tts", "ja_voicevox", "mute"], default=None)
    p.add_argument("--mock", action="store_true")
    p.add_argument("--open-browser", action="store_true")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("preview", help="Validate pack (if v1) and launch local V2.5 WebGL2 runtime server")
    p.add_argument("pack_dir", nargs="?", default="examples/open_mascot_aria")
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--char", default="")
    p.add_argument("--open-browser", action="store_true")
    p.set_defaults(func=cmd_preview)

    p = sub.add_parser("wizard", help="Launch beginner-friendly interactive Chinese CLI wizard")
    p.set_defaults(func=cmd_wizard)

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
