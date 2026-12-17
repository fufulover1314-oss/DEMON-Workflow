/**
 * DEMON-Workflow V2 · Universal Character-Agnostic WebGL2 2.5D Companion Engine
 * Strictly implements ARCHITECTURAL_BASELINE_PROTOCOL:
 * - WebGL2 Deformable ArtMeshes + Unified Kinematic Hierarchy (evalBodyTransform -> evalHeadTransform)
 * - Single offscreen faceCanvas -> faceMesh (ZERO facial detachment!)
 * - 12-slice parabolic curved eyebrows + skin-curtain blink + calligraphy closed-eye crossfade
 * - 8 transparent mouth visemes driven by 60 FPS 3-band FFT formant lip-sync
 * - 20-parameter continuous Micro-Expression Mixer across all 16 presets (E01-E16)
 * - Tactile head-rub, poke, idle micro-life, WebGL2 Sobel rim-light & GPU particles
 * - Multi-character live switching (Aria or any compiled V2.5 character pack) + DeepSeek + VOICEVOX + Mic!
 */

import { WebGL2MeshRenderer } from "./webgl_mesh.js";
import { CompanionAIClient } from "./ai_companion.js";

class Spring {
  constructor(stiffness = 90, damping = 12, initial = 0) {
    this.value = initial;
    this.velocity = 0;
    this.target = initial;
    this.stiffness = stiffness;
    this.damping = damping;
  }
  step(dt) {
    const force = (this.target - this.value) * this.stiffness;
    const damp = this.velocity * this.damping;
    this.velocity += (force - damp) * dt;
    this.value += this.velocity * dt;
    return this.value;
  }
  impulse(v) {
    this.velocity += v;
  }
}

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const smoothstep = (e0, e1, x) => {
  const t = clamp((x - e0) / (e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
};
const lerp = (a, b, t) => a + (b - a) * t;

const LIGHT_PRESETS = {
  moonlight: { label: "冷月星辉", lightPos: [280, 220], rimColor: [0.76, 0.88, 1.0], counterRimColor: [1.0, 0.84, 0.48], ambientTint: [0.96, 0.98, 1.04] },
  gothic:    { label: "哥特绯红", lightPos: [980, 240], rimColor: [1.0, 0.30, 0.58], counterRimColor: [0.36, 0.96, 0.72], ambientTint: [1.0, 0.99, 1.01] },
  sunset:    { label: "黄昏暖金", lightPos: [1080, 380], rimColor: [1.0, 0.68, 0.34], counterRimColor: [0.95, 0.36, 0.56], ambientTint: [1.03, 0.99, 0.95] },
  daylight:  { label: "清透日间", lightPos: [940, 140], rimColor: [0.76, 0.96, 0.92], counterRimColor: [0.85, 0.78, 1.0], ambientTint: [1.01, 1.01, 1.01] },
  cursor:    { label: "鼠标追光", lightPos: [640, 420], rimColor: [0.82, 0.90, 1.0], counterRimColor: [1.0, 0.80, 0.50], ambientTint: [1.0, 1.0, 1.0] },
};

// Default fallback 16 Micro-Expression Presets (E01-E16) used when a character pack has no custom expressions_rig.json
const DEFAULT_EXPRESSION_PRESETS = {
  e01: { code: "E01", label: "淡然平静", speechTone: "neutral", mouth: "mouth_closed", browLY: 0, browRY: 0, browLRot: 0.02, browRRot: -0.02, browLCurve: -0.4, browRCurve: -0.4, eyeSquint: 0.0, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 1.0, eyeSparkle: 0.22, blush: 0.05, blushLines: 0.0, tears: 0.0, sweat: 0.0, gazeAvertX: 0, gazeAvertY: 0, headTilt: 0, headPitch: 0 },
  e02: { code: "E02", label: "得意微笑", speechTone: "happy", mouth: "mouth_smile", browLY: -4.2, browRY: 1.4, browLRot: -0.06, browRRot: -0.04, browLCurve: 3.6, browRCurve: 0.6, eyeSquint: 0.14, happyEye: 0.14, closedHappy: 0.0, closedCalm: 0.0, irisScale: 1.02, eyeSparkle: 0.72, blush: 0.20, blushLines: 0.0, tears: 0.0, sweat: 0.0, gazeAvertX: 0, gazeAvertY: 0, headTilt: 0.036, headPitch: -0.12 },
  e03: { code: "E03", label: "开心大笑", speechTone: "happy", mouth: "mouth_open_happy", browLY: -6.2, browRY: -6.2, browLRot: -0.07, browRRot: 0.07, browLCurve: 4.8, browRCurve: 4.8, eyeSquint: 0.08, happyEye: 0.24, closedHappy: 0.0, closedCalm: 0.0, irisScale: 1.05, eyeSparkle: 0.92, blush: 0.36, blushLines: 0.0, tears: 0.0, sweat: 0.0, gazeAvertX: 0, gazeAvertY: -0.4, headTilt: 0.044, headPitch: -0.10 },
  e04: { code: "E04", label: "眯眼欢笑", speechTone: "happy", mouth: "mouth_open_happy", browLY: -7.0, browRY: -7.0, browLRot: -0.10, browRRot: 0.10, browLCurve: 5.2, browRCurve: 5.2, eyeSquint: 0.0, happyEye: 0.0, closedHappy: 1.0, closedCalm: 0.0, irisScale: 1.0, eyeSparkle: 0.0, blush: 0.46, blushLines: 0.0, tears: 0.0, sweat: 0.0, gazeAvertX: 0, gazeAvertY: 0, headTilt: 0.052, headPitch: -0.08 },
  e05: { code: "E05", label: "腼腆赔笑", speechTone: "soft", mouth: "mouth_open_soft", browLY: -1.5, browRY: -1.5, browLRot: -0.15, browRRot: 0.15, browLCurve: 2.8, browRCurve: 2.8, eyeSquint: 0.08, happyEye: 0.14, closedHappy: 0.0, closedCalm: 0.0, irisScale: 1.04, eyeSparkle: 0.58, blush: 0.50, blushLines: 0.18, tears: 0.0, sweat: 0.0, gazeAvertX: 2.0, gazeAvertY: 0.8, headTilt: -0.030, headPitch: 0.10 },
  e06: { code: "E06", label: "咬牙生气", speechTone: "angry", mouth: "mouth_grit", browLY: 7.2, browRY: 7.2, browLRot: 0.21, browRRot: -0.21, browLCurve: -4.6, browRCurve: -4.6, eyeSquint: 0.18, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 0.88, eyeSparkle: 0.0, blush: 0.22, blushLines: 0.0, tears: 0.0, sweat: 0.0, gazeAvertX: 0, gazeAvertY: -0.5, headTilt: -0.028, headPitch: 0.08 },
  e07: { code: "E07", label: "怒喝惊吼", speechTone: "angry", mouth: "mouth_open_shout", browLY: 6.2, browRY: 6.2, browLRot: 0.23, browRRot: -0.23, browLCurve: -4.0, browRCurve: -4.0, eyeSquint: -0.24, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 0.80, eyeSparkle: 0.18, blush: 0.28, blushLines: 0.0, tears: 0.0, sweat: 0.0, gazeAvertX: 0, gazeAvertY: -0.8, headTilt: -0.020, headPitch: -0.10 },
  e08: { code: "E08", label: "委屈抿嘴", speechTone: "soft", mouth: "mouth_parted", browLY: -0.5, browRY: -0.5, browLRot: -0.15, browRRot: 0.15, browLCurve: 2.2, browRCurve: 2.2, eyeSquint: 0.14, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 1.04, eyeSparkle: 0.38, blush: 0.32, blushLines: 0.0, tears: 0.0, sweat: 0.0, gazeAvertX: -1.5, gazeAvertY: 1.3, headTilt: 0.034, headPitch: 0.15 },
  e09: { code: "E09", label: "泪眼羞恼", speechTone: "flustered", mouth: "mouth_grit", browLY: 1.0, browRY: 1.0, browLRot: -0.22, browRRot: 0.22, browLCurve: 3.2, browRCurve: 3.2, eyeSquint: 0.24, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 1.05, eyeSparkle: 0.85, blush: 0.96, blushLines: 0.92, tears: 1.0, sweat: 0.0, gazeAvertX: 2.4, gazeAvertY: 1.4, headTilt: -0.048, headPitch: 0.20 },
  e10: { code: "E10", label: "震惊冷汗", speechTone: "flustered", mouth: "mouth_open_shout", browLY: -9.0, browRY: -9.0, browLRot: -0.13, browRRot: 0.13, browLCurve: 6.0, browRCurve: 6.0, eyeSquint: -0.26, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 0.78, eyeSparkle: 0.30, blush: 0.14, blushLines: 0.0, tears: 0.0, sweat: 1.0, gazeAvertX: 0, gazeAvertY: -0.8, headTilt: 0.018, headPitch: -0.14 },
  e11: { code: "E11", label: "无语流汗", speechTone: "flustered", mouth: "mouth_small_o", browLY: 2.0, browRY: 2.0, browLRot: -0.08, browRRot: 0.08, browLCurve: -0.8, browRCurve: -0.8, eyeSquint: 0.24, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 0.94, eyeSparkle: 0.0, blush: 0.12, blushLines: 0.0, tears: 0.0, sweat: 1.0, gazeAvertX: -2.2, gazeAvertY: 0.6, headTilt: -0.024, headPitch: 0.08 },
  e12: { code: "E12", label: "半月鄙视", speechTone: "angry", mouth: "mouth_closed", browLY: 5.5, browRY: 5.5, browLRot: 0.17, browRRot: -0.17, browLCurve: -3.5, browRCurve: -3.5, eyeSquint: 0.34, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 0.92, eyeSparkle: 0.0, blush: 0.0, blushLines: 0.0, tears: 0.0, sweat: 0.0, gazeAvertX: -3.6, gazeAvertY: 0.5, headTilt: 0.040, headPitch: -0.10 },
  e13: { code: "E13", label: "闭眼嗜睡", speechTone: "soft", mouth: "mouth_closed", browLY: 1.8, browRY: 1.8, browLRot: -0.12, browRRot: 0.12, browLCurve: 1.2, browRCurve: 1.2, eyeSquint: 0.0, happyEye: 0.0, closedHappy: 0.0, closedCalm: 1.0, irisScale: 1.0, eyeSparkle: 0.0, blush: 0.10, blushLines: 0.0, tears: 0.0, sweat: 0.0, gazeAvertX: 0, gazeAvertY: 1.2, headTilt: 0.050, headPitch: 0.18 },
  e14: { code: "E14", label: "泪眼撒娇", speechTone: "soft", mouth: "mouth_open_soft", browLY: -1.0, browRY: -1.0, browLRot: -0.20, browRRot: 0.20, browLCurve: 3.4, browRCurve: 3.4, eyeSquint: 0.14, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 1.06, eyeSparkle: 0.90, blush: 0.72, blushLines: 0.35, tears: 0.65, sweat: 0.0, gazeAvertX: 1.5, gazeAvertY: 0.9, headTilt: -0.038, headPitch: 0.14 },
  e15: { code: "E15", label: "害羞微张", speechTone: "soft", mouth: "mouth_parted", browLY: -2.0, browRY: -2.0, browLRot: -0.17, browRRot: 0.17, browLCurve: 3.5, browRCurve: 3.5, eyeSquint: 0.12, happyEye: 0.08, closedHappy: 0.0, closedCalm: 0.0, irisScale: 1.06, eyeSparkle: 0.68, blush: 0.88, blushLines: 0.65, tears: 0.0, sweat: 0.0, gazeAvertX: 5.2, gazeAvertY: 1.5, headTilt: -0.042, headPitch: 0.18 },
  e16: { code: "E16", label: "呆萌流汗", speechTone: "flustered", mouth: "mouth_small_o", browLY: -1.5, browRY: -1.5, browLRot: -0.15, browRRot: 0.15, browLCurve: 2.4, browRCurve: 2.4, eyeSquint: 0.16, happyEye: 0.0, closedHappy: 0.0, closedCalm: 0.0, irisScale: 1.02, eyeSparkle: 0.35, blush: 0.62, blushLines: 0.25, tears: 0.0, sweat: 1.0, gazeAvertX: 2.2, gazeAvertY: 1.0, headTilt: -0.030, headPitch: 0.12 },
};

const EXPR_KEYS = [
  "browLY", "browRY", "browLRot", "browRRot", "browLCurve", "browRCurve",
  "eyeSquint", "happyEye", "closedHappy", "closedCalm",
  "irisScale", "eyeSparkle", "blush", "blushLines", "tears", "sweat",
  "gazeAvertX", "gazeAvertY", "headTilt", "headPitch", "shiver", "cheekPuff",
];

const DEFAULT_MOTION_TUNING = {
  yaw_depth_gain: 20.0,
  pitch_depth_gain: 13.0,
  foreshorten_x: 0.060,
  foreshorten_y: 0.042,
  face_dome: 0.20,
  front_hair_depth_base: 0.04,
  front_hair_depth_tip: 0.22,
  back_hair_depth: -0.22,
  headwear_foreshorten_scale: 1.0,
  yaw_tilt_ratio: 0.045,
  cheek_puff_radius: 58.0,
  cheek_puff_dx: 9.0,
  cheek_puff_dy: 2.5,
  cheek_puff_offset_x: 16.0,
  cheek_puff_offset_y: 22.0,
  speech_pause_rms: 0.010,
  speech_close_rate: 11.5,
  speech_end_nod_pitch: 0.0,
  speech_end_nod_bounce: 0.0,
};

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const im = new Image();
    im.onload = () => resolve(im);
    im.onerror = () => reject(new Error("Image load failed: " + url));
    im.src = url;
  });
}

class V2WebGL2CompanionApp {
  constructor() {
    this.canvas = document.getElementById("stage-canvas");
    this.renderer = new WebGL2MeshRenderer(this.canvas, 1280, 1620);
    this.charId = "aria";
    this.manifest = null;
    this.profile = null;
    this.meshEntries = [];   // [{ def, mesh }]
    this.faceMesh = null;
    this.faceTexture = null;
    this.ownedTextures = [];
    this.images = {};
    this.mouthImages = {};
    this.fxImages = {};
    this.exprRig = null;
    this.exprPresets = DEFAULT_EXPRESSION_PRESETS;
    this.exprOverlays = {};
    this.eyeRigSkins = {};
    this.debugEyeDecomp = null;
    this.overlayCurKey = null;
    this.overlayPrevKey = null;
    this.overlayBlend = 1.0;
    this.ready = false;

    this.faceCanvas = document.createElement("canvas");
    this.faceCtx = this.faceCanvas.getContext("2d", { alpha: true });
    this.eyeBuf = document.createElement("canvas");
    this.eyeBuf.width = 240;
    this.eyeBuf.height = 180;
    this.eyeCtx = this.eyeBuf.getContext("2d", { alpha: true });
    this.eyeRigBuf = document.createElement("canvas");
    this.eyeRigBuf.width = 280;
    this.eyeRigBuf.height = 200;
    this.eyeRigCtx = this.eyeRigBuf.getContext("2d", { alpha: true });

    this.cfg = {
      breathGain: 1.0,
      hairGain: 1.08,
      parallaxGain: 1.0,
      autoBlink: true,
      gazeEnabled: true,
      showWireframe: false,
      lightPreset: "moonlight",
      rimGain: 0.72,
      sheenGain: 0.62,
      particlesEnabled: true,
    };

    // Springs (3-stage back hair, 2-stage front hair, dedicated earwear pendulum, head/body/mouth/gaze)
    this.spAngX = new Spring(48, 9.2);
    this.spAngY = new Spring(48, 9.2);
    this.spAngZ = new Spring(42, 8.2);
    this.reactionProfile = {
      preset: "measured",
      param_blend_rate: 8.5,
      overlay_fade_in_s: 0.154,
      overlay_fade_out_s: 0.22,
      head_stiffness_scale: 1.0,
      head_damping_scale: 1.0,
      return_to_base_delay_s: 1.2,
    };
    this.spBodyX = new Spring(32, 8.5);
    this.spBodyZ = new Spring(28, 7.8);
    this.spGazeX = new Spring(95, 13.5);
    this.spGazeY = new Spring(95, 13.5);
    this.spReactBounce = new Spring(115, 11.5);
    this.spRubTilt = new Spring(55, 10.0);

    this.spBack1 = new Spring(30, 5.2);
    this.spBack2 = new Spring(22, 4.4);
    this.spBack3 = new Spring(16, 3.8);
    this.spFront1 = new Spring(52, 7.6);
    this.spFront2 = new Spring(38, 6.4);
    this.spEar1 = new Spring(26, 4.0);

    this.spMouthOpen = new Spring(210, 22);
    this.spMouthRound = new Spring(140, 18);
    this.spMouthWide = new Spring(140, 18);
    this.spAhogeRot = new Spring(95, 7.2);
    this.spAhogeStretch = new Spring(110, 8.2);
    this.spHaloX = new Spring(28, 5.8);
    this.spHaloY = new Spring(28, 5.8);
    this.spHaloZ = new Spring(24, 5.5);
    this.spSpeechNod = new Spring(36, 8.5);
    this.breathScaleCur = 1.0;
    this.speechActiveAccum = 0;
    this.speechPauseAccum = 0;
    this.wasSpeaking = false;
    this.motionTuning = { ...DEFAULT_MOTION_TUNING };
    this.extraState = { halo: false, sunglasses: false, scene: false, transparent: false };
    this.sceneMeshes = { bg: null, fg: null, fgPivot: [1280, 0], horizonY: 1166, shimmer: false };
    this.debugBlink = null;
    this.debugPose = null;

    this.time = 0;
    this.lastTs = 0;
    this.fpsFrames = 0;
    this.fpsAccum = 0;
    this.pointerNormX = 0;
    this.pointerNormY = 0;
    this.isPointerDown = false;
    this.isHeadRubbing = false;
    this.rubIntensity = 0;
    this.lastPointerX = 0;
    this.pokeCount = 0;
    this.pokeResetTimer = 0;

    this.blinkValue = 0;
    this.blinkState = "open";
    this.blinkTimer = 0;
    this.nextBlinkAt = 2.8;

    this.basePreset = "e01";
    this.tempPreset = null;
    this.tempPresetTimer = 0;
    this.expr = { ...DEFAULT_EXPRESSION_PRESETS.e01, shiver: 0 };
    this.idleMouthCur = "mouth_closed";
    this.idleMouthPrev = "mouth_closed";
    this.idleMouthBlend = 1.0;
    this.manualMouth = null;

    // Speech / WebAudio 3-Band Formant Lip-Sync
    this.audioCtx = null;
    this.analyser = null;
    this.audioData = null;
    this.audioFreq = null;
    this.currentAudio = null;
    this.audioPlaying = false;
    this.smoothedRms = 0;
    this.speechPeakEnv = 0.085;
    this.speechOpenEnv = 0;
    this.talkBlend = 0;
    this.demoTalkTimer = 0;
    this.lastAiReplyText = "";
    this.bubbleTimer = null;

    // Multi-stage expression/choreography timeline synced to real audio playback
    this.activeTimeline = null;
    this.timelineRunId = 0;
    this.timelineIndex = -1;
    this.timelineElapsed = 0;
    this.timelineDuration = 0;
    this.timelineAudioSynced = false;
    this.activeSpeechTone = null;

    // Personality-driven idle behavior (overridden per character from profile.idle_and_proactivity)
    this.idleProfile = {
      breath_speed: 1.45,
      breath_amp: 1.0,
      head_sway_amp: 0.18,
      blink_interval_min: 2.8,
      blink_interval_max: 6.2,
      proactive_enabled: false,
      proactive_interval_s: 120,
    };
    this.lastInteractionTime = 0;

    this.curLight = { lightPos: [280, 220], rimColor: [0.76, 0.88, 1.0], counterRimColor: [1.0, 0.84, 0.48], ambientTint: [0.98, 0.99, 1.02] };
    this.particlesBack = [];
    this.particlesFront = [];
    this.ambientSpawnTimer = 0;
    this.rubParticleTimer = 0;

    this.ai = new CompanionAIClient({
      onReply: (res, msg) => this.handleAiReply(res, msg),
      onThinking: (b) => this.handleAiThinking(b),
      onBargeIn: () => this.stopCurrentSpeech(),
      onStatus: (st) => this.handleAiStatus(st),
      onMemory: (mem) => this.handleAiMemory(mem),
      onListening: (act, interim, paused) => this.handleVoiceListening(act, interim, paused),
    });

    this.st = { breath01: 0, bodyX: 0, bodyZ: 0, angX: 0, angY: 0, angZ: 0, bounceY: 0, b1: 0, b2: 0, b3: 0, fg1: 0, fg2: 0, ear1: 0, ahogeRot: 0, ahogeStretch: 0, haloX: 0, haloY: 0, haloZ: 0 };
    this.bindUI();
    this.bootstrap();
  }

