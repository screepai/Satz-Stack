// "Chat with Misaki" (docs/misaki.md): the learner talks to the game's AI character, she answers in text and with
// her Live2D model (misaki-stage.js), and may propose ONE action as an Enter keycap under her bubble. An action never
// runs without a click. The validator decides, the AI explains. History lives in this module and in sessionStorage.
import * as api from './api.js';
import * as store from './storage.js';
import { TOPICS, TOPIC_NAMES } from './pieces.js';
import { el, toast, reducedMotion } from './ui.js';
import { keycap } from './keycap.js';
import { icon } from './icons.js';
import { richText } from './editor.js';
import { misakiAvatar, misakiTitle } from './misaki.js';
import { showStrip, setMode, setStreak } from './strip.js';
import { openCustom } from './custom.js';
import { openPuzzle } from './puzzle-modal.js';
import { mountStage } from './misaki-stage.js';
import { createVoicePlayer, stopAllVoice, voiceSupported } from './misaki-voice.js';
import { createFollowAlong } from './misaki-follow-along.js';
import { isMuted, onMuteChange, prepareAudio } from './sound.js';
import { lang, t } from './i18n.js';
import { LEVELS } from './rank-ui.js';
import { load as loadReviews, focusId, noteGrammarMiss, skipVariant, misakiNudge, markMisakiDay } from './reviews.js';
import { changed as syncChanged } from './sync-ui.js';
import { openGrammarCard } from './grammar-card.js';
import * as memory from './misaki-memory.js';
import * as Reviews from './reviews.js';
import { mountLearning } from './misaki-learning.js';
import { createGermanRecorder, recordingSupported } from './misaki-recorder.js';
import { cleanPerformance } from './misaki-performance.js';
import { loadProfile } from './misaki-profile.js';
import { inlinePuzzleCard, sentenceCheckList, wordCardList } from './misaki-cards.js';
import * as reinforcement from './misaki-reinforcement.js';
import { mountStudyRadar } from './misaki-radar.js';
import * as diary from './misaki-diary.js';
import * as vault from './misaki-vault.js';
import { createLiveClient } from './misaki-live.js';
import { createComposerState } from './misaki-composer.js';
import { LIMITS } from './misaki-limits.js';
import { markDailyStep } from './daily-path.js';

const $ = (id) => document.getElementById(id);
const CHAT_KEY = 'syntaxstack.misaki.chat';
const REVIEW_KEY = 'syntaxstack.misaki.review';
const REVIEW_QUESTION = 'Mình đã làm đúng và sai ở đâu trong bộ câu đố này?';
const ANSWER_QUESTION = 'Bạn giải thích giúp mình câu vừa làm được không?';
// API limits come from the server (misaki-limits.js is generated from backend/app/misaki_limits.py).
const MAX_REVIEW_ATTEMPTS = LIMITS.review_attempts;
const MAX_INPUT = LIMITS.message_chars;
const MAX_MESSAGES = LIMITS.messages;
// Browser-only: messages kept in this tab's history, and the longest bubble kept (reply plus extras such as a photo's text).
const MAX_KEPT = 60;
const MAX_BUBBLE_CHARS = 700;
const VOICE_START_TIMEOUT_MS = 15000;
const VOICE_LANGUAGES = ['vi', 'en', 'ja'];

const GREETINGS = {
  vi: 'Chào bạn! Hôm nay bạn đang vướng chỗ nào?',
  en: 'Hi! What are you stuck on today?',
};
const CHIPS = ['Giải thích Akkusativ và Dativ', 'Khi nào dùng im, khi nào dùng ins?', 'Gợi ý mình nên chơi gì', 'Mình bị kẹt rồi'];
const GRAMMAR_CHIPS = {
  weil_dass: 'Luyện trật tự từ sau weil và dass',
  v2: 'Luyện động từ ở vị trí thứ hai',
  dativ: 'Luyện Dativ',
  akkusativ: 'Luyện Akkusativ',
  genus: 'Luyện giống danh từ',
  konjugation: 'Luyện chia động từ',
};
const DISCLAIMER = 'Do AI tạo, có thể chưa chính xác. Hãy đối chiếu với đáp án và giải thích của trò chơi.';
const SPEECH_NOTE = 'Ghi âm tối đa 15 giây. Âm thanh được gửi cho AI để chép lời; xem lại trước khi gửi tin nhắn.';
// What the chat shows in each Live session phase (misaki-live.js PHASES).
const LIVE_PHASE_VIEW = {
  connecting: { attention: 'thinking', note: 'Đang kết nối hội thoại trực tiếp với Misaki…' },
  live: { attention: 'recording', note: 'Đang nói trực tiếp với Misaki. Hãy nói tiếng Đức tự nhiên (dùng tai nghe để tránh vọng).' },
  closing: { attention: 'idle' },
  idle: { attention: 'idle', clear: true },
};
const SAY = {
  vi: {
    offline: 'Mình đang mất kết nối một chút. Bạn gửi lại giúp mình nhé?',
    rateLimit: 'Bạn nhắn hơi nhanh hoặc đã hết lượt AI hôm nay. Đợi một lát rồi thử lại nhé.',
    busy: 'Misaki đang bận xử lý nhiều cuộc trò chuyện. Bạn thử gửi lại sau vài giây nhé.',
    puzzleFail: 'Mình chưa viết được câu đố lúc này. Bạn thử lại sau nhé.',
    puzzleFast: 'Bạn nhờ mình hơi nhanh đó. Đợi một lát rồi nhờ mình lần nữa nhé.',
    puzzleNote: 'Câu đố của bạn đây. Vào giải thử nhé!',
    noMistakes: 'Mình chưa thấy câu nào bạn làm sai gần đây. Bạn chơi thêm một lượt rồi nhờ mình lại nhé.',
  },
  en: {
    offline: 'I lost the connection for a moment. Could you send that again?',
    rateLimit: 'You are sending messages too fast or reached today’s AI limit. Try again in a bit.',
    busy: 'Misaki is busy helping other learners right now. Please try again in a few seconds.',
    puzzleFail: 'I couldn’t make a puzzle right now. Try again in a bit.',
    puzzleFast: 'Give me a moment, then ask me again.',
    puzzleNote: 'Here’s your puzzle. Give it a try!',
    noMistakes: 'I can’t see any puzzles you got wrong lately. Play a round, then ask me again.',
  },
};

let nav = { show: () => {}, home: () => {}, level: () => 'easy', run: {} };
let ui = null; // DOM nodes, built once
let stage = null;
let playbackScreen = null; // the screen whose visibility the playing voice follows
let review = loadReview(); // { set_id, attempts } of the last puzzle set Misaki wrote, sent with the next chat message
let gameplayAttempt = null;
const voicePlayer = createVoicePlayer((sample) => stage?.setVoiceSampler(sample));
onMuteChange((muted) => {
  if (muted) voicePlayer.stop();
  document.querySelectorAll('.mk-voice').forEach((button) => { button.disabled = muted; });
});
let msgs = null; // [{ role: 'misaki' | 'user', text, mood?, action?, local? }]
// working (a request in flight) / recording (push-to-talk) / live (Live voice): see misaki-composer.js
const composer = createComposerState(() => syncComposer());
let learning = null;
let recorder = null;
let speechAvailable = false;
let photoAvailable = false;
let liveClient = null;
let liveUserRow = null;
let liveAiRow = null;
let studyRadar = null;
let lastEditedSentence = null;
let pendingPronunciationTip = null;
let onScreen = false; // the stage is in view (the screen is open)
let soloed = false; // the learner hid the stage panel
let typingIdleTimer = 0;
const savedLanguage = store.loadMisakiVoiceLanguage();
let voiceLanguage = VOICE_LANGUAGES.includes(savedLanguage) ? savedLanguage : lang();
let voiceAutoplay = store.loadMisakiAutoplay();

export function initMisakiChat(n) {
  nav = { ...nav, ...n, run: { ...(n.run || {}) } };
}

