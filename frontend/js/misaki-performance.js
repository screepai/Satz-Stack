// Semantic Live2D director: Gemini chooses high-level stage direction once per reply;
// the local playback clock maps it to rig-verified DeepSeek-chan parameters and smooths every frame.
export const PARAMETER_LIMITS = Object.freeze({
  AngleX: [-12, 12], AngleY: [-8, 8], AngleZ: [-10, 10],
  ParamBrowLY: [-0.2, 0.5], ParamBrowRY: [-0.2, 0.5], ParamMouthForm: [-0.4, 0.75],
  EyeSmile: [0, 0.6], BrowInnerUp: [0, 0.5],
  key1: [0, 1], key6: [0, 1], key11: [0, 1], // dark_face, eyes_alt, black_glasses (classroom-safe toggles)
  PositionX: [-6, 6], PositionY: [-4, 4], PositionZ: [-6, 6], LeanInput: [-16, 8],
});

// Rig-verified DeepSeek-chan poses (negative LeanInput leans forward; AngleZ tilts head).
export const POSE_PRESETS = Object.freeze({
  default: Object.freeze({}),
  curious: Object.freeze({ AngleX: 6, AngleY: 3, AngleZ: 8, ParamBrowLY: 0.35, ParamBrowRY: 0.05, PositionX: 2.5, LeanInput: -6 }),
  encourage: Object.freeze({ AngleY: -3, AngleZ: -4, LeanInput: -10, PositionY: 2, EyeSmile: 0.35, ParamMouthForm: 0.4 }),
  celebrate: Object.freeze({ AngleY: 4, AngleZ: 6, LeanInput: -8, PositionY: 3, EyeSmile: 0.55, ParamMouthForm: 0.65 }),
  explain: Object.freeze({ AngleX: -4, AngleY: -2, AngleZ: -3, LeanInput: -10, PositionX: -2, ParamBrowLY: 0.2, ParamBrowRY: 0.2 }),
  professor: Object.freeze({ AngleX: -3, AngleY: -2, AngleZ: -3, LeanInput: -10, PositionX: -2, ParamBrowLY: 0.2, ParamBrowRY: 0.2, key11: 1 }),
  playful: Object.freeze({ AngleX: 4, AngleZ: 6, PositionX: 2, ParamMouthForm: 0.45, key6: 1 }),
  surprised: Object.freeze({ AngleY: 4, AngleZ: -5, PositionY: 2, ParamBrowLY: 0.45, ParamBrowRY: 0.45, key1: 1 }),
  gentle: Object.freeze({ AngleY: -3, AngleZ: -6, LeanInput: -6, BrowInnerUp: 0.3, ParamMouthForm: -0.15 }),
  lean_in: Object.freeze({ AngleY: -3, PositionZ: 4, LeanInput: -14, EyeSmile: 0.25 }),
  greet: Object.freeze({ AngleX: -3, AngleZ: 6, PositionY: 2, EyeSmile: 0.45, ParamMouthForm: 0.5 }),
  shrug: Object.freeze({ AngleX: 4, AngleZ: -8, PositionX: 3, ParamBrowLY: 0.35, ParamBrowRY: 0.35 }),
});

// Subtle reactive attention targets while the learner types, records audio, or waits.
export const ATTENTION_PRESETS = Object.freeze({
  idle: Object.freeze({}),
  typing: Object.freeze({ AngleY: -4, LeanInput: -5, ParamBrowLY: 0.12, ParamBrowRY: 0.12 }),
  recording: Object.freeze({ AngleY: -2, AngleZ: 5, LeanInput: -10, EyeSmile: 0.25 }),
  thinking: Object.freeze({ AngleY: 3, AngleZ: 4, LeanInput: -3 }),
});

export const POSES = Object.freeze(Object.keys(POSE_PRESETS));
export const GESTURES = Object.freeze(['none', 'nod', 'shake', 'tilt']);
export const MOTIONS = Object.freeze(['auto', 'none', 'raise_hand', 'point', 'wave']);

const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));
const finite = (n) => typeof n === 'number' && Number.isFinite(n);
const MOVEMENT_PARAM = /^(Angle|Position|LeanInput)/;