  async bootstrap() {
    const params = new URLSearchParams(window.location.search);
    let chars = [{ id: "aria", name_zh: "艾莉娅", name_en: "Aria" }];
    try {
      const r = await fetch("/api/characters", { cache: "no-store" });
      if (r.ok) {
        const d = await r.json();
        if (d.characters?.length) chars = d.characters;
      }
    } catch {}

    const sel = document.getElementById("sel-char");
    sel.innerHTML = "";
    for (const c of chars) {
      const opt = document.createElement("option");
      opt.value = c.id;
      opt.textContent = `${c.name_zh} / ${c.name_en} (V2 2K WebGL2)`;
      sel.appendChild(opt);
    }

    const reqChar = params.get("char");
    const initChar = reqChar && chars.some(c => c.id === reqChar) ? reqChar : chars[0].id;
    sel.value = initChar;
    await this.loadCharacter(initChar);
    requestAnimationFrame((t) => this.loop(t));
  }

  async loadCharacter(charId) {
    this.ready = false;
    this.stopCurrentSpeech();
    this.charId = charId;
    const base = `characters/${charId}`;

    // Destroy old GPU textures cleanly on switch
    for (const tex of this.ownedTextures) this.renderer.destroyTexture(tex);
    this.ownedTextures = [];
    this.meshEntries = [];

    const man = await (await fetch(`${base}/assets/rig_manifest.json?v=${Date.now()}`, { cache: "no-store" })).json();
    let prof = null;
    try { prof = await (await fetch(`${base}/character_profile.json?v=${Date.now()}`)).json(); } catch {}
    let rig = null;
    try {
      const rr = await fetch(`${base}/expressions_rig.json?v=${Date.now()}`, { cache: "no-store" });
      if (rr.ok) rig = await rr.json();
    } catch {}
    this.manifest = man;
    this.profile = prof;
    this.exprRig = rig;
    this.exprPresets = rig?.presets || DEFAULT_EXPRESSION_PRESETS;
    this.applyIdleProfile(prof?.idle_and_proactivity || null);
    this.applyReactionProfile(prof?.expression_profile?.reaction_speed || rig?.reaction_speed || null);

    // Configure offscreen faceCanvas to exact character FACE_RECT
    const fr = man.face_rect;
    this.faceCanvas.width = fr.w;
    this.faceCanvas.height = fr.h;

    // Load facial sub-layers (cache-busted so locally polished layers reload cleanly)
    const cb = Date.now();
    const faceLayerKeys = [
      "head_base", "sclera_L", "sclera_R", "iris_L", "iris_R",
      "lash_upper_L", "lash_upper_R", "lash_lower_L", "lash_lower_R",
      "brow_L", "brow_R",
    ];
    this.images = {};
    await Promise.all(faceLayerKeys.map(async (k) => {
      this.images[k] = await loadImage(`${base}/assets/layers/${k}.png?v=${cb}`);
    }));

    // Load all character-specific studio expression upper-face overlays + optional per-expression eye-rig skins
    this.exprOverlays = {};
    this.eyeRigSkins = {};
    const overlayLoads = [];
    for (const [pk, pv] of Object.entries(this.exprPresets)) {
      if (pv.overlay) {
        overlayLoads.push(
          loadImage(`${base}/${pv.overlay}?v=${cb}`).then((im) => {
            this.exprOverlays[pk] = im;
          }).catch(() => {})
        );
      }
      if (pv.eye_rig && typeof pv.eye_rig === "object") {
        this.eyeRigSkins[pk] = {};
        for (const side of ["L", "R"]) {
          const sp = pv.eye_rig[side]?.skin;
          if (sp) {
            overlayLoads.push(
              loadImage(`${base}/${sp}?v=${cb}`).then((im) => {
                this.eyeRigSkins[pk][side] = im;
              }).catch(() => {})
            );
          }
        }
      }
    }
    await Promise.all(overlayLoads);

    // Apply data-driven motion tuning & ahoge spring config (legacy characters use exact V2.5 defaults)
    this.motionTuning = { ...DEFAULT_MOTION_TUNING, ...(man.motion_tuning || {}) };
    const ahCfg = man.ahoge || null;
    this.spAhogeRot = new Spring(ahCfg?.spring_stiffness || 95, ahCfg?.spring_damping || 7.2);
    this.spAhogeStretch = new Spring((ahCfg?.spring_stiffness || 95) * 1.15, (ahCfg?.spring_damping || 7.2) * 1.15);
    const hlCfg = man.extras?.halo || null;
    this.spHaloX = new Spring(hlCfg?.lag_stiffness || 28, hlCfg?.lag_damping || 5.8);
    this.spHaloY = new Spring(hlCfg?.lag_stiffness || 28, hlCfg?.lag_damping || 5.8);
    this.spHaloZ = new Spring((hlCfg?.lag_stiffness || 28) * 0.85, (hlCfg?.lag_damping || 5.8) * 0.95);
    this.spSpeechNod = new Spring(36, 8.5);
    this.breathScaleCur = 1.0;
    this.speechActiveAccum = 0;
    this.speechPauseAccum = 0;
    this.wasSpeaking = false;

    // Load all transparent mouth visemes
    this.mouthImages = {};
    await Promise.all(Object.entries(man.mouth.visemes).map(async ([k, rel]) => {
      this.mouthImages[k] = await loadImage(`${base}/${rel}?v=${Date.now()}`);
    }));

    // Load closed-eye calligraphy arcs + sweat FX
    this.fxImages = {
      fx_sweat: await loadImage(`${base}/${man.fx.sweat.path}`),
      eye_closed_happy_L: await loadImage(`${base}/${man.fx.closed_eyes.happy_L}`),
      eye_closed_happy_R: await loadImage(`${base}/${man.fx.closed_eyes.happy_R}`),
      eye_closed_calm_L: await loadImage(`${base}/${man.fx.closed_eyes.calm_L}`),
      eye_closed_calm_R: await loadImage(`${base}/${man.fx.closed_eyes.calm_R}`),
    };

    // Build all WebGL2 ArtMeshes in exact manifest Z-order
    this.faceTexture = this.renderer.createTexture(this.faceCanvas, false);
    this.ownedTextures.push(this.faceTexture);

    const W = man.canvas.width;
    const H = man.canvas.height;

    for (const md of man.meshes) {
      if (md.role === "face") {
        const fm = this.renderer.createMesh({
          texture: this.faceTexture,
          x0: fr.x0, y0: fr.y0, w: fr.w, h: fr.h,
          cols: md.cols || 16, rows: md.rows || 18,
          uvRect: [0, 0, 1, 1],
          matType: 0,
          wireColor: md.wire || [0.95, 0.85, 0.45, 0.45],
        });
        this.faceMesh = fm;
        this.meshEntries.push({ def: md, mesh: fm });
      } else {
        const im = await loadImage(`${base}/${md.path}?v=${cb}`);
        const tex = this.renderer.createTexture(im, true);
        this.ownedTextures.push(tex);
        const mesh = this.renderer.createMesh({
          texture: tex,
          x0: md.x0, y0: md.y0, w: md.w, h: md.h,
          cols: md.cols || 14, rows: md.rows || 18,
          uvRect: [md.x0 / W, md.y0 / H, (md.x0 + md.w) / W, (md.y0 + md.h) / H],
          matType: md.mat ?? 2,
          wireColor: md.wire || [0.3, 0.9, 0.7, 0.4],
        });
        this.meshEntries.push({ def: md, mesh });
      }
    }

    // Load optional toggleable extras (halo split back/front, rigid sunglasses, seaside scene)
    this.sceneMeshes = { bg: null, fg: null, fgPivot: [W, 0], horizonY: 1166, shimmer: false };
    const extras = man.extras || {};
    const params = new URLSearchParams(window.location.search);
    const qFlag = (k, defVal) => (params.has(k) ? params.get(k) !== "0" && params.get(k) !== "false" : Boolean(defVal));
    this.extraState = {
      halo: extras.halo ? qFlag("halo", extras.halo.default_enabled) : false,
      sunglasses: extras.sunglasses ? qFlag("glasses", extras.sunglasses.default_enabled) : false,
      scene: extras.scene ? qFlag("scene", extras.scene.default_enabled) : false,
      transparent: qFlag("transparent", false),
    };
    const insertExtraMesh = async (spec, role, extraGroup, anchor = null, depthZ = 0.0) => {
      if (!spec?.path) return;
      try {
        const im = await loadImage(`${base}/${spec.path}?v=${cb}`);
        const tex = this.renderer.createTexture(im, true);
        this.ownedTextures.push(tex);
        const mesh = this.renderer.createMesh({
          texture: tex,
          x0: spec.x0, y0: spec.y0, w: spec.w, h: spec.h,
          cols: 6, rows: 4,
          uvRect: [spec.x0 / W, spec.y0 / H, (spec.x0 + spec.w) / W, (spec.y0 + spec.h) / H],
          matType: 3,
          wireColor: [0.55, 0.95, 1.0, 0.4],
        });
        const entry = { def: { ...spec, role, extraGroup, anchor, depth_z: depthZ }, mesh };
        let idx = this.meshEntries.length;
        if (spec.insert_before) {
          const f = this.meshEntries.findIndex((e) => e.def.key === spec.insert_before);
          if (f >= 0) idx = f;
        } else if (spec.insert_after) {
          const f = this.meshEntries.findIndex((e) => e.def.key === spec.insert_after);
          if (f >= 0) idx = f + 1;
        }
        this.meshEntries.splice(idx, 0, entry);
      } catch {}
    };
    if (extras.halo) {
      await insertExtraMesh(extras.halo.back, "halo", "halo", extras.halo.anchor, 0.02);
      await insertExtraMesh(extras.halo.front, "halo", "halo", extras.halo.anchor, 0.14);
    }
    if (extras.sunglasses) {
      await insertExtraMesh(extras.sunglasses, "rigid_accessory", "sunglasses", extras.sunglasses.anchor, extras.sunglasses.depth_z ?? 0.24);
    }
    if (extras.scene?.background) {
      try {
        const bgIm = await loadImage(`${base}/${extras.scene.background}?v=${cb}`);
        const bgTex = this.renderer.createTexture(bgIm, false);
        this.ownedTextures.push(bgTex);
        this.sceneMeshes.bg = this.renderer.createMesh({ texture: bgTex, x0: 0, y0: 0, w: W, h: H, cols: 2, rows: 2, uvRect: [0, 0, 1, 1], matType: 3 });
        if (extras.scene.foreground) {
          const fgIm = await loadImage(`${base}/${extras.scene.foreground}?v=${cb}`);
          const fgTex = this.renderer.createTexture(fgIm, true);
          this.ownedTextures.push(fgTex);
          this.sceneMeshes.fg = this.renderer.createMesh({ texture: fgTex, x0: 0, y0: 0, w: W, h: H, cols: 6, rows: 6, uvRect: [0, 0, 1, 1], matType: 3 });
          this.sceneMeshes.fgPivot = extras.scene.foreground_pivot || [W, 0];
        }
        this.sceneMeshes.horizonY = extras.scene.horizon_y || 1166;
        this.sceneMeshes.shimmer = Boolean(extras.scene.shimmer);
      } catch {}
    }
    this.rebuildExtrasUI();
    this.applyStageBackdropMode();

    // Apply character lighting & accent theme
    const theme = man.theme || {};
    this.cfg.lightPreset = theme.default_light || theme.light_preset || "moonlight";
    const selLight = document.getElementById("sel-light");
    if (selLight && [...selLight.options].some((o) => o.value === this.cfg.lightPreset)) selLight.value = this.cfg.lightPreset;
    if (theme.accent_hex) {
      document.documentElement.style.setProperty("--accent", theme.accent_hex);
    }
    this.renderer.setLighting({
      hairSheenColor: theme.hair_sheen_rgb || [0.92, 0.96, 1.0],
    });
    this.seedAmbientParticles();

    // Rebuild per-character expression & mouth buttons dynamically
    this.rebuildExpressionUI();

    // Update UI headers & reconnect character-specific AI brain
    const exprCount = Object.keys(this.exprPresets).length;
    const overlayCount = Object.keys(this.exprOverlays).length;
    document.getElementById("char-title").textContent = `${man.display_name.zh} · ${man.display_name.en}`;
    document.getElementById("rig-meta").textContent = overlayCount > 0
      ? `Stage 0 原画表情包 · WebGL2 ArtMesh · ${overlayCount} 套专属贴片 / ${exprCount} 表情 · ${Object.keys(this.mouthImages).length} 原画口型 · ${man.upscaler}`
      : `${rig?.demo_badge || "WebGL2 ArtMesh"} · ${man.meshes.length} 网格 · ${Object.keys(this.mouthImages).length} 口型共振峰 · ${exprCount} 微表情 · ${man.upscaler}`;
    document.getElementById("chat-log").innerHTML = "";
    const defKey = this.getDefaultPresetKey();
    this.manualMouth = null;
    this.tempPreset = null;
    this.tempPresetTimer = 0;
    this.overlayCurKey = defKey;
    this.overlayPrevKey = defKey;
    this.overlayBlend = 1.0;
    this.expr = { shiver: 0, cheekPuff: 0, ...this.exprPresets[defKey] };
    this.setBaseExpression(defKey);
    const defAh = this.exprPresets[defKey]?.ahoge || {};
    this.spAhogeRot.target = this.spAhogeRot.value = defAh.lift_rad || 0;
    this.spAhogeStretch.target = this.spAhogeStretch.value = defAh.stretch_y || 0;
    this.ready = true;
    this.resizeCanvas();

    await this.ai.setCharacter(charId);
    this.refreshVoiceCandidates().catch(() => {});
    const sitGreet = prof?.situational_reactions?.daily?.sample_lines?.[0];
    const greet = sitGreet || prof?.personality?.speech_style?.verbal_habits?.[0] || `你好，我是${man.display_name.zh}。`;
    this.showBubble(greet, 4500);
    this.appendChatMessage("char", `${man.display_name.zh} · 就绪`, greet);
    this.lastInteractionTime = this.time;
  }

  getDefaultPresetKey() {
    const dp = this.exprRig?.default_preset;
    if (dp && this.exprPresets[dp]) return dp;
    const keys = Object.keys(this.exprPresets || {});
    return keys.length ? keys[0] : "e01";
  }