// ---- actions: whitelisted shapes (docs/misaki.md); anything else is dropped ------------------------------------------
const isInt = (v) => Number.isInteger(v);
export function cleanAction(a) {
  if (!a || typeof a !== 'object') return null;
  switch (a.type) {
    case 'retry_puzzle':
    case 'inline_puzzle': {
      const p = a.puzzle;
      return typeof p?.id === 'string' && TOPICS.includes(p.topic)
        && ['fill_blank', 'parsons', 'predict_output', 'find_bug', 'transform', 'reply'].includes(p.type)
        ? { type: a.type, puzzle: p, ...(a.focus ? { focus: a.focus } : {}) } : null;
    }
    case 'rescue': {
      const focus = a.focus_topic || null;
      if (!['rescue', 'practice'].includes(a.mode) || !LEVELS.includes(a.level) || (focus && !TOPICS.includes(focus))) return null;
      return { type: 'rescue', mode: a.mode, level: a.level, focus_topic: focus };
    }
    case 'rows':
      return typeof a.level_id === 'string' && /^[A-Za-z0-9_-]{1,32}$/.test(a.level_id) ? { type: 'rows', level_id: a.level_id } : null;
    case 'make_puzzle': {
      const idea = typeof a.idea === 'string' ? a.idea.slice(0, LIMITS.idea_chars) : '';
      return TOPICS.includes(a.topic) ? { type: 'make_puzzle', topic: a.topic, idea, ...(a.from_mistakes === true ? { from_mistakes: true } : {}) } : null;
    }
    case 'practice_tray':
    case 'review':
    case 'skills':
    case 'article_drill':
      return { type: a.type };
    case 'open_grammar_card':
      return typeof a.key === 'string' && /^[a-z0-9_]{1,40}$/.test(a.key) ? { type: 'open_grammar_card', key: a.key } : null;
    case 'stories':
      return !a.story_id || (typeof a.story_id === 'string' && /^[a-z0-9_]{3,40}$/.test(a.story_id))
        ? { type: 'stories', ...(a.story_id ? { story_id: a.story_id } : {}) } : null;
    case 'pvp_training':
      return isInt(a.misaki) && a.misaki >= 1 && a.misaki <= 4 ? { type: 'pvp_training', misaki: a.misaki } : null;
    default:
      return null;
  }
}

function actionLabel(a) {
  switch (a.type) {
    case 'rescue':
      if (a.mode === 'rescue') return 'Chơi Wort Rescue';
      return a.focus_topic ? `Luyện tập: ${TOPIC_NAMES[a.focus_topic]}` : 'Luyện tập Wort Rescue';
    case 'rows': {
      const n = /^[dr](\d+)$/.exec(a.level_id);
      return n ? `Chơi Satz Rows · Màn ${n[1]}` : 'Chơi Satz Rows';
    }
    case 'make_puzzle': return a.from_mistakes ? 'Ôn lại lỗi sai của mình' : 'Viết câu đố cho mình';
    case 'retry_puzzle': return 'Thử một câu tương tự';
    case 'article_drill': return 'Luyện der/die/das';
    case 'practice_tray': return 'Luyện theo lỗi';
    case 'review': return 'Ôn ngay';
    case 'skills': return 'Mở bản đồ kỹ năng';
    case 'open_grammar_card': return 'Xem ngữ pháp';
    case 'stories': return 'Nghe & Đọc truyện A1–A2';
    case 'pvp_training': return `Luyện tập với ${misakiTitle(a.misaki)}`;
    default: return 'Mở';
  }
}

function referralReply({ target, previous, playable }) {
  const english = lang() === 'en';
  let text = english
    ? `Level ${target.order} is locked. Finish Level ${previous.order} to unlock it.`
    : `Màn ${target.order} đang khóa. Hoàn thành Màn ${previous.order} để mở nhé.`;
  if (playable !== previous) {
    text += english ? ` You can start with Level ${playable.order}.` : ` Bạn có thể bắt đầu ở Màn ${playable.order}.`;
  }
  return { text, mood: 'happy', action: { type: 'rows', level_id: playable.id } };
}

// ---- history -----------------------------------------------------------------------------------------------------
const greeting = () => ({
  role: 'misaki', text: GREETINGS[lang()], language: lang(), mood: 'happy', local: true,
});

function load() {
  try {
    const raw = JSON.parse(sessionStorage.getItem(CHAT_KEY));
    if (Array.isArray(raw) && raw.length) {
      return raw
        .filter((m) => m && (m.role === 'user' || m.role === 'misaki') && typeof m.text === 'string' && m.text)
        .map((m) => ({ role: m.role, text: m.text.slice(0, MAX_BUBBLE_CHARS), mood: m.mood, action: cleanAction(m.action),
          inline_result: m.inline_result && typeof m.inline_result === 'object' ? m.inline_result : null,
          word_cards: Array.isArray(m.word_cards) ? m.word_cards.slice(0, LIMITS.word_cards) : null,
          sentence_checks: Array.isArray(m.sentence_checks) ? m.sentence_checks.slice(0, LIMITS.sentence_checks) : null,
          revised_from: typeof m.revised_from === 'string' ? m.revised_from.slice(0, LIMITS.sentence_chars) : null,
          pronunciation_tip: typeof m.pronunciation_tip === 'string' ? m.pronunciation_tip.slice(0, LIMITS.pronunciation_tip_chars) : null,
          voice: m.voice, animation: m.animation ? cleanPerformance(m.animation) : null,
          local: !!m.local, language: VOICE_LANGUAGES.includes(m.language) ? m.language : null }))
        .slice(-MAX_KEPT);
    }
  } catch {
    /* storage blocked or corrupt: start fresh */
  }
  return null;
}

function save() {
  try {
    sessionStorage.setItem(CHAT_KEY, JSON.stringify(msgs.slice(-MAX_KEPT)));
  } catch {
    /* storage blocked: the history lives on in memory */
  }
}

function loadReview() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(REVIEW_KEY));
    if (typeof saved?.set_id === 'string' && Array.isArray(saved.attempts)) return saved;
  } catch {
    /* the review is optional */
  }
  return null;
}

function saveReview(value) {
  review = value;
  try {
    if (value) sessionStorage.setItem(REVIEW_KEY, JSON.stringify(value));
    else sessionStorage.removeItem(REVIEW_KEY);
  } catch {
    /* keep the review in memory when storage is blocked */
  }
}

/** Keep the two newest tries per puzzle so a later correct answer can be compared to the miss. */
function recordAttempt(setId, puzzleId, answer, result) {
  const attempt = { puzzle_id: puzzleId };
  if (typeof answer?.option_id === 'string') attempt.option_id = answer.option_id;
  if (Array.isArray(answer?.order)) attempt.order = answer.order.map((o) => ({ line_id: o.line_id, indent: o.indent }));
  if (answer?.reveal) attempt.reveal = true;
  const attempts = review?.set_id === setId ? review.attempts : [];
  let previous;
  for (let i = attempts.length - 1; i >= 0; i--) {
    if (attempts[i].puzzle_id === puzzleId) { previous = attempts[i]; break; }
  }
  saveReview({ set_id: setId,
    attempts: [...attempts.filter((entry) => entry.puzzle_id !== puzzleId || entry === previous), attempt].slice(-MAX_REVIEW_ATTEMPTS) });
  if (!result.correct && noteGrammarMiss(result.review_focus, { puzzle_id: puzzleId })) syncChanged();
}

/** The request body's messages: the last 12 that were really exchanged (local apologies are skipped). */
function payload() {
  const sent = msgs.filter((m) => !m.local || m.role === 'user' || Object.values(GREETINGS).includes(m.text));
  return sent.slice(-MAX_MESSAGES).map((m) => ({ role: m.role, text: m.text.slice(0, MAX_INPUT) }));
}

// ---- DOM ---------------------------------------------------------------------------------------------------------
/** Misaki's side of the thread: her avatar, then a column with her bubble and anything under it (action, chips). */
const misakiRow = (bubble, after = null, dataset = undefined) => el('li', { class: 'mk-row mk-row-ai', dataset },
  misakiAvatar({ cls: 'mk-av' }), el('div', { class: 'mk-col' }, bubble, after));

function voiceKey({ voice, text, mood, animation }, screen = ui.root) {
  const ticketed = typeof voice?.ticket === 'string' && voice.expires * 1000 > Date.now();
  if (!voiceSupported || !ticketed) return null;
  const follow = createFollowAlong(text, voice.transcript, voice.lang || null);
  const idleLabel = t('Nghe Misaki');
  const activeLabel = t('Dừng giọng Misaki');
  const button = el('button', { class: 'mk-voice', type: 'button', disabled: isMuted() });
  const start = (buffer, elapsed) => { setMood(mood, animation, { expectSpeech: true }); follow.start(buffer, elapsed); };
  const setState = (active) => {
    if (!active) follow.stop();
    const label = active ? activeLabel : idleLabel;
    button.setAttribute('aria-label', label);
    button.setAttribute('aria-pressed', active ? 'true' : 'false');
    button.title = label;
    button.replaceChildren(icon(active ? 'volume-x' : 'volume', { size: 16 }));
  };
  setState(false);
  button.addEventListener('click', () => {
    playbackScreen = screen;
    let timer;
    // Timeout guards startup latency only; once audio begins (`onStart`), clear it so long replies finish cleanly.
    const onStarted = (buffer, elapsed) => {
      clearTimeout(timer);
      start(buffer, elapsed);
    };
    void Promise.race([
      voicePlayer.toggle(voice, setState, onStarted, follow.align),
      new Promise((_, reject) => {
        timer = setTimeout(() => { voicePlayer.stop(); reject(new Error('timeout')); }, VOICE_START_TIMEOUT_MS);
      }),
    ]).catch(() => {
      stage?.cancelExpectedSpeech();
      toast(t('Giọng Misaki chưa sẵn sàng. Hãy thử lại.'));
    }).finally(() => clearTimeout(timer));
  });
  const play = () => new Promise((resolve) => {
    playbackScreen = screen;
    voicePlayer.play(voice, (active) => {
      setState(active);
      if (!active) resolve();
    }, (buffer, elapsed) => {
      start(buffer, elapsed);
      resolve();
    }, follow.align).then(resolve, () => {
      stage?.cancelExpectedSpeech();
      toast(t('Giọng Misaki chưa sẵn sàng. Hãy thử lại.'));
      resolve();
    });
  });
  return { button, play, spans: follow.spans };
}

