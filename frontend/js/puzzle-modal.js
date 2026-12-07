// Puzzle panel: renders the German puzzle types (fill, pick, sentence ordering, find the error, plus transform, listen and reply), hints, confirm and result.
// Desktop: docks over the side column so the board stays visible. Phone: bottom sheet with a grab handle.
import * as api from './api.js';
import { recordMistake, recordSkill, recordGrammar, recordMetGrammar, practiceHistory, loadTipsSeen, markTipSeen } from './storage.js';
import { getReinforcementState, recordVerifiedOutcome } from './misaki-reinforcement.js';
import { noteGrammarMiss, noteMistake, reviewable } from './reviews.js';
import { HINT_PENALTY_PCT } from './game.js';
import { el, anim, EASE, reducedMotion, toast } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { typeName } from './pieces.js';
import { sentenceListen } from './sentence-voice.js';
import { speechSupported, isListening, setListening, canSpeak, speak, stopSpeaking, audioUrl, preloadAudio, releaseAudio } from './speech.js';
import { TOPIC_NAMES } from './pieces.js';
import { titleBar, label, note, tutorNote } from './editor.js';
import { markedText, genderLegend } from './gender.js';
import { grammarLink } from './grammar-card.js';
import { bump, habitGroups, withHabits } from './step-feedback.js';

// Plain-text sentences. The checker may accept several orders, so nothing here assumes one.
const cap1 = (t) => (t ? t[0].toLocaleUpperCase('de') + t.slice(1) : t);
const joinWords = (ws) => ws.join(' ').replace(/\s+([.,!?;:])/g, '$1');
// The game adds the final punctuation itself: "?" for a question puzzle (puzzle.question), "!" for an imperative (puzzle.exclamation), "." otherwise. No tile for it.
const withEnd = (text, question, exclamation = false) => (text && !/[.?!]$/.test(text) ? text + (question ? '?' : exclamation ? '!' : '.') : text);
// Tile puzzles: sentence ordering plus the three newer types. Transform, reply and listen come with spare tiles, so the answer may use a subset of the tray.
const TILE_TYPES = new Set(['parsons', 'transform', 'reply', 'listen']);
const SPARE_TYPES = new Set(['transform', 'reply', 'listen']);
// Misaki's one-line tip the first time a new type appears (the Vietnamese text is translated by i18n-en.js)
const TIPS = { transform: 'Đổi câu theo yêu cầu nhé!', listen: 'Nghe rồi xếp lại câu nhé!', reply: 'Trả lời bằng một câu nhé!' };
const deNorm = (t) => String(t).toLocaleLowerCase('de').replace(/\s+([.,!?;:])/g, '$1').replace(/\s+/g, ' ').trim();
/** Sentence block for a German puzzle. slot: { text } turns `___` into the inline blank. */
function sentence(text, { slot = null, label = 'Câu tiếng Đức' } = {}) {
  const wrap = el('div', { class: 'sent', role: 'region', 'aria-label': label, lang: 'de' });
  if (slot && text.includes('___')) {
    const [a, b] = text.split('___');
    wrap.append(a, el('span', { class: 'blank' + (slot.text ? ' filled' : ''), 'aria-label': slot.text ? 'Đã điền: ' + slot.text : 'Chỗ trống', text: slot.text || '' }), b);
  } else wrap.append(text);
  return wrap;
}
// Skill map: the puzzle type comes from the template id suffix (falls back to the public `type`).
const SKILL_SUFFIX = { _fill: 'fill_blank', _predict: 'predict_output', _parsons: 'parsons', _bug: 'find_bug' };
function noteSkill(puzzle, topic, correct) {
  if (puzzle.grammar) {
    recordGrammar(puzzle.grammar, correct); // custom sets carry `grammar: null`: skipped
    recordVerifiedOutcome({ grammar: puzzle.grammar, mode: 'puzzle', passed: !!correct });
  }
  const tpl = puzzle.template_id;
  if (!tpl) return;
  const hit = Object.keys(SKILL_SUFFIX).find((x) => tpl.endsWith(x));
  recordSkill({ templateId: tpl, topic: puzzle.topic || topic, type: hit ? SKILL_SUFFIX[hit] : puzzle.type, correct, prompt: puzzle.prompt });
}
const desktop = () => window.matchMedia('(min-width: 1024px)').matches;

function enterKey(label, onclick, { id, disabled = false, cls = '' } = {}) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: label, legendClass: 'kb-label', variant: 'btn', enter: true, cls });
  k.type = 'button';
  if (id) k.id = id;
  k.disabled = disabled;
  k.addEventListener('click', onclick);
  return k;
}

/**
 * opts: {puzzle, topic, title, boss, tag, maxAttempts, free, penalties, awardText, startHint, inlineHost}
 * An inline question resolves as soon as the answer is correct and returns the sentence for the board recap.
 * returns Promise<{correct, maxHint, response}>
 */