  applyIdleProfile(cfg) {
    if (!cfg || typeof cfg !== "object") {
      this.idleProfile = { breath_speed: 1.45, breath_amp: 1.0, head_sway_amp: 0.18, blink_interval_min: 2.8, blink_interval_max: 6.2, proactive_enabled: false, proactive_interval_s: 120 };
      return;
    }
    const bmin = clamp(Number(cfg.blink_interval_min ?? 2.8) || 2.8, 1.5, 6.0);
    const bmax = clamp(Number(cfg.blink_interval_max ?? (bmin + 3.0)) || (bmin + 3.0), bmin + 0.8, 10.0);
    this.idleProfile = {
      breath_speed: clamp(Number(cfg.breath_speed ?? 1.45) || 1.45, 0.7, 2.2),
      breath_amp: clamp(Number(cfg.breath_amp ?? 1.0) || 1.0, 0.5, 1.6),
      head_sway_amp: clamp(Number(cfg.head_sway_amp ?? 0.18) || 0.18, 0.05, 0.38),
      blink_interval_min: bmin,
      blink_interval_max: bmax,
      proactive_enabled: Boolean(cfg.proactive_enabled),
      proactive_interval_s: clamp(Number(cfg.proactive_interval_s ?? 120) || 120, 45, 900),
    };
  }

  applyReactionProfile(cfg) {
    const base = {
      preset: "measured",
      param_blend_rate: 8.5,
      overlay_fade_in_s: 0.154,
      overlay_fade_out_s: 0.22,
      head_stiffness_scale: 1.0,
      head_damping_scale: 1.0,
      return_to_base_delay_s: 1.2,
    };
    if (!cfg || typeof cfg !== "object") {
      this.reactionProfile = { ...base };
    } else {
      this.reactionProfile = {
        preset: String(cfg.preset || "measured"),
        param_blend_rate: clamp(Number(cfg.param_blend_rate ?? base.param_blend_rate) || base.param_blend_rate, 1.5, 24.0),
        overlay_fade_in_s: clamp(Number(cfg.overlay_fade_in_s ?? base.overlay_fade_in_s) || base.overlay_fade_in_s, 0.05, 1.0),
        overlay_fade_out_s: clamp(Number(cfg.overlay_fade_out_s ?? base.overlay_fade_out_s) || base.overlay_fade_out_s, 0.05, 1.2),
        head_stiffness_scale: clamp(Number(cfg.head_stiffness_scale ?? 1.0) || 1.0, 0.45, 1.8),
        head_damping_scale: clamp(Number(cfg.head_damping_scale ?? 1.0) || 1.0, 0.65, 1.7),
        return_to_base_delay_s: clamp(Number(cfg.return_to_base_delay_s ?? base.return_to_base_delay_s) || base.return_to_base_delay_s, 0.3, 12.0),
      };
    }
    // Scale head springs relative to the V2.5 baseline (48/9.2 for X/Y, 42/8.2 for Z)
    const ks = this.reactionProfile.head_stiffness_scale;
    const ds = this.reactionProfile.head_damping_scale;
    this.spAngX.stiffness = 48 * ks;
    this.spAngX.damping = 9.2 * ds;
    this.spAngY.stiffness = 48 * ks;
    this.spAngY.damping = 9.2 * ds;
    this.spAngZ.stiffness = 42 * ks;
    this.spAngZ.damping = 8.2 * ds;
  }

  async refreshVoiceCandidates() {
    const sel = document.getElementById("sel-voice-candidate");
    const btn = document.getElementById("btn-audition-voice");
    if (!sel || !btn) return;
    const data = await this.ai.listVoices();
    const cands = data?.candidates || [];
    if (!cands.length) {
      sel.style.display = "none";
      btn.style.display = "none";
      return;
    }
    sel.innerHTML = "";
    for (const c of cands) {
      const opt = document.createElement("option");
      opt.value = c.id;
      const pros = c.recommended_prosody || {};
      const hint = pros.rate || pros.pitch ? ` (${pros.rate || "+0%"}/${pros.pitch || "+0Hz"})` : "";
      opt.textContent = `${c.label || c.id}${hint}`;
      if (Array.isArray(c.reasons) && c.reasons.length) opt.title = c.reasons.join("；");
      sel.appendChild(opt);
    }
    if (data.selected_voice_id && [...sel.options].some((o) => o.value === data.selected_voice_id)) {
      sel.value = data.selected_voice_id;
    }
    sel.style.display = "";
    btn.style.display = "";
  }

  resizeCanvas() {
    const wrap = document.getElementById("stage-wrap");
    if (!wrap) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const availH = wrap.clientHeight;
    const availW = wrap.clientWidth;
    const aspect = 1280 / 1620;
    let cssH = availH * 0.96;
    let cssW = cssH * aspect;
    if (cssW > availW * 0.96) {
      cssW = availW * 0.96;
      cssH = cssW / aspect;
    }
    this.canvas.style.width = `${Math.round(cssW)}px`;
    this.canvas.style.height = `${Math.round(cssH)}px`;
    this.canvas.width = Math.max(2, Math.round(cssW * dpr));
    this.canvas.height = Math.max(2, Math.round(cssH * dpr));
  }

  // ---------- Unified Face Compositing (ZERO DETACHMENT) ----------

  drawCurvedBrow(fctx, side, dyOffset, rotRad, curvePx) {
    const fr = this.manifest.face_rect;
    const bb = this.manifest.brow_bounds[side];
    const img = this.images[`brow_${side}`];
    if (!bb || !img) return;
    const cx = bb.x0 + bb.w * 0.5 - fr.x0;
    const cy = bb.y0 + bb.h * 0.5 - fr.y0;
    fctx.save();
    fctx.translate(cx, cy + dyOffset);
    fctx.rotate(rotRad);
    fctx.translate(-cx, -cy);
    const slices = 12;
    const step = bb.w / slices;
    for (let i = 0; i < slices; i++) {
      const u = (i + 0.5) / slices;
      const archDy = -curvePx * 4.0 * u * (1.0 - u);
      const sx = bb.x0 + i * step;
      fctx.drawImage(img, sx, bb.y0, step + 0.8, bb.h, sx - fr.x0, bb.y0 - fr.y0 + archDy, step + 0.8, bb.h);
    }
    fctx.restore();
  }

  getEffectiveBlink() {
    return this.debugBlink !== null ? clamp(this.debugBlink, 0, 1) : this.blinkValue;
  }

  hasEyeRig(pk) {
    return Boolean(pk && this.exprPresets?.[pk]?.eye_rig && this.eyeRigSkins?.[pk]?.L && this.eyeRigSkins?.[pk]?.R);
  }

  rebuildExtrasUI() {
    const bar = document.getElementById("extras-bar");
    if (!bar) return;
    bar.innerHTML = "";
    const extras = this.manifest?.extras;
    if (!extras || typeof extras !== "object") {
      bar.style.display = "none";
      return;
    }
    const items = [
      ["halo", extras.halo?.label || "光环"],
      ["sunglasses", extras.sunglasses?.label || "墨镜"],
      ["scene", extras.scene?.label || "场景"],
    ].filter(([k]) => Boolean(extras[k]));
    if (!items.length) {
      bar.style.display = "none";
      return;
    }
    bar.style.display = "inline-flex";
    for (const [key, label] of items) {
      const btn = document.createElement("button");
      btn.className = "btn";
      btn.dataset.extra = key;
      btn.textContent = label;
      btn.classList.toggle("active", Boolean(this.extraState[key]));
      btn.addEventListener("click", () => this.setExtra(key, !this.extraState[key]));
      bar.appendChild(btn);
    }
  }

  applyStageBackdropMode() {
    if (this.extraState.scene && this.extraState.transparent) {
      this.extraState.transparent = false;
    }
    const isTrans = Boolean(this.extraState.transparent);
    const isScene = Boolean(this.extraState.scene && this.sceneMeshes?.bg);
    document.body.classList.toggle("transparent-mode", isTrans);
    const wrap = document.getElementById("stage-wrap");
    if (wrap) {
      wrap.classList.toggle("transparent-mode", isTrans);
      wrap.classList.toggle("scene-mode", isScene && !isTrans);
      const bgCss = isScene && !isTrans ? (this.manifest?.extras?.scene?.backdrop_css || "") : "";
      wrap.style.background = bgCss;
    }
    const btnT = document.getElementById("btn-transparent");
    if (btnT) btnT.classList.toggle("active", isTrans);
    document.querySelectorAll("#extras-bar [data-extra]").forEach((b) => {
      b.classList.toggle("active", Boolean(this.extraState[b.dataset.extra]));
    });
  }

  setExtra(name, on) {
    if (!(name in this.extraState)) return;
    this.extraState[name] = Boolean(on);
    if (name === "scene" && on) this.extraState.transparent = false;
    if (name === "transparent" && on) this.extraState.scene = false;
    this.applyStageBackdropMode();
  }

  setAutoBlink(on) {
    this.cfg.autoBlink = Boolean(on);
    if (!this.cfg.autoBlink) {
      this.blinkState = "open";
      this.blinkTimer = 0;
      this.blinkValue = 0;
    } else {
      this.nextBlinkAt = this.time + Math.max(0.8, this.idleProfile.blink_interval_min * 0.6);
    }
    const btn = document.getElementById("btn-autoblink");
    if (btn) btn.classList.toggle("active", this.cfg.autoBlink);
  }

  setDebugBlink(val) {
    this.debugBlink = val === null || val === undefined ? null : clamp(Number(val) || 0, 0, 1);
  }

  setDebugPose(pose) {
    this.debugPose = pose ? { ...pose } : null;
  }

  captureDataUrl(type = "image/png", quality = 0.92) {
    if (!this.ready) return null;
    this.render();
    this.renderer.gl.finish();
    return this.canvas.toDataURL(type, quality);
  }

  captureFaceDataUrl(type = "image/png") {
    if (!this.ready) return null;
    this.composeFaceCanvas();
    return this.faceCanvas.toDataURL(type);
  }

  getDiagnostics() {
    const activeKey = this.tempPreset || this.basePreset;
    return {
      charId: this.charId,
      ready: this.ready,
      activePreset: activeKey,
      overlayCurKey: this.overlayCurKey,
      overlayBlend: Number(this.overlayBlend.toFixed(4)),
      hasEyeRig: this.hasEyeRig(activeKey),
      blinkState: this.blinkState,
      blinkValue: Number(this.blinkValue.toFixed(4)),
      effectiveBlink: Number(this.getEffectiveBlink().toFixed(4)),
      autoBlink: this.cfg.autoBlink,
      gaze: [Number(this.spGazeX.value.toFixed(2)), Number(this.spGazeY.value.toFixed(2))],
      pose: {
        angX: Number(this.spAngX.value.toFixed(4)),
        angY: Number(this.spAngY.value.toFixed(4)),
        angZ: Number(this.spAngZ.value.toFixed(4)),
        bodyX: Number(this.spBodyX.value.toFixed(4)),
        bodyZ: Number(this.spBodyZ.value.toFixed(4)),
      },
      ahoge: {
        rot: Number(this.spAhogeRot.value.toFixed(4)),
        stretch: Number(this.spAhogeStretch.value.toFixed(4)),
      },
      cheekPuff: Number((this.expr.cheekPuff || 0).toFixed(4)),
      mouthOpen: Number(this.spMouthOpen.value.toFixed(4)),
      talkBlend: Number(this.talkBlend.toFixed(4)),
      speechNod: Number(this.spSpeechNod.value.toFixed(4)),
      timelineIndex: this.timelineIndex,
      timelineActive: Boolean(this.activeTimeline),
      lightPreset: this.cfg.lightPreset,
      extraState: { ...this.extraState },
      meshes: this.meshEntries.map((e) => e.def.key),
      motionTuning: { ...this.motionTuning },
    };
  }

  renderEyeOntoFace(fctx, side) {
    const fr = this.manifest.face_rect;
    const em = this.manifest.eyes[side];
    const [ex0, ey0, ex1, ey1] = em.bbox;
    const pad = 26;
    const ox = Math.max(0, ex0 - pad);
    const oy = Math.max(0, ey0 - pad);
    const bw = ex1 - ex0 + pad * 2;
    const bh = ey1 - ey0 + pad * 2;
    const ectx = this.eyeCtx;
    ectx.clearRect(0, 0, bw, bh);

    const bv = this.getEffectiveBlink();
    const closedHappy = clamp((this.expr.closedHappy || 0) + this.rubIntensity * 0.92, 0, 1);
    const closedCalm = clamp(this.expr.closedCalm || 0, 0, 1);
    const spriteClosed = Math.max(closedHappy, closedCalm);
    const openLayerAlpha = 1.0 - smoothstep(0.22, 0.78, spriteClosed);

    const effSquint = clamp(this.expr.eyeSquint, -0.30, 0.72);
    const happyEye = clamp(this.expr.happyEye, 0, 1);
    const closedAmount = clamp(Math.max(bv, effSquint * 0.65, happyEye * 0.85, spriteClosed), -0.30, 1.0);

    if (openLayerAlpha > 0.01) {
      const sclera = this.images[`sclera_${side}`];
      ectx.globalCompositeOperation = "source-over";
      if (effSquint < -0.02) {
        const openScale = 1.0 + Math.abs(effSquint) * 0.92;
        const lcx = em.center[0] - ox;
        const lcy = em.center[1] - oy;
        ectx.save();
        ectx.translate(lcx, lcy);
        ectx.scale(1.0, openScale);
        ectx.translate(-lcx, -lcy);
        ectx.drawImage(sclera, ox, oy, bw, bh, 0, 0, bw, bh);
        ectx.restore();
      } else {
        ectx.drawImage(sclera, ox, oy, bw, bh, 0, 0, bw, bh);
      }

      // Gaze-tracked iris strictly clipped to sclera (`source-atop`) + dynamic irisScale + sparkle
      const iris = this.images[`iris_${side}`];
      const gx = this.spGazeX.value;
      const gy = this.spGazeY.value;
      const iScale = clamp(this.expr.irisScale + this.rubIntensity * 0.05, 0.75, 1.12);
      const icx = em.center[0] - ox + gx;
      const icy = em.center[1] - oy + gy;

      ectx.globalCompositeOperation = "source-atop";
      ectx.save();
      ectx.translate(icx, icy);
      ectx.scale(iScale, iScale);
      ectx.translate(-icx, -icy);
      ectx.drawImage(iris, ox - gx, oy - gy, bw, bh, 0, 0, bw, bh);
      ectx.restore();

      const sparkle = clamp(this.expr.eyeSparkle + this.rubIntensity * 0.35, 0, 1);
      if (sparkle > 0.05 && closedAmount < 0.72) {
        const pulse = 0.78 + 0.22 * Math.sin(this.time * 4.2 + (side === "L" ? 0 : 1.3));
        ectx.fillStyle = `rgba(255, 255, 255, ${0.65 * sparkle * pulse})`;
        ectx.beginPath();
        ectx.arc(icx - 7, icy - 4, 2.5 * iScale, 0, Math.PI * 2);
        ectx.fill();
        ectx.fillStyle = `rgba(235, 248, 255, ${0.48 * sparkle * pulse})`;
        ectx.beginPath();
        ectx.arc(icx + 7, icy + 5, 1.7 * iScale, 0, Math.PI * 2);
        ectx.fill();
      }

      // Upper eyelid skin curtain matched to character's exact sampled skin_rgb!
      const [sr, sg, sb] = em.skin_rgb;
      const upperClose = Math.max(bv, Math.max(0, effSquint) * 0.65);
      if (upperClose > 0.005) {
        const closeY = em.upper_y + em.blink_travel * upperClose - oy;
        ectx.fillStyle = `rgb(${sr},${sg},${sb})`;
        ectx.fillRect(0, 0, bw, Math.max(0, closeY + 3));
      }
      if (happyEye > 0.04) {
        const lcx = em.center[0] - ox;
        const lowerEdge = em.lower_y - oy;
        const risePx = happyEye * (em.blink_travel * 0.60);
        ectx.fillStyle = `rgb(${sr},${sg},${sb})`;
        ectx.beginPath();
        ectx.ellipse(lcx, lowerEdge + 16 - risePx, (ex1 - ex0) * 0.62, 22, 0, 0, Math.PI * 2);
        ectx.fill();
      }
      ectx.globalCompositeOperation = "source-over";

      fctx.save();
      fctx.globalAlpha = openLayerAlpha;
      fctx.drawImage(this.eyeBuf, 0, 0, bw, bh, ox - fr.x0, oy - fr.y0, bw, bh);

      const lowerAlpha = (1.0 - smoothstep(0.55, 0.90, Math.max(bv, happyEye))) * openLayerAlpha;
      if (lowerAlpha > 0.01) {
        fctx.globalAlpha = lowerAlpha;
        fctx.drawImage(this.images[`lash_lower_${side}`], fr.x0, fr.y0, fr.w, fr.h, 0, 0, fr.w, fr.h);
      }

      const lashUpper = this.images[`lash_upper_${side}`];
      const pivX = em.center[0] - fr.x0;
      const pivY = em.upper_y - fr.y0;
      let travelY = 0;
      let squashY = 1.0;
      if (effSquint < 0 && bv < 0.1) {
        travelY = effSquint * 14.0;
        squashY = 1.0 + Math.abs(effSquint) * 0.25;
      } else {
        travelY = em.blink_travel * Math.max(0, upperClose) * 0.88;
        squashY = 1.0 - Math.max(0, upperClose) * 0.40;
      }
      const blinkClosedSwap = smoothstep(0.76, 0.98, bv);
      fctx.globalAlpha = openLayerAlpha * (1.0 - blinkClosedSwap * 0.88);
      fctx.translate(pivX, pivY + travelY);
      fctx.scale(1.0 + Math.max(0, closedAmount) * 0.03, squashY);
      fctx.translate(-pivX, -pivY);
      fctx.drawImage(lashUpper, fr.x0, fr.y0, fr.w, fr.h, 0, 0, fr.w, fr.h);
      fctx.restore();
    }

    // Calligraphy closed-eye lash arcs (happy ◠ & calm ◡)
    const happySpriteA = smoothstep(0.20, 0.78, closedHappy);
    const calmSpriteA = Math.max(
      smoothstep(0.20, 0.78, closedCalm),
      closedHappy < 0.25 ? smoothstep(0.76, 0.98, bv) : 0
    );
    const [cw, ch] = this.manifest.fx.closed_eyes.size;
    const cxLocal = em.center[0] - fr.x0;
    const cyLocal = em.center[1] - fr.y0;

    if (happySpriteA > 0.01 && this.fxImages[`eye_closed_happy_${side}`]) {
      fctx.save();
      fctx.globalAlpha = happySpriteA;
      fctx.drawImage(this.fxImages[`eye_closed_happy_${side}`], cxLocal - cw / 2, cyLocal - ch / 2, cw, ch);
      fctx.restore();
    }
    if (calmSpriteA > 0.01 && happySpriteA < 0.95 && this.fxImages[`eye_closed_calm_${side}`]) {
      fctx.save();
      fctx.globalAlpha = calmSpriteA * (1.0 - happySpriteA);
      fctx.drawImage(this.fxImages[`eye_closed_calm_${side}`], cxLocal - cw / 2, cyLocal - ch / 2, cw, ch);
      fctx.restore();
    }

    // Glistening tears & animated cheek tear trails (E09 & E14)
    const tearAmt = clamp(this.expr.tears || 0, 0, 1);
    if (tearAmt > 0.03) this.drawEyeTears(fctx, em, side, tearAmt);

    // 3-DOF Parabolic Curved Eyebrow (linked to speech, breath, blink, gaze, rub)
    const speechLift = -clamp((this.spMouthOpen?.value || 0) * 3.2, 0, 3.4);
    const breathLift = -(this.st?.breath01 || 0) * 1.0 * this.cfg.breathGain;
    const blinkDip = bv * 3.5 * (1.0 - spriteClosed);
    const gazeLift = this.spGazeY.value * 0.30;
    const rubSoftenY = this.rubIntensity * -2.2;
    const browY = (side === "L" ? this.expr.browLY : this.expr.browRY) + speechLift + breathLift + blinkDip + gazeLift + rubSoftenY;
    const browRot = (side === "L" ? this.expr.browLRot : this.expr.browRRot) + (side === "L" ? -1 : 1) * this.rubIntensity * 0.08;
    const browCurve = (side === "L" ? this.expr.browLCurve : this.expr.browRCurve) + ((this.spMouthOpen?.value || 0) > 0.32 ? 1.4 : 0);
    this.drawCurvedBrow(fctx, side, browY, browRot, browCurve);
  }

