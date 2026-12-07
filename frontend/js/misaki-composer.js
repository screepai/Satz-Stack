// What the Misaki composer is doing right now, and what each kind of input may do about it.
//
// Three independent sources can hold the composer: a request Misaki is working on (chat turn, puzzle, photo, action),
// the push-to-talk recorder (permission prompt, recording, transcribing) and a Live voice session (connecting, live).
// Each source is switched only by its owner via `set`; every entry point asks `allows(intent)` instead of combining
// the flags itself, so a new input path cannot forget one of them.

export const SOURCES = Object.freeze(['working', 'recording', 'live']);

/** Intent -> may it run with these sources active? The single place the composer's locking rules live. */
const POLICY = Object.freeze({
  // Start something that talks to Misaki or takes over the thread: a text turn, retry, action key, practice
  // puzzle, Photo Clinic, starting Live, or a prompt handed over by another screen.
  start: (a) => !a.working && !a.recording && !a.live,
  // Throw the conversation away (new chat, forget memory, jump in from a puzzle answer). Recording and Live are
  // cancelled by the caller; only an in-flight request blocks it.
  reset: (a) => !a.working,
  // The mic button: start a recording, or stop the one in progress.
  record: (a) => !a.working && !a.live,
  // Misaki looks at the learner while they type.
  typingCue: (a) => !a.working && !a.recording,
  // Look at something already in the thread: answer an inline puzzle card, open a grammar card.
  browse: (a) => !a.working,
  // The activity panel stays usable during Live because the Live stop button lives in it.
  useActivities: (a) => !a.working && !a.recording,
});

export const INTENTS = Object.freeze(Object.keys(POLICY));

export function createComposerState(onChange = () => {}) {
  const active = { working: false, recording: false, live: false };
  const snapshot = () => ({ ...active });
  return {
    /** Owner-only switch for one source; notifies only on a real change. */
    set(source, on) {
      if (!SOURCES.includes(source)) throw new Error(`unknown composer source: ${source}`);
      const next = !!on;
      if (active[source] === next) return;
      active[source] = next;
      onChange(snapshot());
    },
    is(source) {
      return !!active[source];
    },
    allows(intent) {
      const rule = POLICY[intent];
      if (!rule) throw new Error(`unknown composer intent: ${intent}`);
      return rule(active);
    },
    /** One word for logs, CSS hooks and tests; `working` wins because it is what the learner is waiting on. */
    mode() {
      return active.working ? 'working' : active.live ? 'live' : active.recording ? 'recording' : 'idle';
    },
    snapshot,
  };
}
