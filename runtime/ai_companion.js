/**
 * DEMON-Workflow V2 · Multi-Character AI Companion Client (DeepSeek + VOICEVOX + Edge-TTS + Anti-Echo Mic Voice)
 */

export class CompanionAIClient {
  constructor(callbacks) {
    this.cb = callbacks;
    this.characterId = "";
    this.online = false;
    this.provider = "offline";
    this.model = "local";
    this.voiceMode = "edge_tts";
    this.ttsEnabled = true;
    this.busy = false;
    this.abortCtrl = null;

    this.voiceActive = false;
    this.bargeInMode = "safe";
    this.recognition = null;
    this.vadCtx = null;
    this.vadStream = null;
    this.vadAnalyser = null;
    this.vadFreq = null;
    this.vadRaf = 0;
    this.wasSpeaking = false;
    this.speakEndTs = 0;
    this.pausedForTts = false;
    this.resumeTimer = null;
    this.lastReply = "";
  }

  setCharacter(charId) {
    this.interrupt();
    this.characterId = charId;
    return this.checkHealth();
  }

  _isLikelyEcho(transcript, reply) {
    const clean = (s) => String(s || "").replace(/[\s，。！？、,.!?…~\-—·]/g, "").toLowerCase();
    const t = clean(transcript);
    const r = clean(reply);
    if (!t) return true;
    if (!r || t.length < 2) return false;
    if (r.includes(t)) return true;
    let hits = 0;
    for (const ch of t) if (r.includes(ch)) hits++;
    return hits / t.length >= 0.58;
  }

  async checkHealth() {
    try {
      const resp = await fetch(`/api/brain/health?char=${encodeURIComponent(this.characterId)}&v=${Date.now()}`, { cache: "no-store" });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      this.online = true;
      this.provider = data.provider || "deepseek";
      this.model = data.model || "";
      this.voiceMode = data.voice_mode || "edge_tts";
      this.cb.onStatus?.({
        online: true,
        provider: this.provider,
        model: this.model,
        mock: Boolean(data.mock),
        voiceMode: this.voiceMode,
        selectedVoiceId: data.selected_voice_id || "",
        voicevoxOnline: Boolean(data.voicevox_online),
        creationMode: data.creation_mode || "legacy",
        idleConfig: data.idle_config || null,
        reactionSpeed: data.reaction_speed || null,
      });
      if (data.memory) this.cb.onMemory?.(data.memory);
      return data;
    } catch {
      this.online = false;
      this.cb.onStatus?.({ online: false, provider: "offline", model: "local", mock: true, voiceMode: "edge_tts" });
      return null;
    }
  }

