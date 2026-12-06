// "Chat with Misaki" (docs/misaki-chat.md): the learner talks to the game's AI character, she answers in text and with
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

const $ = (id) => document.getElementById(id);
const CHAT_KEY = 'syntaxstack.misaki.chat';
const REVIEW_KEY = 'syntaxstack.misaki.review';
const REVIEW_QUESTION = 'Mình đã làm đúng và sai ở đâu trong bộ câu đố này?';
const ANSWER_QUESTION = 'Bạn giải thích giúp mình câu vừa làm được không?';
const MAX_REVIEW_ATTEMPTS = 8;
const MAX_INPUT = 500; // API: 1 to 500 characters per message
const MAX_MESSAGES = 12; // API: 1 to 12 messages per request
const MAX_KEPT = 60;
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
let busy = false;
let learning = null;
let recorder = null;
let recording = false;
let speechAvailable = false;
let onScreen = false; // the stage is in view (the screen is open)
let soloed = false; // the learner hid the stage panel
let typingIdleTimer = 0;
const savedLanguage = store.loadMisakiVoiceLanguage();
let voiceLanguage = VOICE_LANGUAGES.includes(savedLanguage) ? savedLanguage : lang();
let voiceAutoplay = store.loadMisakiAutoplay();

export function initMisakiChat(n) {
  nav = { ...nav, ...n, run: { ...(n.run || {}) } };
}