function canPlayVoice(screen) {
  return voiceSupported && !screen.hidden && !document.hidden && !isMuted();
}

async function playVoice(voice) {
  let timer;
  await Promise.race([voice.play(), new Promise((resolve) => {
    timer = setTimeout(() => {
      voicePlayer.stop();
      stage?.cancelExpectedSpeech();
      resolve();
    }, VOICE_START_TIMEOUT_MS);
  })]);
  clearTimeout(timer);
}

function actionKey(action) {
  const k = keycap({ tag: 'button', topic: 'neutral', legend: actionLabel(action), legendClass: 'kb-label', variant: 'btn', enter: true, cls: 'mk-action' });
  k.type = 'button';
  k.addEventListener('click', () => runAction(action, k));
  return k;
}

function editSentenceInComposer(sentence) {
  if (!ui?.input) return;
  lastEditedSentence = sentence;
  ui.input.value = sentence;
  grow();
  ui.input.focus({ preventScroll: true });
}

function rowFor(m, voice = voiceKey(m)) {
  if (m.role === 'user') {
    const bubble = keycap({ topic: 'neutral', legend: '', legendClass: 'mk-me-text', cls: 'mk-bubble' });
    bubble.querySelector('.mk-me-text').textContent = m.text;
    if (m.pronunciation_tip) {
      const tip = el('p', { class: 'mk-pron-tip', text: `${t('Gợi ý phát âm')}: ${m.pronunciation_tip}` });
      return el('li', { class: 'mk-row mk-row-me' }, el('div', { class: 'mk-me-col' }, bubble, tip));
    }
    return el('li', { class: 'mk-row mk-row-me' }, bubble);
  }
  const actionEl = m.action?.type === 'inline_puzzle'
    ? inlinePuzzleCard(m.action.puzzle, {
        initialResult: m.inline_result || null,
        isBusy: () => !composer.allows('browse'),
        onAnswer: (res) => {
          m.inline_result = {
            option_id: res.option_id,
            correct: !!res.correct,
            solution_code: res.solution_code,
            gender_marks: res.gender_marks,
            sentence_voice: res.sentence_voice,
            message: res.message,
            explanation: res.explanation,
          };
          save();
          // Feed the checked inline puzzle attempt into the next turn so follow-up questions ("Why was that wrong?") have full server evidence.
          gameplayAttempt = {
            puzzle_review: {
              attempts: [{ puzzle_id: m.action.puzzle.id, option_id: res.option_id, reveal: true }],
            },
          };
          reinforcement.recordVerifiedOutcome({
            grammar: m.action.puzzle?.grammar || res.review_focus?.grammar || null,
            errorGroup: res.error_group || null,
            mode: 'puzzle',
            passed: !!res.correct,
          });
          setMood(res.correct ? 'excited' : 'thinking', {
            pose: res.correct ? 'celebrate' : 'gentle',
            gesture: res.correct ? 'nod' : 'shake',
            motion: res.correct ? 'raise_hand' : 'point',
            energy: 0.55,
          });
        },
        onOpenModal: (puzzle) => void practiceOne({ type: 'retry_puzzle', puzzle }),
      })
    : m.retryText
      ? (() => {
          const btn = el('button', { type: 'button', class: 'btn mk-retry', text: t('Thử gửi lại') });
          btn.addEventListener('click', () => {
            if (!composer.allows('start')) return;
            const textToRetry = m.retryText;
            m.retryText = null;
            btn.remove();
            void send(textToRetry);
          });
          return btn;
        })()
      : (m.action ? actionKey(m.action) : null);
  return misakiRow(
    el('div', { class: 'mk-msg' },
      el('div', { class: 'mk-msg-main' }, el('span', { class: 'sr-only', text: 'Misaki: ' }),
        el('p', { class: 'mk-text', lang: m.language, translate: m.language && 'no' },
          voice?.spans ?? richText(m.text)),
        voice?.button),
      sentenceCheckList(m.sentence_checks, {
        onEdit: editSentenceInComposer,
        onOpenGrammar: (key, btn) => openGrammarCard(key, { opener: btn }),
        previousSentence: m.revised_from || null,
      }),
      wordCardList(m.word_cards)),
    actionEl);
}

function practiceChip() {
  const progress = store.loadGrammar();
  const snap = reinforcement.buildSnapshot();
  const regressed = snap?.transfer_skills?.find((s) => s.stage === 'regressed');
  if (regressed) {
    return {
      text: GRAMMAR_CHIPS[regressed.grammar] || t('Ôn lại quy tắc vừa nhầm'),
      action: { type: 'practice_grammar', grammar: regressed.grammar },
    };
  }
  const missedReview = Object.values(loadReviews().items)
    .filter((item) => {
      const recent = progress[item.focus?.grammar]?.recent;
      return item.firstTry?.correct === false && Array.isArray(recent) && recent.at(-1) === 0;
    })
    .sort((a, b) => b.firstTry.at - a.firstTry.at)[0];
  if (missedReview) {
    const label = missedReview.firstTry.label;
    const text = label?.language === lang() ? `${t('Luyện lại')} · ${label.text}` : t('Luyện lại quy tắc vừa ôn');
    return { text, action: { type: 'practice_review', item: missedReview } };
  }
  const transferDue = snap?.transfer_skills?.find((s) => s.stage === 'transfer_due');
  if (transferDue) {
    return {
      text: t('Thử tự viết câu trong Sửa câu'),
      action: { type: 'start_clinic', grammar: transferDue.grammar },
    };
  }
  const grammar = Object.keys(progress)
    .filter((key) => Array.isArray(progress[key]?.recent) && progress[key].recent.at(-1) === 0)
    .sort((a, b) => (progress[b].updatedAt || 0) - (progress[a].updatedAt || 0))[0];
  if (grammar) {
    return { text: GRAMMAR_CHIPS[grammar] || t('Ôn lại ngữ pháp vừa sai'), action: { type: 'practice_grammar', grammar } };
  }
  const [topic] = store.weakTopics(TOPICS, 1);
  if (topic) {
    const action = { type: 'rescue', mode: 'practice', level: nav.level(), focus_topic: topic };
    return { text: actionLabel(action), action };
  }
  return null;
}

function chipsRow(suggestion) {
  const row = el('li', { class: 'mk-row mk-row-chips', dataset: { chips: '' } },
    el('div', { class: 'mk-chips', role: 'group', 'aria-label': 'Gợi ý câu hỏi' }));
  const chips = CHIPS.slice(suggestion ? 1 : 0).map((text) => ({ text }));
  if (suggestion) chips.unshift(suggestion);
  for (const { text, action } of chips) {
    const c = el('button', { type: 'button', class: 'mk-chip' + (action ? ' is-suggested' : ''), text });
    c.addEventListener('click', () => action ? runAction(action, c) : send(t(text)));
    row.firstChild.append(c);
  }
  return row;
}

const TOOL_STATUS = {
  check_german: 'Misaki đang kiểm tra câu tiếng Đức',
  lookup_word: 'Misaki đang tra từ điển',
  lookup_grammar: 'Misaki đang xem ghi chú ngữ pháp',
  search_teaching_notes: 'Misaki đang xem ghi chú ngữ pháp',
  pick_bank_puzzle: 'Misaki đang chọn câu luyện nhanh',
  diagnose_habits: 'Misaki đang xem tiến độ của bạn',
  inspect_scenes: 'Misaki đang tìm màn chơi phù hợp',
};

function typingRow(text) {
  const label = el('span', { class: 'mk-typing-label', text: t(text) });
  return misakiRow(el('div', { class: 'mk-msg' },
    el('p', { class: 'mk-text tutor-loading' }, label, el('span', { class: 'tutor-dots', 'aria-hidden': 'true' }, el('i'), el('i'), el('i')))),
  null, { typing: '' });
}

function scrollToEnd(smooth = true) {
  const w = ui.scroller;
  const last = ui.log.lastElementChild;
  const top = last ? w.scrollTop + last.getBoundingClientRect().bottom - w.getBoundingClientRect().bottom + 10 : 0;
  w.scrollTo({ top, behavior: smooth && !reducedMotion() ? 'smooth' : 'auto' });
}

