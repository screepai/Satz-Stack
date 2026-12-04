// The LLM picks bounded offsets once per reply; the local playback clock owns all frames.
export const PARAMETER_LIMITS = Object.freeze({
  AngleX: [-12, 12], AngleY: [-8, 8], AngleZ: [-8, 8],
  ParamBrowLY: [-0.2, 0.5], ParamBrowRY: [-0.2, 0.5], ParamMouthForm: [-0.4, 0.75],
  EyeSmile: [0, 0.6], BrowInnerUp: [0, 0.5],
  PositionX: [-6, 6], PositionY: [-4, 4], PositionZ: [-6, 6], LeanInput: [-12, 8],
  ...Object.fromEntries(['Param59', 'Param60', 'Param61', 'Param62', 'Param36', 'Param39', 'Param41', 'Param42', 'Param43'].map(key => [key, [-0.2, 0.2]])),
});
const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));
const finite = (n) => typeof n === 'number' && Number.isFinite(n);

export function cleanPerformance(value) {
  const parameters = {};
  for (const [key, [lo, hi]] of Object.entries(PARAMETER_LIMITS)) {
    if (finite(value?.parameters?.[key])) parameters[key] = clamp(value.parameters[key], lo, hi);
  }
  return { parameters, gesture: ['nod', 'shake'].includes(value?.gesture) ? value.gesture : 'none',
    motion: ['none', 'raise_hand', 'point', 'wave'].includes(value?.motion) ? value.motion : 'auto',
    energy: finite(value?.energy) ? clamp(value.energy, 0, 1) : 0.35 };
}

export function createPerformance() {
  let plan = cleanPerformance();
  let last = null;
  let started = null;
  let assigned = 0;
  let wasPlaying = false;
  let envelope = 0;
  const pose = Object.fromEntries(Object.keys(PARAMETER_LIMITS).map((key) => [key, 0]));
  function reset() {
    plan = cleanPerformance(); last = started = null; envelope = 0; wasPlaying = false;
    for (const key of Object.keys(pose)) pose[key] = 0;
  }
  return {
    reset,
    set(value, now) { plan = cleanPerformance(value); assigned = now; started = null; },
    sample(now, speech, reduce = false) {
      const dt = last === null ? 0 : clamp(now - last, 0, 100);
      last = now;
      const playing = !!speech;
      // A fast attack and slower release bridge gaps between words (also used by AIRI's speech activity profiles).
      const level = finite(speech?.opening) ? clamp(speech.opening, 0, 1) : 0;
      envelope += (level - envelope) * (1 - Math.exp(-dt / (level > envelope ? 150 : 900)));
      if (playing && envelope > 0.04 && started === null) started = now;
      if (!playing && wasPlaying) assigned = now - 8000;
      wasPlaying = playing;
      const active = playing || now - assigned < 8000;
      const blend = 1 - Math.exp(-dt / 200); // match the stage's 200 ms expression blend
      for (const key of Object.keys(pose)) {
        const movement = /^(Angle|Position|LeanInput|Param\d+$)/.test(key);
        const target = active && (!reduce || !movement) ? plan.parameters[key] || 0 : 0;
        pose[key] += (target - pose[key]) * blend;
      }
      let nod = 0, shake = 0;
      const elapsed = started === null ? Infinity : now - started;
      if (!reduce && playing && elapsed < 1200) {
        const phase = elapsed / 1200;
        const wave = Math.sin(phase * Math.PI * 2) * Math.sin(phase * Math.PI);
        if (plan.gesture === 'nod') nod = wave * 4 * plan.energy;
        if (plan.gesture === 'shake') shake = wave * 5 * plan.energy;
      }
      const beat = reduce ? 0 : envelope * plan.energy;
      return { parameters: { ...pose }, pitch: nod + beat * 2, yaw: shake,
        roll: -beat, body: beat * 1.5, speaking: envelope,
        wave: !reduce && playing && elapsed < 2600 && plan.motion === 'wave' ? Math.sin(elapsed / 1000 * Math.PI * 5) * 0.12 * plan.energy : 0 };
    },
  };
}
