// Live classroom ("Lớp học trực tiếp"): teacher create + dashboard, student join, progress reporting.
// Pure presentation + thin API glue. The server owns all data; nothing here decides scores.
import * as api from './api.js';
import { upgradeStoredDifficulty } from './storage.js';
import { watchDashboard } from './dashboard-watch.js';
import { createProgressReporter } from './room-progress.js';
import { activityUrl, replaceActivityUrl } from './browser-links.js';
import { TOPICS, TOPIC_NAMES, TOPIC_GLYPH, SKILL_TYPES, TYPE_NAMES, TYPE_SHORT } from './pieces.js';
import { el, anim, toast, confirmDialog, wait } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { showStrip, setMode, setStreak } from './strip.js';
import * as Tournament from './tournament.js';
import * as TournamentTeach from './tournament-teach.js';

const $ = (id) => document.getElementById(id);
import { LEVEL_NAME, validLevel } from './rank-ui.js';
const ROOMS_KEY = 'syntaxstack.rooms';
const SESSION_KEY = 'syntaxstack.room';
const STALE_S = 60;

let nav = { show: () => {}, home: () => {}, play: () => {}, level: () => 'easy' };
let joinEpoch = 0;
const ownsJoin = (epoch) => epoch === joinEpoch && !$('screen-room-join').hidden;

export function initRooms(n) {
  nav = { ...nav, ...n };
  $('btn-room-new').addEventListener('click', () => openRoomNew());
  $('room-code-in').addEventListener('input', (e) => {
    e.target.value = e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '');
    $('room-code-err').hidden = true;
  });
  $('room-code-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const code = $('room-code-in').value.trim().toUpperCase();
    if (code.length !== 5) {
      const p = $('room-code-err');
      p.textContent = 'Mã phòng gồm 5 ký tự.';
      p.hidden = false;
      $('room-code-in').focus();
      return;
    }
    replaceActivityUrl({ room: code });
    openJoin(code);
  });
  $('btn-leave-room').addEventListener('click', () => nav.home());
  document.addEventListener('fullscreenchange', paintFs);
  for (const [id, text] of [['tp-csv-students', 'Tải CSV học sinh'], ['tp-csv-answers', 'Tải CSV câu trả lời']]) {
    const b = $(id);
    b.replaceChildren(icon('download', { size: 16 }), el('span', { text }));
    b.addEventListener('click', () => downloadCsv(b));
  }
}

/** The filename from a Content-Disposition header (filename*=UTF-8'' first), made safe to use as a download name. */
export function csvFilename(disposition, fallback) {
  const star = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(disposition || '');
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(disposition || '');
  let name = '';
  try { name = star ? decodeURIComponent(star[1].trim()) : plain ? plain[1].trim() : ''; } catch { name = plain ? plain[1].trim() : ''; }
  name = name.replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_').slice(0, 120);
  return name || fallback;
}

/** Teacher dashboard: saves the class CSV. The key goes in a header (api.roomExport), never in a URL. */
async function downloadCsv(btn) {
  if (!teachView || btn.disabled) return;
  const { code, key } = teachView;
  const which = btn.dataset.which;
  const label = btn.querySelector('span');
  const text = label.textContent;
  btn.disabled = true;
  label.textContent = 'Đang tải…';
  try {
    const { blob, disposition } = await api.roomExport(code, key, which);
    const url = URL.createObjectURL(blob);
    const a = el('a', { href: url, download: csvFilename(disposition, `lop-${code}-${which === 'students' ? 'hoc-sinh' : 'cau-tra-loi'}.csv`), hidden: true });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    toast('Đã tải tệp CSV.');
  } catch (e) {
    toast(e.status === 403 ? 'Khoá phòng không đúng trên máy này.' : e.status === 404 ? 'Phòng không còn tồn tại.' : 'Không tải được tệp CSV: ' + e.message);
  } finally {
    label.textContent = text;
    btn.disabled = false;
  }
}

// ---- storage / url -----------------------------------------------------------------------------
function loadRooms() {
  try {
    const v = JSON.parse(localStorage.getItem(ROOMS_KEY));
    return v && typeof v === 'object' ? v : {};
  } catch {
    return {};
  }
}
function saveRooms(all) {
  try {
    localStorage.setItem(ROOMS_KEY, JSON.stringify(all));
  } catch {
    /* storage blocked */
  }
}
let student;

