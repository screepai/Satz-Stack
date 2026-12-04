// Opt-in, device-local learner messages. Never archive assistant claims as teaching evidence.
const KEY = 'syntaxstack.misaki.memory';
const LIMIT = 60;

function load() {
  try {
    const value = JSON.parse(localStorage.getItem(KEY));
    if (value?.enabled === true && Array.isArray(value.messages)) {
      return { enabled: true, messages: value.messages.filter((m) => typeof m === 'string' && m.trim()).map((m) => m.slice(0, 500)).slice(-LIMIT) };
    }
  } catch { /* storage unavailable or corrupt: memory is off */ }
  return { enabled: false, messages: [] };
}

function save(value) {
  try {
    localStorage.setItem(KEY, JSON.stringify(value));
    return true;
  } catch { return false; }
}

export const enabled = () => load().enabled;

export function setEnabled(on) {
  return save({ enabled: !!on, messages: on ? load().messages : [] });
}

export function forget() {
  return save({ enabled: false, messages: [] });
}

export function remember(text) {
  const value = load();
  if (!value.enabled) return;
  text = String(text).replace(/[\w.+-]+@[\w.-]+\.[a-z]{2,}/gi, '[redacted]')
    .replace(/(?<!\w)\+?\d(?:(?:[ ()-]|\.(?=\d))*\d){7,}(?!\w)/g, '[redacted]').slice(0, 500);
  value.messages = [...value.messages, text].slice(-LIMIT);
  save(value);
}

export function context(messages, grammar) {
  const recent = new Set(messages.slice(-12).filter((m) => m.role === 'user').map((m) => m.text.slice(0, 500)));
  const memory = [...new Set(load().messages)].filter((text) => !recent.has(text)).slice(-48);
  const grammar_history = Object.entries(grammar)
    .filter(([key, point]) => /^[a-z_]{1,40}$/.test(key) && Array.isArray(point?.recent))
    .map(([key, point]) => ({ key, recent: point.recent.filter((v) => v === 0 || v === 1).slice(-10) }))
    .filter((point) => point.recent.length).slice(0, 26);
  return { memory, grammar_history };
}