  drawEyeTears(fctx, em, side, tearAmt) {
    const fr = this.manifest.face_rect;
    const cx = em.center[0] - fr.x0;
    const ly = em.lower_y - fr.y0;
    const shimmer = 0.80 + 0.20 * Math.sin(this.time * 5.4 + (side === "L" ? 0 : 1.7));
    fctx.save();
    // Subtle cyan tint rim makes glistening tears clearly visible even on pale porcelain skin
    fctx.fillStyle = `rgba(130, 210, 255, ${0.72 * tearAmt * shimmer})`;
    fctx.beginPath();
    fctx.ellipse(cx, ly + 1.0, 24, 5.2, 0, 0, Math.PI * 2);
    fctx.fill();
    fctx.fillStyle = `rgba(255, 255, 255, ${0.95 * tearAmt * shimmer})`;
    fctx.beginPath();
    fctx.ellipse(cx + (side === "L" ? -14 : 12), ly + 0.5, 4.2, 2.6, 0, 0, Math.PI * 2);
    fctx.fill();
    if (tearAmt > 0.65) {
      const streamA = smoothstep(0.65, 0.98, tearAmt);
      const sx = cx + (side === "L" ? -14 : 10);
      fctx.strokeStyle = `rgba(145, 218, 255, ${0.65 * streamA})`;
      fctx.lineWidth = 3.2;
      fctx.lineCap = "round";
      fctx.beginPath();
      fctx.moveTo(sx, ly + 4);
      fctx.lineTo(sx + (side === "L" ? 4 : -4), ly + 56);
      fctx.stroke();
      const cycle = (this.time * 0.48 + (side === "L" ? 0 : 0.45)) % 1.0;
      const dropY = ly + 4 + cycle * 54;
      const dropA = Math.sin(cycle * Math.PI) * streamA;
      fctx.fillStyle = `rgba(220, 246, 255, ${0.94 * dropA})`;
      fctx.beginPath();
      fctx.ellipse(sx, dropY, 3.2, 5.0, 0, 0, Math.PI * 2);
      fctx.fill();
    }
    fctx.restore();
  }

  drawTransformedMouth(fctx, img, alpha, sx, sy, dy) {
    if (!img || alpha <= 0.008) return;
    const fr = this.manifest.face_rect;
    const [mx0, my0, mw, mh] = this.manifest.mouth.box;
    const lx = mx0 - fr.x0;
    const ly = my0 - fr.y0;
    const pivX = lx + mw * 0.50;
    const pivY = ly + mh * 0.36;
    fctx.save();
    fctx.globalAlpha = clamp(alpha, 0, 1);
    fctx.translate(pivX, pivY + dy);
    fctx.scale(sx, sy);
    fctx.translate(-pivX, -pivY);
    fctx.drawImage(img, lx, ly, mw, mh);
    fctx.restore();
  }

  drawSmoothMouth(fctx) {
    const activePresetKey = this.tempPreset || this.basePreset;
    const defKey = this.getDefaultPresetKey();
    const targetP = this.exprPresets[activePresetKey] || this.exprPresets[defKey];
    const breathMicro = 1.0 + (this.st?.breath01 || 0) * 0.022 * this.cfg.breathGain;
    const shiver = clamp(this.expr.shiver || 0, 0, 1);
    const shDy = shiver > 0.05 ? Math.cos(this.time * 38) * 0.8 * shiver : 0;

    const idleAlpha = 1.0 - this.talkBlend;
    if (idleAlpha > 0.01) {
      const curImg = this.mouthImages[this.idleMouthCur] || this.mouthImages.mouth_closed;
      const prevImg = this.mouthImages[this.idleMouthPrev] || curImg;
      const b = smoothstep(0, 1, this.idleMouthBlend);
      if (b < 0.99 && prevImg !== curImg) {
        this.drawTransformedMouth(fctx, prevImg, idleAlpha * (1.0 - b), 1.0, breathMicro, shDy);
      }
      this.drawTransformedMouth(fctx, curImg, idleAlpha * b, 1.0, breathMicro, shDy);
    }

    // 60 FPS Continuous 3-Band Spectral-Formant Transparent Anime Viseme Lip-Sync!
    if (this.talkBlend > 0.01) {
      const openY = clamp(this.spMouthOpen.value, 0, 1);
      const round = clamp(this.spMouthRound.value, 0, 1);
      const wide = clamp(this.spMouthWide.value, 0, 1);
      const tone = this.activeSpeechTone || targetP?.speechTone || "neutral";
      const pick = (k, fb = "mouth_open_soft") => (this.mouthImages[k] ? k : fb);
      let chain;
      const customChain = Array.isArray(targetP?.viseme_chain)
        ? targetP.viseme_chain.filter((k) => Boolean(this.mouthImages[k]))
        : [];
      if (customChain.length >= 2) {
        chain = customChain;
      } else if (tone === "cry") {
        chain = [pick("mouth_pout", "mouth_closed"), "mouth_parted", "mouth_open_soft", pick("mouth_open_cry", "mouth_open_shout")];
      } else if (tone === "happy") {
        chain = ["mouth_smile", "mouth_parted", round > 0.56 ? "mouth_small_o" : "mouth_open_soft", openY > 0.82 ? "mouth_open_happy" : "mouth_open_soft"];
      } else if (tone === "angry") {
        chain = [pick("mouth_sulk", "mouth_closed"), "mouth_parted", round > 0.55 ? "mouth_small_o" : "mouth_open_soft", "mouth_open_shout"];
      } else {
        chain = ["mouth_closed", "mouth_parted", round > 0.48 ? "mouth_small_o" : "mouth_open_soft", wide > 0.56 ? "mouth_open_happy" : "mouth_open_soft"];
      }
      const maxIdx = Math.max(1, chain.length - 1);
      const pos = clamp(openY * maxIdx, 0, maxIdx - 0.001);
      const i0 = Math.floor(pos);
      const i1 = Math.min(maxIdx, i0 + 1);
      const frac = smoothstep(0.0, 1.0, pos - i0);
      const vowelSx = lerp(0.93, 1.09, wide) * lerp(1.0, 0.90, round);
      const baseSy = 0.94 + openY * 0.14;
      const jawDy = openY * 2.0 + shDy;

      const img0 = this.mouthImages[chain[i0]] || this.mouthImages.mouth_closed;
      const img1 = this.mouthImages[chain[i1]] || this.mouthImages.mouth_open_soft;
      if (img0 === img1) {
        this.drawTransformedMouth(fctx, img0, this.talkBlend, vowelSx, baseSy, jawDy);
      } else {
        this.drawTransformedMouth(fctx, img0, this.talkBlend * (1.0 - frac), vowelSx * (1.0 - frac * 0.04), baseSy * (1.0 + frac * 0.10), jawDy);
        this.drawTransformedMouth(fctx, img1, this.talkBlend * frac, vowelSx * (0.94 + frac * 0.06), baseSy * (0.88 + frac * 0.12), jawDy);
      }
    }
  }

  drawOverlayEyeRig(fctx, presetKey, blinkVal, alpha = 1.0, shx = 0, shy = 0) {
    const rig = this.exprPresets?.[presetKey]?.eye_rig;
    const skins = this.eyeRigSkins?.[presetKey];
    if (!rig || !skins || alpha <= 0.008) return;
    const decomp = this.debugEyeDecomp;
    if (decomp === "orig") return;

    const fr = this.manifest.face_rect;
    const [cw, ch] = this.manifest.fx.closed_eyes.size;
    const bv = clamp(blinkVal, 0, 1);
    const rawGx = this.spGazeX.value;
    const rawGy = this.spGazeY.value;

    for (const side of ["L", "R"]) {
      const m = rig[side];
      const skin = skins[side];
      const em = this.manifest.eyes[side];
      if (!m || !skin || !em) continue;
      const [bx0, by0, bw, bh] = m.box;

      // 1. Erase baked overlay eye socket with seamless matched skin (preserves brows/blush/cheek decals!)
      fctx.save();
      fctx.globalAlpha = clamp(alpha, 0, 1);
      fctx.drawImage(skin, bx0 + shx, by0 + shy, bw, bh);
      fctx.restore();
      if (decomp === "skin") continue;

      const upperY = m.upper_y;
      const closeY = m.close_y;
      const wipeY = upperY + (closeY - upperY) * bv;

      // 2. Un-notched sclera + live gaze-tracked iris clipped to sclera AND softly wiped below upper eyelid
      if (bv < 0.96) {
        if (this.eyeRigBuf.width < bw || this.eyeRigBuf.height < bh) {
          this.eyeRigBuf.width = Math.max(this.eyeRigBuf.width, bw);
          this.eyeRigBuf.height = Math.max(this.eyeRigBuf.height, bh);
        }
        const ectx = this.eyeRigCtx;
        ectx.globalCompositeOperation = "source-over";
        ectx.clearRect(0, 0, bw, bh);

        const sclera = this.images[`sclera_${side}`];
        const iris = this.images[`iris_${side}`];
        const syS = m.open_scale_y ?? 1.0;
        const scBotLocal = (em.lower_y - fr.y0) - by0;
        const dyS = scBotLocal - scBotLocal * syS;
        ectx.drawImage(sclera, fr.x0 + bx0, fr.y0 + by0, bw, bh, 0, dyS, bw, bh * syS);

        const irOff = m.iris_offset || [0, 0];
        const isc = m.iris_scale ?? 1.0;
        const maxGx = m.max_gaze_x ?? 7.8;
        const maxGy = m.max_gaze_y ?? 4.2;
        const gx = m.gaze_enabled === false ? 0 : clamp(rawGx, -maxGx, maxGx);
        const gy = m.gaze_enabled === false ? 0 : clamp(rawGy, -maxGy, maxGy);
        const icxL = (em.center[0] - fr.x0) - bx0;
        const icyL = (em.center[1] - fr.y0) - by0;
        const oxI = icxL - icxL * isc + irOff[0] + gx;
        const oyI = icyL - icyL * isc + irOff[1] + gy;

        ectx.globalCompositeOperation = "source-atop";
        ectx.drawImage(iris, fr.x0 + bx0, fr.y0 + by0, bw, bh, oxI, oyI, bw * isc, bh * isc);

        const sparkle = clamp(m.sparkle ?? 0, 0, 1);
        if (sparkle > 0.05 && bv < 0.72) {
          const pulse = 0.78 + 0.22 * Math.sin(this.time * 4.2 + (side === "L" ? 0 : 1.3));
          const sxC = icxL + irOff[0] + gx;
          const syC = icyL + irOff[1] + gy;
          ectx.fillStyle = `rgba(255, 255, 255, ${0.58 * sparkle * pulse})`;
          ectx.beginPath();
          ectx.arc(sxC - 7, syC - 4, 2.3 * isc, 0, Math.PI * 2);
          ectx.fill();
          ectx.fillStyle = `rgba(235, 248, 255, ${0.42 * sparkle * pulse})`;
          ectx.beginPath();
          ectx.arc(sxC + 7, syC + 5, 1.5 * isc, 0, Math.PI * 2);
          ectx.fill();
          if (sparkle >= 0.45) {
            const rOut = (3.0 + sparkle * 4.6) * isc;
            const rIn = rOut * 0.26;
            ectx.fillStyle = `rgba(255, 255, 255, ${0.72 * sparkle * pulse})`;
            ectx.beginPath();
            for (let k = 0; k < 8; k++) {
              const rad = k % 2 === 0 ? rOut : rIn;
              const a = (k * Math.PI) / 4;
              const px = sxC + Math.cos(a) * rad;
              const py = syC - 1.5 + Math.sin(a) * rad;
              if (k === 0) ectx.moveTo(px, py); else ectx.lineTo(px, py);
            }
            ectx.closePath();
            ectx.fill();
          }
        }

        // Soft 4.5px feathered eyelid wipe from top of eye box down to wipeY
        const wipeLocal = wipeY - by0;
        const fadeTop = wipeLocal - 3.0;
        const fadeBot = wipeLocal + 1.5;
        ectx.globalCompositeOperation = "destination-out";
        if (fadeTop > 0) {
          ectx.fillStyle = "rgba(0,0,0,1)";
          ectx.fillRect(0, 0, bw, fadeTop);
        }
        const wg = ectx.createLinearGradient(0, fadeTop, 0, fadeBot);
        wg.addColorStop(0, "rgba(0,0,0,1)");
        wg.addColorStop(1, "rgba(0,0,0,0)");
        ectx.fillStyle = wg;
        ectx.fillRect(0, fadeTop, bw, fadeBot - fadeTop);
        ectx.globalCompositeOperation = "source-over";

        fctx.save();
        fctx.globalAlpha = clamp(alpha, 0, 1);
        fctx.drawImage(this.eyeRigBuf, 0, 0, bw, bh, bx0 + shx, by0 + shy, bw, bh);
        fctx.restore();
      }
      if (decomp === "eyeball") continue;

      // 3. Lower lash fading smoothly during closure
      const lowA = 1.0 - smoothstep(0.62, 0.94, bv);
      if (lowA > 0.02) {
        fctx.save();
        fctx.globalAlpha = clamp(alpha * lowA, 0, 1);
        fctx.drawImage(this.images[`lash_lower_${side}`], fr.x0 + bx0, fr.y0 + by0, bw, bh, bx0 + shx, by0 + shy, bw, bh);
        fctx.restore();
      }

      // 4. Upper lash riding flush on visible eyeball upper edge, crossfading to calm closed arc at apex
      const swap = smoothstep(0.72, 0.96, bv);
      const luA = 1.0 - swap;
      if (luA > 0.02) {
        const squash = (m.lash_squash_open ?? 1.0) * (1.0 - 0.45 * bv);
        const pivL = m.lash_anchor_y - by0;
        const pasteY = (wipeY - by0 + 1.5) - pivL * squash;
        fctx.save();
        fctx.globalAlpha = clamp(alpha * luA, 0, 1);
        fctx.drawImage(this.images[`lash_upper_${side}`], fr.x0 + bx0, fr.y0 + by0, bw, bh, bx0 + shx, by0 + pasteY + shy, bw, bh * squash);
        fctx.restore();
      }
      const closedImg = this.fxImages[`eye_closed_calm_${side}`];
      if (swap > 0.02 && closedImg) {
        const cxL = em.center[0] - fr.x0 - cw / 2;
        const cyL = closeY - ch / 2 - 4;
        fctx.save();
        fctx.globalAlpha = clamp(alpha * swap, 0, 1);
        fctx.drawImage(closedImg, cxL + shx, cyL + shy, cw, ch);
        fctx.restore();
      }
    }
  }