function renderAll() {
  ui.log.replaceChildren(...msgs.map((message) => rowFor(message)));
  const fresh = !msgs.some((m) => m.role === 'user');
  if (fresh && !learning?.context()) ui.log.lastElementChild?.after(chipsRow(practiceChip()));
  scrollToEnd(false);
}

function append(m, row = rowFor(m)) {
  msgs.push(m);
  save();
  if (m.role === 'user') ui.log.querySelector('[data-chips]')?.remove();
  ui.log.append(row);
  scrollToEnd();
}

/** A request starts or ends: the only writer of the composer's `working` source. */
function setBusy(on) {
  composer.set('working', on);
  syncComposer(); // repaint even when unchanged, as callers rely on it after rebuilding the thread
}

/** Paint every control from the composer state (runs on each change, and after availability changes). */
function syncComposer() {
  if (!ui) return;
  const on = composer.is('working');
  const locked = !composer.allows('start');
  ui.send.disabled = locked;
  ui.language.disabled = locked;
  ui.remember.disabled = locked;
  ui.forget.disabled = locked;
  const speechReady = speechAvailable && recordingSupported();
  ui.record.hidden = !speechReady; // no mic button where recording cannot work; typing still does
  ui.record.disabled = !composer.allows('record') || !speechReady;
  if (ui.photoBtn) {
    ui.photoBtn.hidden = !photoAvailable;
    ui.photoBtn.disabled = locked || !photoAvailable;
  }
  if (!ui.speechStatus.dataset.live) ui.speechStatus.hidden = !speechReady;
  learning?.setDisabled(!composer.allows('useActivities'));
  ui.root.classList.toggle('is-busy', on);
  ui.root.dataset.composer = composer.mode();
  ui.log.setAttribute('aria-busy', on ? 'true' : 'false');
}

function typing(text) {
  const row = typingRow(text);
  ui.log.append(row);
  scrollToEnd();
  return row;
}

function setMood(m, animation = null, options = {}) {
  if (stage?.setMoodAndPerformance) stage.setMoodAndPerformance(m || 'neutral', animation, options);
  else {
    stage?.setMood(m || 'neutral');
    stage?.setPerformance(animation, options);
  }
}

// ---- chat --------------------------------------------------------------------------------------------------------
/** Feed checker-verified sentences into reinforcement and the study diary (chat, Photo Clinic and Live share this). */
function recordCheckedOutcomes(checks, { reinforceMode, diaryMode, grammar = null, note = '', diaryWithoutChecks = false }) {
  let passed = 0;
  let total = 0;
  for (const chk of Array.isArray(checks) ? checks : []) {
    if (!chk?.checked) continue;
    total++;
    if (chk.ok) passed++;
    reinforcement.recordVerifiedOutcome({
      grammar: chk.grammar_key || grammar,
      errorGroup: chk.error_group || null,
      mode: reinforceMode,
      passed: !!chk.ok,
    });
  }
  if (total > 0 || diaryWithoutChecks) {
    diary.recordDiaryEntry({ mode: diaryMode, grammar, passed, total, ...(note ? { note } : {}) });
    markDailyStep('misaki');
    syncChanged();
  }
}

async function send(raw, puzzleRequest, checked = gameplayAttempt) {
  const text = String(raw || '').trim().slice(0, MAX_INPUT);
  if (!text || !composer.allows('start')) return;
  stopAllVoice();
  const requestVoice = true; // every server reply has speech, including while playback is muted
  // Use the send gesture to unlock audio, before the reply arrives.
  if (!isMuted()) prepareAudio();
  const previous = msgs.at(-1);
  // Consume one-shot gameplay attempt context immediately so subsequent turns never re-send stale data.
  if (checked && checked === gameplayAttempt) gameplayAttempt = null;
  const pronTip = pendingPronunciationTip;
  pendingPronunciationTip = null;
  const revisedFrom = lastEditedSentence;
  lastEditedSentence = null;
  append({ role: 'user', text, ...(pronTip ? { pronunciation_tip: pronTip } : {}) });
  speechNote(SPEECH_NOTE, false);
  ui.input.value = '';
  grow();
  ui.input.focus({ preventScroll: true });
  setBusy(true);
  clearTimeout(typingIdleTimer);
  stage?.setAttention('thinking');
  const wait = typing('Misaki đang nghĩ');
  setMood('loading');
  const language = lang();
  const offline = SAY[language].offline;
  let reply;
  let sendError = null;
  let consumedReview = false;
  try {
    const liveVoice = requestVoice;
    const rowsCompleted = Object.entries(store.loadRowsProgress())
      .filter(([, result]) => result?.stars >= 1)
      .map(([id]) => id);
    const habitCounts = new Map();
    for (const entry of store.practiceHistory()) {
      const group = typeof entry?.errorGroup === 'string' && entry.errorGroup.trim() ? entry.errorGroup.trim().slice(0, LIMITS.error_group_chars) : null;
      if (!group) continue;
      const prev = habitCounts.get(group) || { error_group: group, count: 0, ...(TOPICS.includes(entry.topic) ? { topic: entry.topic } : {}) };
      prev.count += 1;
      habitCounts.set(group, prev);
    }
    const mistakeHabits = [...habitCounts.values()].sort((a, b) => b.count - a.count).slice(0, LIMITS.mistake_habits);
    const dueReviews = (Reviews.sessionItems() || [])
      .map((item) => item?.focus)
      .filter((f) => f && typeof f.grammar === 'string')
      .slice(0, LIMITS.due_reviews)
      .map((f) => ({
        grammar: f.grammar,
        ...(f.prep ? { prep: f.prep } : {}),
        ...(f.verb ? { verb: f.verb } : {}),
        ...(f.conjunction ? { conjunction: f.conjunction } : {}),
      }));
    const context = { level: nav.level(), weak_topics: store.weakTopics(TOPICS, LIMITS.weak_topics), rows_completed: rowsCompleted,
      recent_mistakes: store.recentMistakePuzzleIds(1).length > 0,
      ...(mistakeHabits.length ? { mistake_habits: mistakeHabits } : {}),
      ...(dueReviews.length ? { due_reviews: dueReviews } : {}) }; // Misaki only offers "practise my mistakes" when there are some
    Object.assign(context, memory.context(msgs, store.loadGrammar()));
    const profile = loadProfile();
    if (profile) context.profile = profile;
    const reinforceSnap = reinforcement.buildSnapshot();
    if (reinforceSnap) context.reinforcement = reinforceSnap;
    const recentSessions = diary.recentDiary(4);
    if (recentSessions.length) context.diary = recentSessions;
    const vocabLeeches = vault.leechWords();
    if (vocabLeeches.length) context.leeches = vocabLeeches;
    const activity = learning?.context();
    if (activity) context.activity = activity;
    else {
      if (checked) Object.assign(context, checked);
      else if (review?.attempts.length) {
        context.puzzle_review = { set_id: review.set_id, attempts: review.attempts };
        if (puzzleRequest === 'review') consumedReview = true;
      }
      if (puzzleRequest) context.puzzle_request = puzzleRequest;
      if (previous?.role === 'misaki' && previous.action && !['review', 'retry_puzzle', 'inline_puzzle'].includes(previous.action.type)) {
        context.previous_action = previous.action;
      }
    }
    reply = await api.misakiChatStream({
      messages: payload(), context,
      voice: liveVoice, voice_language: liveVoice ? voiceLanguage : undefined, defer_voice_translation: liveVoice,
    }, {
      onStatus({ tool }) {
        const msg = TOOL_STATUS[tool];
        const label = msg && wait.querySelector('.mk-typing-label');
        if (label) label.textContent = t(msg);
      },
      onCards({ sentence_checks: earlyChecks, word_cards: earlyWords }) {
        const host = wait.querySelector('.mk-msg');
        if (!host) return;
        let box = host.querySelector('.mk-early-cards');
        if (!box) {
          box = el('div', { class: 'mk-early-cards' });
          host.append(box);
        }
        const nodes = [];
        const checksEl = sentenceCheckList(earlyChecks, {
          onEdit: editSentenceInComposer,
          onOpenGrammar: (key, btn) => openGrammarCard(key, { opener: btn }),
          previousSentence: revisedFrom || null,
        });
        const wordsEl = wordCardList(earlyWords);
        if (checksEl) nodes.push(checksEl);
        if (wordsEl) nodes.push(wordsEl);
        if (nodes.length) {
          box.replaceChildren(...nodes);
          scrollToEnd();
        }
      },
    });
    if (consumedReview) saveReview(null);
  } catch (err) {
    sendError = err;
    const errorText = err?.status === 429 ? SAY[language].rateLimit
      : err?.status === 503 ? SAY[language].busy
      : offline;
    reply = { text: errorText, mood: 'worried', action: null, local: true, retryText: text };
    if (!ui.input.value.trim()) {
      ui.input.value = text;
      grow();
    }
  }
  try {
    if (reply?.source !== 'safety' && !reply?.local) {
      memory.remember(text);
      markDailyStep('misaki');
      const activityCtx = learning?.context();
      const rawMode = activityCtx?.mode || 'chat';
      // Clinic, Roleplay, Speaking, and Exam count as productive transfer modes; passive chat/lesson/teach_back stay separate.
      const reinforceMode = (rawMode === 'clinic' || rawMode === 'exam') ? 'clinic'
        : rawMode === 'roleplay' ? 'roleplay'
        : rawMode === 'speaking' ? 'speaking'
        : 'puzzle';
      const activeGrammar = activityCtx?.grammar || reply?.focus_grammar || null;
      recordCheckedOutcomes(reply?.sentence_checks, {
        reinforceMode, diaryMode: rawMode, grammar: activeGrammar, diaryWithoutChecks: !!activeGrammar,
      });
      reinforcement.noteTeachingMove({
        strategy: reply?.strategy || null,
        focusGrammar: reply?.focus_grammar || activityCtx?.grammar || null,
        mode: reinforceMode,
      });
    }
    const text2 = typeof reply?.text === 'string' && reply.text.trim() ? reply.text.trim().slice(0, MAX_BUBBLE_CHARS) : offline;
    const hasPassingCheck = Array.isArray(reply?.sentence_checks) && reply.sentence_checks.some((c) => c?.checked && c?.ok);
    const message = { role: 'misaki', text: text2, mood: reply?.mood, action: cleanAction(reply?.action),
      word_cards: Array.isArray(reply?.word_cards) ? reply.word_cards.slice(0, LIMITS.word_cards) : null,
      sentence_checks: Array.isArray(reply?.sentence_checks) ? reply.sentence_checks.slice(0, LIMITS.sentence_checks) : null,
      ...(revisedFrom && hasPassingCheck ? { revised_from: revisedFrom } : {}),
      voice: reply?.voice, animation: reply?.animation ? cleanPerformance(reply.animation) : null,
      ...(reply?.retryText ? { retryText: reply.retryText } : {}),
      language, local: !!reply?.local || !!sendError || text2 === offline };
    const voice = voiceKey(message);
    const willPlayVoice = !!(voice && voiceAutoplay && canPlayVoice(ui.root));
    stage?.setAttention('idle');
    // Set expectSpeech before playVoice so a 0ms cache hit or immediate failure never races the performance driver.
    setMood(reply?.mood, message.animation, { expectSpeech: willPlayVoice });
    if (willPlayVoice) void playVoice(voice); // start streaming audio immediately, overlapping with DOM render
    wait.remove();
    append(message, rowFor(message, voice));
    learning?.onReply(reply);
  } finally {
    wait.remove();
    setBusy(false);
  }
}

