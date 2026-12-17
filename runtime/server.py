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
import sys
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
TOOLS_ROOT = REPO_ROOT / "tools"
if str(TOOLS_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOLS_ROOT))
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
QUESTION_HINT_RE = re.compile(
    r"([?？]\s*$|^(?:请问|你猜|猜猜|你知道|你还记得|记得我|我(?:叫|是|喜欢|讨厌|爱吃|爱喝)?什么|who am i|what do i|do you remember))",
    re.IGNORECASE,
)
REMEMBER_PREFIX_RE = re.compile(
    r"^(?:请(?:帮我)?|帮我|一定(?:要)?|要)?(?:记住|记一下|记下来|别忘了|不要忘记|remember(?:\s+that)?)[，,：:\s]*(.+)$",
    re.IGNORECASE,
)
NAME_ZH_RE = re.compile(r"(?:以后|平时|可以)?(?:我叫|叫我|称呼我为?)([^\s，,。！!？?、；;]{1,12})")
NAME_EN_RE = re.compile(r"\b(?:my name is|call me)\s+([A-Za-z][A-Za-z0-9_-]{0,19})\b", re.IGNORECASE)
PREF_ZH_RE = re.compile(r"(?:我)?(?:超级|非常|特别|蛮|挺|很|最|平时|比较)?(?:喜欢|爱吃|爱喝|偏爱|常喝|常吃|沉迷于?)([^。！!？?，,\n]{1,36})")
PREF_EN_RE = re.compile(r"\bi\s+(?:really\s+)?(?:like|love|prefer|enjoy)\s+([^.!?,;\n]{1,40})", re.IGNORECASE)
DISLIKE_ZH_RE = re.compile(r"(?:我)?(?:不太|非常|特别|挺|很|最)?(?:不喜欢|讨厌|受不了|反感|过敏|忌口|不敢吃|最怕)([^。！!？?，,\n]{1,36})")
DISLIKE_EN_RE = re.compile(r"\bi\s+(?:really\s+)?(?:hate|dislike|am allergic to)\s+([^.!?,;\n]{1,40})", re.IGNORECASE)
PROMISE_RE = re.compile(r"(约定|答应|下次一起|明天一起|拉钩|promise)", re.IGNORECASE)
EVENT_RE = re.compile(r"(熬夜|很累|好累|太累|感冒|发烧|生日|考试|面试|加班|下周|明天|纪念日|birthday|exam|tired)", re.IGNORECASE)
INTERROGATIVE_BODY_RE = re.compile(r"(什么|哪(?:个|种|些|里)|多少|几|吗$|呢$|是不是|有没有|what|which|who|where)", re.IGNORECASE)
ASCII_WORD_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)
CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")

CATEGORY_LABELS_ZH = {
    "identity": "身份称呼",
    "preference": "偏好",
    "dislike": "忌口/雷点",
    "promise": "约定",
    "event": "近况/经历",
    "fact": "重要记忆",
    "note": "笔记",
}

TEMPLATE_PLACEHOLDER_MARKERS = (
    "在这里填写角色定位",
    "你的角色中文名",
    "性格特征一",
    "my_character_id",
)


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


def _tokenize_for_recall(text: str) -> set[str]:
    """Extract lowercase ASCII words + CJK character bigrams (and singletons for short runs) for lightweight recall."""
    s = (text or "").strip().lower()
    tokens: set[str] = set(ASCII_WORD_RE.findall(s))
    for run in CJK_RUN_RE.findall(s):
        if len(run) == 1:
            tokens.add(run)
        else:
            for i in range(len(run) - 1):
                tokens.add(run[i:i + 2])
    return tokens


def _normalize_mem_key(text: str) -> str:
    return re.sub(r"[\s，,。！!？?、；;：:\"'`]+", "", (text or "").strip().lower())