  drawOverlayBlink(fctx, blinkVal) {
    if (blinkVal <= 0.06) return;
    const fr = this.manifest.face_rect;
    const [cw, ch] = this.manifest.fx.closed_eyes.size;
    for (const side of ["L", "R"]) {
      const em = this.manifest.eyes[side];
      const [ex0, ey0, ex1, ey1] = em.bbox;
      const [sr, sg, sb] = em.skin_rgb;
      const lx0 = ex0 - fr.x0 - 8;
      const ly0 = ey0 - fr.y0 - 6;
      const ew = (ex1 - ex0) + 16;
      const eh = (ey1 - ey0) + 14;
      const sweepH = Math.max(0, (eh * 0.95) * blinkVal);

      // Soft skin-matched upper eyelid curtain sweeps naturally over the studio eye overlay
      fctx.save();
      const grad = fctx.createLinearGradient(0, ly0 + sweepH - 6, 0, ly0 + sweepH + 4);
      grad.addColorStop(0, `rgb(${sr},${sg},${sb})`);
      grad.addColorStop(1, `rgba(${sr},${sg},${sb},0)`);
      fctx.fillStyle = `rgb(${sr},${sg},${sb})`;
      fctx.fillRect(lx0, ly0, ew, Math.max(0, sweepH - 5));
      fctx.fillStyle = grad;
      fctx.fillRect(lx0, ly0 + Math.max(0, sweepH - 6), ew, 10);

      // Crisp closed eyelash arc appears smoothly at the blink apex
      const lashA = smoothstep(0.55, 0.96, blinkVal);
      const closedImg = this.fxImages[`eye_closed_calm_${side}`];
      if (lashA > 0.02 && closedImg) {
        const cxLocal = em.center[0] - fr.x0;
        const cyLocal = em.center[1] - fr.y0 + 2;
        fctx.globalAlpha = lashA;
        fctx.drawImage(closedImg, cxLocal - cw / 2, cyLocal - ch / 2, cw, ch);
      }
      fctx.restore();
    }
  }

  composeFaceCanvas() {
    const fr = this.manifest.face_rect;
    const fctx = this.faceCtx;
    fctx.clearRect(0, 0, fr.w, fr.h);
    fctx.drawImage(this.images.head_base, fr.x0, fr.y0, fr.w, fr.h, 0, 0, fr.w, fr.h);

    const activePresetKey = this.tempPreset || this.basePreset;
    const defKey = this.getDefaultPresetKey();
    const targetP = this.exprPresets[activePresetKey] || this.exprPresets[defKey];

    const rubKey = this.exprRig?.headrub_preset || null;
    const rubImg = rubKey ? this.exprOverlays[rubKey] : null;
    const rubOverlayA = rubImg ? smoothstep(0.08, 0.72, this.rubIntensity) : 0.0;

    const curImg = this.exprOverlays[this.overlayCurKey] || null;
    const prevImg = this.exprOverlays[this.overlayPrevKey] || null;
    const ob = smoothstep(0, 1, this.overlayBlend);
    const exprOverlayA = clamp((curImg ? ob : 0) + (prevImg && prevImg !== curImg ? (1.0 - ob) : 0), 0, 1);
    const totalOverlayA = clamp(Math.max(exprOverlayA, rubOverlayA), 0, 1);

    // 1. Live split-eye gaze-tracking rig (drawn whenever neutral/base expression or mid-crossfade)
    if (totalOverlayA < 0.995) {
      const totalBlush = clamp((this.expr.blush || 0) + (rubImg ? 0 : this.rubIntensity * 0.80), 0, 1.15);
      const lineFactor = clamp(Math.max(this.expr.blushLines || 0, (totalBlush - 0.55) * 1.4), 0, 1.0);
      if (totalBlush > 0.02) {
        const drawCheek = (cx, cy) => {
          const lx = cx - fr.x0;
          const ly = cy - fr.y0;
          const g = fctx.createRadialGradient(lx, ly, 4, lx, ly, 46);
          g.addColorStop(0, `rgba(255, 108, 142, ${0.30 * totalBlush})`);
          g.addColorStop(0.65, `rgba(255, 130, 158, ${0.14 * totalBlush})`);
          g.addColorStop(1, "rgba(255, 118, 148, 0)");
          fctx.fillStyle = g;
          fctx.beginPath();
          fctx.arc(lx, ly, 46, 0, Math.PI * 2);
          fctx.fill();
          if (lineFactor > 0.05) {
            fctx.strokeStyle = `rgba(235, 86, 118, ${0.44 * lineFactor})`;
            fctx.lineWidth = 1.5;
            fctx.lineCap = "round";
            for (let k = -3; k <= 3; k++) {
              const bx = lx + k * 6.5;
              fctx.beginPath();
              fctx.moveTo(bx + 2.2, ly - 4.8);
              fctx.lineTo(bx - 2.2, ly + 4.8);
              fctx.stroke();
            }
          }
        };
        drawCheek(this.manifest.cheeks.L[0], this.manifest.cheeks.L[1]);
        drawCheek(this.manifest.cheeks.R[0], this.manifest.cheeks.R[1]);
      }

      this.renderEyeOntoFace(fctx, "L");
      this.renderEyeOntoFace(fctx, "R");

      const sweatAmt = clamp(this.expr.sweat || 0, 0, 1);
      if (sweatAmt > 0.02 && this.fxImages.fx_sweat) {
        const [sx0, sy0, sw, sh] = this.manifest.fx.sweat.box;
        const openX = Math.max(sx0, this.manifest.eyes.L.bbox[0] - 8);
        const openY = this.manifest.eyes.L.bbox[1] - 32;
        const bobY = Math.sin(this.time * 3.1) * 2.0;
        fctx.save();
        fctx.globalAlpha = sweatAmt;
        fctx.drawImage(this.fxImages.fx_sweat, openX - fr.x0, openY - fr.y0 + bobY, sw * 1.15, sh * 1.15);
        fctx.restore();
      }
    }

    // 2. Stage-0 Authentic Studio Upper-Face Expression Overlays (smooth crossfade + live per-expression eye rig!)
    if (totalOverlayA > 0.005) {
      const shiver = clamp(this.expr.shiver || 0, 0, 1);
      const shx = shiver > 0.04 ? Math.sin(this.time * 42) * 1.35 * shiver : 0;
      const shy = shiver > 0.04 ? Math.cos(this.time * 36) * 0.70 * shiver : 0;
      const nonRub = 1.0 - rubOverlayA;
      const effBlink = this.getEffectiveBlink();
      const prevP = this.overlayPrevKey ? this.exprPresets[this.overlayPrevKey] : null;
      if (targetP?.blinkable === false && this.debugBlink === null) {
        this.blinkState = "open";
        this.blinkTimer = 0;
        this.blinkValue = 0;
      }
      const canBlink = (targetP?.blinkable !== false) && rubOverlayA < 0.20 && (prevP?.blinkable !== false || ob > 0.78);
      const prevA = (prevImg && prevImg !== curImg) ? (1.0 - ob) * nonRub : 0;
      const curA = curImg ? ob * nonRub : 0;
      const prevHasRig = prevA > 0.008 && this.hasEyeRig(this.overlayPrevKey);
      const curHasRig = curA > 0.008 && this.hasEyeRig(this.overlayCurKey);

      if (prevA > 0.008) {
        fctx.save();
        fctx.globalAlpha = prevA;
        fctx.drawImage(prevImg, shx, shy, fr.w, fr.h);
        fctx.restore();
        if (prevHasRig) {
          const prevCanBlink = canBlink && prevP?.blinkable !== false;
          this.drawOverlayEyeRig(fctx, this.overlayPrevKey, prevCanBlink ? effBlink : 0, prevA, shx, shy);
        }
      }
      if (curA > 0.008) {
        fctx.save();
        fctx.globalAlpha = curA;
        fctx.drawImage(curImg, shx, shy, fr.w, fr.h);
        fctx.restore();
        if (curHasRig) {
          this.drawOverlayEyeRig(fctx, this.overlayCurKey, canBlink ? effBlink : 0, curA, shx, shy);
        }
      }
      if (rubImg && rubOverlayA > 0.008) {
        fctx.save();
        fctx.globalAlpha = rubOverlayA;
        fctx.drawImage(rubImg, 0, 0, fr.w, fr.h);
        fctx.restore();
      }

      // Legacy fallback for overlay expressions without per-expression eye_rig data
      if (!curHasRig && !prevHasRig && canBlink && effBlink > 0.06) {
        this.drawOverlayBlink(fctx, effBlink);
      }
    }

    // 3. Decoupled Transparent Madhouse Anime Mouths & 60 FPS Lip-Sync (NEVER double-rendered!)
    this.drawSmoothMouth(fctx);
  }

  // ---------- Unified Kinematic & WebGL2 ArtMesh Deformer Math (ZERO DETACHMENT) ----------

  evalBodyTransform(x, y, out) {
    const H = this.manifest.canvas.height;
    const pivotX = this.manifest.pivots.body_bottom[0];
    const chestY = this.manifest.chest_y || 820;
    const neckY = this.manifest.pivots.neck[1];
    const st = this.st;

    const v = clamp((H - y) / Math.max(200, H - neckY), 0, 1);
    const s = v * v * (3 - 2 * v);
    const chestBell = Math.exp(-Math.pow((y - chestY) / 220, 2));
    const dxChest = (x - pivotX) * 0.010 * st.breath01 * this.cfg.breathGain * chestBell;
    const dyBreath = -st.breath01 * 11.5 * this.cfg.breathGain * s;

    const bodyLeanX = st.bodyX * 13.0 * s;
    const shoulderPersp = 1.0 - ((x - pivotX) / 1400) * st.bodyX * 0.10 * s;
    const lx = (x - pivotX) * shoulderPersp + dxChest + bodyLeanX;
    const ly = y - H + dyBreath;

    const cosB = Math.cos(st.bodyZ * s);
    const sinB = Math.sin(st.bodyZ * s);
    out[0] = pivotX + lx * cosB - ly * sinB;
    out[1] = H + lx * sinB + ly * cosB;
    return out;
  }

  evalHeadTransform(x, y, depthZ, neckWorldX, neckWorldY, out, foreshortenScale = 1.0, stateOverride = null) {
    const [nx, ny] = this.manifest.pivots.neck;
    const [headCx, headCy] = this.manifest.head_center;
    const st = stateOverride || this.st;
    const mt = this.motionTuning || DEFAULT_MOTION_TUNING;

    const hx = x - headCx;
    const hy = y - headCy;
    const nxNorm = clamp(hx / 180, -1.6, 1.6);
    const nyNorm = clamp(hy / 180, -1.6, 1.6);

    const depthShiftX = depthZ * st.angX * mt.yaw_depth_gain;
    const depthShiftY = depthZ * st.angY * mt.pitch_depth_gain;
    const foreshortenX = 1.0 - nxNorm * st.angX * (mt.foreshorten_x * foreshortenScale);
    const foreshortenY = 1.0 - nyNorm * st.angY * (mt.foreshorten_y * foreshortenScale);
    const bowY = nxNorm * st.angX * st.angY * 4.8 + (1.0 - Math.min(1, nxNorm * nxNorm)) * st.angY * 3.6 * Math.max(0, depthZ);
    const bowX = -nyNorm * st.angX * 3.2 * (0.4 + Math.max(0, depthZ));

    const wx = headCx + hx * foreshortenX + depthShiftX + bowX;
    const wy = headCy + hy * foreshortenY + depthShiftY + bowY;

    const totalRot = st.angZ + st.bodyZ * 0.7;
    const cosH = Math.cos(totalRot);
    const sinH = Math.sin(totalRot);
    const rx = wx - nx;
    const ry = wy - ny;

    const nodX = st.angX * 4.8;
    const nodY = st.angY * 4.2 + st.bounceY;

    out[0] = neckWorldX + nodX + rx * cosH - ry * sinH;
    out[1] = neckWorldY + nodY + rx * sinH + ry * cosH;
    return out;
  }