export function cleanPerformance(value) {
  const pose = typeof value?.pose === 'string' && Object.hasOwn(POSE_PRESETS, value.pose) ? value.pose : 'default';
  const gesture = GESTURES.includes(value?.gesture) ? value.gesture : 'none';
  const motion = MOTIONS.includes(value?.motion) ? value.motion : 'auto';
  const energy = finite(value?.energy) ? clamp(value.energy, 0, 1) : 0.35;
  return { pose, gesture, motion, energy };
}

export function createPerformance() {
  let plan = cleanPerformance();
  let attention = 'idle';
  let last = null;
  let started = null;
  let assigned = 0;
  let expectSpeech = false;
  let wasPlaying = false;
  let envelope = 0;
  const pose = Object.fromEntries(Object.keys(PARAMETER_LIMITS).map((key) => [key, 0]));

  function reset() {
    plan = cleanPerformance();
    attention = 'idle';
    last = started = null;
    assigned = 0;
    expectSpeech = false;
    wasPlaying = false;
    envelope = 0;
    for (const key of Object.keys(pose)) pose[key] = 0;
  }

  return {
    reset,
    setAttention(state) {
      attention = Object.hasOwn(ATTENTION_PRESETS, state) ? state : 'idle';
    },
    set(value, now, options = {}) {
      plan = cleanPerformance(value);
      assigned = now;
      expectSpeech = !!options?.expectSpeech;
      // When no audio is expected (muted/text-only), start the gesture cleanly after a short visual beat.
      started = expectSpeech ? null : now + 80;
    },
    cancelExpectedSpeech(now = performance.now()) {
      if (!expectSpeech) return;
      expectSpeech = false;
      if (started === null) started = now;
    },
    sample(now, speech, reduce = false) {
      const dt = last === null ? 0 : clamp(now - last, 0, 100);
      last = now;
      const playing = !!speech;
      // Fast attack / slower release bridges pauses between words.
      const level = finite(speech?.opening) ? clamp(speech.opening, 0, 1) : 0;
      envelope += (level - envelope) * (1 - Math.exp(-dt / (level > envelope ? 150 : 900)));
      if (playing && envelope > 0.04 && started === null) started = now;
      if (!playing && wasPlaying) assigned = now - 8000;
      wasPlaying = playing;
      const active = playing || now - assigned < 8000;
      const blend = 1 - Math.exp(-dt / 200);
      const preset = active ? (POSE_PRESETS[plan.pose] || POSE_PRESETS.default) : POSE_PRESETS.default;
      const attPreset = (!playing && attention !== 'idle') ? ATTENTION_PRESETS[attention] : ATTENTION_PRESETS.idle;
      for (const key of Object.keys(pose)) {
        const movement = MOVEMENT_PARAM.test(key);
        const [lo, hi] = PARAMETER_LIMITS[key];
        const raw = (preset[key] || 0) + (attPreset[key] || 0);
        const target = (!reduce || !movement) ? clamp(raw, lo, hi) : 0;
        pose[key] += (target - pose[key]) * blend;
      }
      let nod = 0;
      let shake = 0;
      let tilt = 0;
      let wave = 0;
      const elapsed = started === null ? -1 : now - started;
      const gestureAllowed = !reduce && elapsed >= 0 && (playing || !expectSpeech);
      if (gestureAllowed && elapsed < 1100) {
        const phase = elapsed / 1100;
        const impulse = Math.sin(phase * Math.PI * 2) * Math.sin(phase * Math.PI);
        if (plan.gesture === 'nod') nod = impulse * 5 * plan.energy;
        if (plan.gesture === 'shake') shake = impulse * 6 * plan.energy;
      }
      if (gestureAllowed && plan.gesture === 'tilt' && elapsed < 1400) {
        tilt = Math.sin((elapsed / 1400) * Math.PI) * 7 * plan.energy;
      }
      if (gestureAllowed && plan.motion === 'wave' && elapsed < 2400) {
        wave = Math.sin((elapsed / 1000) * Math.PI * 5) * 0.14 * plan.energy;
      }
      const beat = reduce ? 0 : envelope * plan.energy;
      return {
        parameters: { ...pose },
        pitch: nod + beat * 2,
        yaw: shake,
        roll: tilt - beat,
        body: beat * 1.5,
        speaking: envelope,
        wave,
      };
    },
  };
}
