"""
DEMON-Workflow V3 · Auto Voice Discovery, Matching & Unified Audition Engine
============================================================================
Discovers ONLY genuinely installed/available TTS engines and voices on the host:
  - `edge_tts` (Microsoft public Neural voices via `edge-tts` package; live list
    queried only when `allow_network=True`, offline mode stays 100% network-free)
  - `ja_voicevox` (local loopback VOICEVOX `/speakers` on `127.0.0.1:50021`)
  - `mute` (always-available silent fallback so users can keep building without TTS)

Safety & ethics:
  - Voice cloning of real people or original voice actors (seiyuu) is STRICTLY
    disabled (`CLONING_ALLOWED = False`). Only standard public TTS voices are matched.
  - Pure-Python WAV & MPEG-MP3 duration estimation (zero ffmpeg/ffprobe dependency)
    so multi-stage expression choreography can sync cleanly to real audio playback.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any

try:
    import edge_tts  # type: ignore
except Exception:
    edge_tts = None

REPO_ROOT = Path(__file__).resolve().parent.parent
CLONING_ALLOWED = False
DEFAULT_AUDITION_TEXT_ZH = "你好呀，今天也一起待在桌面上吧。如果忙累了的话，记得告诉我一声。"
DEFAULT_AUDITION_TEXT_JA = "こんにちは、今日もデスクで一緒だよ。疲れたら、いつでも声をかけてね。"
DEFAULT_AUDITION_TEXT_EN = "Hi there, ready to hang out on your desktop today. Let me know if you need a break."
_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# Curated trait metadata for standard public Microsoft Edge-TTS Neural voices.
# When `allow_network=True`, this catalog is intersected with live `edge_tts.list_voices()`.
EDGE_VOICE_CATALOG: list[dict[str, Any]] = [
    {
        "voice": "zh-CN-XiaoyiNeural",
        "label": "晓伊（中文 · 轻快灵动女声）",
        "language": "zh-CN",
        "gender": "Female",
        "age_feel": "young",
        "pitch": "high",
        "timbre": "crisp",
        "energy": "high",
        "tags": ["lively", "crisp", "bright", "young", "natural", "energetic", "high_pitch"],
        "dialect": "standard",
    },
    {
        "voice": "zh-CN-XiaoxiaoNeural",
        "label": "晓晓（中文 · 自然温润女声）",
        "language": "zh-CN",
        "gender": "Female",
        "age_feel": "teen",
        "pitch": "medium",
        "timbre": "natural",
        "energy": "medium",
        "tags": ["warm", "natural", "clear", "balanced", "soft", "gentle"],
        "dialect": "standard",
    },
    {
        "voice": "zh-TW-HsiaoChenNeural",
        "label": "曉臻（中文 · 轻柔平和女声）",
        "language": "zh-TW",
        "gender": "Female",
        "age_feel": "teen",
        "pitch": "medium",
        "timbre": "soft",
        "energy": "medium",
        "tags": ["soft", "gentle", "warm", "calm", "natural"],
        "dialect": "standard_tw",
    },
    {
        "voice": "zh-TW-HsiaoYuNeural",
        "label": "曉雨（中文 · 沉静克制女声）",
        "language": "zh-TW",
        "gender": "Female",
        "age_feel": "adult",
        "pitch": "medium_low",
        "timbre": "cool",
        "energy": "low",
        "tags": ["calm", "composed", "cool", "dry", "lazy", "mature"],
        "dialect": "standard_tw",
    },
    {
        "voice": "zh-CN-YunxiNeural",
        "label": "云希（中文 · 阳光少年男声）",
        "language": "zh-CN",
        "gender": "Male",
        "age_feel": "teen_male",
        "pitch": "medium",
        "timbre": "clear",
        "energy": "high",
        "tags": ["male", "lively", "bright", "energetic"],
        "dialect": "standard",
    },
    {
        "voice": "zh-CN-YunxiaNeural",
        "label": "云夏（中文 · 稚嫩轻快童声）",
        "language": "zh-CN",
        "gender": "Male",
        "age_feel": "young",
        "pitch": "high",
        "timbre": "crisp",
        "energy": "high",
        "tags": ["male", "young", "cute", "lively"],
        "dialect": "standard",
    },
    {
        "voice": "zh-CN-YunyangNeural",
        "label": "云扬（中文 · 沉稳专业男声）",
        "language": "zh-CN",
        "gender": "Male",
        "age_feel": "adult",
        "pitch": "low",
        "timbre": "cool",
        "energy": "low",
        "tags": ["male", "calm", "composed", "mature", "low_pitch"],
        "dialect": "standard",
    },
    {
        "voice": "zh-CN-YunjianNeural",
        "label": "云健（中文 · 热血低沉男声）",
        "language": "zh-CN",
        "gender": "Male",
        "age_feel": "adult",
        "pitch": "low",
        "timbre": "clear",
        "energy": "high",
        "tags": ["male", "energetic", "mature", "low_pitch"],
        "dialect": "standard",
    },
    {
        "voice": "zh-CN-liaoning-XiaobeiNeural",
        "label": "晓北（中文东北话 · 幽默女声）",
        "language": "zh-CN",
        "gender": "Female",
        "age_feel": "adult",
        "pitch": "medium",
        "timbre": "bright",
        "energy": "high",
        "tags": ["humorous", "dialect_northeast"],
        "dialect": "regional",
    },
    {
        "voice": "zh-CN-shaanxi-XiaoniNeural",
        "label": "晓妮（中文陕西话 · 明朗女声）",
        "language": "zh-CN",
        "gender": "Female",
        "age_feel": "teen",
        "pitch": "medium",
        "timbre": "bright",
        "energy": "medium",
        "tags": ["bright", "dialect_shaanxi"],
        "dialect": "regional",
    },
    {
        "voice": "ja-JP-NanamiNeural",
        "label": "Nanami（日语 · 自然清晰女声）",
        "language": "ja-JP",
        "gender": "Female",
        "age_feel": "teen",
        "pitch": "medium_high",
        "timbre": "natural",
        "energy": "medium",
        "tags": ["natural", "clear", "warm", "balanced", "japanese"],
        "dialect": "standard",
    },
    {
        "voice": "ja-JP-KeitaNeural",
        "label": "Keita（日语 · 温和自然男声）",
        "language": "ja-JP",
        "gender": "Male",
        "age_feel": "teen_male",
        "pitch": "medium",
        "timbre": "natural",
        "energy": "medium",
        "tags": ["male", "natural", "calm", "japanese"],
        "dialect": "standard",
    },
    {
        "voice": "en-US-AnaNeural",
        "label": "Ana（英语 · 明亮稚嫩女声）",
        "language": "en-US",
        "gender": "Female",
        "age_feel": "young",
        "pitch": "high",
        "timbre": "crisp",
        "energy": "high",
        "tags": ["young", "cute", "bright", "crisp", "english"],
        "dialect": "standard",
    },
    {
        "voice": "en-US-AriaNeural",
        "label": "Aria（英语 · 自信自然女声）",
        "language": "en-US",
        "gender": "Female",
        "age_feel": "teen",
        "pitch": "medium",
        "timbre": "clear",
        "energy": "medium",
        "tags": ["clear", "natural", "balanced", "english"],
        "dialect": "standard",
    },
]

# Known public VOICEVOX speaker trait hints (used ONLY if actually returned by local `/speakers`)
VOICEVOX_HINTS: dict[str, dict[str, Any]] = {
    "ずんだもん": {"age_feel": "young", "pitch": "high", "timbre": "crisp", "energy": "high", "tags": ["young", "lively", "cute", "crisp"]},
    "四国めたん": {"age_feel": "teen", "pitch": "medium_high", "timbre": "clear", "energy": "medium", "tags": ["clear", "natural", "balanced"]},
    "春日部つむぎ": {"age_feel": "teen", "pitch": "medium_high", "timbre": "bright", "energy": "high", "tags": ["lively", "bright", "energetic"]},
    "雨晴はう": {"age_feel": "young", "pitch": "high", "timbre": "soft", "energy": "medium", "tags": ["young", "soft", "gentle"]},
    "冥鳴ひまり": {"age_feel": "teen", "pitch": "medium", "timbre": "cool", "energy": "low", "tags": ["calm", "cool", "lazy", "dry"]},
    "波音リツ": {"age_feel": "adult", "pitch": "medium_low", "timbre": "cool", "energy": "medium", "tags": ["cool", "mature", "composed"]},
    "もち子さん": {"age_feel": "teen", "pitch": "medium", "timbre": "soft", "energy": "low", "tags": ["soft", "calm", "gentle"]},
    "玄野武宏": {"age_feel": "adult", "pitch": "low", "timbre": "clear", "energy": "medium", "tags": ["male", "calm", "mature"]},
}


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def reject_voice_cloning(config: dict[str, Any] | None) -> None:
    """Enforce no-cloning safety invariant."""
    if not isinstance(config, dict):
        return
    if config.get("cloning_allowed") is True:
        raise ValueError("Voice cloning is disabled by policy (`cloning_allowed` must be false).")
    for bad_key in ("clone_audio", "reference_audio", "voice_clone_sample", "seiyuu_reference"):
        if config.get(bad_key):
            raise ValueError(f"Forbidden voice-cloning field '{bad_key}' is not supported.")


def _parse_signed_int(val: str | int | float | None, default: int = 0) -> int:
    if isinstance(val, (int, float)):
        return int(round(val))
    m = re.search(r"([+-]?\d+)", str(val or ""))
    return int(m.group(1)) if m else default


def combine_rate(base: str, delta: str, lo: int = -35, hi: int = 35) -> str:
    v = max(lo, min(hi, _parse_signed_int(base, 0) + _parse_signed_int(delta, 0)))
    return f"{v:+d}%"


def combine_pitch(base: str, delta: str, lo: int = -20, hi: int = 20) -> str:
    v = max(lo, min(hi, _parse_signed_int(base, 0) + _parse_signed_int(delta, 0)))
    return f"{v:+d}Hz"


def _mp3_duration_s(data: bytes) -> float:
    """Pure-Python MPEG Layer-3 frame duration estimator (supports CBR & VBR without ffmpeg)."""
    n = len(data)
    if n < 4:
        return 0.0
    pos = 0
    # Skip ID3v2 tag if present
    if data[:3] == b"ID3" and n >= 10:
        sz = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        pos = 10 + sz

    br_v1_l3 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
    br_v2_l3 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)
    sr_table = {
        3: (44100, 48000, 32000, 0),  # MPEG1
        2: (22050, 24000, 16000, 0),  # MPEG2
        0: (11025, 12000, 8000, 0),   # MPEG2.5
    }

    total_s = 0.0
    frames = 0
    while pos + 4 <= n:
        if data[pos] != 0xFF or (data[pos + 1] & 0xE0) != 0xE0:
            pos += 1
            continue
        ver = (data[pos + 1] >> 3) & 0x03
        layer = (data[pos + 1] >> 1) & 0x03
        br_idx = (data[pos + 2] >> 4) & 0x0F
        sr_idx = (data[pos + 2] >> 2) & 0x03
        pad = (data[pos + 2] >> 1) & 0x01
        if ver not in sr_table or layer != 1:  # Layer III only
            pos += 1
            continue
        sr = sr_table[ver][sr_idx]
        br_kbps = (br_v1_l3 if ver == 3 else br_v2_l3)[br_idx]
        if sr <= 0 or br_kbps <= 0:
            pos += 1
            continue
        samples = 1152 if ver == 3 else 576
        frame_len = int((samples // 8) * (br_kbps * 1000) // sr) + pad
        if frame_len < 16 or pos + frame_len > n:
            break
        total_s += samples / float(sr)
        frames += 1
        pos += frame_len
    return round(total_s, 3) if frames > 0 else 0.0


def get_audio_duration_s(path: Path) -> float:
    """Return duration in seconds for WAV or MP3 files using pure Python stdlib."""
    if not path.is_file():
        return 0.0
    ext = path.suffix.lower()
    try:
        if ext == ".wav":
            with wave.open(str(path), "rb") as wf:
                fr = wf.getframerate()
                return round(wf.getnframes() / float(fr), 3) if fr > 0 else 0.0
        if ext == ".mp3":
            return _mp3_duration_s(path.read_bytes())
    except Exception:
        return 0.0
    return 0.0


def _find_voicevox_exe() -> Path | None:
    env_exe = os.environ.get("VOICEVOX_EXE", "").strip()
    if env_exe and Path(env_exe).is_file():
        return Path(env_exe)
    roots: list[Path] = []
    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("ProgramFiles", "")
    if local_app:
        wg = Path(local_app) / "Microsoft" / "WinGet" / "Packages"
        if wg.is_dir():
            roots.extend(d for d in wg.glob("*VOICEVOX*") if d.is_dir())
        roots.append(Path(local_app) / "Programs" / "VOICEVOX")
    if prog_files:
        roots.append(Path(prog_files) / "VOICEVOX")
    for r in roots:
        if not r.is_dir():
            continue
        for rel in (Path("vv-engine/run.exe"), Path("VOICEVOX/vv-engine/run.exe"), Path("VOICEVOX.exe")):
            c = r / rel
            if c.is_file():
                return c
    return None


def discover_installed_voices(
    *,
    allow_network: bool = False,
    voicevox_url: str = "http://127.0.0.1:50021",
    probe_voicevox: bool = True,
) -> dict[str, Any]:
    """Discover actually installed/available TTS engines and voices on this machine."""
    voices: list[dict[str, Any]] = []
    engines: dict[str, Any] = {
        "edge_tts": {
            "installed": edge_tts is not None,
            "live_checked": False,
            "available": False,
            "note": "",
        },
        "ja_voicevox": {
            "installed": _find_voicevox_exe() is not None,
            "online": False,
            "base_url": voicevox_url.rstrip("/"),
            "speaker_count": 0,
        },
        "mute": {
            "installed": True,
            "available": True,
        },
    }

    # 1. Edge-TTS
    if edge_tts is not None:
        live_names: set[str] | None = None
        if allow_network:
            try:
                async def _list():
                    return await asyncio.wait_for(edge_tts.list_voices(), timeout=8.0)
                raw_list = asyncio.run(_list())
                live_names = {str(v.get("ShortName", "")) for v in raw_list if isinstance(v, dict)}
                engines["edge_tts"]["live_checked"] = True
                engines["edge_tts"]["available"] = len(live_names) > 0
            except Exception as e:
                engines["edge_tts"]["note"] = f"Live voice query failed ({type(e).__name__}); falling back to offline metadata catalog."
        else:
            engines["edge_tts"]["note"] = "Offline mode: package installed; network voice probe skipped."

        for item in EDGE_VOICE_CATALOG:
            if live_names is not None and item["voice"] not in live_names:
                continue
            voices.append({
                "id": f"edge_tts:{item['voice']}",
                "engine": "edge_tts",
                "voice": item["voice"],
                "label": item["label"],
                "language": item["language"],
                "gender": item["gender"],
                "age_feel": item["age_feel"],
                "pitch": item["pitch"],
                "timbre": item["timbre"],
                "energy": item["energy"],
                "tags": list(item["tags"]),
                "dialect": item["dialect"],
                "ready": bool(engines["edge_tts"]["available"]) if allow_network else False,
                "installed": True,
                "requires_network": True,
                "credit_required": "",
            })
        # Also include any additional live zh-CN / ja-JP standard voices not in catalog
        if live_names is not None:
            known = {it["voice"] for it in EDGE_VOICE_CATALOG}
            for sn in sorted(live_names - known):
                if sn.startswith(("zh-CN-", "ja-JP-")) and sn.endswith("Neural"):
                    lang = "zh-CN" if sn.startswith("zh-CN-") else "ja-JP"
                    voices.append({
                        "id": f"edge_tts:{sn}",
                        "engine": "edge_tts",
                        "voice": sn,
                        "label": f"{sn}（在线发现）",
                        "language": lang,
                        "gender": "Unknown",
                        "age_feel": "teen",
                        "pitch": "medium",
                        "timbre": "clear",
                        "energy": "medium",
                        "tags": ["natural", "japanese" if lang == "ja-JP" else "standard"],
                        "dialect": "standard",
                        "ready": True,
                        "installed": True,
                        "requires_network": True,
                        "credit_required": "",
                    })
    else:
        engines["edge_tts"]["note"] = "Python package `edge-tts` is not installed (`pip install edge-tts`)."

    # 2. Local VOICEVOX (loopback only — never contacts external internet)
    if probe_voicevox:
        try:
            url = f"{voicevox_url.rstrip('/')}/speakers"
            with _LOOPBACK_OPENER.open(url, timeout=0.6) as resp:
                if resp.status == 200:
                    speakers = json.loads(resp.read().decode("utf-8"))
                    engines["ja_voicevox"]["online"] = True
                    engines["ja_voicevox"]["speaker_count"] = len(speakers)
                    for sp in speakers:
                        sname = str(sp.get("name", "")).strip()
                        hint = VOICEVOX_HINTS.get(sname, {
                            "age_feel": "teen", "pitch": "medium", "timbre": "clear", "energy": "medium", "tags": ["natural"],
                        })
                        for st in (sp.get("styles") or [])[:4]:
                            sid = int(st.get("id", 0))
                            st_name = str(st.get("name", "ノーマル")).strip()
                            st_tags = list(hint["tags"]) + ["japanese", "voicevox"]
                            if any(w in st_name for w in ("あまえ", "甘", "ささや", "囁")):
                                st_tags.extend(["soft", "gentle"])
                            if any(w in st_name for w in ("ツン", "怒", "セクシー")):
                                st_tags.extend(["dry", "cool"])
                            if any(w in st_name for w in ("元気", "嬉", "楽")):
                                st_tags.extend(["lively", "bright"])
                            voices.append({
                                "id": f"ja_voicevox:{sid}",
                                "engine": "ja_voicevox",
                                "speaker_id": sid,
                                "speaker_name": sname,
                                "style_name": st_name,
                                "label": f"VOICEVOX {sname}（{st_name}）",
                                "language": "ja-JP",
                                "gender": "Unknown",
                                "age_feel": hint["age_feel"],
                                "pitch": hint["pitch"],
                                "timbre": hint["timbre"],
                                "energy": hint["energy"],
                                "tags": list(dict.fromkeys(st_tags)),
                                "dialect": "standard",
                                "ready": True,
                                "installed": True,
                                "requires_network": False,
                                "credit_required": f"VOICEVOX:{sname}",
                            })
        except Exception:
            pass

    # 3. Mute fallback
    voices.append({
        "id": "mute:silent",
        "engine": "mute",
        "label": "静音模式（仅口型同步，不调用任何语音服务）",
        "language": "any",
        "gender": "None",
        "age_feel": "any",
        "pitch": "medium",
        "timbre": "none",
        "energy": "medium",
        "tags": ["mute", "offline"],
        "dialect": "standard",
        "ready": True,
        "installed": True,
        "requires_network": False,
        "credit_required": "",
    })

    return {
        "discovered_at_utc": utc_now_iso(),
        "cloning_allowed": CLONING_ALLOWED,
        "engines": engines,
        "voices": voices,
    }


def _suggest_prosody(vp: dict[str, Any], voice_entry: dict[str, Any]) -> dict[str, Any]:
    """Compute gentle, natural prosody tweaks without robotic over-pitching."""
    tags = {str(t).lower() for t in (vp.get("tags") or [])}
    user_spec = " ".join(str(x) for x in (vp.get("user_specified") or [])).lower()
    summary = f"{vp.get('summary', '')} {user_spec}".lower()
    energy = str(vp.get("energy") or "medium").lower()
    pitch = str(vp.get("pitch") or "medium").lower()
    pace = str(vp.get("pace") or "medium").lower()
    age = str(vp.get("age_feel") or "teen").lower()

    rate_pct = 0
    pitch_hz = 0
    if energy == "high" or pace == "fast" or "lively" in tags:
        rate_pct += 6
    elif energy == "low" or pace == "slow" or "lazy" in tags or "calm" in tags:
        rate_pct -= 8

    if age == "young" or any(w in summary for w in ("萝莉", "童声", "稚嫩", "loli", "childlike", "幼")):
        # Gentle pitch lift for bright childlike/young timbre; stay natural (never clone seiyuu)!
        pitch_hz += 6 if voice_entry.get("age_feel") == "young" else 10
        if "自然" in summary:
            pitch_hz = min(pitch_hz, 8)
    elif pitch == "high" and voice_entry.get("pitch") not in ("high",):
        pitch_hz += 5
    elif pitch == "medium_high" and voice_entry.get("pitch") in ("medium", "medium_low"):
        pitch_hz += 3
    elif pitch in ("low", "medium_low") or "dry" in tags or "lazy" in tags:
        pitch_hz -= 4 if voice_entry.get("pitch") != "low" else 0
        if "毒舌" in summary or "lazy" in tags:
            pitch_hz -= 2

    rate_pct = max(-18, min(18, rate_pct))
    pitch_hz = max(-10, min(12, pitch_hz))
    if voice_entry.get("engine") == "ja_voicevox":
        return {
            "speed_scale": round(1.0 + rate_pct / 100.0, 2),
            "pitch_scale": round(pitch_hz * 0.008, 3),
            "intonation_scale": 1.12 if energy == "high" else (0.86 if energy == "low" else 1.0),
        }
    return {
        "rate": f"{rate_pct:+d}%",
        "pitch": f"{pitch_hz:+d}Hz",
    }


def match_voices_for_profile(
    profile: dict[str, Any],
    discovered: dict[str, Any],
    *,
    top_k: int = 5,
) -> dict[str, Any]:
    """Rank available public voices against `profile.voice_profile` and return top candidates with reasons."""
    vp = profile.get("voice_profile") if isinstance(profile.get("voice_profile"), dict) else {}
    reject_voice_cloning(vp)

    want_lang = str(vp.get("language") or "zh-CN").strip()
    want_age = str(vp.get("age_feel") or "teen").strip().lower()
    want_pitch = str(vp.get("pitch") or "medium").strip().lower()
    want_timbre = str(vp.get("timbre") or "natural").strip().lower()
    want_energy = str(vp.get("energy") or "medium").strip().lower()
    want_tags = {str(t).strip().lower() for t in (vp.get("tags") or []) if str(t).strip()}
    user_spec = " ".join(str(x) for x in (vp.get("user_specified") or [])).lower()
    want_male = want_age == "teen_male" or "male" in want_tags or any(w in user_spec for w in ("男声", "少年", "青年"))
    want_regional = any(w in user_spec for w in ("东北", "陕西", "方言"))

    scored: list[dict[str, Any]] = []
    for v in (discovered.get("voices") or []):
        if v.get("engine") == "mute":
            continue
        score = 0.0
        reasons: list[str] = []
        vlang = str(v.get("language", ""))
        vtags = {str(t).lower() for t in (v.get("tags") or [])}

        # Language match
        if vlang == want_lang:
            score += 30.0
            reasons.append(f"语种精确匹配（{vlang}）")
        elif vlang.split("-")[0] == want_lang.split("-")[0]:
            score += 20.0
            reasons.append(f"同语系匹配（{vlang}）")
        elif vlang == "ja-JP" and want_lang.startswith("zh") and v.get("engine") == "ja_voicevox":
            score += 8.0
            reasons.append("本地日语 VOICEVOX（运行时支持 reply_ja）")
        else:
            score -= 15.0

        # Regional dialect guard (avoid surprising accents unless user asked)
        if v.get("dialect") == "regional" and not want_regional:
            score -= 18.0

        # Gender alignment
        v_is_male = str(v.get("gender", "")).lower() == "male" or "male" in vtags
        if want_male and v_is_male:
            score += 18.0
            reasons.append("男声音色匹配")
        elif not want_male and v_is_male:
            score -= 22.0
        elif not want_male and str(v.get("gender", "")).lower() == "female":
            score += 8.0

        # Age feel / pitch / timbre / energy
        if v.get("age_feel") == want_age:
            score += 14.0
            reasons.append(f"声线年龄感匹配（{want_age}）")
        elif want_age == "young" and v.get("age_feel") == "teen":
            score += 4.0
        if v.get("pitch") == want_pitch:
            score += 10.0
            reasons.append(f"音高匹配（{want_pitch}）")
        elif {v.get("pitch"), want_pitch} <= {"high", "medium_high"} or {v.get("pitch"), want_pitch} <= {"low", "medium_low"}:
            score += 5.0
        if v.get("timbre") == want_timbre:
            score += 10.0
            reasons.append(f"音质匹配（{want_timbre}）")
        if v.get("energy") == want_energy:
            score += 9.0
            reasons.append(f"能量感匹配（{want_energy}）")

        overlap = sorted(want_tags & vtags)
        if overlap:
            score += min(18.0, len(overlap) * 4.5)
            reasons.append("标签命中：" + "、".join(overlap[:5]))

        # Slight readiness bonus so live-ready voices rank above unprobed/offline ones
        if v.get("ready"):
            score += 6.0
        if v.get("engine") == "edge_tts" and v.get("dialect") == "standard":
            score += 2.0

        prosody = _suggest_prosody(vp, v)
        cand = {
            **v,
            "score": round(score, 2),
            "reasons": reasons or ["基础可用公开音色"],
            "recommended_prosody": prosody,
        }
        scored.append(cand)

    scored.sort(key=lambda x: (-x["score"], x["id"]))
    top = scored[:max(1, int(top_k))]

    # Always append mute option at the end as explicit fallback
    mute_entry = next((v for v in (discovered.get("voices") or []) if v.get("engine") == "mute"), None)
    if mute_entry:
        top_with_mute = list(top) + [{**mute_entry, "score": 0.0, "reasons": ["无语音服务或离线时安全静音兜底"], "recommended_prosody": {}}]
    else:
        top_with_mute = list(top)

    recommended = top[0] if top else (top_with_mute[0] if top_with_mute else None)
    return {
        "cloning_allowed": CLONING_ALLOWED,
        "voice_profile": vp,
        "engines": discovered.get("engines", {}),
        "recommended": recommended,
        "candidates": top_with_mute,
    }


def synthesize_candidate_file(
    candidate: dict[str, Any],
    out_path: Path,
    *,
    text_zh: str = DEFAULT_AUDITION_TEXT_ZH,
    text_ja: str = DEFAULT_AUDITION_TEXT_JA,
    text_en: str = DEFAULT_AUDITION_TEXT_EN,
    voicevox_url: str = "http://127.0.0.1:50021",
    allow_network: bool = True,
) -> dict[str, Any]:
    """Synthesize a single audition clip for `candidate` and return metadata with real duration."""
    eng = str(candidate.get("engine", "mute"))
    if eng == "mute":
        return {"status": "skipped_mute", "file": "", "bytes": 0, "duration_s": 0.0}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if eng == "edge_tts":
        if edge_tts is None:
            return {"status": "error", "error": "edge-tts package not installed", "file": "", "bytes": 0, "duration_s": 0.0}
        if not allow_network:
            return {"status": "skipped_offline", "file": "", "bytes": 0, "duration_s": 0.0}
        lang = str(candidate.get("language", "zh-CN"))
        text = text_ja if lang.startswith("ja") else (text_en if lang.startswith("en") else text_zh)
        pros = candidate.get("recommended_prosody") or {}
        rate = str(pros.get("rate") or "+0%")
        pitch = str(pros.get("pitch") or "+0Hz")
        voice = str(candidate["voice"])
        try:
            async def _run():
                comm = edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch)
                await asyncio.wait_for(comm.save(str(out_path)), timeout=20.0)
            asyncio.run(_run())
            if out_path.is_file() and out_path.stat().st_size > 200:
                return {
                    "status": "ok",
                    "file": str(out_path),
                    "bytes": out_path.stat().st_size,
                    "duration_s": get_audio_duration_s(out_path),
                    "text": text,
                }
            return {"status": "error", "error": "empty audio output", "file": "", "bytes": 0, "duration_s": 0.0}
        except Exception as e:
            return {"status": "error", "error": str(e), "file": "", "bytes": 0, "duration_s": 0.0}

    if eng == "ja_voicevox":
        sid = int(candidate.get("speaker_id", 2))
        pros = candidate.get("recommended_prosody") or {}
        try:
            q = urllib.parse.urlencode({"text": text_ja, "speaker": sid})
            req1 = urllib.request.Request(f"{voicevox_url.rstrip('/')}/audio_query?{q}", method="POST")
            with _LOOPBACK_OPENER.open(req1, timeout=6.0) as r1:
                aq = json.loads(r1.read().decode("utf-8"))
            aq["speedScale"] = float(pros.get("speed_scale", 1.0))
            aq["pitchScale"] = float(pros.get("pitch_scale", 0.0))
            aq["intonationScale"] = float(pros.get("intonation_scale", 1.0))
            req2 = urllib.request.Request(
                f"{voicevox_url.rstrip('/')}/synthesis?speaker={sid}",
                data=json.dumps(aq, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _LOOPBACK_OPENER.open(req2, timeout=12.0) as r2:
                wav = r2.read()
            if len(wav) > 200:
                out_path.write_bytes(wav)
                return {
                    "status": "ok",
                    "file": str(out_path),
                    "bytes": len(wav),
                    "duration_s": get_audio_duration_s(out_path),
                    "text": text_ja,
                }
            return {"status": "error", "error": "empty wav output", "file": "", "bytes": 0, "duration_s": 0.0}
        except Exception as e:
            return {"status": "error", "error": str(e), "file": "", "bytes": 0, "duration_s": 0.0}

    return {"status": "error", "error": f"unsupported engine '{eng}'", "file": "", "bytes": 0, "duration_s": 0.0}


def generate_voice_auditions(
    candidates: list[dict[str, Any]],
    out_dir: Path,
    *,
    max_clips: int = 3,
    text_zh: str = DEFAULT_AUDITION_TEXT_ZH,
    text_ja: str = DEFAULT_AUDITION_TEXT_JA,
    text_en: str = DEFAULT_AUDITION_TEXT_EN,
    voicevox_url: str = "http://127.0.0.1:50021",
    allow_network: bool = True,
) -> dict[str, Any]:
    """Generate unified audition clips for the top N non-mute candidates."""
    out_dir.mkdir(parents=True, exist_ok=True)
    clips: list[dict[str, Any]] = []
    synth_count = 0
    for rank, cand in enumerate(candidates, start=1):
        if cand.get("engine") == "mute":
            continue
        if synth_count >= max_clips:
            break
        ext = ".wav" if cand.get("engine") == "ja_voicevox" else ".mp3"
        safe_id = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(cand.get("id", f"cand_{rank}")))
        out_p = out_dir / f"{rank:02d}_{safe_id}{ext}"
        res = synthesize_candidate_file(
            cand, out_p,
            text_zh=text_zh, text_ja=text_ja, text_en=text_en,
            voicevox_url=voicevox_url, allow_network=allow_network,
        )
        clips.append({
            "rank": rank,
            "voice_id": cand.get("id"),
            "label": cand.get("label"),
            "engine": cand.get("engine"),
            "prosody": cand.get("recommended_prosody", {}),
            **res,
        })
        synth_count += 1

    ok_count = sum(1 for c in clips if c.get("status") == "ok")
    manifest = {
        "generated_at_utc": utc_now_iso(),
        "cloning_allowed": CLONING_ALLOWED,
        "unified_text_zh": text_zh,
        "unified_text_ja": text_ja,
        "ok_count": ok_count,
        "clips": clips,
    }
    (out_dir / "auditions.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return manifest


def build_voice_config(
    char_id: str,
    profile: dict[str, Any],
    match_result: dict[str, Any],
    *,
    selected_id: str | None = None,
    voicevox_url: str = "http://127.0.0.1:50021",
) -> dict[str, Any]:
    """Build a schema v2.0.0 `voice_config.json` (100% compatible with V1 runtime readers)."""
    cid = char_id.strip().lower()
    cands = list(match_result.get("candidates") or [])
    chosen = None
    if selected_id:
        chosen = next((c for c in cands if c.get("id") == selected_id or c.get("voice") == selected_id), None)
    if chosen is None:
        chosen = match_result.get("recommended") or (cands[0] if cands else {"id": "mute:silent", "engine": "mute"})

    primary = str(chosen.get("engine") or "mute")
    edge_best = chosen if primary == "edge_tts" else next((c for c in cands if c.get("engine") == "edge_tts"), None)
    vv_best = chosen if primary == "ja_voicevox" else next((c for c in cands if c.get("engine") == "ja_voicevox"), None)

    edge_cfg = {
        "voice": str((edge_best or {}).get("voice") or "zh-CN-XiaoxiaoNeural"),
        "rate": str(((edge_best or {}).get("recommended_prosody") or {}).get("rate") or "+0%"),
        "pitch": str(((edge_best or {}).get("recommended_prosody") or {}).get("pitch") or "+0Hz"),
    }
    vv_pros = (vv_best or {}).get("recommended_prosody") or {}
    vv_cfg = {
        "base_url": voicevox_url.rstrip("/"),
        "endpoint": voicevox_url.rstrip("/"),
        "speaker_id": int((vv_best or {}).get("speaker_id", 2)),
        "speed_scale": float(vv_pros.get("speed_scale", 1.0)),
        "pitch_scale": float(vv_pros.get("pitch_scale", 0.0)),
        "intonation_scale": float(vv_pros.get("intonation_scale", 1.0)),
        "volume_scale": 1.0,
        "credit_required": str((vv_best or {}).get("credit_required") or ""),
    }

    slim_cands = []
    for c in cands:
        slim_cands.append({
            "id": c.get("id"),
            "engine": c.get("engine"),
            "label": c.get("label"),
            "voice": c.get("voice", ""),
            "speaker_id": c.get("speaker_id"),
            "language": c.get("language", ""),
            "score": c.get("score", 0.0),
            "ready": bool(c.get("ready", False)),
            "reasons": list(c.get("reasons") or []),
            "recommended_prosody": dict(c.get("recommended_prosody") or {}),
            "credit_required": c.get("credit_required", ""),
        })

    cfg = {
        "schema_version": "2.0.0",
        "character_id": cid,
        "cloning_allowed": CLONING_ALLOWED,
        "primary_engine": primary,
        "fallback_engine": "mute",
        "selected_voice_id": str(chosen.get("id") or "mute:silent"),
        "edge_tts": edge_cfg,
        "voicevox": vv_cfg,
        "voice_profile": dict(profile.get("voice_profile") or {}),
        "candidates": slim_cands,
    }
    reject_voice_cloning(cfg)
    return cfg


def install_voice_config(
    voice_cfg_or_path: dict[str, Any] | Path,
    char_id: str,
    *,
    runtime_chars_dir: Path | None = None,
    create_dir: bool = False,
) -> dict[str, Any]:
    cid = char_id.strip().lower()
    if isinstance(voice_cfg_or_path, Path):
        if not voice_cfg_or_path.is_file():
            raise FileNotFoundError(f"voice_config.json not found: {voice_cfg_or_path}")
        obj = json.loads(voice_cfg_or_path.read_text(encoding="utf-8"))
    else:
        obj = dict(voice_cfg_or_path)
    reject_voice_cloning(obj)
    obj.setdefault("character_id", cid)
    obj["cloning_allowed"] = False

    rt_root = Path(runtime_chars_dir) if runtime_chars_dir is not None else (REPO_ROOT / "runtime" / "characters")
    target_dir = rt_root / cid
    if not target_dir.is_dir():
        if create_dir:
            target_dir.mkdir(parents=True, exist_ok=True)
        else:
            return {"installed": False, "reason": "runtime_character_dir_not_found", "target": str(target_dir / "voice_config.json")}
    target = target_dir / "voice_config.json"
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(target)
    return {"installed": True, "target": str(target), "selected_voice_id": obj.get("selected_voice_id", "")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Auto-match installed TTS voices and generate unified audition clips")
    ap.add_argument("--char", required=True)
    ap.add_argument("--profile", default="", help="Path to character_profile.json (default: auto-discover)")
    ap.add_argument("--out-dir", default="", help="Output folder for voice_config.json & auditions")
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--select", default="", help="Explicit candidate voice ID (e.g. edge_tts:zh-CN-XiaoyiNeural)")
    ap.add_argument("--audition", action="store_true", help="Synthesize unified audition clips for top candidates")
    ap.add_argument("--audition-count", type=int, default=3)
    ap.add_argument("--audition-text", default=DEFAULT_AUDITION_TEXT_ZH)
    ap.add_argument("--offline", action="store_true", help="Zero external network calls (skip Edge-TTS probe/synthesis)")
    ap.add_argument("--no-install", action="store_true")
    ap.add_argument("--runtime-dir", default="")
    args = ap.parse_args(argv)

    cid = args.char.strip().lower()
    prof_p = Path(args.profile) if args.profile else (REPO_ROOT / "runtime" / "characters" / cid / "character_profile.json")
    if not prof_p.is_file():
        alt = REPO_ROOT / "work" / cid / "stage0_kit" / "character_profile.json"
        if alt.is_file():
            prof_p = alt
    if not prof_p.is_file():
        print(json.dumps({"ok": False, "error": f"character_profile.json not found for '{cid}'"}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    try:
        profile = json.loads(prof_p.read_text(encoding="utf-8"))
        out_dir = Path(args.out_dir) if args.out_dir else (REPO_ROOT / "work" / cid / "stage0_kit")
        out_dir.mkdir(parents=True, exist_ok=True)
        discovered = discover_installed_voices(allow_network=not args.offline, probe_voicevox=not args.offline)
        matched = match_voices_for_profile(profile, discovered, top_k=args.top_k)
        vcfg = build_voice_config(cid, profile, matched, selected_id=args.select or None)
        vcfg_p = out_dir / "voice_config.json"
        vcfg_p.write_text(json.dumps(vcfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

        aud_res = None
        if args.audition:
            aud_res = generate_voice_auditions(
                matched["candidates"],
                out_dir / "auditions",
                max_clips=args.audition_count,
                text_zh=args.audition_text,
                allow_network=not args.offline,
            )

        inst_res = None
        if not args.no_install:
            rt_dir = Path(args.runtime_dir) if args.runtime_dir else None
            inst_res = install_voice_config(vcfg, cid, runtime_chars_dir=rt_dir)

        print(json.dumps({
            "ok": True,
            "character_id": cid,
            "voice_config": str(vcfg_p),
            "selected_voice_id": vcfg["selected_voice_id"],
            "primary_engine": vcfg["primary_engine"],
            "engines": discovered["engines"],
            "candidates": vcfg["candidates"],
            "auditions": aud_res,
            "runtime_voice_installed": bool(inst_res and inst_res.get("installed")),
            "runtime_voice_target": (inst_res or {}).get("target", ""),
        }, ensure_ascii=False, indent=2))
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