async function runAction(a, key) {
  // A grammar card only shows a rule, so it stays available while recording or in Live; everything else starts work.
  if (!composer.allows(a.type === 'open_grammar_card' ? 'browse' : 'start')) return;
  stopAllVoice();
  if (a.type === 'make_puzzle') return makePuzzle(a, key);
  if (a.type === 'start_clinic') return learning?.start('clinic', { grammar: a.grammar });
  if (['retry_puzzle', 'practice_grammar', 'practice_review'].includes(a.type)) return practiceOne(a, key);
  if (a.type === 'open_grammar_card') return openGrammarCard(a.key, { opener: key }); // focus returns to her action key
  setBusy(true);
  try {
    if (a.type === 'rows') {
      const referral = await nav.lockedLevelReferral(a.level_id);
      if (ui.root.hidden) return;
      if (referral) {
        append({ role: 'misaki', ...referralReply(referral), language: lang() });
        setMood('happy');
        return;
      }
    }
    await nav.run[a.type]?.(a);
  } catch (e) {
    toast(e.message);
  } finally {
    setBusy(false);
  }
}

async function practiceOne(action, key = ui.send) {
  if (!composer.allows('start')) return;
  setBusy(true);
  key.disabled = true;
  try {
    const item = action.item;
    const puzzle = item ? (await api.misakiReviewPuzzle(item, nav.level())).puzzle
      : action.puzzle || await api.nextPuzzle({ kind: 'rescue', grammar: action.grammar, level: nav.level(), exclude_ids: action.excludeIds || [] });
    if (ui.root.hidden) return;
    const focus = action.focus || item?.focus;
    if (focus?.grammar) {
      skipVariant(focusId(focus), puzzle.id);
      syncChanged();
    }
    let first = null;
    const { response } = await openPuzzle({ puzzle, topic: puzzle.topic, title: 'Câu đố từ Misaki',
      closeLabel: 'Về cuộc trò chuyện', standalone: true, maxAttempts: action.lesson ? 1 : 3,
      penalties: false, noReview: true, track: !item && !action.lesson, allowHints: !action.lesson,
      onAttempt: (_answer, result) => {
        if (!action.lesson || first) return;
        first = result;
        if (item) {
          if (Reviews.recordResult(item.id, result.correct)) store.recordGrammar(item.focus.grammar, result.correct);
          reinforcement.recordVerifiedOutcome({
            grammar: item.focus.grammar,
            errorGroup: result.error_group || null,
            mode: 'puzzle',
            passed: !!result.correct,
          });
        } else {
          if (puzzle.grammar) store.recordGrammar(puzzle.grammar, result.correct);
          if (!result.correct) Reviews.noteGrammarMiss(result.review_focus, { puzzle_id: puzzle.id });
          reinforcement.recordVerifiedOutcome({
            grammar: puzzle.grammar || result.review_focus?.grammar || null,
            errorGroup: result.error_group || null,
            mode: 'puzzle',
            passed: !!result.correct,
          });
        }
        syncChanged();
      } });
    if (response && ['retry_puzzle', 'practice_grammar', 'practice_review'].includes(action.type) && !action.lesson) {
      const text = [response.message, response.explanation].filter(Boolean).join(' ');
      if (text) {
        const mood = response.correct ? 'happy' : 'thinking';
        append({ role: 'misaki', text: text.slice(0, LIMITS.reply_chars), language: lang(), mood, local: true });
        setMood(mood);
      }
    }
    return { response: action.lesson ? first : response, puzzleId: puzzle.id };
  } catch (err) {
    toast(err.message);
  } finally {
    setBusy(false);
    key.disabled = false;
    if (!ui.root.hidden && key.isConnected) key.focus({ preventScroll: true });
  }
}

async function makePuzzle(a, key) {
  const liveVoice = true;
  if (!isMuted()) prepareAudio();
  setBusy(true);
  key.disabled = true;
  const wait = typing('Misaki đang viết câu đố…');
  setMood('loading');
  const language = lang();
  const lines = SAY[language];
  let res = null;
  let status = 0;
  // "practise my mistakes": the (up to 5) bank puzzles the learner recently got wrong, never custom "c-" ids
  const fromPuzzles = a.from_mistakes ? store.recentMistakePuzzleIds(5) : null;
  try {
    try {
      if (a.from_mistakes && !fromPuzzles.length) throw Object.assign(new Error('no mistakes'), { status: -1 });
      res = await api.misakiPuzzle({ topic: a.topic, idea: a.idea || '', level: nav.level(),
        ...(fromPuzzles ? { from_puzzles: fromPuzzles } : {}),
        voice: liveVoice, voice_language: liveVoice ? voiceLanguage : undefined, defer_voice_translation: liveVoice });
      if (!Array.isArray(res?.set?.puzzles) || !res.set.puzzles.length) res = null;
    } catch (e) {
      status = e.status || 0;
    }
    wait.remove();
    key.disabled = false;
    if (!res) {
      // her own words; the same button stays under the apology so the learner can try again
      const none = status === -1; // nothing to build from: no retry button, just her explanation
      append({ role: 'misaki', text: none ? lines.noMistakes : status === 429 ? lines.puzzleFast : lines.puzzleFail,
        mood: none ? 'neutral' : status === 429 ? 'shy' : 'sad', action: none ? null : a, local: true, language });
      setMood(none ? 'neutral' : status === 429 ? 'shy' : 'sad');
      return;
    }
    const note = typeof res.note === 'string' && res.note.trim() ? res.note.trim().slice(0, LIMITS.puzzle_note_chars) : lines.puzzleNote;
    const message = { role: 'misaki', text: note, mood: 'happy', local: true, language, voice: res.voice };
    append(message);
    setMood('happy');
    if (ui.root.hidden) return; // the learner left while she was writing: the note waits in the chat
    saveReview({ set_id: res.set.id, attempts: [] });
    const voice = voiceKey(message, $('screen-custom'));
    const noteContent = voice && el('span', { class: 'cu-voiced-note' },
      el('span', { lang: language, translate: 'no' }, voice.spans), voice.button);
    openCustom({ preset: {
      set: res.set, note, noteContent, back: openMisakiChat, backLabel: 'Về cuộc trò chuyện',
      onAttempt: (id, answer, result) => recordAttempt(res.set.id, id, answer, result),
      onReview: () => {
        openMisakiChat();
        send(t(REVIEW_QUESTION), 'review');
      },
    } });
  } finally {
    wait.remove();
    key.disabled = false;
    setBusy(false);
  }
  if (voice && canPlayVoice($('screen-custom'))) void playVoice(voice);
}