export function getStudent() {
  if (student !== undefined) return student;
  try {
    const v = JSON.parse(sessionStorage.getItem(SESSION_KEY));
    student = v && v.code && v.player_token ? upgradeStoredDifficulty(v) : null;
    if (student && student !== v) setStudent(student);
  } catch {
    student = null;
  }
  return student;
}
function setStudent(v) {
  student = v;
  try {
    if (v) sessionStorage.setItem(SESSION_KEY, JSON.stringify(v));
    else sessionStorage.removeItem(SESSION_KEY);
  } catch {
    /* ignore */
  }
}
/** Called from goHome to release the classroom screen and student session. */
export function leaveAll() {
  joinEpoch++;
  stopWatching();
  Tournament.leave();
  setStudent(null);
  reporting?.reporter.close();
  reporting = null;
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
  replaceActivityUrl();
}

export function syncChip(screenId) {
  const chip = $('strip-room');
  const s = getStudent();
  const on = !!s && ['screen-game', 'screen-end', 'screen-tournament'].includes(screenId);
  chip.hidden = !on;
  $('strip').classList.toggle('has-room', on);
  if (on) chip.textContent = `PHÒNG ${s.code} · ${s.nickname}`;
  $('strip').classList.toggle('strip-teach', screenId === 'screen-room-teach');
  const inRoom = !!s;
  $('btn-leave-room').hidden = !inRoom;
  $('btn-menu').hidden = inRoom;
}

// ---- shared bits -------------------------------------------------------------------------------
function submitKey(label) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: label, legendClass: 'kb-label', variant: 'btn', enter: true });
  k.type = 'submit';
  return k;
}
function setBusy(k, busy, label) {
  k.disabled = busy;
  k.querySelector('.kb-label').textContent = busy ? 'Đang xử lý…' : label;
}
function showErr(id, msg) {
  const p = $(id);
  p.replaceChildren(icon('alert', { size: 16 }), el('span', { text: msg }));
  p.hidden = !msg;
}

/** A pasted share link (...?set=abc), a bare id or a "c-..." id -> "c-<id>" for POST /api/rooms, or null when it is none of those. */
export function parseSetRef(text) {
  let raw = String(text || '').trim();
  const q = /[?&]set=([^&#\s]+)/i.exec(raw);
  if (q) raw = decodeURIComponent(q[1]);
  raw = raw.replace(/^c-/i, '').toLowerCase();
  return /^[a-z0-9]{4,24}$/.test(raw) ? 'c-' + raw : null;
}

// ---- teacher: create ---------------------------------------------------------------------------
/** opts.set: a custom set id (from the custom-set screen) to pre-fill "Bộ câu đố tự tạo". */
export function openRoomNew({ set = null } = {}) {
  nav.show('screen-room-new');
  showStrip(true, { back: () => nav.home(), backLabel: 'Về màn hình chính' });
  setMode('LỚP HỌC');
  setStreak(null);
  const lv = validLevel(nav.level());
  const r = document.querySelector(`input[name=room-level][value=${lv}]`);
  if (r) r.checked = true;
  showErr('room-new-err', '');
  const rn = document.querySelector('input[name=room-names][value=random]');
  if (rn) rn.checked = true;
  paintNamesNote();
  const source = document.querySelector(`input[name=room-source][value=${set ? 'set' : 'level'}]`);
  if (source) source.checked = true;
  $('room-set-in').value = set ? 'c-' + String(set).replace(/^c-/, '') : '';
  paintSource();
  const form = $('room-new-form');
  const act = $('room-new-act');
  if (!act.firstChild) act.append(submitKey('Mở phòng'));
  const key = act.firstChild;
  key.disabled = false;
  if (!form._wired) {
    form._wired = true;
    document.querySelectorAll('input[name=room-names]').forEach((i) => i.addEventListener('change', paintNamesNote));
    document.querySelectorAll('input[name=room-source]').forEach((i) => i.addEventListener('change', paintSource));
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (key.disabled) return;
      setBusy(key, true, 'Mở phòng');
      showErr('room-new-err', '');
      try {
        const level = document.querySelector('input[name=room-level]:checked')?.value || 'easy';
        const title = $('room-title-in').value.trim();
        const names = document.querySelector('input[name=room-names]:checked')?.value === 'free' ? 'free' : 'random';
        const fromSet = document.querySelector('input[name=room-source]:checked')?.value === 'set';
        const setId = fromSet ? parseSetRef($('room-set-in').value) : null;
        if (fromSet && !setId) {
          showErr('room-new-err', 'Hãy dán liên kết bộ câu đố (có ?set=…) hoặc mã bắt đầu bằng c-.');
          $('room-set-in').focus();
          return;
        }
        // a custom set replaces the level choice: the API rejects a request that sends both
        const res = await api.createRoom({ ...(setId ? { set_id: setId } : { level }), names, ...(title ? { title } : {}) });
        const all = loadRooms();
        all[res.code] = { teacher_key: res.teacher_key, created: Date.now(), names: res.names || names };
        saveRooms(all);
        if ($('screen-room-new').hidden) return;
        replaceActivityUrl({ teach: res.code });
        openTeach(res.code);
      } catch (err) {
        showErr('room-new-err', err.status === 429 ? 'Bạn mở phòng quá nhanh. Hãy đợi một lát rồi thử lại.'
          : err.status === 404 && document.querySelector('input[name=room-source]:checked')?.value === 'set' ? 'Bộ câu đố đã hết hạn hoặc không tồn tại'
          : 'Không mở được phòng: ' + err.message);
      } finally {
        setBusy(key, false, 'Mở phòng');
      }
    });
  }
  $('room-new-title').focus({ preventScroll: true });
}

