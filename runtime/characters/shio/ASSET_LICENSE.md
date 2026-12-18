# Official Mascot Asset License — 小汐 (Shio)

- **Character**: 小汐 / Shio (`runtime/characters/shio/`)
- **Copyright Holder**: Project Demon / DEMON-Workflow author (`fufulover1314-oss`)
- **Originality**: 100% original character design and illustration owned by the repository author.
- **Asset License**: **Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)**  
  Full text: https://creativecommons.org/licenses/by-nc-4.0/

## Scope

This license applies to the Shio visual & character showcase assets under:
- `runtime/characters/shio/**` (layered textures, expressions, per-expression eye-rig masks, toggleable extras, stage0 anchor, and character/rig JSON profiles)
- `docs/images/shio_*` (README showcase screenshots and animated GIFs)

All executable source code in this repository (`runtime/*.js`, `runtime/*.py`, `runtime/*.html`, `runtime/*.css`, `tools/**`, `tests/**`, etc.) remains licensed under the **MIT License** (see root `LICENSE`).

## You are free to

- **Share** — copy and redistribute the assets in any medium or format for non-commercial purposes (including cloning, testing, learning, tutorials, and open-source forks).
- **Adapt** — remix, transform, and build upon the assets for non-commercial demonstrations.

## Under the following terms

- **Attribution** — Give appropriate credit to the DEMON-Workflow author (`fufulover1314-oss`), link to this license, and indicate if changes were made.
- **NonCommercial** — You may not use Shio's artwork, character likeness, or derived assets for commercial purposes, paid resale, or merchandise without explicit written permission from the copyright holder.

## Provenance & Toggleable Extras Notes

- Shio's runtime assets were produced through the DEMON-Workflow V3.0 pipeline (See-through layering, deterministic PSD repair, Real-ESRGAN 4x anime upscaling, Stage 0 V3 persona & expression generation, and per-expression eye-rig / motion tuning). No third-party model weights or TTS voicebanks are bundled; see `MODEL_LICENSES.md` and `THIRD_PARTY_NOTICES.md`.
- `assets/extras/halo_back.png`, `assets/extras/halo_front.png`, and `assets/extras/sunglasses.png` are optional toggleable accessories (default OFF).
- `assets/extras/seaside_bg.png` and `assets/extras/seaside_palm_fg.png` are synthesized character-free clean-plates matching the original illustration's sampled palette and layout (default OFF).
- `character_profile.json` was generated using Stage 0 V3 reference-guided creation from abstract personality traits only, with `proactive_enabled` set to `false` by default to prevent unexpected background LLM API calls.