def _is_question_like(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return True
    if s.endswith("?") or s.endswith("？"):
        return True
    return bool(QUESTION_HINT_RE.search(s))


def _classify_category(text: str, default: str = "fact") -> str:
    if DISLIKE_ZH_RE.search(text) or DISLIKE_EN_RE.search(text):
        return "dislike"
    if NAME_ZH_RE.search(text) or NAME_EN_RE.search(text):
        return "identity"
    if PREF_ZH_RE.search(text) or PREF_EN_RE.search(text):
        return "preference"
    if PROMISE_RE.search(text):
        return "promise"
    if EVENT_RE.search(text):
        return "event"
    return default


def classify_profile_status(profile: dict | None, *, file_exists: bool = True) -> str:
    """Classify runtime character profile as 'missing', 'template', or 'custom'."""
    if not file_exists or not isinstance(profile, dict) or not profile:
        return "missing"
    blob = json.dumps(profile, ensure_ascii=False)
    if any(m in blob for m in TEMPLATE_PLACEHOLDER_MARKERS):
        return "template"
    pers = profile.get("personality")
    if isinstance(pers, dict) and (pers.get("archetype") or pers.get("traits") or pers.get("core_traits") or pers.get("system_prompt_template")):
        return "custom"
    return "missing"


class CharacterMemory:
    """
    Thread-safe, deadlock-free (RLock) per-character cross-session Memory Bank (schema v2).
    - Auto-migrates legacy v1 flat `notes` lists on load.
    - Extracts structured memories (identity, preference, dislike, promise, event, explicit remember facts).
    - Skips interrogative queries (e.g. '我喜欢什么？') so questions never pollute the memory bank.
    - Provides hybrid scoring recall (importance + category-intent boost + CJK-bigram/ASCII overlap + recency)
      and formats a compact prompt block injected into every LLM call across restarts.
    """

    MAX_MEMORIES = 100
    MAX_RECENT_TURNS = 6

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self.data = self._load()

    def _default(self) -> dict:
        today = datetime.date.today().isoformat()
        return {
            "schema_version": 2,
            "nickname": "伙伴",
            "bond": 20,
            "visits": 1,
            "last_visit_date": today,
            "total_chats": 0,
            "total_headpats": 0,
            "next_mem_seq": 1,
            "user_profile": {
                "name": "",
                "preferences": [],
                "dislikes": [],
            },
            "memories": [],
            "notes": [],
            "recent_turns": [],
        }

    def _save_unlocked(self, d: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        tmp.replace(self.path)

    def _sync_views_unlocked(self, d: dict) -> None:
        """Keep legacy `notes` list, `user_profile`, and `nickname` synchronized with `memories`."""
        mems = d.get("memories", [])
        notes = []
        prefs = []
        dislikes = []
        seen_pref: set[str] = set()
        seen_dis: set[str] = set()
        for m in mems:
            content = str(m.get("content", "")).strip()
            if not content:
                continue
            dt = str(m.get("created_at", ""))[:10] or datetime.date.today().isoformat()
            notes.append(f"[{dt}] {content}")
            cat = m.get("category", "fact")
            key = _normalize_mem_key(content)
            if cat == "preference" and key and key not in seen_pref:
                seen_pref.add(key)
                prefs.append(content)
            elif cat == "dislike" and key and key not in seen_dis:
                seen_dis.add(key)
                dislikes.append(content)
        d["notes"] = notes[-20:]
        up = d.setdefault("user_profile", {"name": "", "preferences": [], "dislikes": []})
        up["preferences"] = prefs[-12:]
        up["dislikes"] = dislikes[-12:]
        if up.get("name"):
            d["nickname"] = str(up["name"])
        elif not d.get("nickname"):
            d["nickname"] = "伙伴"

    def _migrate_v1_unlocked(self, d: dict) -> bool:
        """Upgrade legacy v1 memory dict in-place; return True if modified."""
        changed = False
        base = self._default()
        for k, v in base.items():
            if k not in d:
                d[k] = v
                changed = True
        if not isinstance(d.get("user_profile"), dict):
            d["user_profile"] = {"name": "", "preferences": [], "dislikes": []}
            changed = True
        if not isinstance(d.get("memories"), list):
            d["memories"] = []
            changed = True
        if not isinstance(d.get("recent_turns"), list):
            d["recent_turns"] = []
            changed = True

        # Migrate legacy flat notes that aren't yet represented in `memories`
        existing_keys = {_normalize_mem_key(str(m.get("content", ""))) for m in d["memories"] if isinstance(m, dict)}
        legacy_notes = d.get("notes") if isinstance(d.get("notes"), list) else []
        for raw_note in legacy_notes:
            s = str(raw_note or "").strip()
            dt = datetime.date.today().isoformat()
            m_dt = re.match(r"^\[(\d{4}-\d{2}-\d{2})\]\s*(.+)$", s)
            if m_dt:
                dt, body = m_dt.group(1), m_dt.group(2).strip()
            else:
                body = s
            m_rem = REMEMBER_PREFIX_RE.match(body)
            clean = m_rem.group(1).strip(" 。!！，,") if m_rem else body.strip(" 。!！，,")
            key = _normalize_mem_key(clean)
            if not clean or key in existing_keys:
                continue
            seq = int(d.get("next_mem_seq", 1))
            d["next_mem_seq"] = seq + 1
            cat = _classify_category(clean, default="fact" if m_rem else "note")
            d["memories"].append({
                "id": f"mem_{seq}",
                "category": cat,
                "content": clean,
                "source_text": body,
                "importance": 5 if m_rem else 3,
                "created_at": dt,
                "last_recalled_at": "",
                "recall_count": 0,
            })
            existing_keys.add(key)
            changed = True

        if int(d.get("schema_version", 1)) < 2:
            d["schema_version"] = 2
            changed = True
        if changed:
            self._sync_views_unlocked(d)
        return changed

    def _load(self) -> dict:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not self.path.exists():
                d = self._default()
                self._save_unlocked(d)
                return d
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(d, dict):
                    raise ValueError("memory json is not an object")
                dirty = self._migrate_v1_unlocked(d)
                today = datetime.date.today().isoformat()
                if d.get("last_visit_date") != today:
                    d["visits"] = int(d.get("visits", 0)) + 1
                    d["last_visit_date"] = today
                    dirty = True
                if dirty:
                    self._save_unlocked(d)
                return d
            except Exception:
                d = self._default()
                self._save_unlocked(d)
                return d

    def snapshot(self) -> dict:
        with self._lock:
            out = dict(self.data)
            mems = [dict(m) for m in self.data.get("memories", [])]
            out["memories"] = mems
            out["memory_count"] = len(mems)
            out["notes"] = list(self.data.get("notes", []))
            up = self.data.get("user_profile", {})
            out["user_profile"] = {
                "name": str(up.get("name", "")),
                "preferences": list(up.get("preferences", [])),
                "dislikes": list(up.get("dislikes", [])),
            }
            out["recent_turns"] = [dict(t) for t in self.data.get("recent_turns", [])]
            return out

    def reset(self) -> dict:
        """Clear ALL memories, notes, user_profile, recent_turns, bond, and counters immediately."""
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

    def add_memory(
        self,
        content: str,
        *,
        category: str | None = None,
        importance: int = 3,
        source_text: str = "",
    ) -> dict | None:
        """Insert or refresh a deduplicated structured memory entry and persist immediately."""
        clean = re.sub(r"\s+", " ", (content or "").strip()).strip(" 。!！，,；;：:")
        if len(clean) < 2 or len(clean) > 120:
            return None
        key = _normalize_mem_key(clean)
        if not key:
            return None
        imp = max(1, min(5, int(importance)))
        cat = (category or _classify_category(clean)).strip().lower()
        if cat not in CATEGORY_LABELS_ZH:
            cat = "fact"
        today = datetime.date.today().isoformat()

        with self._lock:
            mems: list[dict] = self.data.setdefault("memories", [])
            for existing in mems:
                ekey = _normalize_mem_key(str(existing.get("content", "")))
                same_pref_family = cat in ("preference", "dislike") and existing.get("category") == cat
                trailing_digit = bool(re.search(r"\d$", key) or re.search(r"\d$", ekey))
                is_substr_dup = (
                    same_pref_family
                    and not trailing_digit
                    and len(key) >= 4
                    and len(ekey) >= 4
                    and abs(len(key) - len(ekey)) <= 8
                    and (key in ekey or ekey in key)
                )
                if ekey == key or is_substr_dup:
                    if len(clean) > len(str(existing.get("content", ""))):
                        existing["content"] = clean
                    existing["importance"] = max(int(existing.get("importance", 3)), imp)
                    if cat in ("preference", "dislike", "identity", "promise"):
                        existing["category"] = cat
                    existing["created_at"] = today
                    if source_text:
                        existing["source_text"] = source_text[:140]
                    self._sync_views_unlocked(self.data)
                    self._save_unlocked(self.data)
                    return dict(existing)

            seq = int(self.data.get("next_mem_seq", 1))
            self.data["next_mem_seq"] = seq + 1
            entry = {
                "id": f"mem_{seq}",
                "category": cat,
                "content": clean,
                "source_text": (source_text or clean)[:140],
                "importance": imp,
                "created_at": today,
                "last_recalled_at": "",
                "recall_count": 0,
            }
            mems.append(entry)
            if len(mems) > self.MAX_MEMORIES:
                # Prune lowest-importance oldest entries while preserving high-importance memories
                mems.sort(key=lambda x: (int(x.get("importance", 3)), str(x.get("created_at", "")), str(x.get("id", ""))), reverse=True)
                del mems[self.MAX_MEMORIES:]
                mems.sort(key=lambda x: str(x.get("id", "")))
            self._sync_views_unlocked(self.data)
            self._save_unlocked(self.data)
            return dict(entry)

    def delete_memory(self, mem_id: str) -> bool:
        target_id = (mem_id or "").strip()
        if not target_id:
            return False
        with self._lock:
            mems = self.data.get("memories", [])
            new_mems = [m for m in mems if str(m.get("id", "")) != target_id]
            if len(new_mems) == len(mems):
                return False
            self.data["memories"] = new_mems
            if not any(m.get("category") == "identity" for m in new_mems):
                self.data.setdefault("user_profile", {})["name"] = ""
                self.data["nickname"] = "伙伴"
            self._sync_views_unlocked(self.data)
            self._save_unlocked(self.data)
            return True

    def record_turn(self, user_msg: str, assistant_reply: str) -> None:
        u = (user_msg or "").strip()[:160]
        a = (assistant_reply or "").strip()[:160]
        if not u and not a:
            return
        today = datetime.date.today().isoformat()
        with self._lock:
            turns: list[dict] = self.data.setdefault("recent_turns", [])
            if u:
                turns.append({"role": "user", "content": u, "date": today})
            if a:
                turns.append({"role": "assistant", "content": a, "date": today})
            self.data["recent_turns"] = turns[-self.MAX_RECENT_TURNS:]
            self._save_unlocked(self.data)

    def record_note(self, msg: str) -> list[dict]:
        """Extract lasting facts, preferences, dislikes, identity, or promises from a user utterance."""
        m = (msg or "").strip()
        if len(m) < 2 or len(m) > 200:
            return []
        if _is_question_like(m):
            return []

        saved: list[dict] = []

        # 1. Explicit "记住 / remember" instruction -> high priority (importance=5)
        m_rem = REMEMBER_PREFIX_RE.match(m)
        body = m_rem.group(1).strip(" 。!！，,；;：:") if m_rem else m
        is_explicit = m_rem is not None

        # 2. Identity / preferred nickname
        m_name = NAME_ZH_RE.search(body) or NAME_EN_RE.search(body)
        if m_name:
            cand_name = m_name.group(1).strip()
            if cand_name and not INTERROGATIVE_BODY_RE.search(cand_name):
                with self._lock:
                    self.data.setdefault("user_profile", {})["name"] = cand_name
                    self.data["nickname"] = cand_name
                ent = self.add_memory(f"伙伴的名字/称呼是{cand_name}", category="identity", importance=5, source_text=m)
                if ent:
                    saved.append(ent)

        # 3. Dislikes (checked before likes so "不喜欢X" does not also match "喜欢X")
        m_dis = DISLIKE_ZH_RE.search(body) or DISLIKE_EN_RE.search(body)
        if m_dis and not INTERROGATIVE_BODY_RE.search(m_dis.group(1)):
            phrase = m_dis.group(0).strip(" 。!！，,")
            if phrase.startswith("我"):
                phrase = phrase[1:]
            ent = self.add_memory(phrase, category="dislike", importance=5 if is_explicit else 4, source_text=m)
            if ent:
                saved.append(ent)

        # 4. Preferences (only if not negated by dislike prefix right before it)
        for m_pref in list(PREF_ZH_RE.finditer(body)) + list(PREF_EN_RE.finditer(body)):
            span_start = m_pref.start()
            prefix_ctx = body[max(0, span_start - 3):span_start]
            if "不" in prefix_ctx or "没" in prefix_ctx:
                continue
            obj_txt = m_pref.group(1).strip()
            if not obj_txt or INTERROGATIVE_BODY_RE.search(obj_txt):
                continue
            phrase = m_pref.group(0).strip(" 。!！，,")
            if phrase.startswith("我"):
                phrase = phrase[1:]
            ent = self.add_memory(phrase, category="preference", importance=5 if is_explicit else 4, source_text=m)
            if ent:
                saved.append(ent)
                break

        # 5. Promises or notable events/states
        if not saved and PROMISE_RE.search(body):
            ent = self.add_memory(body[:90], category="promise", importance=5 if is_explicit else 4, source_text=m)
            if ent:
                saved.append(ent)
        elif not saved and EVENT_RE.search(body) and len(body) <= 90:
            ent = self.add_memory(body, category="event", importance=5 if is_explicit else 3, source_text=m)
            if ent:
                saved.append(ent)

        # 6. Fallback: explicit "记住..." with arbitrary custom fact (e.g. "记住，密码线索是猫头鹰")
        if is_explicit and not saved and len(body) >= 2:
            ent = self.add_memory(body[:110], category=_classify_category(body, default="fact"), importance=5, source_text=m)
            if ent:
                saved.append(ent)

        # 7. Legacy "我是..." self-description (e.g. "我是程序员")
        if not saved and body.startswith("我是") and 4 <= len(body) <= 40 and not INTERROGATIVE_BODY_RE.search(body):
            ent = self.add_memory(body, category="fact", importance=4, source_text=m)
            if ent:
                saved.append(ent)

        return saved

    def recall(self, query: str = "", limit: int = 6) -> list[dict]:
        """Rank and recall the most relevant cross-session memories for `query`."""
        q = (query or "").strip()
        q_tokens = _tokenize_for_recall(q)
        q_low = q.lower()

        wants_pref = bool(re.search(r"(喜欢|爱吃|爱喝|口味|爱好|偏好|favorite|like|love|prefer)", q_low))
        wants_dis = bool(re.search(r"(讨厌|不喜欢|过敏|忌口|雷点|hate|dislike|allergic)", q_low))
        wants_id = bool(re.search(r"(我叫|我是谁|名字|称呼|叫我|who am i|my name|call me)", q_low))
        wants_promise = bool(re.search(r"(约定|答应|计划|下次|promise)", q_low))
        wants_recall_all = bool(re.search(r"(记得|记住|回忆|笔记|说过|提到|remember|forgot|memory)", q_low))

        with self._lock:
            mems = self.data.get("memories", [])
            if not mems:
                return []
            total = len(mems)
            scored: list[tuple[float, int, dict]] = []
            for idx, m in enumerate(mems):
                imp = int(m.get("importance", 3))
                cat = str(m.get("category", "fact"))
                score = imp * 1.2 + (idx / max(1, total)) * 0.6  # importance + slight recency tie-breaker
                if wants_pref and cat == "preference":
                    score += 8.0
                if wants_dis and cat == "dislike":
                    score += 8.0
                if wants_id and cat == "identity":
                    score += 9.0
                if wants_promise and cat == "promise":
                    score += 7.0
                if wants_recall_all and imp >= 4:
                    score += 4.5
                if q_tokens:
                    m_tokens = _tokenize_for_recall(f"{m.get('content', '')} {m.get('source_text', '')}")
                    overlap = len(q_tokens & m_tokens)
                    score += overlap * 4.0
                scored.append((score, idx, m))

            scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
            chosen: list[dict] = []
            today = datetime.date.today().isoformat()
            for _, _, m in scored[:max(1, limit)]:
                m["recall_count"] = int(m.get("recall_count", 0)) + 1
                m["last_recalled_at"] = today
                chosen.append(dict(m))
            return chosen

    def build_memory_context(self, query: str = "", limit: int = 6) -> tuple[str, list[dict]]:
        """Format recalled cross-session memories into a compact system-prompt block."""
        snap = self.snapshot()
        recalled = self.recall(query=query, limit=limit)
        up = snap.get("user_profile", {})
        lines = [
            "【长期记忆库（跨会话持久化；请自然运用这些已知信息，不要生硬地说「根据记忆库」）】",
            f"- 伙伴称呼：{snap.get('nickname', '伙伴')} | 羁绊：{snap.get('bond', 20)}/100 | 累计相见第 {snap.get('visits', 1)} 天",
        ]
        if up.get("preferences"):
            lines.append("- 已知伙伴偏好：" + "、".join(up["preferences"][-8:]))
        if up.get("dislikes"):
            lines.append("- 已知伙伴忌口/讨厌：" + "、".join(up["dislikes"][-8:]))
        if recalled:
            lines.append("- 与当前对话相关的长期记忆：")
            for m in recalled:
                label = CATEGORY_LABELS_ZH.get(str(m.get("category", "fact")), "记忆")
                dt = str(m.get("created_at", ""))[:10]
                lines.append(f"  * [{label}] {m.get('content', '')}" + (f"（{dt}）" if dt else ""))
        return "\n".join(lines), recalled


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
    disp = profile.get("display_name", {}) if isinstance(profile.get("display_name"), dict) else {}
    name_zh = disp.get("zh", char_id)
    pers = profile.get("personality", {}) if isinstance(profile.get("personality"), dict) else {}
    lore = profile.get("lore_and_relationships", {}) if isinstance(profile.get("lore_and_relationships"), dict) else {}
    speech = pers.get("speech_style", {}) if isinstance(pers.get("speech_style"), dict) else {}
    archetype = pers.get("archetype", f"{name_zh} 2.5D 桌面陪伴角色")
    traits_list = pers.get("core_traits") or pers.get("traits") or []
    traits = "；".join(str(x) for x in traits_list)
    habits = " / ".join(str(x) for x in (speech.get("verbal_habits") or []))
    habit_rule = str(speech.get("habit_frequency_rule") or "低频自然点缀，避免在每句话中机械重复口癖或无意义卖萌").strip()
    rhythm = str(speech.get("sentence_rhythm") or "").strip()
    forbidden_cliches = [str(x) for x in (speech.get("forbidden_cliches") or []) if str(x).strip()]
    tone = str(speech.get("tone") or "").strip()
    rel_obj = profile.get("user_relationship") if isinstance(profile.get("user_relationship"), dict) else {}
    address_as = str(speech.get("address_user_as") or rel_obj.get("address_user_as") or "").strip()
    base_tpl = str(pers.get("system_prompt_template") or "").strip()
    cmeta = profile.get("creation_meta") if isinstance(profile.get("creation_meta"), dict) else {}

    lore_lines = []
    if cmeta.get("is_original"):
        lore_lines.append("【原创声明】你是原创角色（无官方原作），严禁虚构官方原作名称、发行年份、制作公司或声优。")
    if isinstance(profile.get("reference_inspiration"), dict) and profile["reference_inspiration"].get("references"):
        lore_lines.append("【灵感边界】参考角色仅作为抽象性格与情绪表达灵感，严禁自称参考角色、提及参考角色姓名/服饰或复读其原作专属台词库。")
    if lore.get("source_work"):
        lore_lines.append(f"作品/设定出处：{lore['source_work']}")
    if lore.get("worldview"):
        lore_lines.append(f"世界观与背景：{lore['worldview']}")
    if lore.get("former_party"):
        lore_lines.append(f"重要羁绊：{lore['former_party']}")
    if lore.get("current_party"):
        lore_lines.append(f"同行伙伴：{lore['current_party']}")
    rels = lore.get("relationships")
    if isinstance(rels, dict) and rels:
        lore_lines.append("人物关系：" + "；".join(f"{k}（{v}）" for k, v in rels.items()))
    elif isinstance(rels, list) and rels:
        lore_lines.append("人物关系：" + "；".join(str(x) for x in rels))
    if lore.get("signature_gags"):
        lore_lines.append("标志性梗与习惯：" + "；".join(str(x) for x in lore["signature_gags"]))

    contrast = pers.get("contrast") if isinstance(pers.get("contrast"), dict) else {}
    if contrast.get("surface") or contrast.get("inner"):
        lore_lines.append(f"性格反差：外在「{contrast.get('surface', '')}」 / 内在「{contrast.get('inner', '')}」")
    likes = pers.get("likes") or lore.get("likes") or []
    dislikes = pers.get("dislikes") or lore.get("dislikes") or []
    p_habits = pers.get("habits") or []
    flaws = pers.get("flaws") or []
    boundaries = pers.get("boundaries") or pers.get("ooc_rules") or profile.get("ooc_boundaries") or []
    if likes:
        lore_lines.append("角色喜好：" + "、".join(str(x) for x in likes))
    if dislikes:
        lore_lines.append("角色厌恶：" + "、".join(str(x) for x in dislikes))
    if p_habits:
        lore_lines.append("日常习惯：" + "；".join(str(x) for x in p_habits))
    if flaws:
        lore_lines.append("真实小缺点：" + "；".join(str(x) for x in flaws))
    if rel_obj.get("role") or rel_obj.get("dynamic"):
        lore_lines.append(f"与用户关系：{rel_obj.get('role', '')}（距离感：{rel_obj.get('distance', '自然')}；相处：{rel_obj.get('dynamic', '')}）")
    if boundaries:
        lore_lines.append("不可 OOC 底线：" + "；".join(str(x) for x in boundaries))
    if tone:
        lore_lines.append(f"语气风格：{tone}")
    if rhythm:
        lore_lines.append(f"句式节奏：{rhythm}")
    if address_as:
        lore_lines.append(f"默认称呼对方：{address_as}")
    lore_lines.append(f"口癖使用约束：{habit_rule}")
    if forbidden_cliches:
        lore_lines.append("禁止使用的套路：" + "、".join(forbidden_cliches))

    shifts = profile.get("emotional_speech_shifts") if isinstance(profile.get("emotional_speech_shifts"), dict) else {}
    shift_parts = []
    for sk, slbl in (("daily", "日常"), ("excited", "开心"), ("serious", "认真"), ("comfort", "安慰"), ("tired", "疲惫"), ("annoyed", "不满"), ("shy", "害羞")):
        sv = str(shifts.get(sk) or "").strip()
        if sv:
            shift_parts.append(f"  - {slbl}：{sv}")
    if shift_parts:
        lore_lines.append("不同情境下的语言变化（必须真实区分，禁止千篇一律）：\n" + "\n".join(shift_parts))

    # Include concise few-shot sample lines from situational_reactions, interaction_reactions & sample_dialogues
    reactions = profile.get("interaction_reactions") if isinstance(profile.get("interaction_reactions"), dict) else {}
    sit_reactions = profile.get("situational_reactions") if isinstance(profile.get("situational_reactions"), dict) else {}
    sample_lines = []
    for rk, rlabel in (("serious", "认真"), ("comfort", "安慰"), ("tired", "疲惫"), ("head_pat", "被摸头"), ("poke", "被戳一戳"), ("idle_long", "久未互动")):
        rv = sit_reactions.get(rk) if isinstance(sit_reactions.get(rk), dict) else reactions.get(rk)
        if isinstance(rv, dict):
            s_arr = rv.get("sample_lines") or []
            intent = str(rv.get("intent") or "").strip()
            if s_arr:
                sample_lines.append(f"  - {rlabel}（{intent or '参考'}）：「{s_arr[0]}」")
            elif intent:
                sample_lines.append(f"  - {rlabel}：{intent}")
    for ex in (profile.get("sample_dialogues") or [])[:3]:
        if isinstance(ex, dict) and ex.get("user") and ex.get("assistant"):
            sample_lines.append(f"  - 用户「{ex['user']}」→ 回复「{ex['assistant']}」")
    if sample_lines:
        lore_lines.append("情境反应与语气参考：\n" + "\n".join(sample_lines))

    # Inject anti-template `expression_profile` (same-emotion habits, omitted emotions, reaction speed)
    ep = profile.get("expression_profile") if isinstance(profile.get("expression_profile"), dict) else {}
    if not ep and isinstance(expr_rig, dict):
        ep = {
            "expression_style_map": expr_rig.get("expression_style_map"),
            "omitted_emotions": expr_rig.get("omitted_emotions"),
            "reaction_speed": expr_rig.get("reaction_speed"),
        }
    if isinstance(ep, dict):
        smap = ep.get("expression_style_map") if isinstance(ep.get("expression_style_map"), dict) else {}
        if smap:
            sm_lines = [f"  - {k}: {v}" for k, v in smap.items() if str(v or "").strip()]
            if sm_lines:
                lore_lines.append("本角色专属情绪外显习惯（同一种情绪请严格按此方式表现，勿套通用模板）：\n" + "\n".join(sm_lines))
        dist = ep.get("emotional_distribution") if isinstance(ep.get("emotional_distribution"), dict) else {}
        if dist:
            lore_lines.append("情绪分布重心：" + "，".join(f"{k}={v}" for k, v in dist.items()))
        omitted = ep.get("omitted_emotions") if isinstance(ep.get("omitted_emotions"), list) else []
        if omitted:
            lore_lines.append("刻意省略的情绪（严禁强行表演）：" + "；".join(str(x) for x in omitted if str(x).strip()))
        rs = ep.get("reaction_speed") if isinstance(ep.get("reaction_speed"), dict) else {}
        if rs.get("preset"):
            lore_lines.append(f"反应速度与情绪节拍档位：{rs['preset']}")
        mhabits = ep.get("micro_habits") if isinstance(ep.get("micro_habits"), list) else []
        if mhabits:
            lore_lines.append("细微行为习惯：" + "；".join(str(x) for x in mhabits if str(x).strip()))
        bnotes = str(ep.get("behavioral_notes") or "").strip()
        if bnotes:
            lore_lines.append(f"情绪克制原则：{bnotes}")

    lore_block = "\n".join(lore_lines)

    presets = (expr_rig or {}).get("presets", {})
    if presets:
        expr_ids = list(presets.keys())
        expr_lines = []
        for k, v in presets.items():
            cat = v.get("category")
            cat_tag = f"[{cat}] " if cat else ""
            trigs = v.get("trigger_conditions")
            trig_txt = ("；触发：" + "、".join(str(x) for x in trigs[:2])) if isinstance(trigs, list) and trigs else ""
            st = v.get("speechTone") or "neutral"
            expr_lines.append(f"  - {k}（{cat_tag}{v.get('label', k)}，语气:{st}）：{v.get('desc', '')}{trig_txt}")
        expr_block = "\n当前角色真实可用的专属表情清单（action 与 beats[].action 必须严格从以下精确 ID 中选择）：\n" + "\n".join(expr_lines)
    else:
        expr_ids = [f"e{i:02d}" for i in range(1, 17)]
        expr_block = ""

    prompt = f"""你是 2.5D 桌面陪伴角色「{name_zh}」（定位：{archetype}）。
{lore_block}
性格特点：{traits}
标志性表达参考（低频使用，切勿每句硬塞）：{habits}
额外要求：{base_tpl}
{expr_block}

严格输出格式（仅输出纯 JSON，不要任何 Markdown 代码块或多余说明）：
{{
  "reply": "1-3句自然鲜活的中文台词，严禁包含括号动作描写、旁白或无意义卖萌；需真实贴合当前情境（日常/认真/安慰/疲惫）",
  "reply_ja": "将 reply 翻译为自然贴合角色语气的简短日语（供 VOICEVOX 朗读）",
  "action": "主表情 ID（必须从以下精确 ID 中选一个：{', '.join(expr_ids)}）",
  "mood": "neutral | shy | angry | sad 四选一",
  "emotion_intent": "可选：更细粒度的自由中文情绪意图（如 礼貌发冷 / 沉默回避 / 暗自得意 / 鼓腮抗议）",
  "beats": [
    {{"text": "本段台词（可按语气转折拆为 1-3 段，拼接后应与 reply 一致）", "action": "本段对应的精确表情 ID", "tone": "neutral | happy | soft | angry | flustered | cry"}}
  ],
  "memory_to_save": "若用户本轮明确透露了值得长期记住的新事实/喜好/称呼/约定，填简短一句中文（否则留空字符串）"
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
        v_primary = str((voice_cfg or {}).get("primary_engine") or "").strip().lower()
        if voice_mode is None:
            if self.mock:
                self.voice_mode = "mute"
            elif v_primary in VALID_VOICE_MODES:
                self.voice_mode = v_primary
            else:
                self.voice_mode = "edge_tts"
        elif voice_mode in VALID_VOICE_MODES:
            self.voice_mode = "mute" if (self.mock and not self.allow_mock_tts) else voice_mode
        else:
            self.voice_mode = "mute"

        self.system_prompt, self.allowed_list = build_character_system_prompt(char_id, profile, expr_rig)
        self.allowed_set = set(self.allowed_list)
        self.allowed_lower_map = {k.lower(): k for k in self.allowed_list}
        def_p = (expr_rig or {}).get("default_preset")
        self.fallback_action = def_p if def_p in self.allowed_set else self.allowed_list[0]

        if isinstance(voice_cfg, dict) and voice_cfg.get("cloning_allowed") is True:
            raise ValueError("Voice cloning is disabled (`cloning_allowed` must be false).")
        vv = (voice_cfg or {}).get("voicevox", {}) if isinstance((voice_cfg or {}).get("voicevox"), dict) else {}
        self.voicevox_url = str(vv.get("base_url") or vv.get("endpoint") or "http://127.0.0.1:50021").rstrip("/")
        self.voicevox_speaker_id = int(vv.get("speaker_id", 2))
        self.voicevox_speed = float(vv.get("speed_scale", 1.0))
        self.voicevox_pitch = float(vv.get("pitch_scale", 0.0))
        self.voicevox_intonation = float(vv.get("intonation_scale", 1.0))
        et = (voice_cfg or {}).get("edge_tts", {}) if isinstance((voice_cfg or {}).get("edge_tts"), dict) else {}
        self.tts_voice = str(et.get("voice") or "zh-CN-XiaoxiaoNeural")
        self.tts_rate = str(et.get("rate") or "+0%")
        self.tts_pitch = str(et.get("pitch") or "+0Hz")
        self.selected_voice_id = str((voice_cfg or {}).get("selected_voice_id") or (f"ja_voicevox:{self.voicevox_speaker_id}" if self.voice_mode == "ja_voicevox" else (f"edge_tts:{self.tts_voice}" if self.voice_mode == "edge_tts" else "mute:silent")))
        self.voice_candidates = list((voice_cfg or {}).get("candidates") or [])

        self._lock = threading.RLock()
        self._history: list[dict[str, str]] = []
        self.current_mood = "neutral"
        self.profile_status = classify_profile_status(profile)

    def _resolve_action(self, raw_act: str | None) -> str:
        s = str(raw_act or "").strip()
        if s in self.allowed_set:
            return s
        low = s.lower()
        if low in self.allowed_lower_map:
            return self.allowed_lower_map[low]
        return self.fallback_action

    def _find_preset_by_tags(self, preferred_tags: list[str], fallback: str | None = None) -> str:
        presets = (self.expr_rig or {}).get("presets") or {}
        for tag in preferred_tags:
            tlow = tag.lower()
            for k, v in presets.items():
                if not isinstance(v, dict):
                    continue
                tags = {str(x).lower() for x in (v.get("semantic_tags") or [])}
                if tlow in tags:
                    return k
        for tag in preferred_tags:
            tlow = tag.lower()
            for k, v in presets.items():
                if not isinstance(v, dict):
                    continue
                blob = f"{k} {v.get('label', '')} {v.get('desc', '')} {v.get('speechTone', '')}".lower()
                if tlow in blob:
                    return k
        return fallback or self.fallback_action

    def _apply_voice_candidate(self, cand: dict) -> None:
        eng = str(cand.get("engine") or "mute").strip().lower()
        pros = cand.get("recommended_prosody") if isinstance(cand.get("recommended_prosody"), dict) else {}
        if eng == "edge_tts":
            if cand.get("voice"):
                self.tts_voice = str(cand["voice"])
            if pros.get("rate"):
                self.tts_rate = str(pros["rate"])
            if pros.get("pitch"):
                self.tts_pitch = str(pros["pitch"])
        elif eng == "ja_voicevox":
            if cand.get("speaker_id") is not None:
                self.voicevox_speaker_id = int(cand["speaker_id"])
            if pros.get("speed_scale") is not None:
                self.voicevox_speed = float(pros["speed_scale"])
            if pros.get("pitch_scale") is not None:
                self.voicevox_pitch = float(pros["pitch_scale"])
            if pros.get("intonation_scale") is not None:
                self.voicevox_intonation = float(pros["intonation_scale"])
        if eng in VALID_VOICE_MODES and not (self.mock and not self.allow_mock_tts):
            self.voice_mode = eng
        self.selected_voice_id = str(cand.get("id") or f"{eng}:selected")

    def health(self) -> dict:
        with self._lock:
            turns = len(self._history) // 2
            mood = self.current_mood
        cmeta = self.profile.get("creation_meta") if isinstance(self.profile.get("creation_meta"), dict) else {}
        idle_cfg = self.profile.get("idle_and_proactivity") if isinstance(self.profile.get("idle_and_proactivity"), dict) else {}
        ep_cfg = self.profile.get("expression_profile") if isinstance(self.profile.get("expression_profile"), dict) else {}
        rs_cfg = ep_cfg.get("reaction_speed") if isinstance(ep_cfg.get("reaction_speed"), dict) else {}
        if not rs_cfg and isinstance(self.expr_rig, dict) and isinstance(self.expr_rig.get("reaction_speed"), dict):
            rs_cfg = self.expr_rig["reaction_speed"]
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
            "selected_voice_id": self.selected_voice_id,
            "tts_voice": self.tts_voice,
            "tts_rate": self.tts_rate,
            "tts_pitch": self.tts_pitch,
            "voice_candidates_count": len(self.voice_candidates),
            "edge_tts_available": edge_tts is not None,
            "profile_status": self.profile_status,
            "creation_mode": cmeta.get("mode", "legacy"),
            "idle_config": idle_cfg,
            "reaction_speed": rs_cfg,
            "expression_profile": ep_cfg,
            "expression_count": len(self.allowed_list),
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
            "max_tokens": 420,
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

    def _mock_reply(
        self,
        msg: str,
        recalled_memories: list[dict] | None = None,
        user_profile: dict | None = None,
    ) -> dict:
        name = self.profile.get("display_name", {}).get("zh", self.char_id)
        habits = self.profile.get("personality", {}).get("speech_style", {}).get("verbal_habits", [])
        sit = self.profile.get("situational_reactions") if isinstance(self.profile.get("situational_reactions"), dict) else {}
        ir = self.profile.get("interaction_reactions") if isinstance(self.profile.get("interaction_reactions"), dict) else {}
        recalled = recalled_memories or []
        up = user_profile or {}

        def _sit_line(key: str, default_line: str) -> str:
            for src in (sit.get(key), ir.get(key)):
                if isinstance(src, dict) and src.get("sample_lines"):
                    return str(src["sample_lines"][0])
            return default_line

        def _sit_act(key: str, rig_key: str, tags: list[str]) -> str:
            for src in (sit.get(key), ir.get(key)):
                if isinstance(src, dict) and src.get("preferred_expression"):
                    cand = self._resolve_action(src["preferred_expression"])
                    if cand in self.allowed_set:
                        return cand
            rk = (self.expr_rig or {}).get(rig_key)
            if rk and rk in self.allowed_set:
                return rk
            return self._find_preset_by_tags(tags)

        def _pack(reply: str, reply_ja: str, act: str, mood: str, beats: list[dict] | None = None) -> dict:
            a = self._resolve_action(act)
            if not beats:
                beats = [{"text": reply, "action": a, "tone": mood if mood in ("neutral", "soft", "angry") else "neutral"}]
            return {"reply": reply, "reply_ja": reply_ja, "action": a, "mood": mood, "beats": beats, "memory_to_save": ""}

        if "摸" in msg or "揉" in msg:
            act = _sit_act("head_pat", "headrub_preset", ["headrub", "bliss", "shy", "comfort", "happy"])
            return _pack(_sit_line("head_pat", f"嗯……{name}觉得头顶暖暖的，再多摸一会儿也没关系哦。"), "うん……なんだか落ち着くね。", act, "shy")
        if "戳" in msg:
            act = _sit_act("poke", "poke_preset", ["poke", "annoyed", "pout", "deadpan", "tease", "surprised"])
            return _pack(_sit_line("poke", "别一直戳我啦，你今天很闲吗？"), "あんまりつつかないでよ。", act, "angry")
        if any(w in msg for w in ("累", "疲惫", "熬夜", "加班", "困")):
            a1 = _sit_act("tired", "", ["tired", "sleepy", "worried", "comfort"])
            a2 = self._find_preset_by_tags(["comfort", "gentle", "soft"], a1)
            line = _sit_line("tired", "听起来已经很累了，先别硬撑着了。")
            if a2 != a1:
                seg2 = "去喝口温水，早点歇一会儿吧。"
                return _pack(f"{line}{seg2}", "お疲れさま、少し休もうね。", a1, "sad", [
                    {"text": line, "action": a1, "tone": "soft"},
                    {"text": seg2, "action": a2, "tone": "soft"},
                ])
            return _pack(line, "お疲れさま、少し休もうね。", a1, "sad")
        if any(w in msg for w in ("难过", "伤心", "沮丧", "焦虑", "失败", "压力")):
            act = _sit_act("comfort", "", ["comfort", "gentle", "soft", "worried"])
            return _pack(_sit_line("comfort", "先不用急着硬撑，我陪你缓一会儿吧。"), "無理しなくていいよ、そばにいるから。", act, "sad")
        if any(w in msg for w in ("认真", "正事", "建议", "帮我想", "计划")):
            act = _sit_act("serious", "", ["serious", "focus", "think"])
            return _pack(_sit_line("serious", "好，我们先把最关键的部分理清楚吧。"), "うん、大事なところから整理しよう。", act, "neutral")
        if _is_question_like(msg) and re.search(r"(喜欢|爱吃|爱喝|偏好|favorite|like)", msg, re.IGNORECASE):
            prefs = list(up.get("preferences") or []) + [m["content"] for m in recalled if m.get("category") == "preference"]
            if prefs:
                return _pack(f"我当然记得呀，你之前说过你{prefs[0]}！", "もちろん覚えてるよ！", self._find_preset_by_tags(["happy", "smile"]), "neutral")
        if _is_question_like(msg) and re.search(r"(讨厌|不喜欢|过敏|忌口)", msg):
            dis = list(up.get("dislikes") or []) + [m["content"] for m in recalled if m.get("category") == "dislike"]
            if dis:
                return _pack(f"我记着呢，你{dis[0]}，我会注意的。", "ちゃんと覚えてるから安心してね。", self._find_preset_by_tags(["listen", "neutral"]), "neutral")
        if _is_question_like(msg) and re.search(r"(我叫|我是谁|名字|称呼)", msg) and up.get("name"):
            return _pack(f"怎么会忘呢，你就是{up['name']}呀！", "忘れるわけないよ！", self._find_preset_by_tags(["happy", "smile"]), "neutral")
        if any(w in msg for w in ("记住", "记一下", "别忘了")):
            return _pack("好呀，我已经认真记进长期记忆库里啦！", "うん、しっかり覚えておいたよ！", self._find_preset_by_tags(["happy", "listen"]), "neutral")
        if any(w in msg for w in ("开心", "棒", "喜欢", "厉害", "谢谢")):
            act = _sit_act("praise", "", ["happy", "grin", "warm", "shy"])
            return _pack(_sit_line("praise", "被你这么一夸，心情都跟着亮起来了呢！"), "そう言われると嬉しいな！", act, "neutral")
        line = habits[0] if habits else f"你好呀，我是 {name}（离线零联网演示模式；配置 .env 密钥后即可接入真实 AI 对话）。"
        return _pack(line, "こんにちは、準備できてるよ。", _sit_act("daily", "default_preset", ["neutral", "daily"]), "neutral")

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
        act = self._resolve_action(obj.get("action"))
        mood = str(obj.get("mood", "neutral")).strip().lower()
        if mood not in ("neutral", "shy", "angry", "sad"):
            mood = "neutral"
        mem_save = str(obj.get("memory_to_save") or "").strip()
        if len(mem_save) > 100 or _is_question_like(mem_save):
            mem_save = ""

        raw_beats = obj.get("beats") if isinstance(obj.get("beats"), list) else []
        beats: list[dict] = []
        valid_tones = {"neutral", "happy", "soft", "angry", "flustered", "cry"}
        for b in raw_beats[:4]:
            if not isinstance(b, dict):
                continue
            btxt = STAGE_DIR_RE.sub("", str(b.get("text") or b.get("segment") or "")).strip()
            if not btxt:
                continue
            bact = self._resolve_action(b.get("action") or act)
            btone = str(b.get("tone") or "neutral").strip().lower()
            if btone not in valid_tones:
                btone = "neutral"
            beats.append({"text": btxt, "action": bact, "tone": btone})
        if not beats:
            beats = [{"text": reply, "action": act, "tone": "neutral"}]
        elif not obj.get("action") and beats:
            act = beats[0]["action"]
        emotion_intent = str(obj.get("emotion_intent") or "").strip()[:60]
        return {"reply": reply, "reply_ja": reply_ja, "action": act, "mood": mood, "emotion_intent": emotion_intent, "beats": beats, "memory_to_save": mem_save}

    def _get_reaction_speed(self) -> dict:
        ep = self.profile.get("expression_profile") if isinstance(self.profile.get("expression_profile"), dict) else {}
        rs = ep.get("reaction_speed") if isinstance(ep.get("reaction_speed"), dict) else {}
        if not rs and isinstance(self.expr_rig, dict) and isinstance(self.expr_rig.get("reaction_speed"), dict):
            rs = self.expr_rig["reaction_speed"]
        return rs if isinstance(rs, dict) else {}

    def _build_timed_choreography(self, parsed: dict, audio_duration_s: float) -> dict:
        presets = (self.expr_rig or {}).get("presets") or {}
        rs_cfg = self._get_reaction_speed()
        act = self._resolve_action(parsed.get("action"))
        mood = str(parsed.get("mood") or "neutral")
        reply = str(parsed.get("reply") or "")
        raw_beats = list(parsed.get("beats") or [{"text": reply, "action": act, "tone": "neutral"}])
        audio_synced = bool(audio_duration_s > 0.25)
        total_speech_s = float(audio_duration_s) if audio_synced else max(1.5, min(7.0, len(reply) * 0.16))

        weights = [max(2.0, float(len(re.sub(r"\s+", "", str(b.get("text", "")))))) for b in raw_beats]
        w_sum = sum(weights) or 1.0
        timed_beats: list[dict] = []
        cursor = 0.0
        for idx, (b, w) in enumerate(zip(raw_beats, weights)):
            bact = self._resolve_action(b.get("action") or act)
            pinfo = presets.get(bact) if isinstance(presets.get(bact), dict) else {}
            pmot = pinfo.get("motion") if isinstance(pinfo.get("motion"), dict) else {}
            pvs = pinfo.get("voice_style") if isinstance(pinfo.get("voice_style"), dict) else {}
            ptr = pinfo.get("transition") if isinstance(pinfo.get("transition"), dict) else {}
            dur = (total_speech_s - cursor) if idx == len(raw_beats) - 1 else max(0.45, total_speech_s * (w / w_sum))
            dur = max(0.35, round(dur, 3))
            start_s = round(cursor, 3)
            end_s = round(min(total_speech_s, cursor + dur), 3) if idx < len(raw_beats) - 1 else round(total_speech_s, 3)
            beat_obj = {
                "index": idx,
                "text": str(b.get("text", "")),
                "expression": bact,
                "tone": str(b.get("tone") or pvs.get("speechTone") or "neutral"),
                "start_s": start_s,
                "end_s": end_s,
                "duration_s": round(max(0.35, end_s - start_s), 3),
                "start_ratio": round(start_s / max(0.1, total_speech_s), 4),
                "end_ratio": round(end_s / max(0.1, total_speech_s), 4),
                "impulse_rot": float(pmot.get("impulse_rot", 0.12 if mood == "shy" else (-0.08 if idx == 0 else 0.0))),
                "impulse_bounce": float(pmot.get("impulse_bounce", 45.0 if idx == 0 else 20.0)),
                "particles": pmot.get("particles") if "particles" in pmot else ("headrub" if idx == 0 and mood in ("shy",) else None),
            }
            if ptr:
                beat_obj["transition"] = dict(ptr)
            timed_beats.append(beat_obj)
            cursor = end_s

        first = timed_beats[0]
        last_preset = presets.get(timed_beats[-1]["expression"]) if isinstance(presets.get(timed_beats[-1]["expression"]), dict) else {}
        last_tr = last_preset.get("transition") if isinstance(last_preset.get("transition"), dict) else {}
        if "return_to_base_delay_s" in rs_cfg or "hold_s" in last_tr:
            try:
                tail_hold = float(last_tr["hold_s"]) if "hold_s" in last_tr else float(rs_cfg["return_to_base_delay_s"])
            except (TypeError, ValueError):
                tail_hold = 1.2
            tail_hold = max(0.3, min(12.0, tail_hold))
            total_duration_s = round(max(2.0, total_speech_s + tail_hold), 3)
        else:
            # Legacy V2.5 baseline hold duration when no reaction_speed or transition is configured
            total_duration_s = round(max(4.5, total_speech_s + 1.0), 3)

        out = {
            "expression": first["expression"],
            "duration_s": total_duration_s,
            "speech_duration_s": round(total_speech_s, 3),
            "audio_synced": audio_synced,
            "particles": first["particles"],
            "impulse_rot": first["impulse_rot"],
            "impulse_bounce": first["impulse_bounce"],
            "beats": timed_beats,
        }
        if parsed.get("emotion_intent"):
            out["emotion_intent"] = str(parsed["emotion_intent"])
        if rs_cfg:
            out["reaction_speed"] = dict(rs_cfg)
        return out

    def _synth_edge_tts(self, text: str, *, rate_delta: str = "+0%", pitch_delta: str = "+0Hz") -> tuple[str, float]:
        if edge_tts is None or not text.strip():
            return "", 0.0
        try:
            from voice_matcher import combine_pitch, combine_rate, get_audio_duration_s
            eff_rate = combine_rate(self.tts_rate, rate_delta)
            eff_pitch = combine_pitch(self.tts_pitch, pitch_delta)
        except Exception:
            eff_rate, eff_pitch = self.tts_rate, self.tts_pitch
            get_audio_duration_s = lambda _p: 0.0  # type: ignore
        TMP_TTS_DIR.mkdir(parents=True, exist_ok=True)
        out = TMP_TTS_DIR / f"tts_{int(time.time() * 1000)}.mp3"
        try:
            async def _run():
                comm = edge_tts.Communicate(text, voice=self.tts_voice, rate=eff_rate, pitch=eff_pitch)
                await asyncio.wait_for(comm.save(str(out)), timeout=20.0)
            asyncio.run(_run())
            if out.is_file() and out.stat().st_size > 200:
                return str(out), float(get_audio_duration_s(out))
        except Exception:
            pass
        return "", 0.0

    def _synth_voicevox(self, text_ja: str) -> tuple[str, float]:
        if not text_ja.strip():
            return "", 0.0
        try:
            from voice_matcher import get_audio_duration_s
        except Exception:
            get_audio_duration_s = lambda _p: 0.0  # type: ignore
        TMP_TTS_DIR.mkdir(parents=True, exist_ok=True)
        out = TMP_TTS_DIR / f"vv_{int(time.time() * 1000)}.wav"
        try:
            q = urllib.parse.urlencode({"text": text_ja, "speaker": self.voicevox_speaker_id})
            req1 = urllib.request.Request(f"{self.voicevox_url}/audio_query?{q}", method="POST")
            with _LOOPBACK_OPENER.open(req1, timeout=6.0) as r1:
                aq = json.loads(r1.read().decode("utf-8"))
            aq["speedScale"] = self.voicevox_speed
            aq["pitchScale"] = self.voicevox_pitch
            aq["intonationScale"] = self.voicevox_intonation
            req2 = urllib.request.Request(
                f"{self.voicevox_url}/synthesis?speaker={self.voicevox_speaker_id}",
                data=json.dumps(aq, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _LOOPBACK_OPENER.open(req2, timeout=10.0) as r2:
                wav = r2.read()
            if len(wav) > 200:
                out.write_bytes(wav)
                return str(out), float(get_audio_duration_s(out))
        except Exception:
            pass
        return "", 0.0

    def _synthesize(self, reply_zh: str, reply_ja: str, *, rate_delta: str = "+0%", pitch_delta: str = "+0Hz") -> tuple[str, str, float]:
        if self.voice_mode == "mute" or (self.mock and not self.allow_mock_tts):
            return "", "", 0.0
        if self.voice_mode == "ja_voicevox":
            wav, dur = self._synth_voicevox(reply_ja or reply_zh)
            if wav:
                return wav, "voicevox", dur
        mp3, dur = self._synth_edge_tts(reply_zh, rate_delta=rate_delta, pitch_delta=pitch_delta)
        if mp3:
            return mp3, "edge_tts", dur
        return "", "", 0.0

    def build_messages(self, user_msg: str, memory_context: str = "") -> list[dict[str, str]]:
        """Assemble the outbound LLM messages with per-turn injected cross-session memory context."""
        sys_text = self.system_prompt
        if memory_context and memory_context.strip():
            sys_text = f"{sys_text.rstrip()}\n\n{memory_context.strip()}\n"
        with self._lock:
            return [{"role": "system", "content": sys_text}] + list(self._history[-16:]) + [{"role": "user", "content": user_msg}]

    def chat(
        self,
        user_msg: str,
        skip_tts: bool = False,
        *,
        memory_context: str = "",
        recalled_memories: list[dict] | None = None,
        user_profile: dict | None = None,
    ) -> dict:
        messages = self.build_messages(user_msg, memory_context=memory_context)
        if self.mock:
            parsed = self._mock_reply(user_msg, recalled_memories=recalled_memories, user_profile=user_profile)
        else:
            try:
                raw = self._call_llm(messages)
                parsed = self._parse_json(raw)
            except Exception:
                parsed = self._mock_reply(user_msg, recalled_memories=recalled_memories, user_profile=user_profile)
        with self._lock:
            self.current_mood = parsed["mood"]
            self._history.append({"role": "user", "content": user_msg})
            self._history.append({"role": "assistant", "content": json.dumps(parsed, ensure_ascii=False)})
            self._history = self._history[-20:]
        presets = (self.expr_rig or {}).get("presets") or {}
        pvs = (presets.get(parsed["action"]) or {}).get("voice_style") if isinstance(presets.get(parsed["action"]), dict) else {}
        r_delta = str((pvs or {}).get("rate_delta") or "+0%")
        p_delta = str((pvs or {}).get("pitch_delta") or "+0Hz")
        ap, eng, dur_s = ("", "", 0.0) if skip_tts else self._synthesize(parsed["reply"], parsed["reply_ja"], rate_delta=r_delta, pitch_delta=p_delta)
        choreo = self._build_timed_choreography(parsed, dur_s)
        return {
            **parsed,
            "audio_path": ap,
            "audio_duration_s": dur_s,
            "tts_engine": eng,
            "voice_mode": self.voice_mode,
            "selected_voice_id": self.selected_voice_id,
            "provider": self.provider,
            "choreography": choreo,
        }


class CharacterPool:
    def __init__(
        self,
        mock: bool = False,
        default_voice_mode: str | None = None,
        allow_mock_tts: bool = False,
        chars_dir: Path | None = None,
        data_dir: Path | None = None,
        work_dir: Path | None = None,
    ):
        self.mock = mock
        self.voice_mode = default_voice_mode
        self.allow_mock_tts = allow_mock_tts
        self.chars_dir = Path(chars_dir) if chars_dir is not None else CHARS_DIR
        self.data_dir = Path(data_dir) if data_dir is not None else DATA_DIR
        self.work_dir = Path(work_dir) if work_dir is not None else (REPO_ROOT / "work")
        self._lock = threading.RLock()
        self._brains: dict[str, StandaloneCharacterBrain] = {}
        self._memories: dict[str, CharacterMemory] = {}
        self._profiles: dict[str, dict] = {}
        self._expr_rigs: dict[str, dict] = {}
        self._profile_meta: dict[str, dict] = {}

    def list_characters(self) -> list[dict]:
        out = []
        if not self.chars_dir.is_dir():
            return out
        for d in sorted(self.chars_dir.iterdir()):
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

    def _load_character_unlocked(self, cid: str) -> None:
        cdir = self.chars_dir / cid
        prof_p = cdir / "character_profile.json"
        voice_p = cdir / "voice_config.json"
        expr_p = cdir / "expressions_rig.json"
        prof_exists = prof_p.is_file()
        prof = json.loads(prof_p.read_text(encoding="utf-8")) if prof_exists else {"display_name": {"zh": cid, "en": cid}}
        vcfg = json.loads(voice_p.read_text(encoding="utf-8")) if voice_p.is_file() else {}
        erig = json.loads(expr_p.read_text(encoding="utf-8")) if expr_p.is_file() else {}
        status = classify_profile_status(prof, file_exists=prof_exists)
        pending_p = self.work_dir / cid / "stage0_kit" / "character_profile.json"
        pending = pending_p.is_file() and status in ("missing", "template")
        if pending:
            print(
                f"[demon_workflow_runtime] WARN: character '{cid}' is using a {status} profile while "
                f"'{pending_p}' exists. Run: python tools/demon_workflow.py install-profile --char {cid}",
                flush=True,
            )
        self._profiles[cid] = prof
        self._expr_rigs[cid] = erig
        self._profile_meta[cid] = {
            "profile_status": status,
            "pending_stage0_profile": pending,
            "pending_stage0_profile_path": str(pending_p) if pending else "",
        }
        brain = StandaloneCharacterBrain(
            cid,
            prof,
            vcfg,
            erig,
            mock=self.mock,
            voice_mode=self.voice_mode,
            allow_mock_tts=self.allow_mock_tts,
        )
        brain.profile_status = status
        self._brains[cid] = brain
        if cid not in self._memories:
            self._memories[cid] = CharacterMemory(self.data_dir / f"memory_{cid}.json")

    def get(self, char_id: str) -> tuple[StandaloneCharacterBrain, CharacterMemory, dict, dict]:
        cid = (char_id or "").strip().lower()
        chars = self.list_characters()
        valid_ids = [c["id"] for c in chars]
        if cid not in valid_ids:
            cid = valid_ids[0] if valid_ids else "aria"
        with self._lock:
            if cid not in self._brains:
                self._load_character_unlocked(cid)
            return self._brains[cid], self._memories[cid], self._profiles[cid], self._expr_rigs[cid]

    def reload(self, char_id: str) -> dict:
        cid = (char_id or "").strip().lower()
        chars = self.list_characters()
        valid_ids = [c["id"] for c in chars]
        if cid not in valid_ids:
            cid = valid_ids[0] if valid_ids else "aria"
        with self._lock:
            self._load_character_unlocked(cid)
            return {"status": "ok", "character_id": cid, **self._profile_meta.get(cid, {})}

    def profile_meta(self, char_id: str) -> dict:
        with self._lock:
            return dict(self._profile_meta.get(char_id, {"profile_status": "missing", "pending_stage0_profile": False}))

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
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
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
                h.update(pool.profile_meta(brain.char_id))
                self._json(200, h)
                return

            if path == "/api/brain/memories":
                brain, mem, _, _ = pool.get(char_id)
                q = (qs.get("q", [""])[0] or "").strip()
                snap = mem.snapshot()
                recalled = mem.recall(q, limit=10) if q else snap["memories"]
                self._json(200, {
                    "status": "ok",
                    "character_id": brain.char_id,
                    "memory_count": snap["memory_count"],
                    "user_profile": snap["user_profile"],
                    "memories": snap["memories"],
                    "recalled": recalled,
                })
                return

            if path == "/api/brain/voices":
                brain, _, prof, _ = pool.get(char_id)
                try:
                    from voice_matcher import discover_installed_voices, match_voices_for_profile
                    allow_net = (not brain.mock) or brain.allow_mock_tts
                    disc = discover_installed_voices(allow_network=allow_net, voicevox_url=brain.voicevox_url, probe_voicevox=allow_net)
                    matched = match_voices_for_profile(prof, disc, top_k=6)
                    cands = brain.voice_candidates if brain.voice_candidates else matched["candidates"]
                    self._json(200, {
                        "status": "ok",
                        "character_id": brain.char_id,
                        "cloning_allowed": False,
                        "selected_voice_id": brain.selected_voice_id,
                        "voice_mode": brain.voice_mode,
                        "engines": disc["engines"],
                        "candidates": cands,
                        "discovered_candidates": matched["candidates"],
                    })
                except Exception as e:
                    self._json(200, {
                        "status": "ok",
                        "character_id": brain.char_id,
                        "cloning_allowed": False,
                        "selected_voice_id": brain.selected_voice_id,
                        "voice_mode": brain.voice_mode,
                        "candidates": brain.voice_candidates,
                        "error": str(e),
                    })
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

            if path == "/api/brain/reload":
                res = pool.reload(char_id)
                self._json(200, res)
                return

            if path == "/api/brain/memories":
                brain, mem, _, _ = pool.get(char_id)
                content = str(req.get("content", "")).strip()
                category = req.get("category")
                importance = int(req.get("importance", 4))
                entry = mem.add_memory(content, category=str(category) if category else None, importance=importance, source_text=content)
                if not entry:
                    self._json(400, {"error": "invalid_memory_content"})
                    return
                self._json(200, {"status": "ok", "character_id": brain.char_id, "entry": entry, "memory": mem.snapshot()})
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

            if path == "/api/brain/voice_select":
                brain, _, prof, _ = pool.get(char_id)
                vid = str(req.get("voice_id") or "").strip()
                persist = bool(req.get("persist", False))
                if not vid:
                    self._json(400, {"error": "missing_voice_id"})
                    return
                try:
                    from voice_matcher import build_voice_config, discover_installed_voices, install_voice_config, match_voices_for_profile
                    allow_net = (not brain.mock) or brain.allow_mock_tts
                    cand = next((c for c in brain.voice_candidates if c.get("id") == vid), None)
                    matched = None
                    if cand is None:
                        disc = discover_installed_voices(allow_network=False, voicevox_url=brain.voicevox_url, probe_voicevox=allow_net)
                        matched = match_voices_for_profile(prof, disc, top_k=12)
                        cand = next((c for c in matched["candidates"] if c.get("id") == vid or c.get("voice") == vid), None)
                    if cand is None:
                        self._json(404, {"error": "voice_candidate_not_found"})
                        return
                    with brain._lock:
                        brain._apply_voice_candidate(cand)
                    saved_to = ""
                    if persist:
                        if matched is None:
                            matched = {"candidates": brain.voice_candidates or [cand], "recommended": cand}
                        vcfg = build_voice_config(brain.char_id, prof, matched, selected_id=cand["id"], voicevox_url=brain.voicevox_url)
                        inst = install_voice_config(vcfg, brain.char_id, runtime_chars_dir=pool.chars_dir)
                        saved_to = inst.get("target", "")
                    self._json(200, {
                        "status": "ok",
                        "character_id": brain.char_id,
                        "selected_voice_id": brain.selected_voice_id,
                        "voice_mode": brain.voice_mode,
                        "tts_voice": brain.tts_voice,
                        "tts_rate": brain.tts_rate,
                        "tts_pitch": brain.tts_pitch,
                        "persisted_to": saved_to,
                    })
                except Exception as e:
                    self._json(400, {"error": str(e)})
                return

            if path == "/api/brain/voice_audition":
                brain, _, prof, _ = pool.get(char_id)
                vid = str(req.get("voice_id") or brain.selected_voice_id).strip()
                text = str(req.get("text") or "").strip()
                if brain.mock and not brain.allow_mock_tts:
                    self._json(200, {"status": "skipped_mock_offline", "audio_url": "", "duration_s": 0.0, "voice_id": vid})
                    return
                try:
                    from voice_matcher import DEFAULT_AUDITION_TEXT_ZH, discover_installed_voices, match_voices_for_profile, synthesize_candidate_file
                    cand = next((c for c in brain.voice_candidates if c.get("id") == vid), None)
                    if cand is None:
                        disc = discover_installed_voices(allow_network=False, voicevox_url=brain.voicevox_url, probe_voicevox=True)
                        matched = match_voices_for_profile(prof, disc, top_k=12)
                        cand = next((c for c in matched["candidates"] if c.get("id") == vid or c.get("voice") == vid), None)
                    if cand is None:
                        self._json(404, {"error": "voice_candidate_not_found"})
                        return
                    ext = ".wav" if cand.get("engine") == "ja_voicevox" else ".mp3"
                    TMP_TTS_DIR.mkdir(parents=True, exist_ok=True)
                    out_p = TMP_TTS_DIR / f"aud_{int(time.time() * 1000)}{ext}"
                    sres = synthesize_candidate_file(
                        cand, out_p,
                        text_zh=text or DEFAULT_AUDITION_TEXT_ZH,
                        voicevox_url=brain.voicevox_url,
                        allow_network=True,
                    )
                    aurl = f"/api/brain/audio/{out_p.name}" if sres.get("status") == "ok" else ""
                    self._json(200, {**sres, "voice_id": cand["id"], "audio_url": aurl})
                except Exception as e:
                    self._json(500, {"error": str(e)})
                return

            if path in ("/api/brain/chat", "/api/brain/interact"):
                brain, mem, prof, _ = pool.get(char_id)
                skip_tts = bool(req.get("skip_tts", False))
                name_zh = prof.get("display_name", {}).get("zh", brain.char_id)
                snap = mem.snapshot()
                hour = datetime.datetime.now().hour
                time_hint = "深夜" if (hour >= 23 or hour < 5) else ("清晨" if hour < 9 else ("傍晚" if hour >= 18 else "白天"))

                user_msg = ""
                if path == "/api/brain/chat":
                    user_msg = str(req.get("message", "")).strip()
                    mem.record_note(user_msg)
                    snap = mem.snapshot()
                    prompt_msg = f"[当前{time_hint}，羁绊{snap['bond']}/100] {user_msg}"
                    recall_query = user_msg
                else:
                    kind = str(req.get("kind", "greet")).strip().lower()
                    count = max(1, int(req.get("count", 1)))
                    next_bond = min(100, int(snap["bond"]) + (1 if "head" in kind else 0))
                    ctx = f"当前{time_hint}，第{snap['visits']}天相见，羁绊{next_bond}/100"
                    if kind in ("headpat", "headrub"):
                        prompt_msg = f"[互动事件: 伙伴轻柔地摸了摸你（{name_zh}）的头（{ctx}）。请严格以{name_zh}的性格决定专属表情与新鲜台词。]"
                    elif kind == "poke":
                        prompt_msg = f"[互动事件: 伙伴戳了你一下（第{count}次，{ctx}）。请严格以{name_zh}的性格给出自然反应。]"
                    else:
                        prompt_msg = f"[互动事件: 伙伴想听你（{name_zh}）即兴说句话（{ctx}）。]"
                    recall_query = kind

                mem_ctx, recalled = mem.build_memory_context(recall_query, limit=6)
                res = brain.chat(
                    prompt_msg,
                    skip_tts=skip_tts,
                    memory_context=mem_ctx,
                    recalled_memories=recalled,
                    user_profile=snap.get("user_profile"),
                )
                if path == "/api/brain/chat":
                    if res.get("memory_to_save"):
                        mem.add_memory(str(res["memory_to_save"]), importance=4, source_text=user_msg)
                    mem.record_turn(user_msg, str(res.get("reply", "")))
                    mem_after = mem.add_bond(2, "chat")
                else:
                    kind = str(req.get("kind", "greet")).strip().lower()
                    mem_after = mem.add_bond(1 if "head" in kind else 0, "headpat" if "head" in kind else "")

                choreo = res.get("choreography") or brain._build_timed_choreography(res, float(res.get("audio_duration_s") or 0.0))
                audio_url = ""
                ap = str(res.get("audio_path", "") or "").strip()
                if ap and Path(ap).is_file():
                    audio_url = f"/api/brain/audio/{Path(ap).name}"
                self._json(200, {
                    **res,
                    "character_id": brain.char_id,
                    "audio_url": audio_url,
                    "choreography": choreo,
                    "memory": mem_after,
                    "recalled_memories": recalled,
                })
                return

            self._json(404, {"error": "not_found"})

        def do_DELETE(self):
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            char_id = (qs.get("char", [""])[0] or "").strip().lower()

            if path.startswith("/api/brain/memories/"):
                mem_id = unquote(path[len("/api/brain/memories/"):]).strip("/")
                brain, mem, _, _ = pool.get(char_id)
                deleted = mem.delete_memory(mem_id)
                if not deleted:
                    self._json(404, {"error": "memory_not_found"})
                    return
                self._json(200, {"status": "ok", "character_id": brain.char_id, "deleted_id": mem_id, "memory": mem.snapshot()})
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
