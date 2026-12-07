// Start screen: block wordmark (shuffled Bauhaus palette + choreographed wave jump on each load),
// icons, live player pulse stats, daily mini-board, and the two game previews.
import { el, anim, EASE, reducedMotion } from './ui.js';
import { keycap } from './keycap.js';
import { icon } from './icons.js';
import { misakiAvatar } from './misaki.js';
import { TOPICS, TOPIC_NAMES, TOPIC_GLYPH, SKILL_TYPES } from './pieces.js';
import { t } from './i18n.js';
import * as store from './storage.js';
import { aggregate } from './skills.js';
import { dailyBoard, dailyDate } from './daily-clear.js';
import * as vault from './misaki-vault.js';
import * as Reviews from './reviews.js';
import * as reinforcement from './misaki-reinforcement.js';
import { buildDailyPlan } from './daily-path.js';

let dailyRunner = () => {};
export function setDailyPathRunner(fn) {
  if (typeof fn === 'function') dailyRunner = fn;
}

const ROWS = ['SATZ', 'STACK'];
const WM_CLASSES = ['wm-red', 'wm-blue', 'wm-yellow', 'wm-paper', 'wm-ink'];
// Non-uniform organic stagger (shrinking gaps + subtle word pause between SATZ and STACK).
const WAVE_DELAYS = [0, 56, 108, 156, 226, 272, 314, 352, 386];
const running = new WeakMap();

/** Pick a fresh, balanced Bauhaus color layout across the 9 tiles: all 3 primary accents present, never identical twins touching. */
function pickWordmarkColors() {
  const pool = ['wm-red', 'wm-blue', 'wm-yellow', 'wm-ink', 'wm-ink', 'wm-paper', 'wm-paper', 'wm-paper', Math.random() < 0.5 ? 'wm-ink' : 'wm-paper'];
  for (let attempt = 0; attempt < 24; attempt++) {
    const a = pool.slice();
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [a[i], a[j]] = [a[j], a[i]];
    }
    const touchesAccent = a.some((cls, i) => i > 0 && cls !== 'wm-paper' && cls !== 'wm-ink' && a[i - 1] === cls);
    const satzHasAccent = a.slice(0, 4).some((cls) => cls !== 'wm-paper' && cls !== 'wm-ink');
    const stackHasAccent = a.slice(4).some((cls) => cls !== 'wm-paper' && cls !== 'wm-ink');
    if (!touchesAccent && satzHasAccent && stackHasAccent) return [a.slice(0, 4), a.slice(4)];
  }
  return [['wm-red', 'wm-paper', 'wm-blue', 'wm-paper'], ['wm-ink', 'wm-paper', 'wm-yellow', 'wm-ink', 'wm-paper']];
}

function applyColors(keys) {
  const [r1, r2] = pickWordmarkColors();
  const colors = [...r1, ...r2];
  keys.forEach((k, i) => {
    k.classList.remove(...WM_CLASSES);
    k.classList.add(colors[i]);
  });
}

export function buildTitle({ onHome } = {}) {
  const keys = [];
  const [r1, r2] = pickWordmarkColors();
  const rows = [r1, r2];
  ROWS.forEach((word, ri) => {
    const row = document.getElementById('tk-' + (ri + 1));
    row.textContent = '';
    [...word].forEach((ch, i) => {
      const k = keycap({ topic: 'neutral', legend: ch, legendClass: 'legend legend-c', cls: rows[ri][i] });
      row.append(k);
      keys.push(k);
    });
  });
  const titleEl = document.querySelector('.title-keys');
  if (titleEl && !titleEl.dataset.wired) {
    titleEl.dataset.wired = '1';
    titleEl.addEventListener('click', () => {
      if (onHome && document.getElementById('screen-start')?.hidden) onHome();
      applyColors(keys);
      playWave(keys, { initialDelay: 0 });
    });
  }
  return keys;
}