  updateAllMeshes() {
    const [nx, ny] = this.manifest.pivots.neck;
    const [headCx, headCy] = this.manifest.head_center;
    const neckWorld = [0, 0];
    this.evalBodyTransform(nx, ny, neckWorld);
    const neckWX = neckWorld[0];
    const neckWY = neckWorld[1];

    const st = this.st;
    const mt = this.motionTuning || DEFAULT_MOTION_TUNING;
    const tmpA = [0, 0];
    const tmpB = [0, 0];

    for (const { def, mesh } of this.meshEntries) {
      if (def.extraGroup && !this.extraState[def.extraGroup]) continue;
      const r = mesh.restPos;
      const c = mesh.curPos;
      const role = def.role;

      if (role === "body") {
        for (let i = 0; i < r.length; i += 2) {
          const x = r[i], y = r[i + 1];
          this.evalBodyTransform(x, y, tmpA);
          const hemMask = smoothstep(def.y0 + def.h * 0.35, def.y0 + def.h * 0.85, y);
          const edgeDist = Math.abs(x - headCx) / 450;
          const rippleX = Math.sin(this.time * 1.5 - y * 0.004) * 2.2 * hemMask * edgeDist * this.cfg.hairGain;
          c[i] = tmpA[0] + rippleX;
          c[i + 1] = tmpA[1];
        }
      } else if (role === "face") {
        const neckStart = ny - 15;
        const neckEnd = ny + 65;
        const puff = clamp(this.expr.cheekPuff || 0, 0, 1.2);
        const puffR = mt.cheek_puff_radius;
        const cL = this.manifest.cheeks?.L || [headCx - 100, headCy + 60];
        const cR = this.manifest.cheeks?.R || [headCx + 100, headCy + 60];
        const pLx = cL[0] - mt.cheek_puff_offset_x, pLy = cL[1] + mt.cheek_puff_offset_y;
        const pRx = cR[0] + mt.cheek_puff_offset_x, pRy = cR[1] + mt.cheek_puff_offset_y;
        for (let i = 0; i < r.length; i += 2) {
          const x = r[i], y = r[i + 1];
          let px0 = x, py0 = y;
          if (puff > 0.01) {
            const dL = Math.hypot(x - pLx, y - pLy);
            if (dL < puffR) {
              const f = Math.pow(1.0 - dL / puffR, 1.6) * puff;
              px0 -= mt.cheek_puff_dx * f;
              py0 += mt.cheek_puff_dy * f;
            }
            const dR = Math.hypot(x - pRx, y - pRy);
            if (dR < puffR) {
              const f = Math.pow(1.0 - dR / puffR, 1.6) * puff;
              px0 += mt.cheek_puff_dx * f;
              py0 += mt.cheek_puff_dy * f;
            }
          }
          const dx = (px0 - headCx) / 145;
          const dy = (py0 - headCy) / 155;
          const dome = Math.max(0, 1.0 - (dx * dx + dy * dy));
          const neckPin = 1.0 - smoothstep(neckStart, neckEnd, y);
          this.evalHeadTransform(px0, py0, mt.face_dome * dome * neckPin, neckWX, neckWY, tmpA);
          if (y > neckStart) {
            const nt = smoothstep(neckStart, neckEnd, y);
            this.evalBodyTransform(x, y, tmpB);
            c[i] = tmpA[0] * (1 - nt) + tmpB[0] * nt;
            c[i + 1] = tmpA[1] * (1 - nt) + tmpB[1] * nt;
          } else {
            c[i] = tmpA[0];
            c[i + 1] = tmpA[1];
          }
        }
      } else if (role === "ahoge") {
        // Root strictly locked (w=0), tip rotates/stretches gracefully along arc_radius!
        const ahCfg = this.manifest.ahoge || {};
        const [arx, ary] = ahCfg.root || [headCx, def.y0 + def.h - 20];
        const arcR = Math.max(40, ahCfg.arc_radius || 220);
        const depthZ = ahCfg.depth_z ?? 0.08;
        const rot = clamp(st.ahogeRot || 0, -0.65, 0.55);
        const str = clamp(st.ahogeStretch || 0, -0.18, 0.36);
        for (let i = 0; i < r.length; i += 2) {
          const x = r[i], y = r[i + 1];
          const dx = x - arx, dy = y - ary;
          const dist = Math.hypot(dx, dy);
          const w = smoothstep(0.0, 1.0, Math.max(0, dist - 8) / arcR);
          const ang = rot * w;
          const ca = Math.cos(ang), sa = Math.sin(ang);
          const lx = dx * (1.0 - str * 0.12 * w);
          const ly = dy * (1.0 + str * w);
          const ax = arx + lx * ca - ly * sa;
          const ay = ary + lx * sa + ly * ca;
          this.evalHeadTransform(ax, ay, depthZ, neckWX, neckWY, tmpA);
          c[i] = tmpA[0];
          c[i + 1] = tmpA[1];
        }
      } else if (role === "halo") {
        const hlCfg = this.manifest.extras?.halo || {};
        const [ax, ay] = def.anchor || hlCfg.anchor || [headCx, def.y0 + def.h * 0.5];
        const bobY = this.debugPose?.lockIdle ? 0 : Math.sin(this.time * (hlCfg.bob_freq || 1.9)) * (hlCfg.bob_amp || 5.5);
        const lagSt = { ...st, angX: st.haloX ?? st.angX, angY: st.haloY ?? st.angY, angZ: st.haloZ ?? st.angZ };
        this.evalHeadTransform(ax, ay, def.depth_z ?? 0.08, neckWX, neckWY, tmpA, 0.25, lagSt);
        const totalRot = lagSt.angZ + st.bodyZ * 0.6;
        const ca = Math.cos(totalRot), sa = Math.sin(totalRot);
        for (let i = 0; i < r.length; i += 2) {
          const dx = r[i] - ax, dy = r[i + 1] - ay;
          c[i] = tmpA[0] + dx * ca - dy * sa;
          c[i + 1] = tmpA[1] + bobY + dx * sa + dy * ca;
        }
      } else if (role === "rigid_accessory") {
        // Strictly rigid to skull anchor — zero stretching or bang-tip bending!
        const [ax, ay] = def.anchor || [def.x0 + def.w * 0.5, def.y0 + def.h * 0.5];
        this.evalHeadTransform(ax, ay, def.depth_z ?? 0.24, neckWX, neckWY, tmpA, 0.0);
        const totalRot = st.angZ + st.bodyZ * 0.7;
        const ca = Math.cos(totalRot), sa = Math.sin(totalRot);
        for (let i = 0; i < r.length; i += 2) {
          const dx = r[i] - ax, dy = r[i + 1] - ay;
          c[i] = tmpA[0] + dx * ca - dy * sa;
          c[i + 1] = tmpA[1] + dx * sa + dy * ca;
        }
      } else if (role === "back_hair") {
        // 100% Scalp-welded at upper head, silky 3-stage cascaded spring tips!
        const scalpEnd = headCy + 55;
        const tipY = def.y0 + def.h;
        for (let i = 0; i < r.length; i += 2) {
          const x = r[i], y = r[i + 1];
          const pNorm = clamp((y - scalpEnd) / Math.max(120, tipY - scalpEnd), 0, 1);
          const hangT = smoothstep(0.0, 0.65, pNorm);
          const scalpWeld = 1.0 - hangT * 0.55; // Keep strong upper head follow so twin-tails stay glued to ties!
          const depthZ = mt.back_hair_depth * smoothstep(0.15, 0.85, pNorm);

          this.evalHeadTransform(x, y, depthZ, neckWX, neckWY, tmpA);
          this.evalBodyTransform(x, y, tmpB);

          let wx = tmpA[0] * scalpWeld + tmpB[0] * (1.0 - scalpWeld);
          let wy = tmpA[1] * scalpWeld + tmpB[1] * (1.0 - scalpWeld);

          const w1 = smoothstep(0.02, 0.45, pNorm);
          const w2 = smoothstep(0.20, 0.78, pNorm);
          const w3 = smoothstep(0.45, 1.0, pNorm);
          const xPhase = (x - headCx) * 0.0055;
          const breeze = this.debugPose?.lockIdle ? 0 : Math.sin(this.time * 1.85 - pNorm * 2.8 + xPhase) * 3.8 * pNorm * pNorm * this.cfg.hairGain;
          const pendX = (st.b1 * 0.36 * w1 + st.b2 * 0.42 * w2 + st.b3 * 0.38 * w3) * pNorm + breeze;
          const pendY = Math.abs(pendX) * 0.032 * pNorm;

          c[i] = wx + pendX;
          c[i + 1] = wy + pendY;
        }
      } else if (role === "front_hair") {
        // Root 100% welded to crown/forehead, gentle bangs tip sway!
        const rootY = def.y0 + def.h * 0.10;
        const tipY = def.y0 + def.h;
        for (let i = 0; i < r.length; i += 2) {
          const x = r[i], y = r[i + 1];
          const t = clamp((y - rootY) / Math.max(80, tipY - rootY), 0, 1);
          const depthZ = mt.front_hair_depth_base + (mt.front_hair_depth_tip - mt.front_hair_depth_base) * smoothstep(0.05, 0.85, t);
          this.evalHeadTransform(x, y, depthZ, neckWX, neckWY, tmpA);

          const w1 = smoothstep(0.14, 0.68, t);
          const w2 = smoothstep(0.42, 1.0, t);
          const tipWave = this.debugPose?.lockIdle ? 0 : Math.sin(this.time * 2.35 - t * 2.4 + (x - headCx) * 0.008) * 1.5 * t * t * this.cfg.hairGain;
          const bendX = (st.fg1 * 0.32 * w1 + st.fg2 * 0.42 * w2) * t + tipWave;

          c[i] = tmpA[0] + bendX;
          c[i + 1] = tmpA[1] + Math.abs(bendX) * 0.025 * t;
        }
      } else if (role === "earwear") {
        // Top earlobes welded 100% to evalHeadTransform; bottom ruby pendulums swing gracefully!
        const rootY = def.y0 + 10;
        const tipY = def.y0 + def.h;
        for (let i = 0; i < r.length; i += 2) {
          const x = r[i], y = r[i + 1];
          const t = clamp((y - rootY) / Math.max(30, tipY - rootY), 0, 1);
          this.evalHeadTransform(x, y, 0.02, neckWX, neckWY, tmpA);
          const swing = (st.ear1 * 0.65 + (this.debugPose?.lockIdle ? 0 : Math.sin(this.time * 2.6 + (x < headCx ? 0 : 0.7)) * 2.4 * this.cfg.hairGain)) * t * t;
          c[i] = tmpA[0] + swing;
          c[i + 1] = tmpA[1] + Math.abs(swing) * 0.05 * t;
        }
      } else if (role === "ears") {
        for (let i = 0; i < r.length; i += 2) {
          this.evalHeadTransform(r[i], r[i + 1], -0.05, neckWX, neckWY, tmpA);
          c[i] = tmpA[0];
          c[i + 1] = tmpA[1];
        }
      } else {
        // headwear / crown / accessories welded tightly to head (data-driven foreshortening damp avoids stretching clips!)
        for (let i = 0; i < r.length; i += 2) {
          const wingDist = smoothstep(60, 220, Math.abs(r[i] - headCx));
          const depthZ = 0.08 * (1 - wingDist) - 0.12 * wingDist;
          this.evalHeadTransform(r[i], r[i + 1], depthZ, neckWX, neckWY, tmpA, mt.headwear_foreshorten_scale);
          c[i] = tmpA[0];
          c[i + 1] = tmpA[1];
        }
      }
    }

    // Gentle synchronized breeze sway for foreground scene foliage (shares phase with back_hair!)
    if (this.extraState.scene && this.sceneMeshes?.fg) {
      const fg = this.sceneMeshes.fg;
      const [pxF, pyF] = this.sceneMeshes.fgPivot || [this.manifest.canvas.width, 0];
      const ang = this.debugPose?.lockIdle ? 0 : Math.sin(this.time * 1.85) * 0.018 * this.cfg.hairGain;
      const r = fg.restPos, c = fg.curPos;
      for (let i = 0; i < r.length; i += 2) {
        const dx = r[i] - pxF, dy = r[i + 1] - pyF;
        const w = clamp(Math.hypot(dx, dy) / 680, 0, 1);
        const a = ang * w * w;
        const ca = Math.cos(a), sa = Math.sin(a);
        c[i] = pxF + dx * ca - dy * sa;
        c[i + 1] = pyF + dx * sa + dy * ca;
      }
    }
  }

  // ---------- Particles & Lighting ----------

  seedAmbientParticles() {
    this.particlesBack = [];
    this.particlesFront = [];
    for (let i = 0; i < 16; i++) this.spawnAmbientOne(true);
  }

  spawnAmbientOne(randomY = false) {
    const theme = this.manifest?.theme || {};
    const c1 = theme.particle_primary || [0.78, 0.90, 1.0];
    const c2 = theme.particle_secondary || [1.0, 0.86, 0.52];
    const isPetal = theme.particle_kind === "petal" && Math.random() < 0.45;
    const isFront = Math.random() < 0.32;
    const list = isFront ? this.particlesFront : this.particlesBack;
    if (list.length > 70) return;
    const col = Math.random() < 0.55 ? c1 : c2;
    list.push({
      x: 120 + Math.random() * 1040,
      y: randomY ? (120 + Math.random() * 1440) : (isPetal ? 60 + Math.random() * 160 : 1540 + Math.random() * 80),
      vx: (Math.random() - 0.5) * 24,
      vy: isPetal ? (22 + Math.random() * 24) : -(16 + Math.random() * 30),
      size: isPetal ? (15 + Math.random() * 12) : (7 + Math.random() * 9),
      rot: Math.random() * Math.PI * 2,
      vrot: (Math.random() - 0.5) * 1.6,
      kind: isPetal ? 1 : (Math.random() < 0.45 ? 2 : 0),
      r: col[0], g: col[1], b: col[2],
      baseA: 0.30 + Math.random() * 0.24, a: 0,
      age: randomY ? Math.random() * 5 : 0, life: 6.5 + Math.random() * 4.5,
      swayFreq: 0.9 + Math.random() * 1.3, swayAmp: 12 + Math.random() * 22, phase: Math.random() * Math.PI * 2,
    });
  }

  spawnParticles(type, cx, cy, count = 12) {
    if (!this.cfg.particlesEnabled) return;
    const theme = this.manifest?.theme || {};
    const c1 = theme.particle_primary || [0.8, 0.9, 1.0];
    for (let i = 0; i < count; i++) {
      const ang = Math.random() * Math.PI * 2;
      const isAngry = type === "angry";
      const isSparkle = type === "sparkle";
      const isSoft = type === "soft";
      const spd = isAngry ? (90 + Math.random() * 120) : (isSparkle ? (35 + Math.random() * 55) : 0);
      this.particlesFront.push({
        x: cx + (Math.random() - 0.5) * 220,
        y: cy + (Math.random() - 0.5) * 100,
        vx: isAngry || isSparkle ? Math.cos(ang) * spd : (Math.random() - 0.5) * 35,
        vy: isAngry ? Math.sin(ang) * spd - 40 : (isSoft ? -(22 + Math.random() * 26) : -(45 + Math.random() * 62)),
        size: isSparkle ? (10 + Math.random() * 10) : (12 + Math.random() * 11),
        rot: Math.random() * Math.PI,
        vrot: (Math.random() - 0.5) * (isSparkle ? 4.2 : 2.4),
        kind: isSoft ? 0 : 2,
        r: isAngry ? 1.0 : (isSparkle ? 1.0 : c1[0]),
        g: isAngry ? 0.25 : (isSparkle ? 0.94 : c1[1]),
        b: isAngry ? 0.38 : (isSparkle ? 0.62 : c1[2]),
        baseA: 0.80, a: 0.80, age: 0, life: isAngry ? 0.8 : 1.5,
        swayFreq: 2.0, swayAmp: 16, phase: Math.random() * 6,
      });
    }
  }

  // ---------- Frame Update ----------

  triggerBlink() {
    this.blinkState = "closing";
    this.blinkTimer = 0;
  }

  setBaseExpression(key) {
    if (!this.exprPresets[key]) return;
    this.basePreset = key;
    this.tempPreset = null;
    this.tempPresetTimer = 0;
    this.manualMouth = null;
    document.querySelectorAll(".expr-btn").forEach((b) => b.classList.toggle("active", b.dataset.expr === key));
    const p = this.exprPresets[key];
    document.getElementById("state-pill").textContent = `${p.code || key.toUpperCase()} · ${p.label || key}`;
  }

  triggerTempExpression(key, dur = 5.0) {
    if (!this.exprPresets[key]) return;
    this.tempPreset = key;
    this.tempPresetTimer = dur;
    document.querySelectorAll(".expr-btn").forEach((b) => b.classList.toggle("active", b.dataset.expr === key));
  }

