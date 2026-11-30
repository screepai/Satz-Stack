// Mock of the progress sync endpoints (?mock=1 only), following docs/api-contract.md "Progress sync codes":
// create / get / put with base_version (409 with the server copy when stale) / delete, 404 for an unknown code.
// The "server" lives in localStorage under syntaxstack.mock.sync (not in the sync allowlist) so a second tab acts as a second device.
import { normalizeCode, formatCode } from './sync.js';

const STORE = 'syntaxstack.mock.sync';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fail = (status, detail, body = null) => Object.assign(new Error(detail), { status, body });
const now = () => Math.floor(Date.now() / 1000);
const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

const read = () => { try { return JSON.parse(localStorage.getItem(STORE)) || {}; } catch { return {}; } };
const write = (all) => { try { localStorage.setItem(STORE, JSON.stringify(all)); } catch { /* storage blocked */ } };

function row(code) {
  const c = normalizeCode(code);
  const all = read();
  if (!c || !all[c]) throw fail(404, 'Mã đồng bộ không đúng hoặc đã hết hạn.');
  return { c, all, r: all[c] };
}

export async function syncCreate(data) {
  await sleep(250);
  if (!data || typeof data !== 'object' || Array.isArray(data)) throw fail(422, 'Dữ liệu không hợp lệ.');
  const all = read();
  const c = Array.from({ length: 12 }, () => ALPHABET[Math.floor(Math.random() * 32)]).join('');
  all[c] = { data, version: 1, updated_at: now() };
  write(all);
  return { code: formatCode(c), version: 1, updated_at: all[c].updated_at };
}

export async function syncGet(code) {
  await sleep(200);
  const { r } = row(code);
  return { data: r.data, version: r.version, updated_at: r.updated_at };
}

export async function syncPut(code, data, baseVersion) {
  await sleep(200);
  const { c, all, r } = row(code);
  if (!Number.isInteger(baseVersion) || baseVersion < 1) throw fail(422, 'base_version không hợp lệ.');
  if (baseVersion !== r.version) throw fail(409, 'Phiên bản cũ.', { data: r.data, version: r.version, updated_at: r.updated_at });
  all[c] = { data, version: r.version + 1, updated_at: now() };
  write(all);
  return { version: all[c].version, updated_at: all[c].updated_at };
}

export async function syncDelete(code) {
  await sleep(150);
  const { c, all } = row(code);
  delete all[c];
  write(all);
  return null;
}
