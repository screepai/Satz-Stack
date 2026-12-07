import { isMock, request } from './api.js';
import { createMachine } from './state-machine.js';

const REQUEST_MS = 30000;
const RETRY_MS = 2000;

const TRANSITIONS = {
  idle: ['polling', 'paused', 'stopped'],
  polling: ['idle', 'backoff', 'paused', 'stopped'],
  backoff: ['polling', 'paused', 'stopped'],
  paused: ['polling', 'stopped'],
  stopped: [],
};

/** A single pending read. The server wakes it after a commit and periodically resends time-based data. */
export function watchDashboard({ path, query = {}, headers, active, mockSnapshot, onSnapshot, onError }) {
  const fsm = createMachine({ name: 'dashboard-watch', initial: 'idle', transitions: TRANSITIONS });
  let revision = null;
  let controller = null;
  let timer = null;

  function clearPending() {
    clearTimeout(timer);
    timer = null;
    controller?.abort();
    controller = null;
  }

  function pause() {
    fsm.bump();
    clearPending();
    fsm.tryTo('paused');
  }

  function stop() {
    fsm.bump();
    clearPending();
    fsm.tryTo('stopped');
    document.removeEventListener('visibilitychange', onVisibility);
  }

  async function read() {
    timer = null;
    if (fsm.is('stopped', 'polling') || document.hidden) return;
    if (!active()) return stop();
    const gen = fsm.bump();
    const current = new AbortController();
    controller = current;
    fsm.to('polling');
    let delay = isMock ? RETRY_MS : 0;
    let result = null;
    let failed = false;
    try {
      const params = new URLSearchParams(query);
      if (revision) params.set('since', revision);
      result = isMock ? { snapshot: await mockSnapshot() } : await request(
        'GET', `${path}?${params}`, null, { headers, signal: current.signal, timeout: REQUEST_MS },
      );
    } catch (error) {
      if (fsm.stale(gen)) return;
      failed = true;
      const terminal = [403, 404, 410].includes(error.status);
      onError(error, terminal);
      if (terminal) return stop();
      delay = RETRY_MS;
    }
    if (fsm.stale(gen)) return;
    controller = null;
    if (!failed) {
      if (!active()) return stop();
      revision = result.revision;
      // Deliver snapshot outside the network try/catch so a render bug is never misclassified as offline.
      onSnapshot(result.snapshot);
      if (fsm.stale(gen)) return;
    }
    fsm.to(failed ? 'backoff' : 'idle');
    timer = setTimeout(read, delay);
  }

  function onVisibility() {
    if (fsm.is('stopped')) return;
    pause();
    if (!document.hidden) {
      revision = null;
      void read();
    }
  }

  document.addEventListener('visibilitychange', onVisibility);
  void read();
  return { stop, refresh: onVisibility, get state() { return fsm.state; } };
}
