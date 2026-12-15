# Model Weights & External Service Licenses (`MODEL_LICENSES.md`)

**Important:** This repository does **not** redistribute any pretrained neural network weights, binary inference engines, or proprietary API keys. When you invoke optional external models or hosted services, you remain subject to each upstream project's license and Terms of Service:

## 1. Auto-Layering Weights (See-through)

| Model Component | Upstream HuggingFace Repo | Base Architecture | License | Key Restrictions |
|---|---|---|---|---|
| **LayerDiff 3D** | `layerdifforg/seethroughv0.0.2_layerdiff3d` | `cagliostrolab/animagine-xl-4.0` | **Fair AI Public License / OpenRAIL++** | Do not bundle weights into MIT repos; abide by OpenRAIL++ use-based restrictions and attribution |
| **Marigold Depth** | `24yearsold/seethroughv0.0.1_marigold` | `prs-eth/marigold-depth-v1-1` | **OpenRAIL++** | Abide by OpenRAIL++ license terms; download directly from HuggingFace |
| **SAM Body Parsing** | `lkeab/hq-sam` derivative | HQ-SAM | **Apache-2.0** | Retain Apache-2.0 notice |

## 2. Optional Local Super-Resolution Weights (Real-ESRGAN)

| Component | Upstream Repo | License | Key Notes |
|---|---|---|---|
| **Real-ESRGAN (`realesrgan-x4plus-anime`)** | https://github.com/xinntao/Real-ESRGAN | **BSD-3-Clause** | Download officially from GitHub Releases; configure via `REALESRGAN_EXE` env var or `tools_bin/realesrgan/` (git-ignored). Not bundled in this repo. |
| **Real-ESRGAN-ncnn-vulkan** | https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan | **MIT** | Runs locally on Vulkan GPUs (NVIDIA / AMD / Intel Arc) with zero network traffic. |

## 3. Optional Stage-0 Expression Generation & LLM / TTS APIs

- **Stage-0 2×2 Expression Sheet Models** (e.g., Nano Banana / FLUX.1 Kontext / IP-Adapter): User-supplied and invoked separately under their respective model/platform terms. Never redistribute generated outputs derived from copyrighted third-party characters in public repositories.
- **LLM Endpoints** (DeepSeek / OpenAI / local Ollama or vLLM): Configured solely by the user in a local git-ignored `.env` file. `runtime/server.py` enforces strict provider isolation (OpenAI keys are never sent to DeepSeek endpoints and vice versa). When running `--mock` or without API keys, `runtime/server.py` defaults to offline `mute` mode with **zero outbound network requests**.
- **Hosted Online Demo Terms**: ModelScope Studio (`ljsabc/See-Through`) and HuggingFace Space (`24yearsold/see-through-demo`) are subject to their respective Terms of Service. Never upload confidential or unlicensed copyrighted artwork without permission.
- **Local Privacy Guarantee**:
  - `Anime2.5DRig` (`https://852wa.github.io/Anime2.5DRig/`) runs 100% client-side in your browser.
  - The standalone WebGL2 `runtime/` included in this repository binds to `127.0.0.1` locally and makes zero external calls in offline `--mock` mode.

## 4. Character Artwork & Redistribution Compliance

- Always keep `"redistributable": false` for personal/fan-art or commercial Galgame/anime characters you do not own redistribution rights for, and keep them strictly out of public Git commits.
- Before publishing any fork or PR, run:
  ```bash
  python -B tools/audit_public_repo.py . --verify-provenance
  ```