function paintSource() {
  const set = document.querySelector('input[name=room-source]:checked')?.value === 'set';
  $('room-level-group').hidden = set;
  $('room-set-group').hidden = !set;
}

function paintNamesNote() {
  const free = document.querySelector('input[name=room-names]:checked')?.value === 'free';
  $('room-names-note').textContent = free ? 'Có bộ lọc từ ngữ; giáo viên có thể ẩn người chơi' : 'Nên dùng khi chiếu lên màn hình lớn';
}

// ---- teacher: dashboard --------------------------------------------------------------------------
let teachWatch = null;
let teachView = null; // cached DOM refs + last rendered json per block

function stopWatching() {
  teachWatch?.stop();
  teachWatch = null;
  teachView = null;
  TournamentTeach.unmountTeach();
}

export function openTeach(code) {
  stopWatching();
  code = String(code || '').toUpperCase();
  let entry = loadRooms()[code];
  if (!entry && api.isMock) {
    // ?mock=1&teach=DEMO1: no real room was created on this machine, so grant the mock key.
    entry = { teacher_key: 'mock-key', created: Date.now() };
    const all = loadRooms();
    all[code] = entry;
    saveRooms(all);
  }
  nav.show('screen-room-teach');
  showStrip(true, { back: () => nav.home(), backLabel: 'Về màn hình chính' });
  setMode(`LỚP HỌC · ${code}`);
  setStreak(null);
  if (!entry) {
    $('teach-main').hidden = true;
    const d = $('teach-denied');
    d.hidden = false;
    const act = $('teach-denied-act');
    const k = keycap({ tag: 'button', topic: 'neutral', legend: 'Mở phòng mới', legendClass: 'kb-label', variant: 'btn', enter: true });
    k.type = 'button';
    k.addEventListener('click', () => { replaceActivityUrl(); openRoomNew(); });
    act.replaceChildren(k, el('button', { class: 'btn', type: 'button', text: 'Về màn hình chính', onclick: () => nav.home() }));
    $('teach-denied-t').focus({ preventScroll: true });
    return;
  }
  $('teach-denied').hidden = true;
  $('teach-main').hidden = false;
  buildTeach(code, entry.teacher_key);
  const key = entry.teacher_key;
  TournamentTeach.mountTeach({ code, key, names: entry.names || 'random', refresh: () => teachWatch?.refresh() });
  setSync('busy');
  teachWatch = watchDashboard({
    path: `/api/rooms/${encodeURIComponent(code)}/updates`,
    headers: { 'X-Teacher-Key': key },
    active: () => !$('screen-room-teach').hidden,
    mockSnapshot: () => api.roomSummary(code, key),
    onSnapshot(summary) {
      renderSummary(summary);
      setSync('ok');
    },
    onError(error, terminal) {
      setSync('error');
      if (terminal) $('tp-sync-t').textContent = error.status === 403
        ? 'khoá phòng không đúng trên máy này' : 'phòng không còn tồn tại';
    },
  });
  $('tp-code').focus({ preventScroll: true });
}

function paintFs() {
  const b = $('tp-fs');
  if (b) b.textContent = document.fullscreenElement ? 'Thoát toàn màn hình' : 'Toàn màn hình';
  TournamentTeach.syncFs(); // the fair-play panel never shows on the projector
}

