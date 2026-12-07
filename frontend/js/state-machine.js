// Tiny, zero-dependency finite-state machine for Satz Stack frontend modules.
//
// Design goals:
// - UX: makes illegal state combinations and stale async continuations impossible via explicit transitions + generation tokens.
// - DX: one frozen transition table per lifecycle; throws immediately on unknown/illegal states in dev and tests.
// - AX: pure ES module with no DOM dependency, directly testable in Node and readable in a single glance.

/**
 * Create an explicit finite-state machine.
 *
 * @param {object} config
 * @param {string} config.name - Short machine name for error messages (e.g. 'drill', 'pvp-client').
 * @param {string} config.initial - Initial state (must be a key in `transitions`).
 * @param {Record<string, readonly string[]>} config.transitions - Adjacency map: state -> allowed next states.
 * @param {(next: string, prev: string, meta?: any) => void} [config.onTransition] - Called after every real state change.
 */
export function createMachine({ name, initial, transitions, onTransition = null }) {
  if (!name || !transitions || typeof transitions !== 'object') {
    throw new Error('createMachine requires { name, initial, transitions }');
  }
  const states = Object.freeze(Object.keys(transitions));
  const table = Object.freeze(
    Object.fromEntries(
      states.map((s) => {
        const nexts = transitions[s];
        if (!Array.isArray(nexts)) throw new Error(`${name}: transitions.${s} must be an array`);
        for (const n of nexts) {
          if (!Object.hasOwn(transitions, n)) throw new Error(`${name}: unknown target state "${n}" from "${s}"`);
        }
        return [s, Object.freeze([...nexts])];
      }),
    ),
  );
  if (!Object.hasOwn(table, initial)) throw new Error(`${name}: unknown initial state "${initial}"`);

  let current = initial;
  let gen = 0;

  return {
    name,
    states,
    transitions: table,
    get state() {
      return current;
    },
    get generation() {
      return gen;
    },
    /** True when the current state matches any of the listed states. */
    is(...candidates) {
      return candidates.includes(current);
    },
    /** True when transitioning from the current state to `next` is declared legal. */
    can(next) {
      return table[current].includes(next);
    },
    /** Advance the async generation token (invalidating any in-flight continuations holding an older token). */
    bump() {
      return ++gen;
    },
    /** True when `token` no longer matches the current generation. */
    stale(token) {
      return token !== gen;
    },
    /** Transition to `next`, or throw if illegal. Bumps generation when `bump: true`. */
    to(next, meta, { bump = false } = {}) {
      if (!Object.hasOwn(table, next)) throw new Error(`${name}: unknown state "${next}"`);
      if (next === current) {
        if (bump) gen++;
        return current;
      }
      if (!table[current].includes(next)) {
        throw new Error(`${name}: illegal transition "${current}" -> "${next}"`);
      }
      const prev = current;
      current = next;
      if (bump) gen++;
      onTransition?.(next, prev, meta);
      return current;
    },
    /** Transition to `next` only if legal (or already there). Returns true iff state is now `next`. */
    tryTo(next, meta, opts) {
      if (next === current) {
        if (opts?.bump) gen++;
        return true;
      }
      if (!Object.hasOwn(table, next) || !table[current].includes(next)) return false;
      this.to(next, meta, opts);
      return true;
    },
    /** Plain snapshot for logs, assertions, and debugging. */
    snapshot() {
      return { name, state: current, generation: gen };
    },
  };
}