  update(dt) {
    this.time += dt;
    if (this.pokeResetTimer > 0) {
      this.pokeResetTimer = Math.max(0, this.pokeResetTimer - dt);
      if (this.pokeResetTimer === 0) this.pokeCount = 0;
    }

    // Advance multi-stage choreography timeline synchronized to real audio playback
    this.stepChoreographyTimeline(dt);

    if (this.tempPresetTimer > 0 && !this.activeTimeline) {
      this.tempPresetTimer = Math.max(0, this.tempPresetTimer - dt);
      if (this.tempPresetTimer === 0) {
        this.tempPreset = null;
        this.activeSpeechTone = null;
        this.setBaseExpression(this.basePreset);
      }
    }

    const rubTarget = this.isHeadRubbing ? 1.0 : 0.0;
    this.rubIntensity += (rubTarget - this.rubIntensity) * Math.min(1, dt * (this.isHeadRubbing ? 6.5 : 4.0));
    if (!this.isHeadRubbing) this.spRubTilt.target = 0;
    const rubTilt = this.spRubTilt.step(dt);

    const activePresetKey = this.tempPreset || this.basePreset;
    const defKey = this.getDefaultPresetKey();
    const targetP = this.exprPresets[activePresetKey] || this.exprPresets[defKey];
    const rp = this.reactionProfile || { param_blend_rate: 8.5, overlay_fade_in_s: 0.154, overlay_fade_out_s: 0.22 };
    const pRate = clamp(Number(targetP?.transition?.blend_rate ?? rp.param_blend_rate) || rp.param_blend_rate, 1.5, 24.0);
    const blendRate = Math.min(1, dt * pRate);
    for (const k of EXPR_KEYS) {
      this.expr[k] = lerp(this.expr[k] ?? 0, targetP[k] ?? 0, blendRate);
    }

    // Smooth 60 FPS crossfade between authentic studio expression overlays (speed scaled by reactionProfile / transition)
    if (activePresetKey !== this.overlayCurKey) {
      this.overlayPrevKey = this.overlayCurKey;
      this.overlayCurKey = activePresetKey;
      this.overlayBlend = 0.0;
      const ahP = targetP?.ahoge;
      if (ahP) {
        if (ahP.impulse_rad) this.spAhogeRot.impulse(ahP.impulse_rad);
        if (ahP.impulse_stretch) this.spAhogeStretch.impulse(ahP.impulse_stretch);
      }
    }
    this.breathScaleCur = lerp(this.breathScaleCur, targetP?.breathScale ?? 1.0, blendRate);
    const returningToBase = activePresetKey === defKey && !targetP?.overlay;
    const prevP = this.overlayPrevKey ? this.exprPresets[this.overlayPrevKey] : null;
    const fadeS = returningToBase
      ? clamp(Number(prevP?.transition?.overlay_fade_out_s ?? rp.overlay_fade_out_s) || rp.overlay_fade_out_s, 0.05, 1.2)
      : clamp(Number(targetP?.transition?.overlay_fade_in_s ?? rp.overlay_fade_in_s) || rp.overlay_fade_in_s, 0.05, 1.0);
    this.overlayBlend = Math.min(1.0, this.overlayBlend + dt / fadeS);

    // Idle mouth crossfade (auto-switches to headrub cozy mouth while rubbing head!)
    const rubKey = this.exprRig?.headrub_preset || null;
    const rubMouth = rubKey && this.rubIntensity > 0.35 ? this.exprPresets[rubKey]?.mouth : null;
    const wantMouth = this.manualMouth || rubMouth || targetP.mouth || "mouth_closed";
    if (wantMouth !== this.idleMouthCur) {
      this.idleMouthPrev = this.idleMouthCur;
      this.idleMouthCur = wantMouth;
      this.idleMouthBlend = 0.0;
    }
    this.idleMouthBlend = Math.min(1.0, this.idleMouthBlend + dt * 7.5);

    // Blink state machine (cadence scaled by personality idle_and_proactivity)
    if (this.debugBlink !== null) {
      this.blinkState = "open";
      this.blinkTimer = 0;
      this.blinkValue = clamp(this.debugBlink, 0, 1);
    } else if (targetP?.blinkable === false) {
      this.blinkState = "open";
      this.blinkTimer = 0;
      this.blinkValue = 0;
    } else {
      if (this.cfg.autoBlink && this.blinkState === "open" && this.time >= this.nextBlinkAt) {
        this.triggerBlink();
        const bSpan = Math.max(0.8, this.idleProfile.blink_interval_max - this.idleProfile.blink_interval_min);
        this.nextBlinkAt = this.time + this.idleProfile.blink_interval_min + Math.random() * bSpan;
      }
      if (this.blinkState === "closing") {
        this.blinkTimer += dt;
        this.blinkValue = smoothstep(0, 0.085, this.blinkTimer);
        if (this.blinkTimer >= 0.085) { this.blinkState = "opening"; this.blinkTimer = 0; }
      } else if (this.blinkState === "opening") {
        this.blinkTimer += dt;
        this.blinkValue = 1.0 - smoothstep(0, 0.13, this.blinkTimer);
        if (this.blinkTimer >= 0.13) { this.blinkState = "open"; this.blinkValue = 0; }
      }
    }

    // Breathing + Head & Body kinematics (personality-driven idle cadence)
    const ip = this.idleProfile;
    const mt = this.motionTuning || DEFAULT_MOTION_TUNING;
    const dp = this.debugPose;
    const lockIdle = Boolean(dp?.lockIdle);
    const breath01 = (lockIdle ? 0.0 : (0.5 + 0.5 * Math.sin(this.time * ip.breath_speed)) * ip.breath_amp) * this.breathScaleCur;
    const px = this.cfg.gazeEnabled ? this.pointerNormX : 0;
    const py = this.cfg.gazeEnabled ? this.pointerNormY : 0;
    const nod = this.spSpeechNod.step(dt);

    if (dp?.lockHead) {
      this.spAngX.target = dp.yaw ?? 0;
      this.spAngY.target = dp.pitch ?? 0;
      this.spAngZ.target = dp.tilt ?? 0;
      this.spBodyX.target = dp.bodyX ?? 0;
      this.spBodyZ.target = dp.bodyZ ?? 0;
    } else {
      const sway = lockIdle ? 0 : ip.head_sway_amp;
      this.spAngX.target = px * 0.95 * this.cfg.parallaxGain + Math.sin(this.time * 0.62) * sway;
      this.spAngY.target = py * 0.72 * this.cfg.parallaxGain + this.expr.headPitch + nod * mt.speech_end_nod_pitch + Math.sin(this.time * 0.45 + 0.8) * (sway * 0.55);
      this.spAngZ.target = px * mt.yaw_tilt_ratio + this.expr.headTilt + rubTilt + Math.sin(this.time * 0.52) * (sway * 0.085);
      this.spBodyX.target = px * 0.45;
      this.spBodyZ.target = px * 0.018;
    }

    const snapSpring = (sp) => { sp.value = sp.target; sp.velocity = 0; return sp.value; };
    const angX = dp?.snap ? snapSpring(this.spAngX) : this.spAngX.step(dt);
    const angY = dp?.snap ? snapSpring(this.spAngY) : this.spAngY.step(dt);
    const angZ = dp?.snap ? snapSpring(this.spAngZ) : this.spAngZ.step(dt);
    const bodyX = dp?.snap ? snapSpring(this.spBodyX) : this.spBodyX.step(dt);
    const bodyZ = dp?.snap ? snapSpring(this.spBodyZ) : this.spBodyZ.step(dt);
    const bounceY = (dp?.snap ? 0 : this.spReactBounce.step(dt) * 0.08) + (dp?.lockHead ? 0 : nod * mt.speech_end_nod_bounce * 0.45);

    // Gaze springs (clamped cleanly inside sclera)
    const gpx = dp && dp.gazeX !== undefined ? dp.gazeX : px;
    const gpy = dp && dp.gazeY !== undefined ? dp.gazeY : py;
    this.spGazeX.target = clamp(gpx * 8.5 + (dp && dp.gazeX !== undefined ? 0 : this.expr.gazeAvertX), -10.5, 10.5);
    this.spGazeY.target = clamp(gpy * 5.2 + (dp && dp.gazeY !== undefined ? 0 : this.expr.gazeAvertY), -6.5, 6.5);
    if (dp?.snap) { snapSpring(this.spGazeX); snapSpring(this.spGazeY); }
    else { this.spGazeX.step(dt); this.spGazeY.step(dt); }

    // 3-Stage Cascaded Hair & Earring Spring Chain!
    const hg = this.cfg.hairGain;
    const headDrive = (-this.spAngX.velocity * 4.5 - this.spAngZ.velocity * 95.0) * hg;
    this.spBack1.target = -angX * 12.0 * hg + headDrive * 0.15;
    const b1 = dp?.snap ? snapSpring(this.spBack1) : this.spBack1.step(dt);
    this.spBack2.target = b1 * 1.12;
    const b2 = dp?.snap ? snapSpring(this.spBack2) : this.spBack2.step(dt);
    this.spBack3.target = b2 * 1.08;
    const b3 = dp?.snap ? snapSpring(this.spBack3) : this.spBack3.step(dt);

    this.spFront1.target = -angX * 5.0 * hg + headDrive * 0.08;
    const fg1 = dp?.snap ? snapSpring(this.spFront1) : this.spFront1.step(dt);
    this.spFront2.target = fg1 * 1.05;
    const fg2 = dp?.snap ? snapSpring(this.spFront2) : this.spFront2.step(dt);

    this.spEar1.target = -angZ * 180.0 * hg + headDrive * 0.22;
    const ear1 = dp?.snap ? snapSpring(this.spEar1) : this.spEar1.step(dt);

    // Ahoge secondary spring & lagged halo springs (data-driven per character)
    const ahCfg = this.manifest.ahoge || null;
    const ahTarget = targetP?.ahoge || {};
    const ahSway = (!ahCfg || lockIdle) ? 0 : Math.sin(this.time * (ahCfg.idle_freq || 2.35)) * (ahCfg.idle_sway_rad || 0.04) * hg;
    const ahDrive = ahCfg ? clamp(-this.spAngX.velocity * 0.045 - this.spAngZ.velocity * 0.35, -0.18, 0.18) * hg : 0;
    this.spAhogeRot.target = (ahTarget.lift_rad || 0) + ahSway + ahDrive;
    this.spAhogeStretch.target = (ahTarget.stretch_y || 0);
    const ahogeRot = dp?.snapAhoge ? snapSpring(this.spAhogeRot) : this.spAhogeRot.step(dt);
    const ahogeStretch = dp?.snapAhoge ? snapSpring(this.spAhogeStretch) : this.spAhogeStretch.step(dt);

    this.spHaloX.target = angX;
    this.spHaloY.target = angY;
    this.spHaloZ.target = angZ;
    const haloX = dp?.snap ? snapSpring(this.spHaloX) : this.spHaloX.step(dt);
    const haloY = dp?.snap ? snapSpring(this.spHaloY) : this.spHaloY.step(dt);
    const haloZ = dp?.snap ? snapSpring(this.spHaloZ) : this.spHaloZ.step(dt);

    // 3-Band Spectral-Formant Lip-Sync Analyzer (Real Audio OR Smooth Multi-Syllable Demo)
    let isSpeaking = false;
    let rawOpen = 0, targetRound = 0.35, targetWide = 0.45;
    if (this.audioPlaying && this.analyser && this.audioData && this.audioFreq) {
      isSpeaking = true;
      this.analyser.getByteTimeDomainData(this.audioData);
      this.analyser.getByteFrequencyData(this.audioFreq);
      let sumSq = 0;
      for (let i = 0; i < this.audioData.length; i++) {
        const v = (this.audioData[i] - 128) / 128;
        sumSq += v * v;
      }
      const rms = Math.sqrt(sumSq / this.audioData.length);
      this.smoothedRms += (rms - this.smoothedRms) * Math.min(1, dt * 18);
      this.speechPeakEnv = rms > this.speechPeakEnv
        ? lerp(this.speechPeakEnv, rms, Math.min(1, dt * 14))
        : Math.max(0.055, this.speechPeakEnv * Math.pow(0.68, dt));

      const sr = this.audioCtx?.sampleRate || 48000;
      const binHz = sr / this.analyser.fftSize;
      const bandAvg = (lo, hi) => {
        const i0 = Math.max(1, Math.floor(lo / binHz));
        const i1 = Math.min(this.audioFreq.length - 1, Math.ceil(hi / binHz));
        let acc = 0;
        for (let i = i0; i <= i1; i++) acc += this.audioFreq[i] / 255;
        return acc / Math.max(1, i1 - i0 + 1);
      };
      const fLow = bandAvg(150, 750), fMid = bandAvg(750, 1950), fHigh = bandAvg(1950, 4800);
      const normRms = clamp((rms - mt.speech_pause_rms * 0.9) / Math.max(0.045, this.speechPeakEnv * 0.92), 0, 1);
      const specOpen = clamp((fLow * 1.15 + fMid * 0.72) * 1.35, 0, 1);
      rawOpen = rms < mt.speech_pause_rms ? 0.0 : Math.pow(clamp(normRms * 0.62 + specOpen * 0.48, 0, 1), 0.78);
      const tot = fLow + fMid + fHigh + 0.001;
      targetRound = clamp(((fLow * 0.55 + fMid * 0.95) / tot) * 1.45 - 0.30, 0, 1);
      targetWide = clamp(((fHigh * 1.35 + fMid * 0.25) / tot) * 1.65, 0, 1);
    } else if (this.demoTalkTimer > 0) {
      isSpeaking = true;
      this.demoTalkTimer = Math.max(0, this.demoTalkTimer - dt);
      const phrase = smoothstep(-0.35, 0.25, Math.sin(this.time * 2.4));
      const syl = Math.max(0, Math.sin(this.time * 13.5) * 0.55 + Math.sin(this.time * 7.8 + 1.1) * 0.45);
      rawOpen = clamp(syl * phrase * 1.05, 0, 1);
      targetRound = 0.5 + 0.45 * Math.sin(this.time * 4.7);
      targetWide = 0.5 + 0.45 * Math.cos(this.time * 5.9);
    }
    const envRate = rawOpen > this.speechOpenEnv ? 28.0 : mt.speech_close_rate;
    this.speechOpenEnv += (rawOpen - this.speechOpenEnv) * Math.min(1, dt * envRate);
    // Phrase-end subtle nod/straighten-up (never per syllable!)
    const hasVoice = isSpeaking && rawOpen > 0.08;
    if (hasVoice) {
      this.speechActiveAccum += dt;
      this.speechPauseAccum = 0;
    } else if (isSpeaking) {
      this.speechPauseAccum += dt;
      if (this.speechPauseAccum >= 0.14 && this.speechActiveAccum >= 0.35) {
        if (mt.speech_end_nod_pitch || mt.speech_end_nod_bounce) this.spSpeechNod.impulse(10.0);
        this.speechActiveAccum = 0;
      }
    } else if (this.wasSpeaking) {
      if (this.speechActiveAccum >= 0.22 && (mt.speech_end_nod_pitch || mt.speech_end_nod_bounce)) {
        this.spSpeechNod.impulse(10.0);
      }
      this.speechActiveAccum = 0;
      this.speechPauseAccum = 0;
    }
    this.wasSpeaking = isSpeaking;
    this.spMouthOpen.target = this.speechOpenEnv;
    this.spMouthRound.target = targetRound;
    this.spMouthWide.target = targetWide;
    this.spMouthOpen.step(dt);
    this.spMouthRound.step(dt);
    this.spMouthWide.step(dt);
    this.talkBlend += ((isSpeaking ? 1 : 0) - this.talkBlend) * Math.min(1, dt * (isSpeaking ? 16 : 9));

    // Lighting & Particles
    const baseL = LIGHT_PRESETS[this.cfg.lightPreset] || LIGHT_PRESETS.moonlight;
    let lx = baseL.lightPos[0] + Math.sin(this.time * 0.45) * 85 + px * 130;
    let ly = baseL.lightPos[1] + Math.cos(this.time * 0.35) * 50 + py * 75;
    if (this.cfg.lightPreset === "cursor") { lx = 640 + px * 600; ly = 560 + py * 520; }
    const lr = Math.min(1, dt * 5.0);
    this.curLight.lightPos[0] = lerp(this.curLight.lightPos[0], lx, lr);
    this.curLight.lightPos[1] = lerp(this.curLight.lightPos[1], ly, lr);
    for (let i = 0; i < 3; i++) {
      this.curLight.rimColor[i] = lerp(this.curLight.rimColor[i], baseL.rimColor[i], lr);
      this.curLight.counterRimColor[i] = lerp(this.curLight.counterRimColor[i], baseL.counterRimColor[i], lr);
      this.curLight.ambientTint[i] = lerp(this.curLight.ambientTint[i], baseL.ambientTint[i], lr);
    }

    if (this.isHeadRubbing && this.cfg.particlesEnabled) {
      this.rubParticleTimer -= dt;
      if (this.rubParticleTimer <= 0) {
        this.rubParticleTimer = 0.14;
        this.spawnParticles("headrub", this.manifest.head_center[0], this.manifest.head_center[1] - 60, 2);
      }
    }
    if (this.cfg.particlesEnabled) {
      this.ambientSpawnTimer -= dt;
      if (this.ambientSpawnTimer <= 0 && this.particlesBack.length + this.particlesFront.length < 24) {
        this.ambientSpawnTimer = 0.50;
        this.spawnAmbientOne(false);
      }
    }
    const stepP = (list) => {
      for (let i = list.length - 1; i >= 0; i--) {
        const p = list[i];
        p.age += dt;
        if (p.age >= p.life) { list.splice(i, 1); continue; }
        p.x += (p.vx + Math.sin(this.time * p.swayFreq + p.phase) * p.swayAmp) * dt;
        p.y += p.vy * dt;
        p.rot += p.vrot * dt;
        const u = p.age / p.life;
        p.a = p.baseA * smoothstep(0, 0.16, u) * (1.0 - smoothstep(0.68, 1.0, u));
      }
    };
    stepP(this.particlesBack);
    stepP(this.particlesFront);

    this.st = { breath01, bodyX, bodyZ, angX, angY, angZ, bounceY, b1, b2, b3, fg1, fg2, ear1, ahogeRot, ahogeStretch, haloX, haloY, haloZ };

    // Optional opt-in proactive idle greeting (disabled unless profile.idle_and_proactivity.proactive_enabled === true)
    if (
      ip.proactive_enabled &&
      !document.hidden &&
      this.ai.online &&
      !this.ai.busy &&
      !this.audioPlaying &&
      this.demoTalkTimer <= 0 &&
      !this.activeTimeline &&
      !this.isHeadRubbing &&
      this.time - this.lastInteractionTime >= ip.proactive_interval_s
    ) {
      this.lastInteractionTime = this.time;
      this.ai.sendInteraction("idle_long", { label: "主动轻声招呼" });
    }
  }

  render() {
    if (!this.ready) return;
    this.composeFaceCanvas();
    this.renderer.updateTexture(this.faceTexture, this.faceCanvas);
    this.updateAllMeshes();

    this.renderer.setLighting({
      lightPos: this.curLight.lightPos,
      rimColor: this.curLight.rimColor,
      counterRimColor: this.curLight.counterRimColor,
      ambientTint: this.curLight.ambientTint,
      rimIntensity: this.cfg.rimGain,
      sheenIntensity: this.cfg.sheenGain,
      time: this.time,
    });

    this.renderer.beginFrame(0, 0);
    if (this.extraState.scene && this.sceneMeshes?.bg) {
      this.renderer.drawMesh(this.sceneMeshes.bg, 1.0);
      if (this.sceneMeshes.shimmer) {
        const W = this.manifest.canvas.width;
        const H = this.manifest.canvas.height;
        const hy = this.sceneMeshes.horizonY || 1166;
        const glints = [];
        for (let i = 0; i < 18; i++) {
          const u = ((i * 0.6180339) % 1.0);
          const v = ((i * 0.381966 + 0.13) % 1.0);
          const tw = 0.5 + 0.5 * Math.sin(this.time * (1.8 + (i % 5) * 0.55) + i * 2.1);
          const a = Math.pow(tw, 2.2) * (0.34 + 0.24 * v);
          if (a < 0.08) continue;
          glints.push({
            x: 80 + u * (W - 160),
            y: hy + 18 + v * (H - hy - 65),
            size: 8 + v * 14,
            rot: 0,
            kind: 2,
            r: 1.0, g: 0.98, b: 0.92,
            a,
          });
        }
        if (glints.length) this.renderer.drawParticles(glints);
      }
    }
    if (this.cfg.particlesEnabled) this.renderer.drawParticles(this.particlesBack);
    for (const { def, mesh } of this.meshEntries) {
      if (def.extraGroup && !this.extraState[def.extraGroup]) continue;
      this.renderer.drawMesh(mesh, 1.0);
    }
    if (this.cfg.particlesEnabled) this.renderer.drawParticles(this.particlesFront);
    if (this.extraState.scene && this.sceneMeshes?.fg) {
      this.renderer.drawMesh(this.sceneMeshes.fg, 1.0);
    }
    if (this.cfg.showWireframe) {
      for (const { def, mesh } of this.meshEntries) {
        if (def.extraGroup && !this.extraState[def.extraGroup]) continue;
        this.renderer.drawWireframe(mesh);
      }
    }
  }

  loop(ts) {
    if (!this.lastTs) this.lastTs = ts;
    const dt = Math.min(0.05, Math.max(0.001, (ts - this.lastTs) / 1000));
    this.lastTs = ts;
    if (this.ready) {
      this.update(dt);
      this.render();
    }
    this.fpsFrames++;
    this.fpsAccum += dt;
    if (this.fpsAccum >= 0.5) {
      document.getElementById("fps-pill").textContent = `${Math.round(this.fpsFrames / this.fpsAccum)} FPS · WebGL2`;
      this.fpsFrames = 0;
      this.fpsAccum = 0;
    }
    requestAnimationFrame((t) => this.loop(t));
  }

  // ---------- Audio Playback, Multi-Beat Timeline & AI Brain Handlers ----------

  cancelChoreographyTimeline() {
    this.timelineRunId++;
    this.activeTimeline = null;
    this.timelineIndex = -1;
    this.timelineElapsed = 0;
    this.timelineDuration = 0;
    this.timelineAudioSynced = false;
    this.activeSpeechTone = null;
  }

  _applyBeat(beat, holdDur) {
    if (!beat) return;
    const defKey = this.getDefaultPresetKey();
    const eKey = this.exprPresets[beat.expression] ? beat.expression : defKey;
    const eObj = this.exprPresets[eKey];
    if (!eObj) return;
    this.activeSpeechTone = beat.tone || eObj.speechTone || "neutral";
    this.triggerTempExpression(eKey, Math.max(1.2, holdDur || 3.5));
    if (beat.impulse_rot) this.spAngZ.impulse(beat.impulse_rot * (beat.index > 0 ? 0.55 : 1.0));
    if (beat.impulse_bounce) this.spReactBounce.impulse(beat.impulse_bounce * (beat.index > 0 ? 0.45 : 1.0));
    if (beat.particles && this.manifest?.head_center) {
      this.spawnParticles(beat.particles, this.manifest.head_center[0], this.manifest.head_center[1], 10);
    }
    const pill = document.getElementById("state-pill");
    if (pill) pill.textContent = `${eObj.code || eKey.toUpperCase()} · ${eObj.label || eKey}`;
  }