  async setVoiceMode(mode) {
    this.voiceMode = mode;
    this.ttsEnabled = mode !== "mute";
    if (!this.online) return { status: "offline", voice_mode: mode };
    const resp = await fetch("/api/brain/voice_mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode, character_id: this.characterId }),
    });
    return resp.ok ? await resp.json() : { status: "error" };
  }

  async listVoices() {
    if (!this.online) return null;
    try {
      const resp = await fetch(`/api/brain/voices?char=${encodeURIComponent(this.characterId)}&v=${Date.now()}`, { cache: "no-store" });
      return resp.ok ? await resp.json() : null;
    } catch {
      return null;
    }
  }

  async selectVoice(voiceId, { persist = true } = {}) {
    if (!this.online || !voiceId) return null;
    try {
      const resp = await fetch("/api/brain/voice_select", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ character_id: this.characterId, voice_id: voiceId, persist }),
      });
      const data = resp.ok ? await resp.json() : null;
      if (data?.voice_mode) {
        this.voiceMode = data.voice_mode;
        this.ttsEnabled = data.voice_mode !== "mute";
      }
      return data;
    } catch {
      return null;
    }
  }

  async auditionVoice(voiceId, text = "") {
    if (!this.online) return null;
    try {
      const resp = await fetch("/api/brain/voice_audition", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ character_id: this.characterId, voice_id: voiceId, text }),
      });
      return resp.ok ? await resp.json() : null;
    } catch {
      return null;
    }
  }

  async resetMemory() {
    if (!this.online) return null;
    try {
      const resp = await fetch("/api/brain/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ character_id: this.characterId }),
      });
      return resp.ok ? await resp.json() : null;
    } catch {
      return null;
    }
  }

  interrupt() {
    if (this.abortCtrl) {
      try { this.abortCtrl.abort(); } catch {}
      this.abortCtrl = null;
    }
    this.busy = false;
    this.cb.onBargeIn?.();
  }

  async sendMessage(text) {
    const msg = String(text || "").trim();
    if (!msg) return null;
    this.interrupt();
    this.busy = true;
    this.abortCtrl = new AbortController();
    this.cb.onThinking?.(true);
    try {
      const resp = await fetch("/api/brain/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ character_id: this.characterId, message: msg, skip_tts: !this.ttsEnabled }),
        signal: this.abortCtrl.signal,
      });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      this.busy = false;
      this.cb.onThinking?.(false);
      if (data.memory) this.cb.onMemory?.(data.memory);
      this.cb.onReply?.(data, msg);
      return data;
    } catch (err) {
      this.busy = false;
      this.cb.onThinking?.(false);
      if (err.name === "AbortError") return null;
      const fb = {
        reply: "……好像暂时连不上大脑服务了，先检查本地 runtime/server.py 是否在运行吧。",
        audio_url: "",
        choreography: { expression: null, duration_s: 4.0 },
      };
      this.cb.onReply?.(fb, msg);
      return fb;
    }
  }

  async sendInteraction(kind, { count = 1, label = "" } = {}) {
    this.interrupt();
    this.busy = true;
    this.abortCtrl = new AbortController();
    this.cb.onThinking?.(true);
    try {
      const resp = await fetch("/api/brain/interact", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ character_id: this.characterId, kind, count, skip_tts: !this.ttsEnabled }),
        signal: this.abortCtrl.signal,
      });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      this.busy = false;
      this.cb.onThinking?.(false);
      if (data.memory) this.cb.onMemory?.(data.memory);
      this.cb.onReply?.(data, label || kind);
      return data;
    } catch (err) {
      this.busy = false;
      this.cb.onThinking?.(false);
      if (err.name === "AbortError") return null;
      return null;
    }
  }

  async startVoiceWithBargeIn(getPlaybackStateFn) {
    if (this.voiceActive) {
      this.stopVoice();
      return false;
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) throw new Error("请使用 Chrome / Edge 浏览器开启语音输入。");

    const rec = new SR();
    rec.lang = "zh-CN";
    rec.continuous = true;
    rec.interimResults = true;

    rec.onresult = (evt) => {
      const now = performance.now();
      const pb = getPlaybackStateFn?.() || { speaking: false, replyText: this.lastReply };
      if (pb.replyText) this.lastReply = pb.replyText;
      if (this.busy || pb.speaking || this.pausedForTts || now - this.speakEndTs < 520) return;

      let interim = "";
      let finalTxt = "";
      for (let i = evt.resultIndex; i < evt.results.length; i++) {
        if (evt.results[i].isFinal) finalTxt += evt.results[i][0].transcript;
        else interim += evt.results[i][0].transcript;
      }
      if (interim) this.cb.onListening?.(true, interim, false);
      const cleanFinal = finalTxt.replace(/[\s，。！？、,.!?…]/g, "");
      if (cleanFinal.length >= 1) {
        if (now - this.speakEndTs < 1100 && this._isLikelyEcho(cleanFinal, this.lastReply)) {
          this.cb.onListening?.(true, "", false);
          return;
        }
        this.cb.onListening?.(true, "", false);
        this.sendMessage(finalTxt.trim());
      }
    };
    rec.onerror = () => {};
    rec.onend = () => {
      if (this.voiceActive && !this.pausedForTts) {
        setTimeout(() => {
          if (this.voiceActive && !this.pausedForTts) {
            try { rec.start(); } catch {}
          }
        }, 120);
      }
    };

    this.recognition = rec;
    this.voiceActive = true;
    this.pausedForTts = false;
    this.wasSpeaking = false;

    const poll = () => {
      if (!this.voiceActive) return;
      const pb = getPlaybackStateFn?.() || { speaking: false };
      const shield = pb.speaking || this.busy;
      if (shield && !this.wasSpeaking) {
        this.wasSpeaking = true;
        this.pausedForTts = true;
        clearTimeout(this.resumeTimer);
        try { this.recognition?.abort(); } catch {}
        this.cb.onListening?.(true, "", true);
      } else if (!shield && this.wasSpeaking) {
        this.wasSpeaking = false;
        this.speakEndTs = performance.now();
        clearTimeout(this.resumeTimer);
        this.resumeTimer = setTimeout(() => {
          if (!this.voiceActive) return;
          const cur = getPlaybackStateFn?.() || { speaking: false };
          if (cur.speaking || this.busy) return;
          this.pausedForTts = false;
          try { this.recognition?.start(); } catch {}
          this.cb.onListening?.(true, "", false);
        }, 520);
      }
      this.vadRaf = requestAnimationFrame(poll);
    };

    rec.start();
    this.cb.onListening?.(true, "", false);
    this.vadRaf = requestAnimationFrame(poll);
    return true;
  }

  stopVoice() {
    this.voiceActive = false;
    this.pausedForTts = false;
    clearTimeout(this.resumeTimer);
    if (this.vadRaf) cancelAnimationFrame(this.vadRaf);
    try { this.recognition?.abort(); } catch {}
    this.recognition = null;
    this.cb.onListening?.(false, "", false);
  }
}