function buildTeach(code, key) {
  // join panel
  const codeEl = $('tp-code');
  codeEl.setAttribute('aria-label', 'Mã phòng ' + code.split('').join(' '));
  codeEl.replaceChildren(...[...code].map((ch, i) => {
    const k = keycap({ topic: TOPICS[i % 4], legend: ch, legendClass: 'legend legend-c' });
    k.setAttribute('aria-hidden', 'true');
    return k;
  }));
  const img = $('tp-qr');
  img.src = api.roomQrUrl(code);
  img.alt = `Mã QR vào phòng ${code}`;
  const joinUrl = activityUrl({ room: code });
  $('tp-url').textContent = joinUrl.host + joinUrl.pathname + joinUrl.search;
  $('tp-title').textContent = '';
  $('tp-count').replaceChildren();
  $('tp-mock').hidden = !api.isMock;
  $('tp-fs').hidden = !document.documentElement.requestFullscreen;
  paintFs();
  const close = $('tp-close');
  close.disabled = false;
  close.textContent = 'Đóng phòng';
  const copilotBody = $('tp-copilot-body');
  if (copilotBody) {
    copilotBody.replaceChildren(el('p', { class: 'tp-none', text: 'Bấm Phân tích lớp học để Misaki tóm tắt lỗi nổi bật và gợi ý bài ôn.' }));
  }

  // heatmap skeleton
  const grid = el('div', { class: 'sk-grid sk-map hm-grid', role: 'table', 'aria-label': 'Bản đồ nhiệt của cả lớp: 4 chủ đề, mỗi chủ đề 7 dạng câu đố' });
  grid.append(el('span', { class: 'sk-corner', 'aria-hidden': 'true' }));
  for (const ty of SKILL_TYPES) {
    grid.append(el('span', { class: 'pv-label sk-colh', 'aria-hidden': 'true' },
      el('span', { class: 'full', text: TYPE_NAMES[ty] }), el('span', { class: 'short', text: TYPE_SHORT[ty] })));
  }
  const cells = {};
  for (const t of TOPICS) {
    const lab = keycap({ topic: t, legend: el('span', {}, el('span', { class: 'full', text: TOPIC_NAMES[t] }), el('span', { class: 'short', text: TOPIC_GLYPH[t] })), legendClass: 'sk-lab', cls: 'sk-labkey' });
    lab.setAttribute('aria-hidden', 'true');
    grid.append(lab);
    for (const ty of SKILL_TYPES) {
      const n = el('b', { class: 'hm-n', text: '–' });
      const pct = el('span', { class: 'hm-pct', 'aria-hidden': 'true' });
      const c = el('div', { class: 'hm-cell', role: 'cell', 'data-lv': '0', 'aria-label': `${TOPIC_NAMES[t]}, ${TYPE_NAMES[ty]}: chưa có dữ liệu` }, n, pct);
      cells[`${t}:${ty}`] = { c, n, pct, v: '' };
      grid.append(c);
    }
  }
  $('tp-grid').replaceChildren(grid);
  teachView = { cells, json: {}, code, key, open: true };

  if (!$('tp-close')._wired) {
    $('tp-close')._wired = true;
    $('tp-close').addEventListener('click', async () => {
      if (!teachView) return;
      const { code: c, key: k } = teachView;
      const ch = await confirmDialog({
        title: 'Đóng phòng?',
        text: 'Học sinh sẽ không thể vào phòng hoặc tải thêm câu đố. Bạn vẫn xem được kết quả đã ghi nhận.',
        buttons: [{ label: 'Đóng phòng', value: 'go', variant: 'primary' }, { label: 'Để mở', value: 'no', variant: 'ghost' }],
      });
      if (ch !== 'go' || teachView?.code !== c) return;
      try {
        await api.closeRoom(c, k);
        if (teachView?.code !== c) return;
        paintOpen(false);
        teachWatch?.refresh();
      } catch (e) {
        toast('Không đóng được phòng: ' + e.message);
      }
    });
    $('tp-del').addEventListener('click', async () => {
      if (!teachView) return;
      const { code: c, key: k } = teachView;
      const ch = await confirmDialog({
        title: 'Xoá dữ liệu phòng?',
        text: 'Toàn bộ kết quả của phòng này sẽ bị xoá và không khôi phục được.',
        buttons: [{ label: 'Xoá dữ liệu', value: 'go', variant: 'danger' }, { label: 'Giữ lại', value: 'no', variant: 'ghost' }],
      });
      if (ch !== 'go' || teachView?.code !== c) return;
      try {
        await api.deleteRoom(c, k);
      } catch (e) {
        if (e.status !== 404) {
          toast('Không xoá được phòng: ' + e.message);
          return;
        }
      }
      const all = loadRooms();
      delete all[c];
      saveRooms(all);
      toast('Đã xoá dữ liệu phòng.');
      nav.home();
    });
    $('tp-fs').addEventListener('click', () => {
      if (document.fullscreenElement) document.exitFullscreen?.();
      else document.documentElement.requestFullscreen?.().catch(() => toast('Trình duyệt không cho phép toàn màn hình.'));
    });
    const runBtn = $('tp-copilot-run');
    const setBtn = $('tp-copilot-set');
    if (runBtn) {
      runBtn.addEventListener('click', async () => {
        if (!teachView || runBtn.disabled) return;
        const { code: c, key: k } = teachView;
        const prev = runBtn.textContent;
        runBtn.disabled = true;
        runBtn.textContent = 'Đang phân tích…';
        try {
          const data = await api.roomCopilot(c, k);
          if (!teachView || teachView.code !== c) return;
          const chips = (data.top_misconceptions || []).map((m) =>
            el('span', { class: 'chip t-neutral', text: `${m.label} (${m.count})` }));
          $('tp-copilot-body').replaceChildren(
            el('p', { class: 'tp-cp-sum', text: data.summary }),
            el('p', { class: 'tp-cp-tip', text: data.teaching_tip }),
            chips.length ? el('div', { class: 'tp-cp-chips' }, ...chips) : null,
          );
        } catch (e) {
          toast('Chưa phân tích được lớp: ' + e.message);
        } finally {
          runBtn.disabled = false;
          runBtn.textContent = prev;
        }
      });
    }
    if (setBtn) {
      setBtn.addEventListener('click', async () => {
        if (!teachView || setBtn.disabled) return;
        const { code: c, key: k } = teachView;
        const prev = setBtn.textContent;
        setBtn.disabled = true;
        setBtn.textContent = 'Đang tạo bộ ôn…';
        try {
          const data = await api.roomCopilotFollowup(c, k);
          if (!teachView || teachView.code !== c) return;
          const setId = data?.set?.id;
          const openBtn = el('button', { class: 'btn', type: 'button', text: 'Mở phòng mới với bộ này' });
          openBtn.addEventListener('click', () => openRoomNew({ set: setId }));
          const copyBtn = el('button', { class: 'btn', type: 'button', text: 'Sao chép liên kết chia sẻ' });
          copyBtn.addEventListener('click', async () => {
            const url = activityUrl({ set: String(setId).replace(/^c-/, '') }).href;
            try { await navigator.clipboard.writeText(url); toast('Đã sao chép liên kết bộ câu đố.'); }
            catch { toast(url); }
          });
          $('tp-copilot-body').replaceChildren(
            el('p', { class: 'tp-cp-sum', text: data.note || 'Đã tạo bộ câu đố ôn tập cho lớp.' }),
            el('div', { class: 'tp-cp-acts' }, openBtn, copyBtn),
          );
        } catch (e) {
          toast('Chưa tạo được bộ ôn: ' + e.message);
        } finally {
          setBtn.disabled = false;
          setBtn.textContent = prev;
        }
      });
    }
  }
  renderEmpty();
}

