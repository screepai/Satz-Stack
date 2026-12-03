const SEND_INTERVAL_MS = 2000;
const MAX_RETRIES = 4;

/** Serial, latest-wins classroom progress. An attempted write counts only after acknowledgement. */
export function createProgressReporter(send) {
  let pending = null;
  let acknowledged = '';
  let sending = false;
  let timer = null;
  let lastSent = 0;
  let retries = 0;
  let retryingKey = null;
  let generation = 0;
  let closed = false;

  function clearBackoff() {
    retries = 0;
    retryingKey = null;
  }

  function schedule() {
    if (sending || !pending || timer !== null) return;
    if (!retries && pending.key === acknowledged) {
      pending = null;
      return;
    }
    const interval = retries ? SEND_INTERVAL_MS * retries : pending.immediate ? 0 : SEND_INTERVAL_MS;
    const delay = Math.max(0, lastSent + interval - Date.now());
    if (delay) timer = setTimeout(flush, delay);
    else void flush();
  }

  async function flush() {
    timer = null;
    if (!pending) return;
    const current = pending;
    const mine = generation;
    pending = null;
    sending = true;
    lastSent = Date.now();
    try {
      await send(current.snapshot);
      if (mine !== generation) return;
      acknowledged = current.key;
      clearBackoff();
    } catch (error) {
      if (mine !== generation) return;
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
      sending = false;
      schedule();
    }
  }

  return {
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
      generation++;
      clearTimeout(timer);
      timer = null;
      pending = null;
      clearBackoff();
      acknowledged = '';
      lastSent = 0;
    },
    close() {
      closed = true;
      if (pending && !pending.immediate) {
        pending = null;
        clearTimeout(timer);
        timer = null;
      }
    },
  };
}