/** Choreographed keycap wave jump on load (and when the wordmark is clicked). Survives interruption. */
export function playWave(keys, { initialDelay = 160 } = {}) {
  if (reducedMotion()) return;
  keys.forEach((k, i) => {
    const prev = running.get(k);
    if (prev) prev.forEach((a) => a.cancel());
    const delay = initialDelay + (WAVE_DELAYS[i] ?? i * 48);
    const cap = k.firstElementChild;
    const a1 = anim(cap, [
      { transform: 'translateY(0)' },
      { transform: 'translateY(3px)', offset: 0.28 },
      { transform: 'translateY(-1px)', offset: 0.65 },
      { transform: 'translateY(0)' },
    ], { duration: 340, delay, easing: EASE.out });
    const a2 = anim(k, [
      { transform: 'translateY(0)' },
      { transform: 'translateY(1px)', offset: 0.22 },
      { transform: 'translateY(-6px)', offset: 0.56 },
      { transform: 'translateY(0)' },
    ], { duration: 360, delay, easing: EASE.out });
    running.set(k, [a1, a2].filter(Boolean));
  });
}

// ---- home backdrop: clean warm paper ground (no competing edge shapes) ---------------------------------------
export function buildBackdrop() {
  if (document.querySelector('.home-bg')) return;
  document.body.append(el('div', { class: 'home-bg', 'aria-hidden': 'true' }));
}

// ---- previews ------------------------------------------------------------------------------------------------
export function buildPreviews() {
  // Hydrate rail, mobile tabbar, and home icons + Misaki's Kontakt avatar once.
  document.querySelectorAll('#app [data-home-icon]').forEach((slot) => {
    if (!slot.childElementCount) slot.append(icon(slot.dataset.homeIcon, { size: Number(slot.dataset.iconSize) || 18 }));
  });
  const misakiSlot = document.getElementById('home-misaki-av');
  if (misakiSlot && !misakiSlot.childElementCount) misakiSlot.append(misakiAvatar({ cls: 'hk-av' }));

  // Wort Rescue: 5x4 mini plate with Bauhaus topic caps inside a board frame
  const map = { v: 'variables', c: 'conditions', l: 'loops', f: 'functions' };
  const pattern = ['.vv.c', 'cvvll', 'cc.lf', 'f.llv'];
  const grid = el('div', { class: 'mp-grid' });
  for (const rowStr of pattern) {
    for (const ch of rowStr) {
      const cell = el('div', { class: 'cell' + (ch === '.' ? ' empty' : '') });
      const t = map[ch] || 'neutral';
      cell.append(keycap({ topic: t, legend: map[ch] ? TOPIC_GLYPH[map[ch]] : '' }));
      grid.append(cell);
    }
  }
  document.getElementById('pv-rescue').replaceChildren(grid);

  // Satz Rows: three sentence rows of German word caps
  const mk = (n, items) => {
    const place = (node, col, span = 1) => {
      node.style.gridRow = '1';
      node.style.gridColumn = `${col + 2} / span ${span}`;
      return node;
    };
    const num = el('span', { class: 'mp-n', text: n });
    num.style.gridRow = '1';
    num.style.gridColumn = '1';
    const row = el('div', { class: 'mp-row' }, num);
    let col = 0;
    for (const [text, w, topic] of items) {
      row.append(place(keycap({ topic, legend: text, legendClass: 'legend legend-c' }), col, w));
      col += w;
    }
    for (; col < 10; col++) row.append(place(el('i', { class: 'sock' }), col));
    return row;
  };
  document.getElementById('pv-rows').replaceChildren(el('div', { class: 'mp-code' },
    mk('1', [['Ich', 1, 'variables'], ['warte', 2, 'loops'], ['auf', 1, 'conditions'], ['den', 1, 'neutral'], ['Bus', 1, 'variables']]),
    mk('2', [['Er', 1, 'variables'], ['denkt', 2, 'loops'], ['an', 1, 'conditions'], ['die', 1, 'neutral'], ['Prüfung', 2, 'variables']]),
    mk('3', [['Wir', 1, 'variables'], ['fahren', 2, 'loops'], ['mit', 1, 'conditions'], ['dem', 1, 'neutral'], ['Zug', 1, 'variables']])));

  renderDailyMini();
  refreshHomeStats();
}