function paintOpen(open) {
  teachView.open = open;
  const close = $('tp-close');
  close.disabled = !open;
  close.textContent = open ? 'Đóng phòng' : 'Phòng đã đóng';
  const tp = $('tp-title');
  if (teachView.set) { // a custom-set room shows the set instead of the level
    tp.replaceChildren(el('span', { text: teachView.title || 'Bộ câu đố' }), el('span', { class: 'chip t-neutral', text: 'TỰ TẠO' }),
      ...(open ? [] : [el('span', { text: 'ĐÃ ĐÓNG' })]));
  } else {
    tp.textContent = (teachView.title ? teachView.title + ' · ' : '') + (open ? LEVEL_NAME[teachView.level] || '' : 'ĐÃ ĐÓNG');
  }
}

function renderEmpty() {
  $('tp-empty').hidden = false;
  $('tp-mist').replaceChildren(el('p', { class: 'tp-none', text: 'Chưa có lỗi nào.' }));
  $('tp-uns').replaceChildren(el('li', { class: 'tp-none', text: 'Chưa có câu nào bị bỏ lại.' }));
  $('tp-players').replaceChildren(el('li', { class: 'tp-none', text: 'Chưa có ai vào phòng.' }));
  $('tp-recent').replaceChildren(el('li', { class: 'tp-none', text: 'Chưa có hoạt động.' }));
  $('tp-count').replaceChildren(el('b', { text: '0' }), ' người đã vào');
}

/** Only loading and trouble are shown; a healthy live feed is the normal state, so the line hides (keeping its space). */
function setSync(state) {
  const bad = state === 'error';
  $('tp-sync-led').style.setProperty('--c', bad ? 'var(--crash)' : 'var(--muted)');
  $('tp-sync').classList.toggle('is-ok', state === 'ok');
  $('tp-sync').classList.toggle('is-bad', bad);
  $('tp-sync-t').textContent = bad ? 'mất kết nối, đang thử lại' : 'Đang tải…';
}

