import { createMachine } from './state-machine.js';

const SEND_INTERVAL_MS = 2000;
const MAX_RETRIES = 4;

export const PROGRESS_TRANSITIONS = Object.freeze({
  idle: ['scheduled', 'sending', 'closed'],
  scheduled: ['sending', 'idle', 'closed'],
  sending: ['idle', 'scheduled', 'backoff', 'closed'],
  backoff: ['sending', 'idle', 'closed'],
  closed: ['sending', 'backoff', 'closed'], // closed may still drain one final immediate snapshot
});

/** Serial, latest-wins classroom progress. An attempted write counts only after acknowledgement. */
export function createProgressReporter(send) {
  const fsm = createMachine({ name: 'room-progress', initial: 'idle', transitions: PROGRESS_TRANSITIONS });
  let pending = null;
  let acknowledged = '';
  let timer = null;
  let lastSent = 0;
  let retries = 0;
  let retryingKey = null;
  let closed = false;

  function clearBackoff() {
    retries = 0;
    retryingKey = null;
  }

  function schedule() {
    if (fsm.is('sending') || !pending || timer !== null) return;
    if (!retries && pending.key === acknowledged) {
      pending = null;
      if (!closed) fsm.tryTo('idle');
      return;
    }
    const interval = retries ? SEND_INTERVAL_MS * retries : pending.immediate ? 0 : SEND_INTERVAL_MS;
    const delay = Math.max(0, lastSent + interval - Date.now());
    if (delay) {
      fsm.tryTo(retries ? 'backoff' : 'scheduled');
      timer = setTimeout(flush, delay);
    } else {
      void flush();
    }
  }

  async function flush() {
    timer = null;
    if (!pending) {
      if (!closed) fsm.tryTo('idle');
      return;
    }
    const current = pending;
    const mine = fsm.generation;
    pending = null;
    fsm.tryTo('sending');
    lastSent = Date.now();
    try {
      await send(current.snapshot);
      if (fsm.stale(mine)) return;
      acknowledged = current.key;
      clearBackoff();
    } catch (error) {
      if (fsm.stale(mine)) return;
      const transient = !error.status || error.status >= 500 || [408, 429].includes(error.status);
      const newerFinal = pending?.immediate && pending.key !== current.key;
      if (transient && !newerFinal && retries < MAX_RETRIES && (!closed || current.immediate)) {
        pending ??= current;
        retryingKey = pending.key;
        retries++;
      } else {
        clearBackoff();
      }
    } finally {
      if (!fsm.stale(mine)) {
        fsm.tryTo(closed ? 'closed' : 'idle');
        schedule();
      }
    }
  }

  return {
    get state() {
      return fsm.state;
    },
    report(snapshot, immediate = false) {
      if (closed) return;
      const key = JSON.stringify(snapshot);
      pending = { snapshot, key, immediate };
      if (immediate && retryingKey !== key) {
        clearBackoff();
        clearTimeout(timer);
        timer = null;
      }
      schedule();
    },
    reset() {
      fsm.bump(); // invalidates any hung in-flight send() so future reports are never wedged
      clearTimeout(timer);
      timer = null;
      pending = null;
      clearBackoff();
      acknowledged = '';
      lastSent = 0;
      if (!closed) fsm.tryTo('idle');
    },
    close() {
      closed = true;
      if (pending && !pending.immediate) {
        pending = null;
        clearTimeout(timer);
        timer = null;
      }
      if (!fsm.is('sending')) fsm.tryTo('closed');
    },
  };
}