// ---- actions: whitelisted shapes (docs/misaki-chat.md section 2); anything else is dropped ----------------------------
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
      const idea = typeof a.idea === 'string' ? a.idea.slice(0, 200) : '';
      return TOPICS.includes(a.topic) ? { type: 'make_puzzle', topic: a.topic, idea, ...(a.from_mistakes === true ? { from_mistakes: true } : {}) } : null;
    }
    case 'practice_tray':
    case 'review':
    case 'skills':
    case 'article_drill':
      return { type: a.type };
    case 'open_grammar_card':
      return typeof a.key === 'string' && /^[a-z0-9_]{1,40}$/.test(a.key) ? { type: 'open_grammar_card', key: a.key } : null;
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
      const n = /^r(\d+)$/.exec(a.level_id);
      return n ? `Chơi Satz Rows · Màn ${n[1]}` : 'Chơi Satz Rows';
    }
    case 'make_puzzle': return a.from_mistakes ? 'Ôn lại lỗi sai của mình' : 'Viết câu đố cho mình';
    case 'retry_puzzle': return 'Thử một câu tương tự';
    case 'article_drill': return 'Luyện der/die/das';
    case 'practice_tray': return 'Luyện theo lỗi';
    case 'review': return 'Ôn ngay';
    case 'skills': return 'Mở bản đồ kỹ năng';
    case 'open_grammar_card': return 'Xem ngữ pháp';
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
        .map((m) => ({ role: m.role, text: m.text.slice(0, 700), mood: m.mood, action: cleanAction(m.action),
          inline_result: m.inline_result && typeof m.inline_result === 'object' ? m.inline_result : null,
          word_cards: Array.isArray(m.word_cards) ? m.word_cards.slice(0, 2) : null,
          sentence_checks: Array.isArray(m.sentence_checks) ? m.sentence_checks.slice(0, 4) : null,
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
    void Promise.race([
      voicePlayer.toggle(voice, setState, start, follow.align),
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
  ui.input.value = sentence;
  grow();
  ui.input.focus({ preventScroll: true });
}

function rowFor(m, voice = voiceKey(m)) {
  if (m.role === 'user') {
    const bubble = keycap({ topic: 'neutral', legend: '', legendClass: 'mk-me-text', cls: 'mk-bubble' });
    bubble.querySelector('.mk-me-text').textContent = m.text;
    return el('li', { class: 'mk-row mk-row-me' }, bubble);
  }
  const actionEl = m.action?.type === 'inline_puzzle'
    ? inlinePuzzleCard(m.action.puzzle, {
        initialResult: m.inline_result || null,
        isBusy: () => busy,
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
            if (busy) return;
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
      sentenceCheckList(m.sentence_checks, { onEdit: editSentenceInComposer }),
      wordCardList(m.word_cards)),
    actionEl);
}

function practiceChip() {
  const progress = store.loadGrammar();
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
  const grammar = Object.keys(GRAMMAR_CHIPS)
    .filter((key) => Array.isArray(progress[key]?.recent) && progress[key].recent.at(-1) === 0)
    .sort((a, b) => progress[b].updatedAt - progress[a].updatedAt)[0];
  if (grammar) return { text: GRAMMAR_CHIPS[grammar], action: { type: 'practice_grammar', grammar } };
  const [topic] = store.weakTopics(TOPICS, 1);
  if (topic) {
    const action = { type: 'rescue', mode: 'practice', level: nav.level(), focus_topic: topic };
    return { text: actionLabel(action), action };
  }
  return null;
}

function chipsRow(suggestion, fresh) {
  const row = el('li', { class: 'mk-row mk-row-chips', dataset: { chips: '' } },
    el('div', { class: 'mk-chips', role: 'group', 'aria-label': 'Gợi ý câu hỏi' }));
  const chips = fresh ? CHIPS.slice(suggestion ? 1 : 0).map((text) => ({ text })) : [];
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
  const suggestion = learning?.context() ? null : practiceChip();
  if (!learning?.context() && (fresh || suggestion)) ui.log.lastElementChild?.after(chipsRow(suggestion, fresh));
  scrollToEnd(false);
}

function append(m, row = rowFor(m)) {
  msgs.push(m);
  save();
  if (m.role === 'user') ui.log.querySelector('[data-chips]')?.remove();
  ui.log.append(row);
  scrollToEnd();
}

function setBusy(on) {
  busy = on;
  ui.send.disabled = on || recording;
  ui.language.disabled = on || recording;
  ui.remember.disabled = on || recording;
  ui.forget.disabled = on || recording;
  const speechReady = speechAvailable && recordingSupported();
  ui.record.hidden = !speechReady; // no mic button where recording cannot work; typing still does
  ui.record.disabled = on || !speechReady;
  if (!ui.speechStatus.dataset.live) ui.speechStatus.hidden = !speechReady;
  learning?.setDisabled(on || recording);
  ui.root.classList.toggle('is-busy', on);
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
async function send(raw, puzzleRequest, checked = gameplayAttempt) {
  const text = String(raw || '').trim().slice(0, MAX_INPUT);
  if (!text || busy || recording) return;
  stopAllVoice();
  const requestVoice = true; // every server reply has speech, including while playback is muted
  // Use the send gesture to unlock audio, before the reply arrives.
  if (!isMuted()) prepareAudio();
  const previous = msgs.at(-1);
  // Consume one-shot gameplay attempt context immediately so subsequent turns never re-send stale data.
  if (checked && checked === gameplayAttempt) gameplayAttempt = null;
  append({ role: 'user', text });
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
      const group = typeof entry?.errorGroup === 'string' && entry.errorGroup.trim() ? entry.errorGroup.trim().slice(0, 60) : null;
      if (!group) continue;
      const prev = habitCounts.get(group) || { error_group: group, count: 0, ...(TOPICS.includes(entry.topic) ? { topic: entry.topic } : {}) };
      prev.count += 1;
      habitCounts.set(group, prev);
    }
    const mistakeHabits = [...habitCounts.values()].sort((a, b) => b.count - a.count).slice(0, 8);
    const dueReviews = (Reviews.sessionItems() || [])
      .map((item) => item?.focus)
      .filter((f) => f && typeof f.grammar === 'string')
      .slice(0, 6)
      .map((f) => ({
        grammar: f.grammar,
        ...(f.prep ? { prep: f.prep } : {}),
        ...(f.verb ? { verb: f.verb } : {}),
        ...(f.conjunction ? { conjunction: f.conjunction } : {}),
      }));
    const context = { level: nav.level(), weak_topics: store.weakTopics(TOPICS, 4), rows_completed: rowsCompleted,
      recent_mistakes: store.recentMistakePuzzleIds(1).length > 0,
      ...(mistakeHabits.length ? { mistake_habits: mistakeHabits } : {}),
      ...(dueReviews.length ? { due_reviews: dueReviews } : {}) }; // Misaki only offers "practise my mistakes" when there are some
    Object.assign(context, memory.context(msgs, store.loadGrammar()));
    const profile = loadProfile();
    if (profile) context.profile = profile;
    const reinforceSnap = reinforcement.buildSnapshot();
    if (reinforceSnap) context.reinforcement = reinforceSnap;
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
  if (reply?.source !== 'safety' && !reply?.local) {
    memory.remember(text);
    const activityCtx = learning?.context();
    const rawMode = activityCtx?.mode || 'chat';
    // Only Clinic and Roleplay count as productive transfer modes; free chat / lesson / teach_back / speaking stay separate.
    const reinforceMode = rawMode === 'clinic' ? 'clinic' : rawMode === 'roleplay' ? 'roleplay' : 'puzzle';
    const activeGrammar = activityCtx?.grammar || reply?.focus_grammar || null;
    if (Array.isArray(reply?.sentence_checks)) {
      for (const chk of reply.sentence_checks) {
        if (!chk?.checked) continue;
        reinforcement.recordVerifiedOutcome({
          grammar: chk.grammar_key || activeGrammar,
          errorGroup: chk.error_group || null,
          mode: reinforceMode,
          passed: !!chk.ok,
        });
      }
    }
    reinforcement.noteTeachingMove({
      strategy: reply?.strategy || null,
      focusGrammar: reply?.focus_grammar || activityCtx?.grammar || null,
      mode: reinforceMode,
    });
  }
  const text2 = typeof reply?.text === 'string' && reply.text.trim() ? reply.text.trim().slice(0, 700) : offline;
  const message = { role: 'misaki', text: text2, mood: reply?.mood, action: cleanAction(reply?.action),
    word_cards: Array.isArray(reply?.word_cards) ? reply.word_cards.slice(0, 2) : null,
    sentence_checks: Array.isArray(reply?.sentence_checks) ? reply.sentence_checks.slice(0, 4) : null,
    voice: reply?.voice, animation: reply?.animation ? cleanPerformance(reply.animation) : null,
    ...(reply?.retryText ? { retryText: reply.retryText } : {}),
    language, local: !!reply?.local || !!sendError || text2 === offline };
  const voice = voiceKey(message);
  const willPlayVoice = !!(voice && voiceAutoplay && canPlayVoice(ui.root));
  if (willPlayVoice) void playVoice(voice); // start streaming audio immediately, overlapping with DOM render
  wait.remove();
  append(message, rowFor(message, voice));
  learning?.onReply(reply);
  stage?.setAttention('idle');
  setMood(reply?.mood, message.animation, { expectSpeech: willPlayVoice });
  setBusy(false);
}

async function runAction(a, key) {
  if (busy) return;
  stopAllVoice();
  if (a.type === 'make_puzzle') return makePuzzle(a, key);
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
  if (busy || recording) return;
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
        append({ role: 'misaki', text: text.slice(0, 600), language: lang(), mood, local: true });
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
    setBusy(false);
    return;
  }
  const note = typeof res.note === 'string' && res.note.trim() ? res.note.trim().slice(0, 300) : lines.puzzleNote;
  const message = { role: 'misaki', text: note, mood: 'happy', local: true, language, voice: res.voice };
  append(message);
  setMood('happy');
  setBusy(false);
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
  if (voice && canPlayVoice($('screen-custom'))) void playVoice(voice);
}

// ---- composer ----------------------------------------------------------------------------------------------------
function grow() {
  const t = ui.input;
  t.style.height = 'auto';
  t.style.height = Math.min(t.scrollHeight, 132) + 'px';
}

function newChat() {
  if (busy) return;
  setSheet(false, { restoreFocus: false });
  recorder?.cancel();
  learning?.reset();
  voicePlayer.stop();
  msgs = [greeting()];
  saveReview(null);
  gameplayAttempt = null;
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
  // the mic sits inside the message field; it only shows where recording can work (setBusy)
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
    if (busy) return;
    if (!memory.forget()) {
      toast(t('Không lưu được bộ nhớ trên thiết bị này.'));
      return;
    }
    reinforcement.forgetReinforcement();
    remember.checked = false;
    // Also clear the active conversation so forgotten messages cannot return as recent context.
    newChat();
  });
  const memoryControls = el('div', { class: 'mk-memory' },
    el('label', {}, remember, 'Nhớ tin nhắn trên thiết bị này'),
    el('p', { class: 'mk-note', text: 'Tin nhắn liên quan được gửi cho AI khi trò chuyện.' }), forget);
  const form = el('form', { class: 'mk-composer', novalidate: true },
    el('div', { class: 'mk-compose-row' }, el('div', { class: 'mk-field' }, input, record), send_),
    el('div', { class: 'mk-notes' }, privacy, speechStatus));
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    send(input.value);
  });
  input.addEventListener('input', () => {
    grow();
    if (!busy && !recording) {
      stage?.setAttention(input.value.trim() ? 'typing' : 'idle');
      clearTimeout(typingIdleTimer);
      if (input.value.trim()) typingIdleTimer = setTimeout(() => stage?.setAttention('idle'), 1800);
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

  // options sheet: covers the thread; learning profile (filled once the activity catalogue loads), memory, sources
  const profileHost = el('div', { class: 'mk-sheet-sec' });
  const sheetTitle = el('h3', { id: 'mk-sheet-h', class: 'mk-sheet-h', tabindex: '-1', text: 'Tùy chọn và thông tin' });
  const close = tool('x', 'Đóng');
  close.addEventListener('click', () => setSheet(false));
  const sheet = el('section', { id: 'mk-sheet', class: 'mk-sheet', role: 'dialog', 'aria-modal': 'true', hidden: true, 'aria-labelledby': 'mk-sheet-h' },
    el('div', { class: 'mk-sheet-top' }, sheetTitle, close),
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
    activities, learningChoices, record, speechStatus, sheet, sheetTitle, options, profileHost, header, form };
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
  if (open) ui.sheetTitle.focus({ preventScroll: true });
  else if (restoreFocus && hadFocus) ui.options.focus({ preventScroll: true });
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

// ---- screen ------------------------------------------------------------------------------------------------------
export function openMisakiFromAnswer(attempt, back) {
  if (busy) return toast(t('Misaki đang nghĩ'));
  openMisakiChat({ back });
  learning?.reset();
  gameplayAttempt = attempt;
  void send(t(ANSWER_QUESTION), 'review');
}

export function openMisakiChat({ back } = {}) {
  gameplayAttempt = null;
  nav.show('screen-misaki');
  showStrip(true, { back: back || nav.home, backLabel: back ? 'Về bài vừa làm' : 'Về màn hình chính' });
  setMode('TRÒ CHUYỆN VỚI MISAKI');
  setStreak(null);
  if (!ui) {
    ui = build();
    learning = mountLearning({ host: ui.activities, controlsHost: ui.learningChoices, profileHost: ui.profileHost,
      startFresh() { newChat(); ui.log.querySelector('[data-chips]')?.remove(); }, append, practice: practiceOne,
      onAvailability(available) {
        speechAvailable = available;
        if (!available || !recordingSupported()) speechNote('Ghi âm chưa khả dụng. Bạn vẫn có thể gõ câu để luyện nói.', false);
        setBusy(busy);
      } });
    recorder = createGermanRecorder({ transcribe: (body, signal) => api.misakiTranscribe(body, signal),
      autoStopSilenceMs: 2400,
      onLevel(level) {
        ui.record.style.setProperty('--mic-level', level.toFixed(2));
      },
      onTranscript(text, tip) {
        ui.input.value = text;
        grow();
        ui.input.focus({ preventScroll: true });
        speechNote(tip ? `${t('Gợi ý phát âm')}: ${tip}` : 'Xem lại bản chép, sửa nếu cần rồi bấm Gửi.');
      },
      onState(state) {
        recording = state !== 'idle';
        stage?.setAttention(state === 'recording' ? 'recording' : state === 'transcribing' ? 'thinking' : 'idle');
        setRecordButton(state);
        ui.record.setAttribute('aria-pressed', String(recording));
        if (state !== 'idle') speechNote(state === 'recording' ? 'Đang ghi âm tiếng Đức…' : state === 'permission' ? 'Đang chờ quyền dùng mic…' : 'Đang chép lời…');
        setBusy(busy);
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
        onScreen = false;
        syncStage();
      }
    });
    voiceVisibility.observe(ui.root, { attributeFilter: ['hidden'] });
    voiceVisibility.observe($('screen-custom'), { attributeFilter: ['hidden'] });
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) { stopAllVoice(); recorder.cancel(); }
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
  setBusy(busy);
  setMood(busy ? 'loading' : [...msgs].reverse().find((m) => m.role === 'misaki')?.mood);
  $('mk-title').focus({ preventScroll: true });
}