const same = (k, v) => {
  const s = JSON.stringify(v);
  if (teachView.json[k] === s) return true;
  teachView.json[k] = s;
  return false;
};

function chip(topic, text) {
  return el('span', { class: 'chip t-' + (TOPIC_NAMES[topic] ? topic : 'neutral'), text: text || TOPIC_NAMES[topic] || 'Chung' });
}

export function agoText(s) {
  s = Math.max(0, Math.round(Number(s) || 0));
  if (s < 5) return 'vừa xong';
  if (s < 60) return `${s} giây trước`;
  if (s < 3600) return `${Math.floor(s / 60)} phút trước`;
  return `${Math.floor(s / 3600)} giờ trước`;
}

function renderSummary(s) {
  if (!teachView) return;
  teachView.level = s.level;
  teachView.title = s.title || '';
  teachView.set = s.set_id || '';
  if (!same('meta', [s.title, s.level, s.open, s.set_id])) paintOpen(!!s.open);
  TournamentTeach.renderTeach(s);
  const answers = s.totals?.answers || 0;
  $('tp-empty').hidden = answers > 0;

  const nPlayers = s.totals?.players ?? s.players?.length ?? 0;
  if (!same('count', nPlayers)) {
    $('tp-count').replaceChildren(el('b', { text: String(nPlayers) }), ' người đã vào');
  }

  // heatmap
  for (const t of TOPICS) {
    for (const ty of SKILL_TYPES) {
      const ref = teachView.cells[`${t}:${ty}`];
      const g = s.grid?.[t]?.[ty] || { answers: 0, correct: 0 };
      const v = `${g.correct}/${g.answers}`;
      if (ref.v === v) continue;
      const first = ref.v === '';
      ref.v = v;
      const rate = g.answers ? g.correct / g.answers : null;
      const lv = rate == null ? '0' : rate < 0.5 ? 'crash' : rate < 0.8 ? 'warn' : 'ok';
      ref.c.dataset.lv = lv;
      ref.n.textContent = g.answers ? v : '–';
      ref.pct.textContent = g.answers ? Math.round(rate * 100) + '%' : '';
      ref.c.setAttribute('aria-label', g.answers
        ? `${TOPIC_NAMES[t]}, ${TYPE_NAMES[ty]}: ${g.correct} trên ${g.answers} đúng`
        : `${TOPIC_NAMES[t]}, ${TYPE_NAMES[ty]}: chưa có dữ liệu`);
      if (!first && g.answers) {
        anim(ref.c, [{ filter: 'brightness(1)' }, { filter: 'brightness(1.7)', offset: 0.3 }, { filter: 'brightness(1)' }], { duration: 700 });
      }
    }
  }

  // top mistakes
  if (!same('mist', s.top_mistakes)) {
    const list = s.top_mistakes || [];
    if (!list.length) {
      $('tp-mist').replaceChildren(el('p', { class: 'tp-none', text: 'Chưa có lỗi nào.' }));
    } else {
      const [top, ...rest] = list;
      $('tp-mist').replaceChildren(
        el('div', { class: 'mist-top t-' + (TOPIC_NAMES[top.topic] ? top.topic : 'neutral') },
          el('p', { class: 'mist-label', text: top.label }),
          el('div', { class: 'mist-meta' },
            el('b', { class: 'mist-count', text: '×' + top.count }),
            chip(top.topic),
            el('span', { class: 'mist-who', text: `${top.players} người` }))),
        // replaceChildren() turns a null argument into the text "null", so only pass the list when there is one
        ...(rest.length ? [el('ol', { class: 'mist-list' }, ...rest.slice(0, 4).map((m) =>
          el('li', {}, el('span', { class: 'mist-l', text: m.label }), chip(m.topic), el('b', { class: 'mist-c', text: '×' + m.count }))))] : []));
    }
  }

  // unsolved
  if (!same('uns', s.unsolved)) {
    const list = (s.unsolved || []).slice(0, 5);
    $('tp-uns').replaceChildren(...(list.length
      ? list.map((u) => el('li', { class: 'uns-item' },
          el('p', { class: 'uns-prompt', text: u.prompt }),
          el('div', { class: 'uns-meta' }, chip(u.topic), el('span', { text: `${u.attempts} lượt thử · ${u.players} người` }))))
      : [el('li', { class: 'tp-none', text: 'Chưa có câu nào bị bỏ lại.' })]));
  }

  // leaderboard
  if (!same('players', s.players)) {
    const list = [...(s.players || [])].sort((a, b) => b.score - a.score || b.correct - a.correct);
    const STATUS = { playing: ['ok', 'đang chơi'], nofit: ['warn', 'hết chỗ'], crash: ['crash', 'đã sập'] };
    $('tp-players').replaceChildren(...(list.length
      ? list.map((p, i) => {
          const stale = p.last_seen_s > STALE_S;
          const [color, word] = STATUS[p.status] || STATUS.playing;
          return el('li', { class: 'pl-row' + (stale ? ' is-stale' : '') },
            el('span', { class: 'pl-rank', text: String(i + 1) }),
            el('span', { class: 'pl-led' }, el('i', { class: 'led' + (stale ? '' : ' on'), style: { '--c': `var(--${color})` } }),
              el('span', { class: 'sr-only', text: stale ? 'không hoạt động' : word })),
            el('span', { class: 'pl-name', text: p.nickname }),
            el('span', { class: 'pl-ok' }, icon('check', { size: 14 }), `${p.correct}/${p.answers}`),
            el('b', { class: 'pl-score', text: String(p.score) }),
            p.player_id ? el('button', { class: 'pl-hide', type: 'button', 'aria-label': `Ẩn ${p.nickname} khỏi phòng`, text: 'Ẩn', onclick: (ev) => hidePlayer(p, ev.currentTarget.closest('.pl-row')) }) : null);
        })
      : [el('li', { class: 'tp-none', text: 'Chưa có ai vào phòng.' })]));
  }

  // Recent activity includes elapsed time, which changes between snapshots.
  const rec = (s.recent || []).slice(0, 8);
  $('tp-recent').replaceChildren(...(rec.length
    ? rec.map((r) => el('li', { class: 'rc-item ' + (r.correct ? 'is-ok' : 'is-bad') },
        el('span', { class: 'rc-mark' }, icon(r.correct ? 'check' : 'x', { size: 16 }), el('span', { class: 'sr-only', text: r.correct ? 'đúng' : 'sai' })),
        el('b', { class: 'rc-name', text: r.nickname }),
        el('span', { class: 'rc-what', text: [TOPIC_NAMES[r.topic], TYPE_SHORT[r.type] && TYPE_NAMES[r.type], !r.correct && r.mistake_label].filter(Boolean).join(' · ') }),
        el('span', { class: 'rc-ago', text: agoText(r.ago_s) })))
    : [el('li', { class: 'tp-none', text: 'Chưa có hoạt động.' })]));
}