export function openPuzzle(opts) {
  const { topic, title, boss = null, tag = null, maxAttempts = 1, free = 0, penalties = true,
    awardText, startHint = 0, initialHints = [], onResult = null, onAttempt = null, onHint = null, track = true, standalone = false, noReview = false, coachLevel = null,
    intro = '', introSource = 'canned', closeLabel = 'Về báo cáo', clock = null, closeOn = null, listenToggle = false,
    inlineHost = null, allowHints = true, misakiReview = false, puzzleApi = api.plainPuzzles } = opts;
  let puzzle = opts.puzzle; // a Listen puzzle can be swapped for another one ("I can't listen now"); callers get the last one back as `puzzle`
  // listenToggle: Wort Rescue practice only. Sentence-ordering puzzles then get the "Nghe" switch (the puzzle carries `speech` when listening was on at fetch time).
  // clock: { get: () => seconds left, total } (PvP lock limit only; solo modes pass nothing). closeOn: a promise that closes the panel when it settles.
  const root = document.getElementById('modal-root');
  const app = document.getElementById('app');
  const gameScreen = document.getElementById('screen-game');

  return new Promise((resolve) => {
    // Sentence ordering starts with every tile in the answer row; the spare-tile types start with an empty answer and a full tray.
    const freshState = () => ({
      option: null,
      lineId: null,
      order: puzzle.type === 'parsons' ? puzzle.lines.map((l) => ({ id: l.id, indent: 0 })) : [],
      active: puzzle.type === 'parsons' ? puzzle.lines[0].id : null,
      hints: [...initialHints],
      attempts: 0,
      phase: 'answer', // answer | confirm | sending | result
      error: '',
      note: '',
      info: '', // a calm status line (the Listen swap)
      primary: null,
      voiceOk: null, // listening: null = still looking for a German voice, true / false = found / none
      listenNote: '',
      showTr: false, // reply: the bubble's translation is open
      tip: null, // the puzzle type whose first-time tip is showing
      swapping: false, // a Listen swap request is running
      counts: {}, // stepped feedback: error group -> misses so far on this puzzle (a new puzzle starts empty)
      sentCounts: {}, // the counts the last check was sent with (the reveal request repeats them)
      feedback: null, // the feedback of the latest wrong check: { count, stage, text, grammar, show_answer }
      revealing: false, // the "show answer" request is running
    });
    let st = freshState();
    const maxHint = () => Math.min(3, Math.max(startHint, st.hints.length)); // a 4th listen hint costs like the 3rd
    const lineById = (id) => puzzle.lines.find((l) => l.id === id);
    // find_bug options carry `line_id`. If a server build omits it, infer the target line from shared words (best effort).
    const words = (t) => new Set(t.match(/[\wÀ-ỹ]+/g) || []);
    const guessed = new Map();
    const optLine = (o) => {
      if (o.line_id) return o.line_id;
      if (guessed.has(o.id)) return guessed.get(o.id);
      const w = words(o.text);
      let best = null;
      let bestScore = 0;
      for (const l of puzzle.lines) {
        const lw = words(l.text);
        let sc = [...w].filter((x) => lw.has(x)).length;
        if ((o.text.match(/^\w+/) || [''])[0] === (l.text.match(/^\w+/) || ['x'])[0]) sc += 1.5;
        if (sc > bestScore) {
          bestScore = sc;
          best = l.id;
        }
      }
      guessed.set(o.id, best);
      return best;
    };

    const titleId = 'pz-title';
    const metaText = () => inlineHost ? title : (boss ? boss.toUpperCase() : tag ? tag : `Mức ${puzzle.tier}/3`);
    const barHolder = el('div');
    const body = el('div', { class: 'pz-body' });
    const edge = el('div', { class: 'pz-edge', 'aria-hidden': 'true' });
    const panel = el('div', { class: 'pz-panel editor', role: inlineHost ? 'region' : 'dialog', 'aria-modal': inlineHost ? null : 'true', 'aria-labelledby': titleId, tabindex: '-1' },
      el('div', { class: 'pz-grab', 'aria-hidden': 'true' }, el('i')), barHolder, body, edge);
    // ---- lock clock (PvP): a 3px bar draining left to right on the top edge + a seconds chip in the header ----
    const clockChip = clock ? el('span', { class: 'pz-clock-chip', 'data-s': 'ok' }) : null;
    const clockBar = clock ? el('div', { class: 'pz-clock', 'aria-hidden': 'true', 'data-s': 'ok' }, el('i')) : null;
    let clockTimer = 0;
    let clockAnchor = null; // { left, at }: where the bar animation was started
    let clockShown = -1;
    function clockTick() {
      if (!clock || st.closing) return;
      const left = Math.max(0, clock.get());
      const lvl = left > 10 ? 'ok' : left > 5 ? 'warn' : 'crit';
      const whole = Math.ceil(left);
      if (whole !== clockShown) {
        clockShown = whole;
        clockChip.textContent = whole + ' s';
        clockChip.setAttribute('aria-label', `Còn ${whole} giây`);
      }
      if (clockChip.dataset.s !== lvl) { clockChip.dataset.s = lvl; clockBar.dataset.s = lvl; }
      const bar = clockBar.firstChild;
      if (reducedMotion()) {
        bar.style.transform = 'scaleX(' + Math.min(1, left / clock.total) + ')';
        return;
      }
      const now = performance.now();
      const drift = clockAnchor ? Math.abs(left - (clockAnchor.left - (now - clockAnchor.at) / 1000)) : 99;
      if (drift > 0.4) { // (re)start the linear drain from the time left now; a new server state can reseed it
        clockAnchor = { left, at: now };
        bar.style.animation = 'none';
        void bar.offsetWidth;
        bar.style.animation = '';
        bar.style.setProperty('--clock-dur', clock.total + 's');
        bar.style.setProperty('--clock-delay', -(clock.total - left) + 's');
      }
    }
    if (clockBar) panel.append(clockBar);
    const scrim = el('div', { class: 'pz-scrim' });
    const layer = el('div', { class: `${inlineHost ? 'pz-inline' : 'pz-layer'} t-${topic}${standalone ? ' standalone' : ''}` }, scrim, panel);

    panel.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        if (standalone && st.phase !== 'sending') finish();
      }
      if (e.key === 'Enter' && !e.target.closest('button, input, a') && st.primary) {
        e.preventDefault();
        st.primary();
      }
    });

    // ---- docking ----
    function dock() {
      if (standalone) return;
      const side = document.querySelector('#screen-game .side');
      if (!side || !desktop()) return;
      const r = side.getBoundingClientRect();
      layer.style.setProperty('--dock-x', r.left + 'px');
      layer.style.setProperty('--dock-y', Math.max(r.top, 64) + 'px');
      layer.style.setProperty('--dock-w', r.width + 'px');
    }
    if (!inlineHost) window.addEventListener('resize', dock);

    // ---- answer widgets ----
    function correctOptionId() {
      if (st.phase !== 'result') return null;
      if (st.correct) return st.option;
      const sol = st.response?.solution_code;
      if (!sol || !puzzle.options) return null;
      const S = deNorm(sol);
      for (const o of puzzle.options) {
        let cand;
        if (puzzle.type === 'fill_blank') cand = puzzle.code.replace('___', o.text);
        else if (puzzle.type === 'predict_output') cand = o.text;
        else cand = joinWords(puzzle.lines.map((l) => (l.id === optLine(o) ? o.text : l.text)));
        if (deNorm(cand) === S) return o.id;
      }
      return null;
    }

    function optionKeys(list = puzzle.options, find = false) {
      const block = puzzle.type === 'predict_output';
      const grp = el('div', { class: 'opts' + (block ? ' opts-block' : ''), role: 'radiogroup', 'aria-label': 'Lựa chọn' });
      const result = st.phase === 'result';
      const rightId = correctOptionId();
      for (const o of list) {
        const sel = st.option === o.id;
        const target = find ? lineById(optLine(o)) : null;
        const legend = el('span', { class: 'opt-fl' }, target ? el('span', { class: 'opt-line', text: `sửa "${target.text}"` }) /* needs a Vietnamese diacritic: the EN translator only runs patterns on such text */ : null, el('span', { class: 'opt-de', lang: 'de', text: o.text }));
        let state = '';
        if (result) {
          if (o.id === rightId || (sel && st.correct)) state = ' is-correct';
          else if (sel) state = ' is-wrong';
        }
        const k = keycap({ tag: 'button', topic: 'neutral', legend, legendClass: 'kb-label', variant: 'btn', cls: 'opt' + (find ? ' opt-find' : '') + ' opt-de-key' + (sel ? ' sel' : '') + state });
        k.type = 'button';
        k.setAttribute('role', 'radio');
        k.setAttribute('aria-checked', sel ? 'true' : 'false');
        k.disabled = st.phase !== 'answer';
        k.addEventListener('click', () => {
          st.option = o.id;
          render();
          body.querySelector('.opt.sel')?.focus({ preventScroll: true });
        });
        grp.append(k);
      }
      return grp;
    }

    function smallKey(iconName, aria, fn, off) {
      const k = keycap({ tag: 'button', topic: 'neutral', legend: icon(iconName, { size: 18 }), legendClass: 'legend legend-c', cls: 'sk' });
      k.type = 'button';
      k.disabled = off;
      k.setAttribute('aria-label', aria);
      k.addEventListener('click', fn);
      return k;
    }

    // German parsons: a wrapping row of word-chunk tiles. Tap selects, arrow keys / the two buttons reorder, drag reorders.
    const chunkText = (it, i) => (i === 0 ? cap1(lineById(it.id).text) : lineById(it.id).text);
    const focusActiveChunk = () => body.querySelector('.pcard.active .pchunk')?.focus({ preventScroll: true });
    // The answer row: tap selects a tile, arrow keys / the buttons reorder, drag reorders. Sentence ordering starts with every tile here.
    function answerList(dis) {
      const list = el('ul', { class: 'pl pl-de', 'aria-label': 'Các từ trong câu, sắp xếp từ trái sang phải', lang: 'de' });
      st.order.forEach((it, i) => {
        const text = chunkText(it, i);
        const chip = keycap({ tag: 'button', topic: 'neutral', legend: text, legendClass: 'chunk-text', cls: 'pchunk' });
        chip.type = 'button';
        chip.disabled = dis;
        chip.setAttribute('aria-label', `Từ ${text}, vị trí ${i + 1}`);
        chip.setAttribute('aria-pressed', st.active === it.id ? 'true' : 'false');
        chip.addEventListener('click', () => {
          if (chip.dataset.dragged) return;
          st.active = it.id;
          render();
          focusActiveChunk();
        });
        chip.addEventListener('keydown', (e) => {
          if (dis || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return;
          e.preventDefault();
          st.active = it.id;
          move(i, e.key === 'ArrowLeft' ? -1 : 1);
          focusActiveChunk();
        });
        chip.addEventListener('pointerdown', (e) => startChunkDrag(e, li, chip));
        const li = el('li', { class: 'pcard pcard-de' + (st.active === it.id ? ' active' : ''), dataset: { id: it.id } }, chip);
        list.append(li);
      });
      return list;
    }
    function chunkControls(extra = null) {
      const ai = st.order.findIndex((o) => o.id === st.active);
      const act = ai >= 0 ? lineById(st.active).text : '';
      return el('div', { class: 'pc-ctl', role: 'group', 'aria-label': 'Điều khiển từ ' + act },
        smallKey('arrow-left', `Đưa từ ${act} sang trái`, () => { move(ai, -1); focusActiveChunk(); }, ai <= 0),
        smallKey('arrow-right', `Đưa từ ${act} sang phải`, () => { move(ai, 1); focusActiveChunk(); }, ai < 0 || ai === st.order.length - 1),
        extra ? extra(ai, act) : null);
    }
    function parsonsWidget() {
      const dis = st.phase !== 'answer';
      const preview = el('div', { class: 'pv' }, label('Câu của bạn', 'pv-label'),
        sentence(withEnd(joinWords(st.order.map(chunkText)), puzzle.question, puzzle.exclamation), { label: 'Câu của bạn' }));
      return el('div', { class: 'parsons parsons-de' }, answerList(dis), dis ? null : chunkControls(), preview);
    }
    // Transform, reply and listen: an answer row on top, the tray of tiles below. Tap a tray tile to add it, tap an answer tile and "Trả về khay" to put it back. Spare tiles stay in the tray.
    const focusTray = () => (body.querySelector('.ptray') || body.querySelector('.pcard.active .pchunk'))?.focus({ preventScroll: true });
    function unplace(i) {
      if (i < 0) return;
      st.order.splice(i, 1);
      st.active = st.order[Math.min(i, st.order.length - 1)]?.id ?? null;
      render();
      (st.active ? focusActiveChunk : focusTray)();
    }
    function trayWidget() {
      const dis = st.phase !== 'answer' || st.swapping;
      const used = new Set(st.order.map((o) => o.id));
      const left = puzzle.lines.filter((l) => !used.has(l.id));
      const zone = st.order.length
        ? answerList(dis)
        : el('p', { class: 'pl-empty', text: 'Chạm vào các từ bên dưới để ghép câu.' });
      const drop = (ai, act) => el('button', { class: 'btn pc-drop', type: 'button', onclick: () => unplace(ai) },
        icon('x', { size: 16 }), el('span', { text: 'Trả về khay' }), el('span', { class: 'sr-only', text: ': ' + act }));
      const tray = el('ul', { class: 'pl pl-de pl-tray', 'aria-label': 'Khay từ. Chạm vào một từ để thêm vào câu', lang: 'de' });
      for (const l of left) {
        const chip = keycap({ tag: 'button', topic: 'neutral', legend: l.text, legendClass: 'chunk-text', cls: 'ptray' });
        chip.type = 'button';
        chip.disabled = dis;
        chip.setAttribute('aria-label', `Thêm từ ${l.text} vào câu`);
        chip.addEventListener('click', () => {
          st.order.push({ id: l.id, indent: 0 });
          st.active = l.id;
          render();
          focusTray();
        });
        tray.append(el('li', { class: 'pcard pcard-de' }, chip));
      }
      const preview = st.order.length
        ? el('div', { class: 'pv' }, label('Câu của bạn', 'pv-label'),
          sentence(withEnd(joinWords(st.order.map(chunkText)), puzzle.question, puzzle.exclamation), { label: 'Câu của bạn' }))
        : null;
      return el('div', { class: 'parsons parsons-de tray-w' },
        el('div', { class: 'ans-zone' + (st.order.length ? '' : ' is-empty') }, zone),
        dis || !st.order.length ? null : chunkControls(drop),
        preview,
        left.length ? label('Khay từ', 'pv-label') : null,
        left.length ? tray : null);
    }
    function startChunkDrag(e, li, chip) {
      if (st.phase !== 'answer' || (e.pointerType === 'mouse' && e.button !== 0)) return;
      const list = li.parentElement;
      const x0 = e.clientX;
      const y0 = e.clientY;
      let dragging = false;
      const onMove = (ev) => {
        if (!dragging) {
          if (Math.hypot(ev.clientX - x0, ev.clientY - y0) < 6) return;
          dragging = true;
          li.classList.add('dragging');
        }
        const over = [...list.children].find((x) => {
          if (x === li) return false;
          const r = x.getBoundingClientRect();
          return ev.clientX >= r.left && ev.clientX <= r.right && ev.clientY >= r.top && ev.clientY <= r.bottom;
        });
        if (!over) return;
        const r = over.getBoundingClientRect();
        if (ev.clientX < r.left + r.width / 2) list.insertBefore(li, over);
        else over.after(li);
      };
      const onUp = () => {
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        window.removeEventListener('pointercancel', onUp);
        if (!dragging) return; // a plain tap falls through to the click handler
        chip.dataset.dragged = '1'; // swallow the click that follows the release
        setTimeout(() => delete chip.dataset.dragged, 0);
        const ids = [...list.children].map((x) => x.dataset.id);
        st.order = ids.map((id) => st.order.find((o) => o.id === id));
        st.active = li.dataset.id;
        render();
        focusActiveChunk();
      };
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);
    }

    function move(i, d) {
      const j = i + d;
      if (j < 0 || j >= st.order.length) return;
      [st.order[i], st.order[j]] = [st.order[j], st.order[i]];
      render();
    }
    function findBugWidget() {
      const selOpt = puzzle.options.find((o) => o.id === st.option);
      const hi = st.lineId || (selOpt && optLine(selOpt));
      const row = el('div', { class: 'sent sent-pick', role: 'listbox', 'aria-label': 'Chạm vào một từ để chỉ xem các cách sửa của từ đó', lang: 'de' });
      puzzle.lines.forEach((l) => {
        row.append(el('button', {
          class: 'word' + (hi === l.id ? ' target' : ''), type: 'button', role: 'option', 'aria-selected': st.lineId === l.id ? 'true' : 'false',
          disabled: st.phase !== 'answer', text: l.text,
          onclick: () => { st.lineId = st.lineId === l.id ? null : l.id; render(); },
        }));
      });
      let list = puzzle.options;
      let head = 'Chọn cách sửa đúng. Chạm vào một từ để lọc các lựa chọn.';
      if (st.lineId) {
        const filtered = puzzle.options.filter((o) => optLine(o) === st.lineId || o.id === st.option);
        if (filtered.length) {
          list = filtered;
          head = `Các cách sửa từ "${lineById(st.lineId).text}":`;
        } else head = 'Không có lựa chọn cho từ này. Đang hiện tất cả:';
      }
      const wrap = el('div', { class: 'fb' }, row);
      wrap.append(el('div', { class: 'fb-filter' }, note(head, 'sub'),
        st.lineId ? el('button', { class: 'btn', type: 'button', text: 'Xem tất cả', onclick: () => { st.lineId = null; render(); } }) : null));
      wrap.append(optionKeys(list, true));
      return wrap;
    }

    // ---- listening (sentence ordering, practice only): hear the German sentence, build it without the meaning line ----
    let canListen = false;
    let clipUrl = null;
    const listening = () => canListen && !!puzzle.speech && isListening() && st.voiceOk !== false;
    // Server audio (`speech_audio`, a same-origin WAV) is used first; the browser voice is the fallback when it is absent or fails.
    // A Listen puzzle has nothing else: no text exists in the browser before the answer.
    function setClip() {
      canListen = listenToggle && puzzle.type === 'parsons';
      clipUrl = (puzzle.type === 'parsons' && puzzle.speech) || puzzle.type === 'listen' || puzzle.type === 'reply' ? audioUrl(puzzle.speech_audio) : null;
    }
    setClip();
    const noSoundNote = () => (clipUrl ? 'Không phát được âm thanh câu này, nên bài giữ ở chế độ đọc thường.'
      : speechSupported ? 'Máy này chưa có giọng đọc tiếng Đức, nên bài giữ ở chế độ đọc thường.' : 'Trình duyệt này không đọc to được, nên bài giữ ở chế độ đọc thường.');
    async function checkVoice(autoplay) {
      st.voiceOk = null;
      st.listenNote = '';
      if (clipUrl) preloadAudio(clipUrl); // only now that the puzzle is open
      const ok = clipUrl ? true : await canSpeak();
      if (st.closing) return;
      st.voiceOk = ok;
      if (!ok) st.listenNote = noSoundNote();
      render();
      if (ok && autoplay && st.phase === 'answer') say(false);
    }
    /** Plays the sentence. When neither the clip nor a browser voice works, the reading mode (with the meaning line) comes back. */
    async function say(slow) {
      const mine = puzzle;
      const ok = await speak(puzzle.speech || '', { slow, audio: clipUrl });
      if (!ok && puzzle.type === 'listen') {
        if (puzzle === mine) cantListen(true); // the audio does not play: swap, no penalty
        return;
      }
      if (!ok && !st.closing && st.voiceOk !== false) {
        st.voiceOk = false;
        st.listenNote = noSoundNote();
        render();
      }
    }
    function speakerKey(label, aria, slow, name) {
      const k = keycap({ tag: 'button', topic: 'neutral', legend: el('span', { class: 'ls-in' }, icon('volume', { size: 18 }), el('span', { text: label })), legendClass: 'kb-label', variant: 'btn', cls: 'ls-speak ' + name });
      k.type = 'button';
      k.setAttribute('aria-label', aria);
      k.addEventListener('click', () => { say(slow); });
      return k;
    }
    function listenBar() {
      const on = isListening();
      const toggle = keycap({ tag: 'button', topic: 'neutral', legend: el('span', { class: 'ls-in' }, icon('volume', { size: 18 }), el('span', { text: 'Nghe' })), legendClass: 'kb-label', variant: 'btn', cls: 'ls-toggle' });
      toggle.type = 'button';
      toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
      toggle.setAttribute('aria-label', 'Chế độ nghe câu tiếng Đức');
      toggle.addEventListener('click', () => {
        const next = !isListening();
        setListening(next);
        st.listenNote = '';
        if (!next) stopSpeaking();
        else if (!puzzle.speech) st.listenNote = 'Đã bật. Câu đố sắp xếp câu tiếp theo sẽ có âm thanh.';
        else checkVoice(true);
        render();
        body.querySelector('.ls-toggle')?.focus({ preventScroll: true });
      });
      const row = el('div', { class: 'ls-row' }, toggle);
      if (listening() && st.phase === 'answer') {
        row.append(speakerKey('Nghe câu', 'Nghe câu tiếng Đức', false, 'ls-play'), speakerKey('Chậm', 'Nghe chậm câu tiếng Đức', true, 'ls-slow'));
      }
      return el('div', { class: 'ls' }, row,
        st.listenNote ? el('p', { class: 'ls-note', role: 'status', text: st.listenNote }) : null,
        listening() && st.phase === 'answer' ? el('p', { class: 'ls-note', text: 'Câu hỏi đã ẩn nghĩa. Nghe rồi sắp xếp các từ.' }) : null);
    }
    /** After a sentence-ordering puzzle (when it carries `speech`): hear the finished sentence again. */
    function replayLine() {
      if (puzzle.type !== 'parsons' || !puzzle.speech || !(speechSupported || clipUrl)) return null;
      const b = el('button', { class: 'btn sv-btn ls-replay', type: 'button', 'aria-label': 'Nghe lại câu: ' + puzzle.speech }, icon('volume', { size: 16 }), el('span', { text: 'Nghe lại câu' }));
      b.addEventListener('click', async () => { if (!(await speak(puzzle.speech, { audio: clipUrl }))) toast(clipUrl ? 'Không phát được âm thanh câu này.' : 'Máy này chưa có giọng đọc tiếng Đức.'); });
      return b;
    }

    // ---- listen puzzle: play / slow play (unlimited), no text anywhere before the answer, and a way out when there is no sound ----
    function listenPanel() {
      const off = st.swapping;
      const play = speakerKey('Nghe', 'Nghe câu tiếng Đức', false, 'ls-play');
      const slow = speakerKey('Chậm', 'Nghe chậm câu tiếng Đức', true, 'ls-slow');
      play.disabled = off;
      slow.disabled = off;
      const cant = el('button', { class: 'btn ls-cant', type: 'button', disabled: off, onclick: () => cantListen(false) },
        icon('volume-x', { size: 16 }), el('span', { text: 'Mình không nghe được lúc này' }));
      return el('div', { class: 'ls ls-listen' }, el('div', { class: 'ls-row' }, play, slow),
        el('p', { class: 'ls-note', text: 'Nghe câu rồi xếp các từ. Bạn nghe lại bao nhiêu lần cũng được.' }), cant);
    }
    /** Swaps the Listen puzzle for another type (cant-listen). No score, no streak, no answer is sent. `auto`: the audio failed on its own. */
    async function cantListen(auto) {
      if (st.swapping || st.phase === 'result' || st.phase === 'sending' || st.closing || puzzle.type !== 'listen') return;
      st.swapping = true;
      st.note = '';
      stopSpeaking();
      render();
      let res;
      try {
        res = await puzzleApi.cantListen(puzzle.id);
        if (!res?.puzzle?.id) throw new Error('Máy chủ không trả về câu đố khác');
      } catch (e) {
        if (st.closing) return;
        st.swapping = false;
        st.note = 'Không đổi được câu đố: ' + e.message;
        render();
        return;
      }
      if (st.closing) return;
      if (clipUrl) releaseAudio(clipUrl);
      puzzle = res.puzzle;
      st = freshState();
      prepare();
      st.info = auto ? 'Không phát được âm thanh nên mình đổi sang câu khác. Không bị trừ điểm.' : 'Đã đổi sang câu khác. Không bị trừ điểm và chuỗi vẫn giữ nguyên.';
      render();
      panel.focus({ preventScroll: true });
    }
    /** After a Listen puzzle is answered: the sentence, its gloss and a replay button together. */
    function listenedBlock(r) {
      if (puzzle.type !== 'listen' || !r?.listened_text) return null;
      const url = audioUrl(r.speech_audio) || clipUrl;
      const marks = genderMarks();
      const again = url ? el('button', { class: 'btn sv-btn ls-replay', type: 'button', 'aria-label': 'Nghe lại câu: ' + r.listened_text }, icon('volume', { size: 16 }), el('span', { text: 'Nghe lại câu' })) : null;
      again?.addEventListener('click', async () => { if (!(await speak('', { audio: url }))) toast('Không phát được âm thanh câu này.'); });
      return el('div', { class: 'ln-res' }, label('Câu bạn vừa nghe', 'ln-label'),
        el('p', { class: 'ln-text', lang: 'de', translate: 'no' }, marks ? markedText(r.listened_text, marks) : r.listened_text),
        marks ? genderLegend() : null,
        r.gloss ? el('p', { class: 'ln-gloss', text: r.gloss }) : null,
        again);
    }

    // ---- transform: the sentence to change and what to do with it ----
    function transformBlock() {
      return el('div', { class: 'tf' }, label('Câu gốc', 'tf-label'), sentence(puzzle.source || '', { label: 'Câu gốc' }),
        el('p', { class: 'tf-chip', role: 'note' }, icon('arrow-down', { size: 16 }), el('span', { text: puzzle.instruction || '' })));
    }

    // ---- reply: a chat message from someone else, tap it to read the meaning ----
    function replyBubble() {
      const open = st.showTr;
      const bubble = el('button', { class: 'rp-bubble' + (open ? ' is-open' : ''), type: 'button', 'aria-expanded': open ? 'true' : 'false', 'aria-controls': 'rp-tr' },
        el('span', { class: 'rp-de', lang: 'de', translate: 'no', text: puzzle.bubble || '' }),
        open
          ? el('span', { class: 'rp-tr', id: 'rp-tr', text: puzzle.bubble_translation || '' })
          : el('span', { class: 'rp-hint', text: 'Chạm để xem nghĩa' }));
      bubble.addEventListener('click', () => {
        st.showTr = !st.showTr;
        render();
        body.querySelector('.rp-bubble')?.focus({ preventScroll: true });
      });
      // audio only when the payload carries it (the server voice may be off)
      const hear = clipUrl ? speakerKey('Nghe', 'Nghe câu của bạn kia', false, 'rp-play') : null;
      return el('div', { class: 'rp' }, el('span', { class: 'rp-av', 'aria-hidden': 'true' }, 'DE'), bubble, hear);
    }

    // ---- Misaki's first-time tip for a new puzzle type ----
    function tipBlock() {
      const box = tutorNote({ text: TIPS[st.tip], named: true, cls: 'tip' });
      const x = el('button', { class: 'icon-btn tip-x', type: 'button', 'aria-label': 'Ẩn lời nhắc' }, icon('x', { size: 16 }));
      x.addEventListener('click', () => {
        st.tip = null;
        render();
        panel.focus({ preventScroll: true });
      });
      box.querySelector('.tutor-head')?.append(x);
      return box;
    }

    // Everything that depends on the current puzzle, at open and after a swap.
    function prepare() {
      setClip();
      if (puzzle.grammar) recordMetGrammar(puzzle.grammar); // met_grammar for the next puzzle request
      if (!clock && TIPS[puzzle.type] && !loadTipsSeen().includes(puzzle.type)) {
        st.tip = puzzle.type;
        markTipSeen(puzzle.type);
      }
      if (puzzle.type === 'listen') {
        const mine = puzzle;
        const guard = () => { if (puzzle === mine && st.phase !== 'result') cantListen(true); };
        if (!clipUrl) queueMicrotask(guard); // no usable audio at all
        else preloadAudio(clipUrl)?.addEventListener('error', guard, { once: true }); // the file fails to load (404, 503)
      }
    }

    // ---- hints ----
    const hintLevels = () => (puzzle.type === 'listen' ? 4 : 3); // listen: slow replay, word count, first word, verb
    function penaltyText(level) {
      if (!penalties) return 'không ảnh hưởng điểm';
      if (level <= free) return 'miễn phí';
      return `−${HINT_PENALTY_PCT[Math.min(level, 3)]}% điểm`;
    }
    async function showHint() {
      const level = st.hints.length + 1;
      if (level > hintLevels() || st.phase !== 'answer' || st.hintBusy || st.swapping) return;
      const mine = puzzle;
      st.note = '';
      st.hintBusy = true;
      render();
      try {
        const h = await puzzleApi.getHint(puzzle.id, level, { coach: !!coachLevel });
        if (puzzle !== mine) return;
        st.hints.push(h);
        onHint?.(level, h);
      } catch (e) {
        if (puzzle !== mine) return;
        st.note = 'Không tải được gợi ý: ' + e.message;
      }
      st.hintBusy = false;
      if (st.closing) return;
      render();
      if (mine.type === 'listen' && level === 1 && st.hints.length === 1) say(true); // hint 1 is the slow replay: play it
    }

    // ---- submit ----
    function payload(reveal) {
      if (TILE_TYPES.has(puzzle.type)) return { order: st.order.map((o) => ({ line_id: o.id, indent: o.indent })), reveal };
      if (puzzle.type === 'find_bug') {
        // v2 answers with option_id only; line_id is ignored by the server but kept for older builds
        const o = puzzle.options.find((x) => x.id === st.option);
        return { option_id: st.option, line_id: o ? optLine(o) : undefined, reveal };
      }
      return { option_id: st.option, reveal };
    }
    const complete = () => (puzzle.type === 'parsons' ? true : SPARE_TYPES.has(puzzle.type) ? st.order.length > 0 : !!st.option);

    // The answer is shown only when the player asks for it ("Xem đáp án"), except in a one-try puzzle (nothing left to step through).
    // Never in ranked, races, duels or a classroom: the server refuses there, and the button is not drawn.
    const canReveal = (fb) => !!fb?.show_answer && !puzzleApi.inCompetition;

    async function submit() {
      if (st.phase === 'sending' || st.phase === 'result' || st.swapping || st.revealing || st.closing) return;
      st.attempts++;
      st.errorGrammar = null;
      st.feedback = null;
      const final = st.attempts >= maxAttempts;
      st.phase = 'sending';
      st.error = '';
      render();
      let res;
      const answer = payload(final && maxAttempts <= 1);
      const habits = habitGroups(practiceHistory(), getReinforcementState().skills);
      const counts = withHabits(st.counts, habits);
      try {
        res = await puzzleApi.submitAnswer(puzzle.id, { ...answer, mistake_counts: counts, habit_groups: habits });
      } catch (e) {
        if (st.closing) return;
        st.attempts--;
        st.phase = 'answer';
        st.error = 'Không gửi được câu trả lời: ' + e.message + '. Hãy thử lại.';
        render();
        return;
      }
      if (st.closing) return;
      // A scored serve names the puzzle by a run-scoped alias; once answered, the server names the bank puzzle, and the
      // review, rematch, debrief and mistake stores use that from here on (docs/tournament.md section 16.1).
      if (res.puzzle_id && res.puzzle_id !== puzzle.id) puzzle.id = res.puzzle_id;
      st.lastAnswer = answer;
      st.sentCounts = counts;
      st.sentHabits = habits;
      onAttempt?.(answer, res, puzzle);
      if (!res.correct) {
        bump(st.counts, res.error_group); // only the diagnosed group goes up
        st.feedback = res.feedback || null;
        st.wrongAnswer = answer;
        if (!standalone && !api.isMock) recordMistake({ topic, puzzleId: puzzle.id, errorGroup: res.error_group });
        // spaced review: Wort Rescue and standalone practice only (never ranked, PvP, classroom, custom sets or the review session itself)
        if (!noReview && !puzzleApi.inCompetition && reviewable(puzzle)) {
          if (!noteGrammarMiss(res.review_focus, { puzzle_id: puzzle.id }) && !api.isMock) noteMistake(puzzle, topic);
        }
      }
      if (res.correct || final) {
        st.phase = 'result';
        st.response = res;
        st.correct = res.correct;
        if (track) noteSkill(puzzle, topic, !!res.correct);
        if (inlineHost && res.correct) return finish();
        render();
        flashEdge(res.correct);
        if (onResult) onResult(res, { maxHint: maxHint(), answer: st.wrongAnswer || null });
        body.querySelector('#pz-continue')?.focus({ preventScroll: true });
        body.querySelector('.res')?.scrollIntoView({ block: 'nearest' });
      } else {
        st.phase = 'answer';
        st.error = res.feedback?.text || res.message || 'Chưa đúng.'; // hint step: the authored hint; rule step: the rule line
        st.errorGrammar = res.feedback ? res.feedback.grammar : res.grammar || null; // the card link comes with the rule step
        render();
        anim(panel, [0, -5, 5, -4, 4, 0].map((x) => ({ transform: `translateX(${x}px)` })), { duration: 260, easing: EASE.out });
      }
    }

    /** "Xem đáp án": the same answer again with reveal: true. The puzzle is not marked correct and earns nothing. */
    async function revealAnswer() {
      if (st.revealing || !st.lastAnswer || st.closing) return;
      st.revealing = true;
      st.note = '';
      render();
      let res;
      try {
        res = await puzzleApi.submitAnswer(puzzle.id, { ...st.lastAnswer, reveal: true, mistake_counts: st.sentCounts,
          habit_groups: st.sentHabits });
      } catch (e) {
        st.revealing = false;
        if (st.closing) return;
        st.note = 'Không lấy được đáp án: ' + e.message + '. Hãy thử lại.';
        render();
        return;
      }
      st.revealing = false;
      if (st.closing) return;
      if (res.correct) return render(); // cannot happen for an answer that was wrong a moment ago; keep the screen as it is
      const wasOpen = st.phase !== 'result'; // a wrong try with attempts left: showing the answer ends the puzzle here
      const oldAudio = audioUrl(st.response?.speech_audio);
      st.lastAnswer = { ...st.lastAnswer, reveal: true };
      if (st.wrongAnswer) st.wrongAnswer = { ...st.wrongAnswer, reveal: true };
      st.response = res;
      st.correct = false;
      st.phase = 'result';
      st.feedback = null;
      if (oldAudio && oldAudio !== audioUrl(res.speech_audio)) releaseAudio(oldAudio);
      if (wasOpen) {
        if (track) noteSkill(puzzle, topic, false);
        if (onResult) onResult(res, { maxHint: maxHint(), answer: st.wrongAnswer || null });
      }
      render();
      body.querySelector('#pz-continue')?.focus({ preventScroll: true });
      body.querySelector('.res')?.scrollIntoView({ block: 'nearest' });
    }
    function revealButton() {
      return el('button', { class: 'btn pz-reveal', type: 'button', disabled: st.revealing, onclick: revealAnswer },
        icon('eye', { size: 16 }), el('span', { text: st.revealing ? 'Đang lấy đáp án…' : 'Xem đáp án' }));
    }

    function flashEdge(ok) {
      edge.style.borderColor = ok ? 'var(--matcha)' : 'var(--crash)';
      anim(edge, [{ opacity: 0 }, { opacity: 1, offset: 0.25 }, { opacity: 0 }], { duration: 520, easing: EASE.out });
    }

    function finish({ askMisaki = false } = {}) {
      if (st.closing) return;
      st.closing = true;
      clearInterval(clockTimer);
      stopSpeaking();
      if (clipUrl) releaseAudio(clipUrl);
      const replayUrl = audioUrl(st.response?.speech_audio);
      if (replayUrl) releaseAudio(replayUrl);
      const result = { correct: !!st.correct, maxHint: maxHint(), response: st.response, answer: st.wrongAnswer || null, timedOut: !!st.timedOut, puzzle };
      if (misakiReview && st.lastAnswer) {
        const attempts = st.correct && st.wrongAnswer ? [st.wrongAnswer, st.lastAnswer] : [st.lastAnswer];
        result.misakiAttempt = { puzzle_review: { attempts: attempts.map((answer) => ({ ...answer, puzzle_id: puzzle.id })) } };
        result.askMisaki = askMisaki;
      }
      if (inlineHost) {
        layer.remove();
        return resolve({ ...result, sentence: st.correct ? st.response.listened_text || st.response.solution_code || st.response.sentence_voice?.transcript || playerText() : '' });
      }
      window.removeEventListener('resize', dock);
      layer.style.pointerEvents = 'none';
      panel.style.pointerEvents = 'none';
      app.inert = false;
      gameScreen.classList.remove('dim');
      document.body.classList.remove('modal-open');
      // resolve immediately so the next animation (clear / crash) starts the moment "Tiếp tục" is pressed
      resolve(result);
      const out = desktop() ? [{ transform: 'none', opacity: 1 }, { transform: 'translateX(12px)', opacity: 0 }] : [{ transform: 'translateY(0)' }, { transform: 'translateY(100%)' }];
      anim(scrim, [{ opacity: 1 }, { opacity: 0 }], { duration: 180, easing: EASE.out, fill: 'forwards' });
      anim(panel, out, { duration: 180, easing: EASE.out, fill: 'forwards' }).finished.then(() => layer.remove());
    }

    // ---- render ----
    function render() {
      const keepScroll = body.scrollTop;
      const bar = titleBar({ label: TOPIC_NAMES[topic] || 'Câu tiếng Đức', meta: metaText(), check: st.phase === 'result' && st.correct });
      if (clockChip) bar.querySelector('.ed-meta').after(clockChip);
      barHolder.replaceChildren(bar);
      body.textContent = '';
      const hideMeaning = listening() && st.phase !== 'result'; // the prompt carries the Vietnamese / English meaning of the sentence
      body.append(el('h2', { id: titleId, class: inlineHost ? 'sr-only' : 'pz-title lbl', text: `${title} · ${typeName(puzzle.type)}` }));
      if (st.tip) body.append(tipBlock());
      const promptLine = el('p', { class: 'prompt', text: hideMeaning ? 'Nghe câu tiếng Đức rồi sắp xếp các từ thành câu đúng.' : puzzle.prompt });
      if (puzzle.type === 'transform') {
        body.append(transformBlock());
        if (deNorm(puzzle.prompt || '') !== deNorm(puzzle.instruction || '')) body.append(promptLine); // the server may send the instruction as the prompt too
      } else if (puzzle.type === 'reply') {
        body.append(replyBubble(), label('Ý bạn muốn nói', 'rp-label'), promptLine);
      } else body.append(promptLine);
      if (puzzle.type === 'listen' && st.phase !== 'result') body.append(listenPanel());
      if (canListen) body.append(listenBar());
      if (intro) body.append(tutorNote({ text: intro, source: introSource, cls: 'explain' }));

      if (puzzle.type === 'fill_blank') {
        const chosen = puzzle.options.find((o) => o.id === st.option);
        body.append(sentence(puzzle.code, { slot: { text: chosen ? chosen.text : '' } }), optionKeys());
      } else if (puzzle.type === 'predict_output') {
        body.append(optionKeys());
      } else if (puzzle.type === 'parsons') {
        body.append(parsonsWidget());
      } else if (SPARE_TYPES.has(puzzle.type)) {
        body.append(trayWidget());
      } else {
        body.append(findBugWidget());
      }

      if (st.hints.length) {
        const hl = el('ol', { class: 'hints', 'aria-live': 'polite' });
        st.hints.forEach((h, i) => hl.append(el('li', {}, coachLevel
          ? tutorNote({ text: h.text, source: h.source, context: `Gợi ý ${i + 1}`, named: true })
          : note(`Gợi ý ${i + 1}: ${h.text}`))));
        body.append(hl);
      }
      if (st.note) body.append(el('p', { class: 'msg-err', role: 'alert', text: st.note }));
      if (st.info) body.append(el('p', { class: 'cm sub', role: 'status', text: st.info }));
      if (st.error) body.append(el('p', { class: 'msg-err', role: 'alert' }, icon('x', { size: 14 }), st.error));
      if (st.error && st.errorGrammar) body.append(grammarLink(st.errorGrammar));
      if (st.error && st.phase === 'answer' && canReveal(st.feedback)) body.append(revealButton());

      if (st.phase === 'result') body.append(resultPanel());
      else body.append(footer());
      if (standalone && st.phase !== 'result' && st.phase !== 'sending') {
        body.append(el('button', { class: 'btn', type: 'button', text: closeLabel, onclick: finish }));
      }
      body.scrollTop = keepScroll;
    }

    function attemptsDots() {
      if (maxAttempts <= 1) return null;
      const dots = el('div', { class: 'dots', role: 'img', 'aria-label': `Còn ${maxAttempts - st.attempts} lần thử` });
      for (let i = 0; i < maxAttempts; i++) dots.append(el('i', { class: i < st.attempts ? 'used' : '' }));
      return el('div', { class: 'attempts' }, el('span', { text: 'Lượt thử' }), dots);
    }

    function footer() {
      const next = st.hints.length + 1;
      const busy = st.phase === 'sending' || st.swapping || st.revealing;

      if (st.phase === 'confirm') {
        st.primary = busy ? null : submit;
        return el('div', { class: 'confirm', role: 'group', 'aria-label': 'Xác nhận' },
          el('p', { class: 'confirm-q', text: 'Chốt câu trả lời này? Chỉ có 1 lần.' }),
          el('div', { class: 'foot-row' },
            enterKey('Chốt', submit, { disabled: busy }),
            el('button', { class: 'btn', type: 'button', text: 'Xem lại', disabled: busy, onclick: () => { st.phase = 'answer'; render(); } })));
      }

      const hintBtn = !allowHints ? null : next <= hintLevels()
        ? el('button', { class: 'btn hint-btn', type: 'button', disabled: busy || st.hintBusy, onclick: showHint },
            icon('bulb', { size: 18 }), st.hintBusy ? 'Đang tải gợi ý…' : coachLevel ? 'Hỏi Misaki' : `Gợi ý ${next}/${hintLevels()}`,
            el('span', { class: 'pen', text: ' · ' + penaltyText(next) }))
        : el('span', { class: 'hint-done', text: 'Đã xem hết gợi ý' });
      const go = () => (maxAttempts === 1 ? ((st.phase = 'confirm'), render()) : submit());
      st.primary = complete() && !busy && !st.hintBusy ? go : null;
      const checkKey = enterKey(busy ? 'Đang chấm…' : 'Kiểm tra', go, { disabled: !complete() || busy || st.hintBusy });
      return el('div', { class: 'foot' }, attemptsDots(), el('div', { class: 'foot-row' }, hintBtn, checkKey));
    }

    function playerText() {
      const chosen = puzzle.options?.find((o) => o.id === st.option);
      if (puzzle.type === 'fill_blank') return puzzle.code.replace('___', chosen ? chosen.text : '___');
      if (puzzle.type === 'predict_output') return chosen ? chosen.text : '';
      if (TILE_TYPES.has(puzzle.type)) return withEnd(joinWords(st.order.map(chunkText)), puzzle.question, puzzle.exclamation);
      return withEnd(joinWords(puzzle.lines.map((l) => (chosen && l.id === optLine(chosen) ? chosen.text : l.text))), puzzle.question, puzzle.exclamation);
    }

    function explainControl() {
      if (misakiReview && st.lastAnswer) {
        return el('button', { class: 'btn', type: 'button', text: 'Hỏi Misaki về câu này',
          onclick: () => finish({ askMisaki: true }) });
      }
      const answer = coachLevel ? st.lastAnswer : st.wrongAnswer;
      if (!answer) return null;
      // the plain explanation names the right answer, so it waits until the answer has been shown
      if (!coachLevel && !st.correct && !st.response?.solution_code && !puzzleApi.inCompetition) return null;
      const note = el('div', { 'aria-live': 'polite' });
      const button = el('button', { class: 'btn', type: 'button', text: coachLevel ? 'Hỏi Misaki' : 'Vì sao mình sai?' });
      button.addEventListener('click', async () => {
        if (st.closing) return;
        button.disabled = true;
        note.replaceChildren(tutorNote({ loading: true, named: !!coachLevel }));
        try {
          const previous = coachLevel && st.correct ? st.wrongAnswer : undefined;
          const result = await puzzleApi.explainChoice(puzzle.id, { ...answer, previous }, { coach: !!coachLevel, level: coachLevel });
          if (st.closing) return;
          note.replaceChildren(tutorNote({ text: result.text, source: result.source, cls: 'explain', named: !!coachLevel }),
            ...(result.follow_up ? [predictionCheck(result.follow_up)] : []));
          button.hidden = true;
        } catch (e) {
          if (st.closing) return;
          note.textContent = 'Không tải được giải thích: ' + e.message;
          button.disabled = false;
        }
      });
      return el('div', {}, button, note);
    }

    function predictionCheck(followup) {
      const status = el('p', { role: 'status' });
      const opts = el('div', { class: 'opts opts-block' });
      for (const option of followup.options) {
        opts.append(el('button', { class: 'btn', type: 'button', onclick: async () => {
          if (st.closing) return;
          for (const key of opts.children) key.disabled = true;
          try {
            const checked = await api.submitAnswer(followup.id, { option_id: option.id, reveal: true });
            if (st.closing) return;
            status.textContent = checked.message;
          } catch (e) {
            if (st.closing) return;
            status.textContent = e.message;
            for (const key of opts.children) key.disabled = false;
          }
        } }, el('span', { class: 'opt-de', lang: 'de', text: option.text })));
      }
      return el('details', {}, el('summary', { text: 'Thử câu hỏi tiếp theo' }),
        el('p', { text: followup.prompt }), followup.code ? sentence(followup.code) : null, opts, status);
    }

    // Result: the player's sentence (red) above the correct one (Matcha).
    function sentenceDiff(mine, right, marks = null) {
      const row = (sign, cls, text, marked = null) => el('div', { class: 'diff-line ' + cls },
        el('span', { class: 'sign', 'aria-hidden': 'true', text: sign }),
        marked ? el('span', { class: 'lt', lang: 'de' }, markedText(text, marked)) : el('span', { class: 'lt', lang: 'de', text }));
      return el('div', { class: 'diff diff-de', role: 'region', 'aria-label': 'So sánh với đáp án' },
        mine && deNorm(mine) !== deNorm(right) ? row('-', 'del', mine) : null, row('+', 'add', right, marks));
    }

    // Noun gender marks come with a correct or revealed answer (`gender_marks`). Absent or empty: nothing is added.
    const genderMarks = () => (Array.isArray(st.response?.gender_marks) && st.response.gender_marks.length ? st.response.gender_marks : null);

    // The correct sentence with a "Nghe" button. Absent ticket (voice not configured) -> nothing at all.
    function listenLine(voice, known, showText = true) {
      const text = known || voice?.transcript || '';
      const listen = sentenceListen(voice, text);
      if (!listen) return null;
      return el('div', { class: 'sv-line' }, showText && text ? el('span', { class: 'sv-text', lang: 'de', text }) : null, listen);
    }

    function resultPanel() {
      const r = st.response;
      st.primary = finish;
      const marks = genderMarks();
      if (st.correct) {
        const txt = awardText ? awardText(maxHint()) : null;
        const listenRes = puzzle.type === 'listen';
        const solved = marks && !listenRes ? (r?.solution_code || playerText()) : '';
        return el('div', { class: 'res ok', role: 'status' },
          el('div', { class: 'res-title' }, icon('check', { size: 20 }), 'Chính xác!'),
          txt ? el('div', { class: 'res-pts', text: txt }) : null,
          marks && solved ? el('div', { class: 'sent sent-solved', role: 'region', 'aria-label': 'Câu tiếng Đức', lang: 'de' }, markedText(solved, marks)) : null,
          marks && solved ? genderLegend() : null,
          listenRes ? listenedBlock(r) : listenLine(r?.sentence_voice, r?.solution_code, !(marks && solved)),
          listenRes ? null : replayLine(),
          explainControl(),
          enterKey('Tiếp tục', finish, { id: 'pz-continue' }));
      }
      const sol = r.solution_code || null;
      return el('div', { class: 'res bad', role: 'status' },
        el('div', { class: 'res-title' }, icon('x', { size: 20 }), 'Chưa đúng'),
        r.message ? el('p', { class: 'res-msg', text: r.message }) : null,
        sol ? sentenceDiff(r.sentence || playerText(), sol, puzzle.type === 'listen' ? null : marks) : null,
        sol && marks && puzzle.type !== 'listen' ? genderLegend() : null,
        puzzle.type === 'listen' ? listenedBlock(r) : listenLine(r.sentence_voice, sol, false),
        puzzle.type === 'listen' ? null : replayLine(),
        r.explanation ? note(r.explanation, 'explain') : null,
        grammarLink(r.grammar), // wrong answers only (null otherwise)
        !sol && !puzzleApi.inCompetition ? revealButton() : null, // the last try missed and the puzzle is over: the answer waits for a click, it is never shown on its own
        explainControl(),
        enterKey('Tiếp tục', finish, { id: 'pz-continue' }));
    }

    // ---- mount ----
    (inlineHost || root).append(layer);
    if (!inlineHost) {
      app.inert = true;
      gameScreen.classList.add('dim');
      document.body.classList.add('modal-open');
      dock();
    }
    prepare();
    render();
    panel.focus({ preventScroll: true });
    if (canListen && puzzle.speech && isListening()) checkVoice(true); // plays once when the puzzle opens
    if (inlineHost) {
      if (closeOn) closeOn.then(finish);
      return;
    }
    anim(scrim, [{ opacity: 0 }, { opacity: 1 }], { duration: 260, easing: EASE.out, fill: 'backwards' });
    anim(panel,
      desktop()
        ? [{ transform: 'translateX(24px)', opacity: 0 }, { transform: 'none', opacity: 1 }]
        : [{ transform: 'translateY(100%)' }, { transform: 'translateY(0)' }],
      { duration: desktop() ? 260 : 340, easing: desktop() ? EASE.out : EASE.drawer, fill: 'backwards' });
    if (reducedMotion()) panel.style.opacity = '1';
    if (clock) {
      clockTick();
      clockTimer = setInterval(clockTick, 250);
    }
    if (closeOn) closeOn.then(() => { st.timedOut = true; finish(); });
  });
}
