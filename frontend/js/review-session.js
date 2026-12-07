// The review session ("Ôn tập"): due mistakes oldest first, one sibling puzzle each, then a short summary card.
// Schedule logic is in reviews.js; this file fetches the puzzles and the shared runner (puzzle-run.js) drives the puzzle panel.
import * as api from './api.js';
import { runPuzzles } from './puzzle-run.js';
import { confirmDialog, toast } from './ui.js';
import { TOPIC_NAMES } from './pieces.js';
import { recordGrammar } from './storage.js';
import { lang, t } from './i18n.js';
import { changed as syncChanged } from './sync-ui.js';
import * as Reviews from './reviews.js';
import { markDailyStep } from './daily-path.js';

const $ = (id) => document.getElementById(id);
let level = () => 'easy';
let onDone = () => {};
let running = false;

export function initReviews({ level: lv, onDone: done }) {
  if (lv) level = lv;
  if (done) onDone = done;
  $('btn-review').addEventListener('click', () => startReviewSession());
  syncBadge();
}

/** Show or hide the home badge: "N câu cần ôn hôm nay", hidden when nothing is due. */
export function syncBadge() {
  const btn = $('btn-review');
  if (!btn) return;
  const n = Reviews.todayCount();
  btn.hidden = n === 0;
  btn.textContent = `${n} câu cần ôn hôm nay`;
}

/** A sibling variant from the same template; falls back to the rematch endpoint when none (or the same puzzle) comes back. */
async function variantFor(item) {
  const lvl = level();
  if (item.focus) {
    const variant = await api.misakiReviewPuzzle(item, lvl);
    Reviews.skipVariant(item.id, variant.puzzle.id);
    return variant;
  }
  try {
    const p = await api.nextPuzzle({ kind: 'rescue', template_id: item.templateId, tier: item.tier, level: lvl, topic: item.topic, exclude_ids: [item.id] });
    if (p && p.id !== item.id) return { puzzle: p };
  } catch {
    /* fall through to rematch */
  }
  const r = await api.rematch(item.id, lvl);
  return { puzzle: r.puzzle, intro: r.text, introSource: r.source };
}

export async function startReviewSession() {
  if (running) return;
  const items = Reviews.sessionItems();
  if (!items.length) {
    syncBadge();
    return;
  }
  running = true;
  let right = 0;
  let asked = 0;
  try {
    ({ asked, right } = await runPuzzles(items, {
      load: variantFor,
      onLoadError: (e, item) => {
        if (item.focus && e.status === 404) {
          Reviews.retireUnavailable(item.id);
          syncChanged();
        }
        toast('Không tải được câu ôn: ' + e.message);
      },
      open: (v, item) => {
        const topic = v.puzzle.topic || item.topic;
        const options = {
          puzzle: v.puzzle, topic, title: `Ôn tập · ${TOPIC_NAMES[topic] || ''}`.replace(/ · $/, ''),
          tag: 'ôn tập', noReview: true, track: false,
          intro: v.intro || '', introSource: v.introSource || 'canned',
          closeLabel: 'Dừng ôn tập',
        };
        if (!item.focus) return options;
        return { ...options, allowHints: false,
          awardText: () => `${t('Đúng ngay lần đầu')} · ${v.label}`,
          onAttempt: (_answer, result) => {
            if (Reviews.recordResult(item.id, result.correct, { text: v.label, language: lang() })) {
              recordGrammar(item.focus.grammar, result.correct);
              syncChanged();
            }
          } };
      },
      onAnswered: (item, res) => { if (!item.focus) Reviews.recordResult(item.id, res.correct); },
    }));
  } finally {
    running = false;
    syncBadge();
  }
  if (!asked) return;
  markDailyStep('grammar');
  syncChanged();
  const next = Reviews.nextDue();
  const when = next ? ` · Lần ôn tiếp: ${Reviews.dueLabel(next)}` : '';
  await confirmDialog({
    title: `Xong! ${right}/${asked} đúng${when}`,
    text: right === asked ? 'Bạn nhớ hết rồi. Những câu này sẽ quay lại sau một khoảng nghỉ dài hơn.' : 'Những câu chưa đúng sẽ quay lại vào ngày mai.',
    buttons: [{ label: 'Xong', value: 'ok' }],
  });
  onDone();
}