function renderDailyMini() {
  const slot = document.getElementById('home-daily-meta');
  if (!slot) return;
  const day = dailyDate();
  const [, mm, dd] = day.split('-');
  const { grid } = dailyBoard(day);
  const mini = el('span', { class: 'lt-mini-grid' });
  for (const row of grid) {
    for (const cell of row) {
      mini.append(el('i', { class: cell ? `t-${cell.topic}` : 'empty' }));
    }
  }
  slot.replaceChildren(
    mini,
    el('span', { class: 'lt-daily-info' },
      el('span', { class: 'lt-chip', text: `${dd}/${mm}` }),
      el('span', { class: 'lt-daily-lbl', text: 'Khay hôm nay' })),
  );
}

/** Hydrate the home pulse bar, learn-tile live indicators, and game card badges from local storage. */
export function refreshHomeStats() {
  const hs = store.getHighScore();
  const hsEl = document.getElementById('home-stat-hs');
  if (hsEl) hsEl.textContent = hs ? String(hs) : '0';

  const rows = store.loadRowsProgress();
  const rowEntries = Object.values(rows);
  const stars = rowEntries.reduce((sum, r) => sum + (Number(r?.stars) || 0), 0);
  const rowsDone = rowEntries.filter((r) => (Number(r?.stars) || 0) > 0).length;
  const starsEl = document.getElementById('home-stat-stars');
  if (starsEl) starsEl.textContent = String(stars);

  const skillMap = aggregate(store.loadSkills());
  const allSkills = Object.values(skillMap);
  const mastered = allSkills.filter((m) => m.level === 3).length;
  const totalSkills = allSkills.length || TOPICS.length * SKILL_TYPES.length;
  const skillsEl = document.getElementById('home-stat-skills');
  if (skillsEl) skillsEl.textContent = `${mastered}/${totalSkills}`;

  // Learn tile 2: recent mistakes live status
  const mistakesSlot = document.getElementById('home-mistakes-meta');
  if (mistakesSlot) {
    const history = store.practiceHistory();
    const focus = store.practiceFocus(TOPICS);
    if (history.length > 0 && focus.topic) {
      mistakesSlot.replaceChildren(
        el('span', { class: 'lt-chip lt-chip-warn', text: `${history.length} lỗi gần đây` }),
        el('span', { class: 'lt-topic-tag', text: TOPIC_NAMES[focus.topic] || '' }),
      );
    } else {
      mistakesSlot.replaceChildren(
        el('span', { class: 'lt-chip', text: 'Chưa có lỗi' }),
        el('span', { class: 'lt-topic-tag', text: 'Luyện tập tự do' }),
      );
    }
  }

  // Learn tile 3: 4-topic mini mastery bars
  const barsSlot = document.getElementById('home-skills-meta');
  if (barsSlot) {
    const tracks = el('span', { class: 'lt-bar-grid' });
    for (const topic of TOPICS) {
      let score = 0;
      for (const ty of SKILL_TYPES) score += skillMap[`${topic}:${ty}`]?.level || 0;
      const pct = Math.round((score / (SKILL_TYPES.length * 3)) * 100);
      tracks.append(
        el('span', { class: `lt-track t-${topic}` },
          el('i', { style: { width: `${Math.max(pct, score > 0 ? 12 : 0)}%` } })),
      );
    }
    barsSlot.replaceChildren(tracks, el('span', { class: 'lt-chip', text: `${mastered}/${totalSkills}` }));
  }

  // Game card corner badges
  const rescueBadge = document.getElementById('mc-rescue-badge');
  if (rescueBadge) {
    rescueBadge.textContent = hs ? `Điểm cao: ${hs}` : 'Xếp khối 8×8';
  }
  const rowsBadge = document.getElementById('mc-rows-badge');
  if (rowsBadge) {
    rowsBadge.textContent = rowsDone ? `${stars} sao · ${rowsDone} màn` : 'Ghép câu A1–B1';
  }

  renderDailyPath(rows);
}

