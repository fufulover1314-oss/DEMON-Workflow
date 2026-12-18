# Third-Party Notices

This repository contains **only** original DEMON-Workflow scripts, schemas, templates, documentation, a standalone zero-private-dependency WebGL2 2.5D companion runtime (`runtime/`), an original CC0-1.0 / MIT procedural example character (`examples/open_mascot_aria/` and `runtime/characters/aria/`), and the author-owned official original showcase mascot **Shio (小汐)** (`runtime/characters/shio/`, released under CC-BY-NC-4.0; see `runtime/characters/shio/ASSET_LICENSE.md`).

No upstream neural network weights, copyrighted game/anime artwork, or third-party voicebanks are bundled. Users install Python dependencies and invoke optional external tools separately under their own licenses:

## 1. Core Python Dependencies (Installed via `requirements.txt`)

| Package | License | Usage in DEMON-Workflow |
|---|---|---|
| `Pillow` | MIT-CMU (HPND) | Image pre-processing, alpha compositing, PNG layer export |
| `numpy` | BSD-3-Clause | Pixel array masking, edge alignment, and skin color calibration |
| `scipy` | BSD-3-Clause | Connected-component noise cleanup, Powell sub-pixel registration, silhouette diff |
| `psd-tools` | MIT | Reading See-through PSDs and writing 4-channel RGBA `TRANSPARENCY_MASK (-1)` PSDs |

## 2. Optional External Open-Source Tools & Services (Not Bundled)

| Project | Repository / Site | License | Role in Workflow |
|---|---|---|---|
| **See-through** | https://github.com/shitagaki-lab/see-through | Apache-2.0 (code); see `MODEL_LICENSES.md` for weights | Automatic single-image anime layering & occlusion inpainting |
| **Real-ESRGAN NCNN Vulkan** | https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan | MIT (executable) / BSD-3-Clause (Real-ESRGAN model) | Optional local Vulkan 4x anime super-resolution (`realesrgan-x4plus-anime`) |
| **Anime2.5DRig** | https://github.com/852wa/Anime2.5DRig (Web: https://852wa.github.io/Anime2.5DRig/) | MIT (bundles `ag-psd` MIT & `MediaPipe FaceMesh` Apache-2.0) | Optional zero-code browser client-side auto-rigging verification & `.rig.json` export |
| **VOICEVOX Engine** | https://github.com/VOICEVOX/voicevox_engine | LGPL-3.0 (engine); individual voicebanks carry per-speaker credit & commercial terms | Optional local Japanese TTS backend (`http://127.0.0.1:50021`) |
| **edge-tts** *(optional Python package)* | https://github.com/rany2/edge-tts | LGPL-3.0 | Optional online TTS wrapper (disabled by default in offline `--mock` mode) |
| **StretchyStudio** *(evaluated, not required)* | https://github.com/MangoLion/stretchystudio | MIT | Evaluated during Phase 2 R&D; not required for the standard workflow |

## 3. Attribution & Compliance Reminders

- When publishing audio synthesized with **VOICEVOX**, you **must** include the speaker's mandatory credit string (e.g. `VOICEVOX:ずんだもん`) per https://voicevox.hiroshiba.jp/term/.
- Do **not** copy sample PSD files from `852wa/Anime2.5DRig` or third-party copyrighted characters into any public fork or redistribution.
- All built-in media assets under `examples/open_mascot_aria/` and `runtime/characters/aria/` are deterministically reproducible via `tools/generate_open_sample_psd.py` and verified by `python tools/audit_public_repo.py . --verify-provenance`.
- All official mascot media assets under `runtime/characters/shio/` and `docs/images/shio_*` are author-owned original artwork (CC-BY-NC-4.0) registered with exact SHA-256 checksums in `schemas/public_media_manifest.json`.
