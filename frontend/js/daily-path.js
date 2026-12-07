// Daily Guided Path ("Lộ trình hôm nay · ~10 phút"):
// Chains 4 focused micro-steps (Vocab -> Grammar -> Hören/Lesen Story -> Misaki Production)
// from live local progress, tracks daily completion & streaks, and syncs across devices via sync.js.
import { dailyDate } from './daily-clear.js';
import { pickRecommendedStory, loadStoryProgress } from './stories-store.js';

export const STORAGE_KEY = 'syntaxstack.daily.path.v1';
const VERSION = 1;
const MAX_DAYS = 30;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export const STEP_IDS = Object.freeze(['vocab', 'grammar', 'story', 'misaki']);
const STEP_SET = new Set(STEP_IDS);

// Canonical Satz Rows progression (d1..d19) so step 2 can pick the next uncompleted scene without a network call.
const SCENE_IDS = Object.freeze(Array.from({ length: 19 }, (_, i) => `d${i + 1}`));

function cleanSteps(raw) {
  if (!Array.isArray(raw)) return [];
  const seen = new Set();
  for (const s of raw) if (typeof s === 'string' && STEP_SET.has(s)) seen.add(s);
  return STEP_IDS.filter((id) => seen.has(id));
}

function cleanDays(raw) {
  const days = {};
  if (!raw || typeof raw !== 'object') return days;
  for (const [d, steps] of Object.entries(raw)) {
    if (!DATE_RE.test(d)) continue;
    const list = cleanSteps(steps);
    if (list.length) days[d] = list;
  }
  return Object.fromEntries(
    Object.entries(days)
      .sort((a, b) => a[0].localeCompare(b[0]))
      .slice(-MAX_DAYS),
  );
}

export function loadDailyPath() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (raw && raw.v === VERSION && raw.days && typeof raw.days === 'object') {
      return { v: VERSION, days: cleanDays(raw.days) };
    }
  } catch { /* storage unavailable or corrupt */ }
  return { v: VERSION, days: {} };
}

function persist(state) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ v: VERSION, days: cleanDays(state.days) }));
    return true;
  } catch {
    return false;
  }
}

export function markDailyStep(stepId, date = dailyDate()) {
  if (!STEP_SET.has(stepId) || !DATE_RE.test(date)) return false;
  const state = loadDailyPath();
  const prev = state.days[date] || [];
  if (prev.includes(stepId)) return true;
  state.days[date] = cleanSteps([...prev, stepId]);
  return persist(state);
}

function prevIsoDate(iso) {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d - 1));
  return dt.toISOString().slice(0, 10);
}

/** Count consecutive days with all 4 daily steps completed (keeps yesterday's streak alive until midnight). */
export function computeStreak(days, today = dailyDate()) {
  const full = (d) => (days?.[d]?.length || 0) >= STEP_IDS.length;
  let cursor = full(today) ? today : prevIsoDate(today);
  let streak = 0;
  while (streak < MAX_DAYS && full(cursor)) {
    streak++;
    cursor = prevIsoDate(cursor);
  }
  return streak;
}

/**
 * Pure 4-step daily autopilot planner.
 * Returns { date, steps, doneCount, totalSteps, allDone, streak, nextStep }.
 */