// ---- composer ----------------------------------------------------------------------------------------------------
function grow() {
  const t = ui.input;
  t.style.height = 'auto';
  t.style.height = Math.min(t.scrollHeight, 132) + 'px';
}

function newChat() {
  if (!composer.allows('reset')) return;
  setSheet(false, { restoreFocus: false });
  recorder?.cancel();
  liveClient?.stop();
  learning?.reset();
  voicePlayer.stop();
  msgs = [greeting()];
  saveReview(null);
  gameplayAttempt = null;
  lastEditedSentence = null;
  pendingPronunciationTip = null;
  setBusy(false);
  save();
  renderAll();
  setMood('happy');
  ui.input.focus({ preventScroll: true });
  ui.input.value = '';
  grow();
}

function build() {
  const input = el('textarea', {
    id: 'mk-input', class: 'mk-input', rows: 1, maxlength: MAX_INPUT, autocomplete: 'off', enterkeyhint: 'send',
    'aria-label': 'Tin nhắn cho Misaki', placeholder: 'Nhắn cho Misaki…', 'aria-describedby': 'mk-privacy',
  });
  const send_ = keycap({ tag: 'button', topic: 'neutral', legend: 'Gửi', legendClass: 'kb-label', variant: 'btn', enter: true, cls: 'mk-send' });
  send_.type = 'submit';
  // the mic and photo buttons sit inside the message field; they only show when supported
  const photoInput = el('input', { type: 'file', accept: 'image/jpeg,image/png,image/webp', hidden: true });
  const photoBtn = el('button', {
    type: 'button', class: 'mk-photo', hidden: true,
    'aria-label': t('Chụp hoặc tải ảnh tiếng Đức để Misaki phân tích'),
    title: t('Phân tích ảnh tiếng Đức'),
  }, icon('camera', { size: 18 }));
  photoBtn.addEventListener('click', () => { if (composer.allows('start')) photoInput.click(); });
  photoInput.addEventListener('change', () => {
    const file = photoInput.files?.[0];
    photoInput.value = '';
    if (file) void handlePhotoUpload(file);
  });
  const record = el('button', { type: 'button', class: 'mk-record', 'aria-pressed': 'false', 'aria-describedby': 'mk-speech-status', hidden: true });
  record.addEventListener('click', () => { stopAllVoice(); recorder?.toggle(); });
  const speechStatus = el('p', { id: 'mk-speech-status', class: 'mk-note mk-speech', role: 'status', hidden: true, text: SPEECH_NOTE });
  // chat text goes to an outside AI provider; learners may be minors
  const privacy = el('p', { id: 'mk-privacy', class: 'mk-note',
    text: 'Đừng nhập thông tin cá nhân (tên thật, số điện thoại, địa chỉ).' });
  const autoplayBox = el('input', { type: 'checkbox' });
  autoplayBox.checked = voiceAutoplay;
  autoplayBox.addEventListener('change', () => {
    voiceAutoplay = autoplayBox.checked;
    store.saveMisakiAutoplay(voiceAutoplay);
    syncChanged();
    if (!voiceAutoplay) stopAllVoice();
  });
  const autoplayControls = el('div', { class: 'mk-memory', hidden: !voiceSupported },
    el('label', {}, autoplayBox, 'Tự động đọc câu trả lời của Misaki'),
    el('p', { class: 'mk-note', text: 'Tắt mục này nếu bạn chỉ muốn bấm nút nghe khi cần.' }));
  const remember = el('input', { type: 'checkbox' });
  remember.checked = memory.enabled();
  remember.addEventListener('change', () => {
    if (!memory.setEnabled(remember.checked)) {
      remember.checked = memory.enabled();
      toast(t('Không lưu được bộ nhớ trên thiết bị này.'));
    }
  });
  const forget = el('button', { type: 'button', class: 'btn', text: 'Quên lịch sử đã nhớ' });
  forget.addEventListener('click', () => {
    if (!composer.allows('reset')) return;
    if (!memory.forget()) {
      toast(t('Không lưu được bộ nhớ trên thiết bị này.'));
      return;
    }
    reinforcement.forgetReinforcement();
    diary.forgetDiary();
    remember.checked = false;
    // Also clear the active conversation so forgotten messages cannot return as recent context.
    newChat();
  });
  const memoryControls = el('div', { class: 'mk-memory' },
    el('label', {}, remember, 'Nhớ tin nhắn trên thiết bị này'),
    el('p', { class: 'mk-note', text: 'Tin nhắn liên quan được gửi cho AI khi trò chuyện.' }), forget);
  const form = el('form', { class: 'mk-composer', novalidate: true },
    el('div', { class: 'mk-compose-row' }, el('div', { class: 'mk-field' }, input, photoBtn, photoInput, record), send_),
    el('div', { class: 'mk-notes' }, privacy, speechStatus));
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    send(input.value);
  });
  input.addEventListener('input', () => {
    grow();
    if (composer.allows('typingCue')) {
      stage?.setAttention(input.value.trim() ? 'typing' : 'idle');
      clearTimeout(typingIdleTimer);
      if (input.value.trim()) typingIdleTimer = setTimeout(() => { if (composer.allows('typingCue')) stage?.setAttention('idle'); }, 1800);
    }
  });
  input.addEventListener('keydown', (e) => {
    // Enter sends, Shift+Enter is a new line (not while an input method is composing)
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      form.requestSubmit();
    }
  });

  const voiceLabel = 'Ngôn ngữ giọng nói của Misaki';
  const language = el('select', { class: 'mk-language', 'aria-label': voiceLabel },
    VOICE_LANGUAGES.map((code) => el('option', { value: code, text: code.toUpperCase() })));
  language.value = voiceLanguage;
  language.addEventListener('change', () => {
    voiceLanguage = language.value;
    store.saveMisakiVoiceLanguage(voiceLanguage);
    voicePlayer.stop();
    document.querySelectorAll('.mk-voice').forEach((button) => { button.disabled = isMuted(); });
  });
  const voiceControl = el('label', { class: 'mk-voice-language', hidden: !voiceSupported, title: voiceLabel },
    icon('volume', { size: 14 }), language);
  // header tools: small square icon buttons with a tooltip (their names are in aria-label)
  const tool = (name, label, attrs = {}) => el('button', { type: 'button', class: 'mk-tool', 'aria-label': label, title: label, ...attrs },
    icon(name, { size: 16 }));
  const fresh = tool('rotate', 'Cuộc trò chuyện mới');
  fresh.addEventListener('click', newChat);
  const options = tool('sliders', 'Tùy chọn và thông tin', { 'aria-expanded': 'false', 'aria-controls': 'mk-sheet' });
  options.addEventListener('click', () => setSheet(ui.sheet.hidden));
  // hide / show Misaki's stage panel, pressed while she is hidden
  const toggle = tool('panel-left', 'Ẩn Misaki', { 'aria-controls': 'mk-stage' });
  toggle.addEventListener('click', () => setSolo(!soloed));
  const header = el('header', { class: 'mk-head' },
    misakiAvatar({ cls: 'mk-head-av' }),
    el('div', { class: 'mk-head-t' },
      el('h2', { class: 'mk-head-name', text: 'Misaki' }),
      el('p', { class: 'mk-head-sub', text: 'Gia sư tiếng Đức · AI' })),
    el('div', { class: 'mk-bar-r' }, voiceControl, fresh, options, toggle));

  const log = el('ol', { class: 'mk-log', role: 'log', 'aria-live': 'polite', 'aria-relevant': 'additions', 'aria-label': 'Cuộc trò chuyện với Misaki' });
  const credits = el('p', { class: 'mk-note' }, 'Tài liệu tham khảo: ',
    el('a', { href: 'https://coerll.utexas.edu/gg/', target: '_blank', rel: 'noopener noreferrer', text: 'Grimm Grammar' }),
    ' — Zsuzsanna Abrams / UT Austin (',
    el('a', { href: 'https://creativecommons.org/licenses/by/4.0/', target: '_blank', rel: 'noopener noreferrer', text: 'CC BY 4.0' }),
    '). ', 'Ghi chú đã được rút gọn, dịch và thêm ví dụ.');

  // options sheet: covers the thread; study radar + word vault, learning profile, memory, sources
  const radarHost = el('div', { class: 'mk-radar-host' });
  const profileHost = el('div', { class: 'mk-sheet-sec' });
  const sheetTitle = el('h3', { id: 'mk-sheet-h', class: 'mk-sheet-h', tabindex: '-1', text: 'Tùy chọn và thông tin' });
  const close = tool('x', 'Đóng');
  close.addEventListener('click', () => setSheet(false));
  const sheet = el('section', { id: 'mk-sheet', class: 'mk-sheet', role: 'dialog', 'aria-modal': 'true', hidden: true, 'aria-labelledby': 'mk-sheet-h' },
    el('div', { class: 'mk-sheet-top' }, sheetTitle, close),
    radarHost,
    profileHost,
    voiceSupported ? el('div', { class: 'mk-sheet-sec' }, el('h4', { class: 'mk-sheet-sh', text: 'Giọng nói của Misaki' }), autoplayControls) : null,
    el('div', { class: 'mk-sheet-sec' }, el('h4', { class: 'mk-sheet-sh', text: 'Bộ nhớ trò chuyện' }), memoryControls),
    el('div', { class: 'mk-sheet-sec' }, el('h4', { class: 'mk-sheet-sh', text: 'Về câu trả lời của Misaki' }),
      el('p', { class: 'mk-note', text: DISCLAIMER }), credits));
  sheet.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      setSheet(false);
      return;
    }
    if (e.key === 'Tab') {
      const focusables = [...sheet.querySelectorAll('a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])')]
        .filter((node) => node.offsetParent !== null);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === sheetTitle)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  });

  const activities = el('div', { class: 'mk-learning' });
  const learningChoices = el('div', { class: 'mk-learning-bar' });
  // the thread hugs the composer, like a messenger; the AI notice opens it and scrolls away with old messages
  const scroller = el('div', { class: 'mk-scroll' },
    el('div', { class: 'mk-thread' }, el('p', { class: 'mk-ai-note', text: DISCLAIMER }), log));
  const main = el('div', { class: 'mk-main' }, activities, scroller, sheet);
  const win = el('div', { class: 'editor mk-win' }, header, learningChoices, main, form);
  $('mk-chat').replaceChildren(win);
  return { root: $('screen-misaki'), log, scroller, input, send: send_, toggle, language, remember, forget,
    activities, learningChoices, record, photoBtn, speechStatus, sheet, sheetTitle, options, radarHost, profileHost, header, form };
}