function stepSubtitle(step) {
  switch (step.subKey) {
    case 'anki_due': return `${step.count} ${t('thẻ đến hạn hôm nay')} · ~${step.minutes} ${t('phút')}`;
    case 'drill_60s': return t('60 giây ôn nhanh mạo từ der/die/das');
    case 'regressed_rule': return `${t('Chủ điểm')}: ${step.grammar.replace(/_/g, ' ')} · ~${step.minutes} ${t('phút')}`;
    case 'review_due': return `${step.count} ${t('câu cần ôn tập')} · ~${step.minutes} ${t('phút')}`;
    case 'next_scene': return `${t('Màn')} ${step.sceneOrder} · ~${step.minutes} ${t('phút')}`;
    case 'story_pick': return `${step.storyLevel} · ${step.storyTitleDe}`;
    case 'transfer_clinic': return `${t('Sửa câu')}: ${step.grammar.replace(/_/g, ' ')}`;
    case 'leech_drill': return `${step.leeches.length} ${t('từ hay quên trong Sổ từ')}`;
    default: return t('Nhập vai hoặc luyện nói nhanh cùng Misaki');
  }
}

export function renderDailyPath(rowsProgress = store.loadRowsProgress()) {
  const host = document.getElementById('home-daily-path');
  if (!host) return;
  const snap = reinforcement.buildSnapshot();
  const plan = buildDailyPlan({
    dueAnkiCount: vault.dueCount(),
    dueReviewCount: Reviews.todayCount(),
    rowsProgress,
    transferSkills: snap?.transfer_skills || [],
    leeches: vault.leechWords(),
  });

  const streakBadge = plan.streak > 0
    ? el('span', { class: 'dp-streak', text: `${plan.streak} ${t('ngày liên tiếp')}` })
    : null;

  const cta = plan.nextStep
    ? keycap({
        tag: 'button', topic: 'neutral',
        legend: plan.doneCount === 0 ? t('Bắt đầu lộ trình') : t('Tiếp tục bước kế tiếp'),
        legendClass: 'kb-label', variant: 'btn', enter: true,
      })
    : el('span', { class: 'dp-progress-pill is-done', text: `✓ ${t('Hoàn thành hôm nay!')}` });
  if (plan.nextStep && cta.tagName === 'BUTTON') {
    cta.type = 'button';
    cta.addEventListener('click', () => dailyRunner(plan.nextStep));
  }

  const head = el('div', { class: 'dp-head' },
    el('div', { class: 'dp-title-wrap' },
      el('span', { class: 'dp-eyebrow' },
        el('span', { text: 'LỘ TRÌNH HÔM NAY · ~10 PHÚT' }),
        streakBadge,
      ),
      el('h2', { class: 'dp-title', text: plan.allDone ? 'Bạn đã hoàn thành đủ 4 bước hôm nay!' : '4 bước ngắn mỗi ngày cho trình độ A1–A2' }),
    ),
    el('div', { class: 'dp-cta-wrap' },
      el('span', { class: `dp-progress-pill${plan.allDone ? ' is-done' : ''}`, text: `${plan.doneCount}/${plan.totalSteps}` }),
      cta,
    ),
  );

  const bar = el('div', { class: 'dp-bar', 'aria-hidden': 'true' },
    el('i', { style: { width: `${Math.round((plan.doneCount / plan.totalSteps) * 100)}%` } }),
  );

  const stepEls = plan.steps.map((step, i) => {
    const isNext = plan.nextStep?.id === step.id;
    const btn = el('button', {
      type: 'button',
      class: `dp-step${step.done ? ' is-done' : ''}${isNext ? ' is-next' : ''}`,
    },
      el('span', { class: 'dp-num', text: step.done ? '✓' : String(i + 1) }),
      el('span', { class: 'dp-step-body' },
        el('span', { class: 'dp-step-title', text: t(step.titleKey) }),
        el('span', { class: 'dp-step-sub', text: stepSubtitle(step) }),
      ),
    );
    btn.addEventListener('click', () => dailyRunner(step));
    return btn;
  });

  host.replaceChildren(head, bar, el('div', { class: 'dp-steps' }, ...stepEls));
}
