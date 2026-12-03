import { isMock, request } from './api.js';

const REQUEST_MS = 30000;
const RETRY_MS = 2000;

/** A single pending read. The server wakes it after a commit and periodically resends time-based data. */
export function watchDashboard({ path, query = {}, headers, active, mockSnapshot, onSnapshot, onError }) {
  let revision = null;
  let controller = null;
  let timer = null;
  let stopped = false;

  function pause() {
    clearTimeout(timer);
    timer = null;
    controller?.abort();
    controller = null;
  }

  function stop() {
    stopped = true;
    pause();
    document.removeEventListener('visibilitychange', onVisibility);
  }

  async function read() {
    timer = null;
    if (stopped || controller || document.hidden) return;
    if (!active()) return stop();
    const current = new AbortController();
    controller = current;
    let delay = isMock ? RETRY_MS : 0;
    try {
      const params = new URLSearchParams(query);
      if (revision) params.set('since', revision);
      const result = isMock ? { snapshot: await mockSnapshot() } : await request(
        'GET', `${path}?${params}`, null, { headers, signal: current.signal, timeout: REQUEST_MS },
      );
      if (controller !== current) return;
      if (!active()) return stop();
      revision = result.revision;
      onSnapshot(result.snapshot);
    } catch (error) {
      if (controller !== current) return;
      const terminal = [403, 404, 410].includes(error.status);
      onError(error, terminal);
      if (terminal) return stop();
      delay = RETRY_MS;
    } finally {
      if (controller === current) {
        controller = null;
        timer = setTimeout(read, delay);
      }
    }
  }

  function onVisibility() {
    pause();
    if (!document.hidden) {
      revision = null;
      void read();
    }
  }

  document.addEventListener('visibilitychange', onVisibility);
  void read();
  return { stop, refresh: onVisibility };
}