// ---- options sheet ------------------------------------------------------------------------------------------------
function setSheet(open, { restoreFocus = true } = {}) {
  if (!ui || ui.sheet.hidden === !open) return;
  const hadFocus = ui.sheet.contains(document.activeElement);
  ui.sheet.hidden = !open;
  ui.scroller.inert = open;
  ui.activities.inert = open;
  if (ui.header) ui.header.inert = open;
  if (ui.learningChoices) ui.learningChoices.inert = open;
  if (ui.form) ui.form.inert = open;
  ui.options.setAttribute('aria-expanded', String(open));
  if (open) {
    studyRadar?.refresh();
    ui.sheetTitle.focus({ preventScroll: true });
  } else if (restoreFocus && hadFocus) ui.options.focus({ preventScroll: true });
}

/** The line under the composer about recording: the standing notice, or what the recorder is doing right now. */
function speechNote(text, live = true) {
  ui.speechStatus.textContent = t(text);
  if (live) ui.speechStatus.dataset.live = '1';
  else delete ui.speechStatus.dataset.live;
  ui.speechStatus.hidden = !live && !(speechAvailable && recordingSupported());
}

function setRecordButton(state) {
  const label = t(state === 'recording' ? 'Dừng ghi âm' : state === 'idle' ? 'Ghi âm tiếng Đức' : 'Hủy ghi âm');
  ui.record.replaceChildren(icon(state === 'recording' ? 'square' : state === 'idle' ? 'mic' : 'x', { size: 18 }));
  ui.record.setAttribute('aria-label', label);
  ui.record.title = label;
}

// ---- hide / show the stage ----------------------------------------------------------------------------------------
/** The WebGL loop only runs while the stage is on screen: the screen is open and the panel is not hidden. */
function syncStage() {
  if (!stage) return;
  if (onScreen && !soloed && !document.hidden) stage.resume();
  else stage.pause();
}

function setSolo(hidden, { save = true } = {}) {
  soloed = hidden;
  ui.root.classList.toggle('is-solo', hidden);
  $('mk-stage').inert = hidden; // out of the tab order and the accessibility tree while collapsed
  ui.toggle.setAttribute('aria-pressed', hidden ? 'true' : 'false');
  const label = hidden ? 'Hiện Misaki' : 'Ẩn Misaki';
  ui.toggle.setAttribute('aria-label', label);
  ui.toggle.title = label;
  if (save) store.saveMisakiStageHidden(hidden);
  syncStage();
}

async function encodePhotoAsJpeg(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = () => reject(new Error('invalid image'));
      i.src = url;
    });
    const maxDim = 1024;
    const scale = Math.min(1, maxDim / Math.max(img.naturalWidth || 1, img.naturalHeight || 1));
    const w = Math.max(1, Math.round((img.naturalWidth || 1) * scale));
    const h = Math.max(1, Math.round((img.naturalHeight || 1) * scale));
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    canvas.getContext('2d').drawImage(img, 0, 0, w, h);
    const dataUrl = canvas.toDataURL('image/jpeg', 0.82);
    const base64 = dataUrl.split(',')[1] || '';
    return { image: base64, mime: 'image/jpeg' };
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function handlePhotoUpload(file) {
  if (!composer.allows('start')) return;
  stopAllVoice();
  setBusy(true);
  stage?.setAttention('thinking');
  const wait = typing('Misaki đang đọc ảnh tiếng Đức');
  setMood('loading');
  const note = ui.input.value.trim().slice(0, LIMITS.photo_note_chars);
  if (note) { ui.input.value = ''; grow(); }
  const photoTurn = { role: 'user', text: note ? `[${t('Ảnh tiếng Đức')}] ${note}` : `[${t('Ảnh tiếng Đức')}]` };
  const photoRow = rowFor(photoTurn);
  append(photoTurn, photoRow);
  try {
    const encoded = await encodePhotoAsJpeg(file);
    const res = await api.misakiPhoto({ ...encoded, ...(note ? { note } : {}) });
    wait.remove();
    const parts = [res.summary];
    if (res.extracted_text) parts.push(`«${res.extracted_text}»`);
    append({
      role: 'misaki',
      text: parts.filter(Boolean).join('\n').slice(0, MAX_BUBBLE_CHARS),
      mood: res.source === 'safety' ? 'worried' : 'happy',
      action: cleanAction(res.action),
      sentence_checks: Array.isArray(res.sentence_checks) ? res.sentence_checks.slice(0, LIMITS.sentence_checks) : null,
      word_cards: Array.isArray(res.word_cards) ? res.word_cards.slice(0, LIMITS.word_cards) : null,
      language: lang(),
      // A real AI reading of the photo: keep it in the history so a follow-up ("why is sentence 2 wrong?") has context.
      local: res.source === 'safety',
    });
    recordCheckedOutcomes(res.sentence_checks, { reinforceMode: 'clinic', diaryMode: 'clinic', note: 'photo' });
    setMood(res.source === 'safety' ? 'worried' : 'happy');
  } catch (err) {
    wait.remove();
    // No reading came back: drop the photo turn so the next chat request never carries an unanswered photo,
    // and give the learner their note back to retry.
    const at = msgs.lastIndexOf(photoTurn);
    if (at >= 0) { msgs.splice(at, 1); save(); }
    photoRow.remove();
    if (note && !ui.input.value) { ui.input.value = note; grow(); }
    toast(err?.message || t('Chưa phân tích được ảnh lúc này.'));
    setMood('worried');
  } finally {
    stage?.setAttention('idle');
    setBusy(false);
  }
}

function toggleLiveSession() {
  if (!liveClient) return;
  if (liveClient.isActive()) {
    liveClient.stop();
    return;
  }
  if (!composer.allows('start')) return;
  stopAllVoice();
  recorder?.cancel();
  if (!isMuted()) prepareAudio();
  void liveClient.start({ scenario: learning?.liveScenario?.() || '' });
}

// ---- screen ------------------------------------------------------------------------------------------------------
export function openMisakiFromAnswer(attempt, back) {
  if (!composer.allows('reset')) return toast(t('Misaki đang nghĩ'));
  openMisakiChat({ back });
  learning?.reset();
  gameplayAttempt = attempt;
  void send(t(ANSWER_QUESTION), 'review');
}

