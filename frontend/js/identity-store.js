// The browser-held device ID and nickname used by play and the API.
const DEVICE_KEY = 'syntaxstack.device';
const NICK_KEY = 'syntaxstack.nickname';
let memoryDevice = null; // used when localStorage is blocked, so one tab still has a stable id

function randomHex32() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');
}

export function getDeviceId() {
  try {
    const v = localStorage.getItem(DEVICE_KEY);
    if (v && /^[0-9a-f]{32}$/.test(v)) return v;
    const id = randomHex32();
    localStorage.setItem(DEVICE_KEY, id);
    return id;
  } catch {
    return (memoryDevice ||= randomHex32());
  }
}

export function getNickname() {
  try {
    const v = (localStorage.getItem(NICK_KEY) || '').trim();
    return checkNickname(v) ? v : '';
  } catch {
    return '';
  }
}

export function clearNickname() {
  try {
    localStorage.removeItem(NICK_KEY);
  } catch {
    /* ignore */
  }
}

export function setNickname(name) {
  try {
    localStorage.setItem(NICK_KEY, name);
  } catch {
    /* storage blocked: the name lives for this page only via the caller */
  }
}

/** Returns the cleaned nickname, or '' when it is not allowed. */
export function checkNickname(raw) {
  const v = String(raw ?? '').trim();
  if (!v || [...v].length > 20) return '';
  if (/[\p{Cc}\p{Cf}]/u.test(v)) return '';
  return v;
}