async function hidePlayer(p, row) {
  if (!teachView) return;
  const { code, key } = teachView;
  const ch = await confirmDialog({
    title: 'Ẩn người chơi?',
    text: `Ẩn ${p.nickname} khỏi phòng? Người này sẽ không được tính nữa.`,
    buttons: [{ label: 'Ẩn người chơi', value: 'go', variant: 'danger' }, { label: 'Giữ lại', value: 'no', variant: 'ghost' }],
  });
  if (ch !== 'go') return;
  try {
    await api.kickPlayer(code, p.player_id, key);
  } catch (e) {
    if (e.status !== 404) {
      toast('Không ẩn được người chơi: ' + e.message);
      return;
    }
  }
  if (row?.isConnected) row.remove();
  if (!$('tp-players').children.length) $('tp-players').append(el('li', { class: 'tp-none', text: 'Chưa có ai vào phòng.' }));
  if (teachView?.code === code) teachView.json.players = null;
  toast(`Đã ẩn ${p.nickname}.`);
  if (teachView?.code === code) teachWatch?.refresh();
}

// ---- student: join -------------------------------------------------------------------------------
export async function openJoin(code) {
  code = String(code || '').toUpperCase();
  nav.show('screen-room-join');
  showStrip(true, { back: () => nav.home(), backLabel: 'Về màn hình chính' });
  setMode('LỚP HỌC · ' + code);
  setStreak(null);
  $('rj-code').textContent = 'PHÒNG ' + code;
  $('rj-set').hidden = true;
  $('rj-title').textContent = 'Vào phòng';
  $('rj-sub').textContent = 'Đang tìm phòng…';
  showErr('rj-err', '');
  const act = $('rj-act');
  if (!act.firstChild) act.append(submitKey('Vào phòng'));
  const key = act.firstChild;
  setBusy(key, false, 'Vào phòng');
  key.disabled = true;
  const input = $('rj-nick');
  $('rj-free').hidden = true;
  $('rj-random').hidden = true;
  $('rj-got').hidden = true;
  const prev = getStudent();
  if (prev && prev.code === code) input.value = prev.nickname;
  const form = $('room-join-form');
  form._code = code;
  let info = null;
  const mine = ++joinEpoch;

  if (!form._wired) {
    form._wired = true;
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (key.disabled || !form._info) return;
      const room = form._info;
      const code = form._code;
      const free = room.names === 'free';
      const epoch = joinEpoch;
      const nickname = free ? input.value.trim() : '';
      if (free && !nickname) {
        showErr('rj-err', 'Hãy nhập một biệt danh.');
        input.focus();
        return;
      }
      setBusy(key, true, 'Vào phòng');
      showErr('rj-err', '');
      try {
        const r = await api.joinRoom(code, nickname);
        if (!ownsJoin(epoch)) return;
        const name = r.nickname || nickname;
        if (!free && name) {
          // random mode: show the assigned name for a moment before the game starts
          const got = $('rj-got');
          got.replaceChildren('Tên của bạn: ', el('b', { text: name }));
          got.hidden = false;
          await wait(1400);
          if (!ownsJoin(epoch)) return;
        }
        setStudent({ code, player_token: r.player_token, nickname: name, level: r.level, set_id: r.set_id || room.set_id || null });
        replaceActivityUrl({ room: code });
        // a room with a tournament shows its waiting screen instead of free play
        const view = await Tournament.probe(code, r.player_token);
        if (!ownsJoin(epoch)) return;
        if (view) Tournament.enter(getStudent(), view);
        else {
          nav.play(r.level || room.level);
          Tournament.watchForStart(getStudent()); // the teacher may start a tournament later
        }
      } catch (err) {
        if (!ownsJoin(epoch)) return;
        const msg = { 404: 'Không tìm thấy phòng', 410: 'Phòng đã đóng', 409: 'Phòng đã đủ người' }[err.status] || (err.status === 422 ? err.message || 'Biệt danh này không được dùng. Hãy chọn tên khác.' : err.message);
        showErr('rj-err', msg);
        setBusy(key, false, 'Vào phòng');
        if (err.status === 404 || err.status === 410 || err.status === 409) key.disabled = true;
        return;
      }
      setBusy(key, false, 'Vào phòng');
    });
  }
  form._info = null;

  try {
    info = await api.getRoom(code);
  } catch (err) {
    if (!ownsJoin(mine)) return;
    $('rj-sub').textContent = '';
    showErr('rj-err', err.status === 404 ? 'Không tìm thấy phòng' : err.status === 410 ? 'Phòng đã đóng' : 'Không tải được phòng: ' + err.message);
    $('rj-title').focus({ preventScroll: true });
    return;
  }
  if (!ownsJoin(mine)) return;
  form._info = info;
  $('rj-title').textContent = info.title || 'Vào phòng';
  $('rj-set').hidden = !info.set_id;
  $('rj-sub').textContent = `${info.set_id ? 'Bộ câu đố tự tạo' : `Cấp độ ${LEVEL_NAME[info.level] || info.level}`} · Wort Rescue · ${info.players} người đã vào`;
  if (info.open === false) {
    showErr('rj-err', 'Phòng đã đóng');
    $('rj-title').focus({ preventScroll: true });
    return;
  }
  const free = info.names === 'free';
  $('rj-free').hidden = !free;
  $('rj-random').hidden = free;
  key.disabled = false;
  if (free) input.focus({ preventScroll: true });
  else key.focus({ preventScroll: true });
}

// ---- student: progress reporting -------------------------------------------------------------------
let reporting = null;

/** G = the Wort Rescue game state. Sends on change, at most every 2 s; the final state is sent at once.
 *  Rescue games only: the server bounds the score by Rescue rules, and a Practice score must not overwrite it. */
export function reportProgress(G, { force = false } = {}) {
  const student = getStudent();
  if (!student || !G || G.mode !== 'rescue') return;
  const { code, player_token } = student;
  if (reporting?.token !== player_token) {
    reporting?.reporter.close();
    reporting = { token: player_token, reporter: createProgressReporter(
      (snapshot) => api.roomProgress(code, { player_token, ...snapshot }),
    ) };
  }
  const over = G.phase === 'over';
  const snap = { score: G.score | 0, status: over ? (G.endReason === 'crash' ? 'crash' : 'nofit') : 'playing', bugs_fixed: G.bugsFixed | 0 };
  reporting.reporter.report(snap, force || over);
}

/** New game in the same room: let the next report go out immediately. */
export function resetProgress() {
  reporting?.reporter.reset();
}
