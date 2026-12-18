# Changelog

All notable changes to **DEMON-Workflow** are documented in this file.

## [v3.0.0] - 2026-12-17

### Added
- **Official Original Mascot — 小汐 (Shio)** (`runtime/characters/shio/`, `CC-BY-NC-4.0`, see `ASSET_LICENSE.md`):
  - Full 2K WebGL2 character built end-to-end with the V3.0 pipeline (Real-ESRGAN 4x anime upscaling, 9 Stage 0 studio-grade expressions, 10 transparent anime mouth visemes, 14 per-expression `eye_rig` socket skin masks, split `ahoge` layer).
  - Toggleable seaside extras (default OFF): split back/front cyan angel halo (ahoge threads through), skull-rigid rose-pink sunglasses, synthesized character-free seaside background, live water shimmer glints, and breeze-synchronized foreground palm fronds.
  - Default `proactive_enabled: false` to prevent unintended background LLM API calls.
  - Live showcase screenshots & animated GIFs in `docs/images/shio_*` (registered in `schemas/public_media_manifest.json`).
- **Stage −1 · Illustration Normalization** (`normalize-source` / `stage_minus1_normalizer.py`):
  - `auto / keep / rebuild` routing with minimal-change padding (boundary flood-fill protects white dresses & pale hair).
  - Structured observer-perspective identity extraction, `agent_assisted` / `api_adapter` / `web_manual_relay` channels, candidate archiving, targeted repair, and resume/version locking.
  - Dual See-through entrypoint and raw-source guard on `repair-psd`.
- **Stage 0 V3 · Persona Architect & Reference-Guided Creation** (`create-persona`, `match-voice`):
  - Four modes: `canon_reconstruction`, `reference_guided_creation` (natural-language parsing + 9-dimension abstract trait fusion without copying canon IP/quotes/voices), `assisted_creation`, and `autonomous_creation`.
  - Field locking, low-cost preview card (`STAGE0_PREVIEW.md`), incremental rebuilds, and automatic voice discovery + unified audition line (no voice cloning).
- **V3.003 Anti-Template Expression System**:
  - Decoupled arbitrary semantic `snake_case` IDs and freeform counts (`1–40` or `--expr-count auto` / `0`).
  - `expression_profile` (`expression_style_map`, `omitted_emotions`, 5-level `reaction_speed` driving spring physics & crossfade durations), arbitrary `cols×rows` grids, freeform single-image patching, declarative `composites`, and multi-beat (`beats`) audio-synchronized choreography with interruption cancellation.
- **V3.0 WebGL2 Runtime Motion Polish** (`runtime/v2_engine.js`, `runtime/webgl_mesh.js`, `runtime/index.html`, `runtime/style.css`):
  - Data-driven `drawOverlayEyeRig()` per-expression blink & live sclera-clipped iris gaze tracking (with 4-point star sparkle for high-sparkle presets), eliminating half-blink skin strips and full-blink double lashes while keeping legacy `drawOverlayBlink()` fallback and `blinkable: false` native closed-eye expressions untouched.
  - Removed forced `triggerBlink()` on `_applyBeat()` transitions.
  - Data-driven `motion_tuning` (2.5D yaw/pitch perspective foreshortening, `face_dome`, `headwear_foreshorten_scale`, `yaw_tilt_ratio`, `cheekPuff` radial bulge, speech pause close threshold/rate, and phrase-end subtle nod without per-syllable head bobbing).
  - Dedicated `ahoge` (root-locked spring), `halo` (lagged floating bob), and `rigid_accessory` mesh roles; `uMatType == 3` unlit premultiplied-alpha shader path; data-driven `extras.scene.backdrop_css` seamless pillarbox gradient.
  - Top-bar controls for auto-blink toggle (`#btn-autoblink`), transparent desktop-pet background (`#btn-transparent`), and per-character `#extras-bar` (hidden automatically when a character has no extras).
- **Audit & Testing**:
  - `tools/audit_public_repo.py` now validates `eye_rig` skin paths, `extras` asset paths, and mandatory `ASSET_LICENSE.md` for non-`aria` approved official mascots (`{"aria", "shio"}`).
  - Added `test_27_runtime_motion_polish_and_shio_mascot_contracts` (27 unit tests total).

### Changed
- Updated `README.md`, `AGENTS.md`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `.gitignore`, and `schemas/public_media_manifest.json` (116 SHA-256 verified media entries: 50 Aria + 66 Shio).

## [v1.1.0] - 2026-12-16
- Enforced repository-wide `LF` line endings via `.gitattributes` and added cross-platform Windows + Linux GitHub Actions CI (`--verify-provenance --check-lf`).
- Added cross-session structured memory bank (`/api/brain/memories`) with relevance recall and live LLM prompt injection.
- Added automatic Stage 0 profile binding (`install-profile` and `/api/brain/reload`).

## [v1.0.0] - 2026-12-15
- Initial public release of DEMON-Workflow V2.5: See-through layering guide, deterministic PSD repair, 2K Real-ESRGAN WebGL2 ArtMesh compiler, Stage 0 prompt kit (DeepSeek + Doubao / Gemini Web / ChatGPT), sub-pixel expression patcher, standalone runtime, and procedural CC0/MIT mascot Aria.