export function buildDailyPlan({
  date = dailyDate(),
  dueAnkiCount = 0,
  dueReviewCount = 0,
  rowsProgress = {},
  transferSkills = [],
  leeches = [],
  storyProgress = null,
  dailyState = null,
} = {}) {
  const state = dailyState || loadDailyPath();
  const doneSet = new Set(state.days?.[date] || []);
  const sProg = storyProgress || loadStoryProgress();
  const rowsDone = Object.values(rowsProgress || {}).filter((r) => (Number(r?.stars) || 0) > 0).length;
  const nextScene = SCENE_IDS.find((id) => !((Number(rowsProgress?.[id]?.stars) || 0) > 0)) || 'd1';

  const regressed = (transferSkills || []).find((s) => s?.stage === 'regressed');
  const transferDue = (transferSkills || []).find((s) => s?.stage === 'transfer_due');
  const recStory = pickRecommendedStory({ rowsCompletedCount: rowsDone, progress: sProg });

  // Step 1: Vocab warm-up (Anki due deck or 60s der/die/das drill)
  const step1 = dueAnkiCount > 0
    ? {
        id: 'vocab',
        kind: 'anki',
        minutes: 2,
        titleKey: 'Ôn thẻ từ Anki',
        subKey: 'anki_due',
        count: dueAnkiCount,
        target: { type: 'anki' },
      }
    : {
        id: 'vocab',
        kind: 'drill',
        minutes: 1,
        titleKey: 'Luyện nhanh der/die/das',
        subKey: 'drill_60s',
        target: { type: 'drill' },
      };

  // Step 2: Core grammar (regressed rule -> spaced review -> next Satz Rows scene)
  const step2 = regressed
    ? {
        id: 'grammar',
        kind: 'regressed',
        minutes: 3,
        titleKey: 'Củng cố ngữ pháp vừa nhầm',
        subKey: 'regressed_rule',
        grammar: regressed.grammar,
        target: { type: 'grammar_puzzle', grammar: regressed.grammar },
      }
    : dueReviewCount > 0
      ? {
          id: 'grammar',
          kind: 'review',
          minutes: 3,
          titleKey: 'Ôn câu ngữ pháp đến hạn',
          subKey: 'review_due',
          count: dueReviewCount,
          target: { type: 'review' },
        }
      : {
          id: 'grammar',
          kind: 'rows',
          minutes: 3,
          titleKey: 'Ghép câu Satz Rows',
          subKey: 'next_scene',
          levelId: nextScene,
          sceneOrder: Number(nextScene.slice(1)) || 1,
          target: { type: 'rows', levelId: nextScene },
        };

  // Step 3: Hören & Lesen graded story
  const step3 = {
    id: 'story',
    kind: 'story',
    minutes: 3,
    titleKey: 'Nghe & Đọc truyện ngắn',
    subKey: 'story_pick',
    storyId: recStory.id,
    storyLevel: recStory.level,
    storyTitleDe: recStory.titleDe || recStory.title_de || recStory.id,
    target: { type: 'story', storyId: recStory.id },
  };

  // Step 4: Active output with Misaki (transfer_due Clinic -> leech practice -> Roleplay)
  const step4 = transferDue
    ? {
        id: 'misaki',
        kind: 'clinic',
        minutes: 2,
        titleKey: 'Tự viết câu cùng Misaki',
        subKey: 'transfer_clinic',
        grammar: transferDue.grammar,
        target: { type: 'misaki_clinic', grammar: transferDue.grammar },
      }
    : (leeches || []).length > 0
      ? {
          id: 'misaki',
          kind: 'leeches',
          minutes: 2,
          titleKey: 'Luyện từ hay quên với Misaki',
          subKey: 'leech_drill',
          leeches: leeches.slice(0, 4),
          target: { type: 'misaki_leeches', leeches: leeches.slice(0, 4) },
        }
      : {
          id: 'misaki',
          kind: 'roleplay',
          minutes: 2,
          titleKey: 'Hội thoại 2 phút với Misaki',
          subKey: 'roleplay_live',
          target: { type: 'misaki_roleplay' },
        };

  const steps = [step1, step2, step3, step4].map((s) => ({ ...s, done: doneSet.has(s.id) }));
  const doneCount = steps.filter((s) => s.done).length;
  const nextStep = steps.find((s) => !s.done) || null;
  return {
    date,
    steps,
    doneCount,
    totalSteps: steps.length,
    allDone: doneCount >= steps.length,
    streak: computeStreak(state.days, date),
    nextStep,
  };
}

export function mergeDailyPath(local, remote) {
  const merged = {};
  for (const src of [remote, local]) {
    if (!src || typeof src !== 'object' || !src.days || typeof src.days !== 'object') continue;
    for (const [d, rawSteps] of Object.entries(src.days)) {
      if (!DATE_RE.test(d)) continue;
      merged[d] = cleanSteps([...(merged[d] || []), ...cleanSteps(rawSteps)]);
    }
  }
  return { v: VERSION, days: cleanDays(merged) };
}