  stepChoreographyTimeline(dt) {
    if (!this.activeTimeline || !this.activeTimeline.length) return;
    let t = 0;
    let dur = this.timelineDuration || 2.0;
    if (this.audioPlaying && this.currentAudio && Number.isFinite(this.currentAudio.duration) && this.currentAudio.duration > 0.1) {
      t = this.currentAudio.currentTime;
      dur = this.currentAudio.duration;
    } else {
      this.timelineElapsed += dt;
      t = this.timelineElapsed;
    }
    const ratio = clamp(t / Math.max(0.1, dur), 0, 1);
    let targetIdx = this.activeTimeline.length - 1;
    for (let i = 0; i < this.activeTimeline.length; i++) {
      const b = this.activeTimeline[i];
      const endR = typeof b.end_ratio === "number" ? b.end_ratio : ((i + 1) / this.activeTimeline.length);
      if (ratio < endR || i === this.activeTimeline.length - 1) {
        targetIdx = i;
        break;
      }
    }
    if (targetIdx !== this.timelineIndex && targetIdx > this.timelineIndex) {
      this.timelineIndex = targetIdx;
      const rem = Math.max(1.5, dur - t + 1.0);
      this._applyBeat(this.activeTimeline[targetIdx], rem);
    }
    if (!this.audioPlaying && this.demoTalkTimer <= 0 && t >= dur + 0.15) {
      this.activeTimeline = null;
      this.activeSpeechTone = null;
      if (this.tempPresetTimer < 0.8) this.tempPresetTimer = 0.8;
    }
  }

  stopCurrentSpeech() {
    // Cancel any unexecuted choreography beats & lip-sync immediately on barge-in/interrupt!
    this.cancelChoreographyTimeline();
    if (this.currentAudio) {
      try {
        this.currentAudio.onerror = null;
        this.currentAudio.onended = null;
        this.currentAudio.pause();
        this.currentAudio.currentTime = 0;
      } catch {}
      this.currentAudio = null;
    }
    this.audioPlaying = false;
    this.smoothedRms = 0;
    this.speechOpenEnv = 0;
    this.spMouthOpen.target = 0;
    this.spMouthOpen.value = 0;
    this.talkBlend = 0;
    this.demoTalkTimer = 0;
  }

  async playAudioUrl(src, { keepTimeline = false } = {}) {
    if (!src) { this.demoTalkTimer = 2.4; return; }
    const savedRunId = keepTimeline ? this.timelineRunId : null;
    try {
      if (keepTimeline) {
        if (this.currentAudio) {
          try { this.currentAudio.onerror = null; this.currentAudio.onended = null; this.currentAudio.pause(); } catch {}
          this.currentAudio = null;
        }
        this.audioPlaying = false;
      } else {
        this.stopCurrentSpeech();
      }
      if (!this.audioCtx) this.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      if (this.audioCtx.state === "suspended") await this.audioCtx.resume();
      const audio = new Audio(src);
      audio.crossOrigin = "anonymous";
      const source = this.audioCtx.createMediaElementSource(audio);
      this.analyser = this.audioCtx.createAnalyser();
      this.analyser.fftSize = 512;
      this.analyser.smoothingTimeConstant = 0.52;
      this.audioData = new Uint8Array(this.analyser.fftSize);
      this.audioFreq = new Uint8Array(this.analyser.frequencyBinCount);
      source.connect(this.analyser);
      this.analyser.connect(this.audioCtx.destination);
      if (savedRunId !== null && savedRunId !== this.timelineRunId) return;
      this.currentAudio = audio;
      this.audioPlaying = true;
      audio.onerror = () => { this.audioPlaying = false; this.cancelChoreographyTimeline(); };
      audio.onended = () => {
        this.audioPlaying = false;
        this.smoothedRms = 0;
        this.activeSpeechTone = null;
        if (this.activeTimeline) {
          this.activeTimeline = null;
          if (this.tempPresetTimer < 0.9) this.tempPresetTimer = 0.9;
        }
      };
      await audio.play();
    } catch {
      this.audioPlaying = false;
      if (savedRunId === null || savedRunId === this.timelineRunId) {
        this.demoTalkTimer = Math.max(1.8, this.timelineDuration || 2.6);
      }
    }
  }

  showBubble(text, ms = 4200) {
    const el = document.getElementById("speech-bubble");
    const tx = document.getElementById("speech-text");
    const nm = document.getElementById("speech-name");
    nm.textContent = this.manifest?.display_name?.zh || this.charId;
    tx.textContent = text;
    el.classList.remove("hidden");
    clearTimeout(this.bubbleTimer);
    this.bubbleTimer = setTimeout(() => el.classList.add("hidden"), ms);
  }

  appendChatMessage(role, tag, text, sub = "") {
    const log = document.getElementById("chat-log");
    const div = document.createElement("div");
    div.className = `msg ${role}`;
    div.innerHTML = `<span class="msg-tag"></span><p></p>${sub ? '<span class="msg-sub"></span>' : ""}`;
    div.querySelector(".msg-tag").textContent = tag;
    div.querySelector("p").textContent = text;
    if (sub) div.querySelector(".msg-sub").textContent = sub;
    log.appendChild(div);
    while (log.children.length > 24) log.removeChild(log.firstChild);
    log.scrollTop = log.scrollHeight;
  }

  handleAiStatus(st) {
    document.getElementById("brain-pill").textContent = st.online
      ? (st.mock ? "Mock 离线测试" : `${st.provider} · 在线`)
      : "大脑离线";
    const sel = document.getElementById("sel-voice");
    if (sel && st.voiceMode && [...sel.options].some(o => o.value === st.voiceMode)) sel.value = st.voiceMode;
    if (st.idleConfig) this.applyIdleProfile(st.idleConfig);
    if (st.reactionSpeed && Object.keys(st.reactionSpeed).length) this.applyReactionProfile(st.reactionSpeed);
  }

  handleAiMemory(mem) {
    if (mem) document.getElementById("bond-pill").textContent = `♥ 羁绊 ${mem.bond ?? 20} · 第${mem.visits ?? 1}天`;
  }

  handleAiThinking(isThinking) {
    const btn = document.getElementById("btn-send");
    btn.disabled = isThinking;
    btn.textContent = isThinking ? "思考…" : "发送";
    if (isThinking) document.getElementById("state-pill").textContent = "AI · 思考中…";
  }

  handleVoiceListening(active, interim, paused) {
    const btn = document.getElementById("btn-mic");
    btn.classList.toggle("active", active && !paused);
    const inp = document.getElementById("chat-input");
    if (interim) inp.placeholder = `聆听中: ${interim}`;
    else if (active && paused) inp.placeholder = "🔇 角色说话中（防回声保护）";
    else if (active) inp.placeholder = "🎤 语音聆听中，请直接说话…";
    else inp.placeholder = "输入想说的话，或点击右侧语音聊天…";
  }

  handleAiReply(res, _userMsg) {
    this.stopCurrentSpeech();
    this.lastInteractionTime = this.time;
    const reply = res.reply || "……";
    this.lastAiReplyText = `${reply} ${res.reply_ja || ""}`.trim();
    const defKey = this.getDefaultPresetKey();
    const ch = res.choreography || { expression: defKey, duration_s: 5.5 };
    const eKey = ch.expression && this.exprPresets[ch.expression] ? ch.expression : defKey;
    const eObj = this.exprPresets[eKey];

    const speechDur = clamp(Number(ch.speech_duration_s || res.audio_duration_s || reply.length * 0.16), 1.5, 12.0);
    const beats = Array.isArray(ch.beats) && ch.beats.length
      ? ch.beats
      : [{ index: 0, text: reply, expression: eKey, tone: eObj.speechTone || "neutral", start_s: 0, end_s: speechDur, start_ratio: 0, end_ratio: 1, impulse_rot: ch.impulse_rot, impulse_bounce: ch.impulse_bounce, particles: ch.particles }];

    this.timelineRunId++;
    this.activeTimeline = beats;
    this.timelineIndex = 0;
    this.timelineElapsed = 0;
    this.timelineDuration = speechDur;
    this.timelineAudioSynced = Boolean(ch.audio_synced && res.audio_url);
    this._applyBeat(beats[0], ch.duration_s || (speechDur + 1.2));

    const name = this.manifest?.display_name?.zh || this.charId;
    const beatTag = beats.length > 1 ? ` · ${beats.length}段演出` : "";
    const sub = res.tts_engine === "voicevox" && res.reply_ja ? `JP: ${res.reply_ja}` : "";
    this.appendChatMessage("char", `${name} · ${eObj.code || eKey.toUpperCase()} ${eObj.label || eKey}${beatTag}${res.tts_engine ? " · " + res.tts_engine : ""}`, reply, sub);
    this.showBubble(reply, Math.max(4200, speechDur * 1000 + 1200));

    if (res.audio_url) this.playAudioUrl(res.audio_url + "?v=" + Date.now(), { keepTimeline: true });
    else this.demoTalkTimer = speechDur;
  }

  // ---------- UI & Tactile Input Wiring ----------

  rebuildExpressionUI() {
    const titleEl = document.getElementById("expr-title");
    const count = Object.keys(this.exprPresets || {}).length;
    if (titleEl) {
      titleEl.textContent = this.exprRig?.ui_title || `${count} 套连续微表情（12切片弯眉 + 眼睑）`;
    }
    const grid = document.getElementById("expr-grid");
    grid.style.gridTemplateColumns = count <= 6 ? "repeat(3, 1fr)" : "repeat(4, 1fr)";
    grid.innerHTML = "";
    for (const [k, p] of Object.entries(this.exprPresets)) {
      const b = document.createElement("button");
      b.className = "btn expr-btn";
      b.dataset.expr = k;
      if (p.category) b.dataset.category = p.category;
      const trigs = Array.isArray(p.trigger_conditions) && p.trigger_conditions.length ? ` | 触发：${p.trigger_conditions.join("、")}` : "";
      b.title = `${p.desc || p.label || k}${trigs}`;
      b.textContent = `${p.code || k.toUpperCase().slice(0, 6)} ${p.label || k}`;
      b.addEventListener("click", () => {
        this.cancelChoreographyTimeline();
        this.setBaseExpression(k);
      });
      grid.appendChild(b);
    }

    const mGrid = document.getElementById("mouth-grid");
    mGrid.innerHTML = "";
    const defaultMouthUi = [
      { id: "mouth_closed", label: "闭嘴" }, { id: "mouth_smile", label: "微笑" },
      { id: "mouth_parted", label: "微张" }, { id: "mouth_small_o", label: "小O" },
      { id: "mouth_open_soft", label: "柔张" }, { id: "mouth_open_happy", label: "开心张" },
      { id: "mouth_open_shout", label: "大喊" }, { id: "mouth_grit", label: "咬牙" },
    ];
    const items = this.exprRig?.mouth_ui || defaultMouthUi;
    for (const { id, label } of items) {
      if (!this.mouthImages[id]) continue;
      const b = document.createElement("button");
      b.className = "btn small";
      b.textContent = label;
      b.addEventListener("click", () => {
        this.manualMouth = id;
        this.demoTalkTimer = 0;
      });
      mGrid.appendChild(b);
    }
  }

  bindUI() {
    this.rebuildExpressionUI();

    window.addEventListener("resize", () => this.resizeCanvas());
    document.getElementById("sel-char").addEventListener("change", (e) => this.loadCharacter(e.target.value));
    document.getElementById("sel-light").addEventListener("change", (e) => { this.cfg.lightPreset = e.target.value; });
    document.getElementById("btn-wire").addEventListener("click", (e) => {
      this.cfg.showWireframe = !this.cfg.showWireframe;
      e.currentTarget.classList.toggle("active", this.cfg.showWireframe);
    });
    const btnAutoBlink = document.getElementById("btn-autoblink");
    if (btnAutoBlink) btnAutoBlink.addEventListener("click", () => this.setAutoBlink(!this.cfg.autoBlink));
    const btnTrans = document.getElementById("btn-transparent");
    if (btnTrans) btnTrans.addEventListener("click", () => this.setExtra("transparent", !this.extraState.transparent));
    document.getElementById("btn-demo-talk").addEventListener("click", () => {
      this.manualMouth = null;
      this.demoTalkTimer = 3.6;
      this.showBubble("测试 8 帧透明口型共振峰平滑切换 + 12 切片弯曲眉毛联动！", 3600);
    });
    document.getElementById("btn-pat").addEventListener("click", () => {
      this.spReactBounce.impulse(75);
      this.spBack1.impulse(28);
      this.spawnParticles("headrub", this.manifest.head_center[0], this.manifest.head_center[1] - 40, 10);
      this.ai.sendInteraction("headpat", { label: "摸头互动" });
    });
    document.getElementById("btn-poke").addEventListener("click", () => {
      this.pokeCount++;
      this.pokeResetTimer = 10;
      this.spReactBounce.impulse(-75);
      this.spAngZ.impulse(0.22);
      this.ai.sendInteraction("poke", { count: this.pokeCount, label: "戳一戳" });
    });

    // Pointer tracking + direct press-and-rub headpat on WebGL2 canvas!
    this.canvas.addEventListener("pointermove", (e) => {
      const rect = this.canvas.getBoundingClientRect();
      this.pointerNormX = clamp(((e.clientX - rect.left) / rect.width) * 2 - 1, -1, 1);
      this.pointerNormY = clamp(((e.clientY - rect.top) / rect.height) * 2 - 1, -1, 1);
      if (this.isHeadRubbing) {
        const dx = e.clientX - this.lastPointerX;
        this.lastPointerX = e.clientX;
        this.spRubTilt.target = clamp(dx * 0.012, -0.09, 0.09);
        this.spFront1.impulse(dx * 1.4);
        this.spBack1.impulse(dx * 1.2);
      }
    });
    this.canvas.addEventListener("pointerdown", (e) => {
      if (!this.ready) return;
      const rect = this.canvas.getBoundingClientRect();
      const ly = ((e.clientY - rect.top) / rect.height) * 1620;
      this.isPointerDown = true;
      this.lastPointerX = e.clientX;
      if (ly < this.manifest.head_center[1] + 20) {
        this.isHeadRubbing = true;
        this.spReactBounce.impulse(55);
      } else {
        this.pokeCount++;
        this.pokeResetTimer = 10;
        this.spReactBounce.impulse(-70);
        this.ai.sendInteraction("poke", { count: this.pokeCount, label: "戳一戳" });
      }
    });
    window.addEventListener("pointerup", () => {
      if (this.isHeadRubbing) {
        this.isHeadRubbing = false;
        this.ai.sendInteraction("headrub", { label: "揉头发摸头" });
      }
      this.isPointerDown = false;
    });

    // Chat + Voice mode + Mic
    document.getElementById("chat-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const inp = document.getElementById("chat-input");
      const msg = inp.value.trim();
      if (!msg) return;
      this.appendChatMessage("user", "你", msg);
      inp.value = "";
      this.ai.sendMessage(msg);
    });
    document.getElementById("sel-voice").addEventListener("change", async (e) => {
      const mode = e.target.value;
      const sel = e.target;
      if (mode === "ja_voicevox") {
        sel.disabled = true;
        this.showBubble("正在后台自动启动本地 VOICEVOX 日语引擎…", 5000);
        const res = await this.ai.setVoiceMode(mode);
        sel.disabled = false;
        this.showBubble(res.voicevox_online ? `VOICEVOX v${res.voicevox_version} 已就绪！` : "VOICEVOX 未就绪，将自动使用中文语音兜底。", 3500);
      } else {
        await this.ai.setVoiceMode(mode);
      }
    });
    document.getElementById("btn-mic").addEventListener("click", async () => {
      try {
        const on = await this.ai.startVoiceWithBargeIn(() => ({
          speaking: this.audioPlaying || this.demoTalkTimer > 0,
          replyText: this.lastAiReplyText,
        }));
        if (on) this.showBubble("麦克风语音对话已开启（防回声保护生效），直接开口说话即可！", 3500);
      } catch (err) {
        this.showBubble(err.message, 3800);
      }
    });
    document.getElementById("btn-reset-mem").addEventListener("click", async () => {
      const res = await this.ai.resetMemory();
      if (res?.memory) this.handleAiMemory(res.memory);
      document.getElementById("chat-log").innerHTML = "";
      this.showBubble("对话历史与本地记忆已彻底清空。", 2400);
    });
    const selCand = document.getElementById("sel-voice-candidate");
    if (selCand) {
      selCand.addEventListener("change", async (e) => {
        const vid = e.target.value;
        const r = await this.ai.selectVoice(vid, { persist: true });
        if (r?.status === "ok") {
          const selM = document.getElementById("sel-voice");
          if (selM && r.voice_mode) selM.value = r.voice_mode;
          this.showBubble(`已切换音色：${r.selected_voice_id}（${r.tts_rate || "+0%"} / ${r.tts_pitch || "+0Hz"}）`, 2600);
        }
      });
    }
    const btnAud = document.getElementById("btn-audition-voice");
    if (btnAud) {
      btnAud.addEventListener("click", async () => {
        const vid = selCand?.value || "";
        btnAud.disabled = true;
        btnAud.textContent = "生成…";
        const r = await this.ai.auditionVoice(vid);
        btnAud.disabled = false;
        btnAud.textContent = "试听";
        if (r?.audio_url) {
          this.showBubble(r.text || "正在播放统一试听台词…", Math.max(2500, (r.duration_s || 3) * 1000));
          this.playAudioUrl(r.audio_url + "?v=" + Date.now());
        } else {
          this.showBubble(r?.status === "skipped_mock_offline" ? "当前为离线 Mock 模式，已跳过联网试听。" : "试听合成未成功，已保持静音兜底。", 2600);
        }
      });
    }
  }
}

window.__demonApp = new V2WebGL2CompanionApp();