export function openMisakiChat({ back, prompt, activity, grammar } = {}) {
  gameplayAttempt = null;
  nav.show('screen-misaki');
  showStrip(true, { back: back || nav.home, backLabel: back ? 'Về bài vừa làm' : 'Về màn hình chính' });
  setMode('TRÒ CHUYỆN VỚI MISAKI');
  setStreak(null);
  if (!ui) {
    ui = build();
    studyRadar = mountStudyRadar(ui.radarHost, {
      onPracticeGrammar: (grammar) => void practiceOne({ type: 'practice_grammar', grammar }),
      onStartClinic: (grammar) => void learning?.start('clinic', { grammar }),
      onOpenLexicon: (tab) => nav.openLexicon?.({ tab }),
      onCloseSheet: () => setSheet(false, { restoreFocus: false }),
    });
    liveClient = createLiveClient({
      setSampler: (sample) => stage?.setVoiceSampler(sample),
      onState(state) {
        const view = LIVE_PHASE_VIEW[state];
        composer.set('live', state !== 'idle');
        stage?.setAttention(view.attention);
        if (view.note) speechNote(view.note);
        if (view.clear) {
          liveUserRow?.remove();
          liveAiRow?.remove();
          liveUserRow = liveAiRow = null;
          speechNote(SPEECH_NOTE, false);
        }
        learning?.refreshLive?.();
        syncComposer();
      },
      onTranscript(who, chunk) {
        if (!chunk) return;
        if (who === 'user') {
          if (!liveUserRow) {
            liveUserRow = rowFor({ role: 'user', text: chunk });
            liveUserRow.dataset.liveTmp = '1';
            ui.log.append(liveUserRow);
          } else {
            const p = liveUserRow.querySelector('.mk-me-text');
            if (p) p.textContent += chunk;
          }
        } else {
          if (!liveAiRow) {
            liveAiRow = rowFor({ role: 'misaki', text: chunk, mood: 'happy', language: lang(), local: true });
            liveAiRow.dataset.liveTmp = '1';
            ui.log.append(liveAiRow);
          } else {
            const p = liveAiRow.querySelector('.mk-text');
            if (p) p.textContent += chunk;
          }
        }
        scrollToEnd();
      },
      onTurnDone({ user_text: uText, ai_text: aText, sentence_checks: checks }) {
        liveUserRow?.remove();
        liveAiRow?.remove();
        liveUserRow = liveAiRow = null;
        if (uText) append({ role: 'user', text: uText });
        if (aText || (Array.isArray(checks) && checks.length)) {
          append({
            role: 'misaki',
            text: aText || t('Mình đã nghe rõ câu của bạn!'),
            mood: 'happy',
            sentence_checks: Array.isArray(checks) ? checks.slice(0, LIMITS.sentence_checks) : null,
            language: lang(),
            local: !aText, // her real Live reply joins the history; the canned "heard you" line does not
          });
        }
        recordCheckedOutcomes(checks, { reinforceMode: 'speaking', diaryMode: 'speaking', note: 'live' });
        setMood('happy', { pose: 'encourage', gesture: 'nod', motion: 'auto', energy: 0.4 });
      },
      onSafety(reply) {
        if (reply?.text) append({ role: 'misaki', text: reply.text, mood: 'worried', local: true, language: lang() });
        setMood('worried');
      },
      onError(code) {
        const msg = code === 'permission' ? 'Chưa được phép dùng mic. Bạn có thể gõ câu thay thế.'
          : code === 'busy' || code === 'limit' ? 'Kênh nói trực tiếp đang bận hoặc đã hết lượt hôm nay. Hãy dùng nút ghi âm thường nhé.'
          : code === 'timeout' ? 'Phiên nói trực tiếp đã đạt giới hạn 5 phút. Bạn có thể bắt đầu phiên mới nếu muốn tiếp tục.'
          : 'Không kết nối được hội thoại trực tiếp. Bạn có thể dùng nút ghi âm thường hoặc gõ câu.';
        speechNote(msg);
      },
    });
    learning = mountLearning({ host: ui.activities, controlsHost: ui.learningChoices, profileHost: ui.profileHost,
      startFresh() { newChat(); ui.log.querySelector('[data-chips]')?.remove(); }, append, practice: practiceOne,
      onToggleLive: toggleLiveSession,
      isLiveActive: () => composer.is('live'),
      // Ending or switching the activity also ends its Live call, so it never outlives its Stop button.
      onLeave() { if (liveClient?.isActive()) liveClient.stop(); },
      onAvailability(avail) {
        const caps = typeof avail === 'object' && avail ? avail : { speaking: !!avail, photo: false, live: false };
        speechAvailable = !!caps.speaking;
        photoAvailable = !!caps.photo;
        if (!speechAvailable || !recordingSupported()) speechNote('Ghi âm chưa khả dụng. Bạn vẫn có thể gõ câu để luyện nói.', false);
        syncComposer();
      } });
    recorder = createGermanRecorder({ transcribe: (body, signal) => api.misakiTranscribe(body, signal),
      autoStopSilenceMs: 2400,
      onLevel(level) {
        ui.record.style.setProperty('--mic-level', level.toFixed(2));
      },
      onTranscript(text, tip) {
        pendingPronunciationTip = tip || null;
        ui.input.value = text;
        grow();
        ui.input.focus({ preventScroll: true });
        speechNote(tip ? `${t('Gợi ý phát âm')}: ${tip}` : 'Xem lại bản chép, sửa nếu cần rồi bấm Gửi.');
      },
      onState(state) {
        composer.set('recording', state !== 'idle');
        stage?.setAttention(state === 'recording' ? 'recording' : state === 'transcribing' ? 'thinking' : 'idle');
        setRecordButton(state);
        ui.record.setAttribute('aria-pressed', String(composer.is('recording')));
        if (state !== 'idle') speechNote(state === 'recording' ? 'Đang ghi âm tiếng Đức…' : state === 'permission' ? 'Đang chờ quyền dùng mic…' : 'Đang chép lời…');
        syncComposer();
      },
      onError(code) {
        speechNote(code === 'permission' ? 'Chưa được phép dùng mic. Bạn có thể gõ câu thay thế.'
          : code === 'mic_unavailable' ? 'Không tìm thấy mic hoặc mic đang bận. Bạn có thể gõ câu thay thế.'
          : code === 'size' ? 'Đoạn ghi âm quá lớn. Hãy thử một câu ngắn hơn.'
          : code === 'empty' ? 'Chưa nghe rõ câu tiếng Đức. Thử lại hoặc gõ câu nhé.'
          : 'Không chép được lời nói. Bạn có thể thử lại hoặc gõ câu.');
      } });
    setRecordButton('idle');
    learning.load();
    $('mk-plate').replaceChildren(keycap({ topic: 'conditions', legend: 'MISAKI', legendClass: 'kb-label', cls: 'mk-plate-key' }));
    stage = mountStage($('mk-view'), { isPhone: () => !matchMedia('(min-width: 900px)').matches, bodySwitch: $('mk-body') });
    // no WebGL frames while the screen is hidden
    new IntersectionObserver(([e]) => {
      onScreen = e.isIntersecting || !ui.root.hidden;
      syncStage();
    }).observe($('mk-panel'));
    const voiceVisibility = new MutationObserver(() => {
      if (playbackScreen?.hidden || ui.root.hidden) stopAllVoice();
      if (ui.root.hidden) {
        recorder.cancel();
        liveClient?.stop();
        onScreen = false;
        syncStage();
      }
    });
    voiceVisibility.observe(ui.root, { attributeFilter: ['hidden'] });
    voiceVisibility.observe($('screen-custom'), { attributeFilter: ['hidden'] });
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) { stopAllVoice(); recorder.cancel(); liveClient?.stop(); }
      syncStage();
    });
    setSolo(store.loadMisakiStageHidden(), { save: false });
    stage.ready.then(syncStage); // a model that finishes loading while the panel is hidden must not start rendering
  }
  onScreen = true;
  syncStage();
  if (!msgs) {
    msgs = load();
    if (!msgs?.some((m) => m.role === 'user')) msgs = [greeting()];
  }
  renderAll();
  const due = misakiNudge(); // once per day: a local bubble, no API call
  if (due) {
    markMisakiDay();
    append({ role: 'misaki', text: t(`Hôm nay có ${due} câu cần ôn. Ôn luôn nhé?`), mood: 'happy', action: { type: 'review' }, local: true, language: lang() });
  }
  syncComposer();
  setMood(composer.is('working') ? 'loading' : [...msgs].reverse().find((m) => m.role === 'misaki')?.mood);
  $('mk-title').focus({ preventScroll: true });
  if (typeof activity === 'string' && composer.allows('start')) {
    void learning?.start(activity, grammar ? { grammar } : {});
  } else if (typeof prompt === 'string' && prompt.trim() && composer.allows('start')) {
    learning?.reset();
    void send(prompt.trim());
  }
}
