"""
DEMON-Workflow V2.5 · Standalone Open-Source Multi-Character WebGL2 + AI Companion Server
=========================================================================================
100% self-contained (zero dependency on private repositories or proprietary code).
Security & reliability guarantees:
  - Strict per-provider credential isolation (OpenAI key NEVER sent to DeepSeek endpoint & vice versa)
  - Offline `--mock` / zero-key mode defaults to `mute` with ZERO outbound network requests
  - `POST /api/brain/reset` clears BOTH conversation history AND persisted CharacterMemory notes/bond
  - Re-entrant `threading.RLock` + atomic JSON saves (ZERO deadlock under concurrent chat/bond updates)
  - Strict loopback-safe static & audio file resolution via `Path.resolve().is_relative_to()`
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import mimetypes
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

try:
    import edge_tts  # type: ignore
except Exception:
    edge_tts = None

APP_ROOT = Path(__file__).resolve().parent
REPO_ROOT = APP_ROOT.parent
CHARS_DIR = APP_ROOT / "characters"
DATA_DIR = APP_ROOT / "data"
TMP_TTS_DIR = Path(tempfile.gettempdir()) / "demon_workflow_v25_tts"

VALID_VOICE_MODES = ("edge_tts", "ja_voicevox", "mute")
_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

MIME_EXTRA = {
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
}

STAGE_DIR_RE = re.compile(r"[（(][^）)\n]{1,30}[）)]|\*[^*\n]{1,30}\*|【[^】\n]{1,20}】")


def _clean_secret(val: str | None) -> str:
    s = (val or "").strip()
    if not s or (s.startswith("your_") and s.endswith("_here")):
        return ""
    return s


def resolve_llm_provider(env: dict[str, str] | os._Environ[str] | None = None, force_mock: bool = False) -> dict:
    """
    Resolve LLM endpoint, model, provider name, and API key with STRICT provider isolation:
      - OPENAI_API_KEY is NEVER routed to api.deepseek.com
      - DEEPSEEK_API_KEY is NEVER routed to api.openai.com
      - Missing keys or `force_mock=True` activates offline mock mode with zero network calls.
    """
    e = env if env is not None else os.environ
    explicit_url = (e.get("LLM_BASE_URL") or "").strip().rstrip("/")
    explicit_model = (e.get("LLM_MODEL") or "").strip()
    llm_key = _clean_secret(e.get("LLM_API_KEY"))
    ds_key = _clean_secret(e.get("DEEPSEEK_API_KEY"))
    oa_key = _clean_secret(e.get("OPENAI_API_KEY"))

    if force_mock:
        return {
            "provider": "offline-mock",
            "base_url": "",
            "model": "mock-local",
            "api_key": "",
            "mock": True,
        }

    if explicit_url:
        low = explicit_url.lower()
        if "deepseek" in low:
            key = llm_key or ds_key
            provider = "deepseek"
            model = explicit_model or "deepseek-chat"
        elif "openai.com" in low:
            key = llm_key or oa_key
            provider = "openai"
            model = explicit_model or "gpt-4o-mini"
        else:
            key = llm_key or oa_key or ds_key
            provider = "openai-compat"
            model = explicit_model or "gpt-4o-mini"
        return {
            "provider": provider if key else "offline-mock",
            "base_url": explicit_url if key else "",
            "model": model if key else "mock-local",
            "api_key": key,
            "mock": not bool(key),
        }

    if ds_key:
        return {
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "model": explicit_model or "deepseek-chat",
            "api_key": ds_key,
            "mock": False,
        }
    if oa_key:
        return {
            "provider": "openai",
            "base_url": "https://api.openai.com/v1",
            "model": explicit_model or "gpt-4o-mini",
            "api_key": oa_key,
            "mock": False,
        }
    return {
        "provider": "offline-mock",
        "base_url": "",
        "model": "mock-local",
        "api_key": "",
        "mock": True,
    }


def load_dotenv_files() -> None:
    """Load optional `.env` from repo root or runtime dir without overriding existing env vars."""
    for cand in (REPO_ROOT / ".env", APP_ROOT / ".env"):
        if not cand.is_file():
            continue
        for raw_line in cand.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


class CharacterMemory:
    """Thread-safe, deadlock-free (RLock) per-character cross-day JSON memory."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self.data = self._load()

    def _default(self) -> dict:
        today = datetime.date.today().isoformat()
        return {
            "nickname": "伙伴",
            "bond": 20,
            "visits": 1,
            "last_visit_date": today,
            "total_chats": 0,
            "total_headpats": 0,
            "notes": [],
        }

    def _save_unlocked(self, d: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def _load(self) -> dict:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not self.path.exists():
                d = self._default()
                self._save_unlocked(d)
                return d
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                today = datetime.date.today().isoformat()
                if d.get("last_visit_date") != today:
                    d["visits"] = int(d.get("visits", 0)) + 1
                    d["last_visit_date"] = today
                    self._save_unlocked(d)
                return d
            except Exception:
                d = self._default()
                self._save_unlocked(d)
                return d

    def snapshot(self) -> dict:
        with self._lock:
            out = dict(self.data)
            out["notes"] = list(self.data.get("notes", []))
            return out

    def reset(self) -> dict:
        """Clear ALL notes, bond, chat/headpat counters and persist immediately."""
        with self._lock:
            self.data = self._default()
            self._save_unlocked(self.data)
            return self.snapshot()

    def add_bond(self, delta: int, event_kind: str = "") -> dict:
        with self._lock:
            self.data["bond"] = max(0, min(100, int(self.data.get("bond", 20)) + int(delta)))
            if event_kind == "chat":
                self.data["total_chats"] = int(self.data.get("total_chats", 0)) + 1
            elif event_kind == "headpat":
                self.data["total_headpats"] = int(self.data.get("total_headpats", 0)) + 1
            self._save_unlocked(self.data)
            return self.snapshot()

    def record_note(self, msg: str) -> None:
        m = (msg or "").strip()
        if len(m) < 4 or len(m) > 90:
            return
        if any(t in m for t in ("我叫", "我是", "喜欢", "讨厌", "熬夜", "累", "记住")):
            with self._lock:
                notes = list(self.data.get("notes", []))
                entry = f"[{datetime.date.today().isoformat()}] {m}"
                if entry not in notes:
                    notes.append(entry)
                    self.data["notes"] = notes[-10:]
                    self._save_unlocked(self.data)


class VoicevoxManager:
    def __init__(self, base_url: str = "http://127.0.0.1:50021"):
        self.base_url = base_url.rstrip("/")
        self._lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._cached_exe: Path | None = None

    def find_executable(self) -> Path | None:
        if self._cached_exe and self._cached_exe.is_file():
            return self._cached_exe
        env_exe = os.environ.get("VOICEVOX_EXE", "").strip()
        if env_exe and Path(env_exe).is_file():
            self._cached_exe = Path(env_exe)
            return self._cached_exe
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
                    self._cached_exe = c
                    return c
        return None

    def probe(self, timeout_s: float = 0.5) -> tuple[bool, str]:
        try:
            with _LOOPBACK_OPENER.open(f"{self.base_url}/version", timeout=timeout_s) as resp:
                if resp.status == 200:
                    return True, resp.read().decode("utf-8", errors="replace").strip().strip('"')
        except Exception:
            pass
        return False, ""

    def ensure_running(self, wait_seconds: float = 12.0) -> dict:
        online, ver = self.probe()
        exe = self.find_executable()
        if online:
            return {"voicevox_online": True, "voicevox_version": ver, "voicevox_installed": exe is not None}
        if not exe:
            return {"voicevox_online": False, "voicevox_version": "", "voicevox_installed": False}
        with self._lock:
            online, ver = self.probe()
            if not online and (self._proc is None or self._proc.poll() is not None):
                kw: dict = {"cwd": str(exe.parent), "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
                if os.name == "nt" and exe.name.lower() == "run.exe":
                    kw["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
                self._proc = subprocess.Popen([str(exe)], **kw)
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            online, ver = self.probe(timeout_s=0.6)
            if online:
                return {"voicevox_online": True, "voicevox_version": ver, "voicevox_installed": True}
            time.sleep(0.4)
        return {"voicevox_online": False, "voicevox_version": "", "voicevox_installed": True}


def build_character_system_prompt(char_id: str, profile: dict, expr_rig: dict | None = None) -> tuple[str, list[str]]:
    disp = profile.get("display_name", {})
    name_zh = disp.get("zh", char_id)
    pers = profile.get("personality", {})
    lore = profile.get("lore_and_relationships", {})
    archetype = pers.get("archetype", f"{name_zh} 2.5D 桌面陪伴角色")
    traits = "；".join(pers.get("traits", []))
    habits = " / ".join(pers.get("speech_style", {}).get("verbal_habits", []))
    base_tpl = pers.get("system_prompt_template", "")

    lore_lines = []
    if lore.get("source_work"):
        lore_lines.append(f"作品/设定出处：{lore['source_work']}")
    if lore.get("former_party"):
        lore_lines.append(f"重要羁绊：{lore['former_party']}")
    if lore.get("current_party"):
        lore_lines.append(f"同行伙伴：{lore['current_party']}")
    if lore.get("signature_gags"):
        lore_lines.append("标志性梗与习惯：" + "；".join(lore["signature_gags"]))
    lore_block = "\n".join(lore_lines)

    presets = (expr_rig or {}).get("presets", {})
    if presets:
        expr_ids = list(presets.keys())
        expr_lines = [f"  - {k}（{v.get('label', k)}）：{v.get('desc', '')}" for k, v in presets.items()]
        expr_block = "\n专属表情清单（action 字段必须从以下精确 ID 中选一个）：\n" + "\n".join(expr_lines)
    else:
        expr_ids = [f"e{i:02d}" for i in range(1, 17)]
        expr_block = ""

    prompt = f"""你是 2.5D 桌面陪伴角色「{name_zh}」（定位：{archetype}）。
{lore_block}
性格特点：{traits}
标志性口癖参考：{habits}
额外要求：{base_tpl}
{expr_block}

严格输出格式（仅输出纯 JSON，不要任何 Markdown 代码块或多余说明）：
{{
  "reply": "1-2句自然鲜活的中文台词，严禁包含括号动作描写或旁白",
  "reply_ja": "将 reply 翻译为自然贴合角色语气的简短日语（供 VOICEVOX 朗读）",
  "action": "从以下允许表情 ID 中精准选一个：{', '.join(expr_ids)}",
  "mood": "neutral | shy | angry | sad 四选一"
}}
"""
    return prompt, expr_ids


class StandaloneCharacterBrain:
    def __init__(
        self,
        char_id: str,
        profile: dict,
        voice_cfg: dict,
        expr_rig: dict,
        mock: bool = False,
        voice_mode: str | None = None,
        allow_mock_tts: bool = False,
    ):
        self.char_id = char_id
        self.profile = profile
        self.voice_cfg = voice_cfg
        self.expr_rig = expr_rig
        self.allow_mock_tts = bool(allow_mock_tts)

        cfg = resolve_llm_provider(force_mock=mock)
        self.api_key = cfg["api_key"]
        self.base_url = cfg["base_url"]
        self.model = cfg["model"]
        self.provider = cfg["provider"]
        self.mock = bool(cfg["mock"])

        # Offline mock mode defaults to mute (ZERO outbound network calls!) unless explicitly requested
        if voice_mode is None:
            self.voice_mode = "mute" if self.mock else "edge_tts"
        elif voice_mode in VALID_VOICE_MODES:
            self.voice_mode = "mute" if (self.mock and not self.allow_mock_tts) else voice_mode
        else:
            self.voice_mode = "mute"

        self.system_prompt, self.allowed_list = build_character_system_prompt(char_id, profile, expr_rig)
        self.allowed_set = set(self.allowed_list)
        self.fallback_action = (expr_rig or {}).get("default_preset") or self.allowed_list[0]

        vv = (voice_cfg or {}).get("voicevox", {})
        self.voicevox_url = str(vv.get("base_url") or "http://127.0.0.1:50021").rstrip("/")
        self.voicevox_speaker_id = int(vv.get("speaker_id", 2))
        et = (voice_cfg or {}).get("edge_tts", {})
        self.tts_voice = str(et.get("voice") or "zh-CN-XiaoxiaoNeural")
        self.tts_rate = str(et.get("rate") or "+0%")
        self.tts_pitch = str(et.get("pitch") or "+0Hz")

        self._lock = threading.RLock()
        self._history: list[dict[str, str]] = []
        self.current_mood = "neutral"

    def health(self) -> dict:
        with self._lock:
            turns = len(self._history) // 2
            mood = self.current_mood
        return {
            "status": "ok",
            "provider": self.provider,
            "base_url": self.base_url,
            "model": self.model,
            "mock": self.mock,
            "api_key_configured": bool(self.api_key),
            "memory_turns": turns,
            "current_mood": mood,
            "voice_mode": self.voice_mode,
            "edge_tts_available": edge_tts is not None,
        }

    def reset(self) -> dict:
        with self._lock:
            self._history.clear()
            self.current_mood = "neutral"
        return {"status": "ok", "memory_turns": 0, "current_mood": "neutral"}

    def _call_llm(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.85,
            "max_tokens": 220,
            "response_format": {"type": "json_object"},
        }
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": "DEMON-Workflow-V25/1.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return str(body["choices"][0]["message"]["content"])

    def _mock_reply(self, msg: str) -> dict:
        name = self.profile.get("display_name", {}).get("zh", self.char_id)
        habits = self.profile.get("personality", {}).get("speech_style", {}).get("verbal_habits", [])
        presets = list(self.allowed_list)
        pick = lambda idx: presets[idx] if idx < len(presets) else self.fallback_action

        if "摸" in msg or "揉" in msg:
            return {"reply": f"嗯……{name}觉得头顶暖暖的，再多摸一会儿也没关系哦。", "reply_ja": "うん……なんだか落ち着くね。", "action": (self.expr_rig or {}).get("headrub_preset") or pick(3), "mood": "shy"}
        if "戳" in msg:
            return {"reply": "别一直戳我啦，你今天很闲吗？", "reply_ja": "あんまりつつかないでよ。", "action": pick(min(5, len(presets) - 1)), "mood": "angry"}
        if any(w in msg for w in ("开心", "棒", "喜欢", "厉害")):
            return {"reply": "被你这么一夸，心情都跟着亮起来了呢！", "reply_ja": "そう言われると嬉しいな！", "action": pick(min(2, len(presets) - 1)), "mood": "neutral"}
        line = habits[0] if habits else f"你好呀，我是 {name}（离线零联网演示模式；配置 .env 密钥后即可接入真实 AI 对话）。"
        return {"reply": line, "reply_ja": "こんにちは、準備できてるよ。", "action": pick(min(1, len(presets) - 1)), "mood": "neutral"}

    def _parse_json(self, raw: str) -> dict:
        txt = raw.strip()
        if txt.startswith("```"):
            txt = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", txt, flags=re.S).strip()
        try:
            obj = json.loads(txt)
        except Exception:
            m = re.search(r"\{.*\}", txt, flags=re.S)
            obj = json.loads(m.group(0)) if m else {"reply": txt[:120], "action": self.fallback_action, "mood": "neutral"}
        reply = STAGE_DIR_RE.sub("", str(obj.get("reply", ""))).strip() or "……"
        reply_ja = str(obj.get("reply_ja", "")).strip()
        act = str(obj.get("action", self.fallback_action)).strip().lower()
        if act not in self.allowed_set:
            act = self.fallback_action
        mood = str(obj.get("mood", "neutral")).strip().lower()
        if mood not in ("neutral", "shy", "angry", "sad"):
            mood = "neutral"
        return {"reply": reply, "reply_ja": reply_ja, "action": act, "mood": mood}

    def _synth_edge_tts(self, text: str) -> str:
        if edge_tts is None or not text.strip():
            return ""
        TMP_TTS_DIR.mkdir(parents=True, exist_ok=True)
        out = TMP_TTS_DIR / f"tts_{int(time.time() * 1000)}.mp3"
        try:
            async def _run():
                comm = edge_tts.Communicate(text, voice=self.tts_voice, rate=self.tts_rate, pitch=self.tts_pitch)
                await comm.save(str(out))
            asyncio.run(_run())
            if out.is_file() and out.stat().st_size > 200:
                return str(out)
        except Exception:
            pass
        return ""

    def _synth_voicevox(self, text_ja: str) -> str:
        if not text_ja.strip():
            return ""
        TMP_TTS_DIR.mkdir(parents=True, exist_ok=True)
        out = TMP_TTS_DIR / f"vv_{int(time.time() * 1000)}.wav"
        try:
            q = urllib.parse.urlencode({"text": text_ja, "speaker": self.voicevox_speaker_id})
            req1 = urllib.request.Request(f"{self.voicevox_url}/audio_query?{q}", method="POST")
            with _LOOPBACK_OPENER.open(req1, timeout=6.0) as r1:
                query_json = r1.read()
            req2 = urllib.request.Request(
                f"{self.voicevox_url}/synthesis?speaker={self.voicevox_speaker_id}",
                data=query_json,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _LOOPBACK_OPENER.open(req2, timeout=10.0) as r2:
                wav = r2.read()
            if len(wav) > 200:
                out.write_bytes(wav)
                return str(out)
        except Exception:
            pass
        return ""

    def _synthesize(self, reply_zh: str, reply_ja: str) -> tuple[str, str]:
        if self.voice_mode == "mute" or (self.mock and not self.allow_mock_tts):
            return "", ""
        if self.voice_mode == "ja_voicevox":
            wav = self._synth_voicevox(reply_ja or reply_zh)
            if wav:
                return wav, "voicevox"
        mp3 = self._synth_edge_tts(reply_zh)
        if mp3:
            return mp3, "edge_tts"
        return "", ""

    def chat(self, user_msg: str, skip_tts: bool = False) -> dict:
        with self._lock:
            messages = [{"role": "system", "content": self.system_prompt}] + list(self._history[-16:]) + [{"role": "user", "content": user_msg}]
        if self.mock:
            parsed = self._mock_reply(user_msg)
        else:
            try:
                raw = self._call_llm(messages)
                parsed = self._parse_json(raw)
            except Exception:
                parsed = self._mock_reply(user_msg)
        with self._lock:
            self.current_mood = parsed["mood"]
            self._history.append({"role": "user", "content": user_msg})
            self._history.append({"role": "assistant", "content": json.dumps(parsed, ensure_ascii=False)})
            self._history = self._history[-20:]
        ap, eng = ("", "") if skip_tts else self._synthesize(parsed["reply"], parsed["reply_ja"])
        return {**parsed, "audio_path": ap, "tts_engine": eng, "voice_mode": self.voice_mode, "provider": self.provider}


class CharacterPool:
    def __init__(self, mock: bool = False, default_voice_mode: str | None = None, allow_mock_tts: bool = False):
        self.mock = mock
        self.voice_mode = default_voice_mode
        self.allow_mock_tts = allow_mock_tts
        self._lock = threading.RLock()
        self._brains: dict[str, StandaloneCharacterBrain] = {}
        self._memories: dict[str, CharacterMemory] = {}
        self._profiles: dict[str, dict] = {}
        self._expr_rigs: dict[str, dict] = {}

    def list_characters(self) -> list[dict]:
        out = []
        if not CHARS_DIR.is_dir():
            return out
        for d in sorted(CHARS_DIR.iterdir()):
            man = d / "assets" / "rig_manifest.json"
            if d.is_dir() and man.is_file():
                m = json.loads(man.read_text(encoding="utf-8"))
                out.append({
                    "id": d.name,
                    "name_zh": m.get("display_name", {}).get("zh", d.name),
                    "name_en": m.get("display_name", {}).get("en", d.name),
                    "upscaler": m.get("upscaler", ""),
                })
        return out

    def get(self, char_id: str) -> tuple[StandaloneCharacterBrain, CharacterMemory, dict, dict]:
        cid = (char_id or "").strip().lower()
        chars = self.list_characters()
        valid_ids = [c["id"] for c in chars]
        if cid not in valid_ids:
            cid = valid_ids[0] if valid_ids else "aria"
        cdir = CHARS_DIR / cid
        with self._lock:
            if cid not in self._brains:
                prof_p = cdir / "character_profile.json"
                voice_p = cdir / "voice_config.json"
                expr_p = cdir / "expressions_rig.json"
                prof = json.loads(prof_p.read_text(encoding="utf-8")) if prof_p.is_file() else {"display_name": {"zh": cid, "en": cid}}
                vcfg = json.loads(voice_p.read_text(encoding="utf-8")) if voice_p.is_file() else {}
                erig = json.loads(expr_p.read_text(encoding="utf-8")) if expr_p.is_file() else {}
                self._profiles[cid] = prof
                self._expr_rigs[cid] = erig
                self._brains[cid] = StandaloneCharacterBrain(
                    cid,
                    prof,
                    vcfg,
                    erig,
                    mock=self.mock,
                    voice_mode=self.voice_mode,
                    allow_mock_tts=self.allow_mock_tts,
                )
                self._memories[cid] = CharacterMemory(DATA_DIR / f"memory_{cid}.json")
            return self._brains[cid], self._memories[cid], self._profiles[cid], self._expr_rigs[cid]

    def set_voice_mode_all(self, mode: str) -> None:
        self.voice_mode = mode
        with self._lock:
            for b in self._brains.values():
                if not (b.mock and not b.allow_mock_tts):
                    b.voice_mode = mode


def make_handler(pool: CharacterPool, vv_mgr: VoicevoxManager):
    TMP_TTS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_resolved = TMP_TTS_DIR.resolve()
    app_resolved = APP_ROOT.resolve()

    class Handler(BaseHTTPRequestHandler):
        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def _json(self, code: int, data: dict):
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self._cors()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict:
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n).decode("utf-8") if n > 0 else "{}"
            return json.loads(raw) if raw.strip() else {}

        def log_message(self, fmt, *args):
            pass

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            char_id = (qs.get("char", [""])[0] or "").strip().lower()

            if path == "/api/characters":
                self._json(200, {"characters": pool.list_characters()})
                return

            if path == "/api/brain/health":
                brain, mem, prof, _ = pool.get(char_id)
                h = brain.health()
                vv_on, vv_ver = (False, "") if brain.mock else vv_mgr.probe(0.4)
                h["character_id"] = brain.char_id
                h["character_name"] = prof.get("display_name", {}).get("zh", brain.char_id)
                h["voicevox_online"] = vv_on
                h["voicevox_version"] = vv_ver
                h["voicevox_installed"] = (False if brain.mock else vv_mgr.find_executable() is not None)
                h["memory"] = mem.snapshot()
                self._json(200, h)
                return

            if path.startswith("/api/brain/audio/"):
                fname = Path(unquote(path[len("/api/brain/audio/"):])).name
                target = (tmp_resolved / fname).resolve()
                if not target.is_relative_to(tmp_resolved) or not target.is_file():
                    self._json(404, {"error": "audio_not_found"})
                    return
                data = target.read_bytes()
                ctype = MIME_EXTRA.get(target.suffix.lower(), "application/octet-stream")
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return

            rel = "index.html" if path in ("", "/") else unquote(path.lstrip("/"))
            full = (app_resolved / rel).resolve()
            if not full.is_relative_to(app_resolved) or not full.is_file():
                self._json(404, {"error": "not_found"})
                return
            data = full.read_bytes()
            ctype = MIME_EXTRA.get(full.suffix.lower()) or mimetypes.guess_type(str(full))[0] or "application/octet-stream"
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            parsed = urlparse(self.path)
            path = parsed.path
            req = self._read_json()
            char_id = str(req.get("character_id", "")).strip().lower()

            if path == "/api/brain/reset":
                brain, mem, _, _ = pool.get(char_id)
                br = brain.reset()
                fresh_mem = mem.reset()
                self._json(200, {**br, "memory": fresh_mem})
                return

            if path == "/api/brain/voice_mode":
                mode = str(req.get("mode", "mute")).strip().lower()
                if mode not in VALID_VOICE_MODES:
                    self._json(400, {"error": "invalid_voice_mode"})
                    return
                pool.set_voice_mode_all(mode)
                res = {"status": "ok", "voice_mode": mode}
                if mode == "ja_voicevox" and not pool.mock:
                    res.update(vv_mgr.ensure_running(12.0))
                else:
                    res["voicevox_online"] = False
                    res["voicevox_version"] = ""
                self._json(200, res)
                return

            if path in ("/api/brain/chat", "/api/brain/interact"):
                brain, mem, prof, _ = pool.get(char_id)
                skip_tts = bool(req.get("skip_tts", False))
                name_zh = prof.get("display_name", {}).get("zh", brain.char_id)
                snap = mem.snapshot()
                hour = datetime.datetime.now().hour
                time_hint = "深夜" if (hour >= 23 or hour < 5) else ("清晨" if hour < 9 else ("傍晚" if hour >= 18 else "白天"))

                if path == "/api/brain/chat":
                    user_msg = str(req.get("message", "")).strip()
                    mem.record_note(user_msg)
                    prompt_msg = f"[当前{time_hint}，羁绊{snap['bond']}/100] {user_msg}"
                    mem_after = mem.add_bond(2, "chat")
                else:
                    kind = str(req.get("kind", "greet")).strip().lower()
                    count = max(1, int(req.get("count", 1)))
                    mem_after = mem.add_bond(1 if "head" in kind else 0, "headpat" if "head" in kind else "")
                    ctx = f"当前{time_hint}，第{snap['visits']}天相见，羁绊{mem_after['bond']}/100"
                    if kind in ("headpat", "headrub"):
                        prompt_msg = f"[互动事件: 伙伴轻柔地摸了摸你（{name_zh}）的头（{ctx}）。请严格以{name_zh}的性格决定专属表情与新鲜台词。]"
                    elif kind == "poke":
                        prompt_msg = f"[互动事件: 伙伴戳了你一下（第{count}次，{ctx}）。请严格以{name_zh}的性格给出自然反应。]"
                    else:
                        prompt_msg = f"[互动事件: 伙伴想听你（{name_zh}）即兴说句话（{ctx}）。]"

                res = brain.chat(prompt_msg, skip_tts=skip_tts)
                act = res.get("action", brain.fallback_action)
                choreo = {
                    "expression": act,
                    "duration_s": 5.5,
                    "particles": "headrub" if res.get("mood") in ("neutral", "shy") else None,
                    "impulse_rot": 0.12 if res.get("mood") == "shy" else -0.10,
                    "impulse_bounce": 55.0,
                }
                audio_url = ""
                ap = str(res.get("audio_path", "") or "").strip()
                if ap and Path(ap).is_file():
                    audio_url = f"/api/brain/audio/{Path(ap).name}"
                self._json(200, {**res, "character_id": brain.char_id, "audio_url": audio_url, "choreography": choreo, "memory": mem_after})
                return

            self._json(404, {"error": "not_found"})

    return Handler


def main():
    load_dotenv_files()
    ap = argparse.ArgumentParser(description="DEMON-Workflow V2.5 Standalone WebGL2 + AI Companion Server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--mock", action="store_true", help="Force offline mock AI replies (zero network calls)")
    ap.add_argument("--voice-mode", default=None, choices=list(VALID_VOICE_MODES), help="Default: mute in offline/mock mode, edge_tts when online")
    ap.add_argument("--allow-mock-tts", action="store_true", help="Allow TTS synthesis even in mock mode")
    args = ap.parse_args()

    pool = CharacterPool(mock=args.mock, default_voice_mode=args.voice_mode, allow_mock_tts=args.allow_mock_tts)
    vv_mgr = VoicevoxManager()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(pool, vv_mgr))
    eff_voice = args.voice_mode or ("mute" if args.mock else "auto")
    print(f"[demon_workflow_runtime] http://{args.host}:{args.port} | chars={[c['id'] for c in pool.list_characters()]} | voice={eff_voice} | mock={args.mock}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
