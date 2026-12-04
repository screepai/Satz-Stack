// "Chat with Misaki" (docs/misaki-chat.md): the learner talks to the game's AI character, she answers in text and with
// her Live2D model (misaki-stage.js), and may propose ONE action as an Enter keycap under her bubble. An action never
// runs without a click. The validator decides, the AI explains. History lives in this module and in sessionStorage.
import * as api from './api.js';
import * as store from './storage.js';
import { TOPICS, TOPIC_NAMES } from './pieces.js';
import { el, toast, reducedMotion } from './ui.js';
import { keycap } from './keycap.js';
import { icon } from './icons.js';
import { titleBar, richText } from './editor.js';
import { misakiAvatar, misakiTitle } from './misaki.js';
import { showStrip, setMode, setStreak } from './strip.js';
import { openCustom } from './custom.js';
import { openPuzzle } from './puzzle-modal.js';
import { mountStage } from './misaki-stage.js';
import { createVoicePlayer, voiceSupported } from './misaki-voice.js';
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
const SAY = {
  vi: {
    offline: 'Mình đang mất kết nối một chút. Bạn gửi lại giúp mình nhé?',
    puzzleFail: 'Mình chưa viết được câu đố lúc này. Bạn thử lại sau nhé.',
    puzzleFast: 'Bạn nhờ mình hơi nhanh đó. Đợi một lát rồi nhờ mình lần nữa nhé.',
    puzzleNote: 'Câu đố của bạn đây. Vào giải thử nhé!',
    noMistakes: 'Mình chưa thấy câu nào bạn làm sai gần đây. Bạn chơi thêm một lượt rồi nhờ mình lại nhé.',
  },
  en: {
    offline: 'I lost the connection for a moment. Could you send that again?',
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
const savedLanguage = store.loadMisakiVoiceLanguage();
let voiceLanguage = VOICE_LANGUAGES.includes(savedLanguage) ? savedLanguage : lang();

export function initMisakiChat(n) {
  nav = { ...nav, ...n, run: { ...(n.run || {}) } };
}

// ---- actions: whitelisted shapes (docs/misaki-chat.md section 2); anything else is dropped ----------------------------
const isInt = (v) => Number.isInteger(v);
export function cleanAction(a) {
  if (!a || typeof a !== 'object') return null;
  switch (a.type) {
    case 'retry_puzzle': {
      const p = a.puzzle;
      return typeof p?.id === 'string' && TOPICS.includes(p.topic)
        && ['fill_blank', 'parsons', 'predict_output', 'find_bug'].includes(p.type)
        ? { type: a.type, puzzle: p, focus: a.focus } : null;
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
  const previous = attempts.findLast((entry) => entry.puzzle_id === puzzleId);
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
const head = (voiceButton) => el('div', { class: 'tutor-head' }, misakiAvatar({ cls: 'tutor-badge' }),
  el('span', { class: 'tutor-label', text: 'MISAKI' }), voiceButton);

function voiceKey({ voice, text, mood, animation }, screen = ui.root) {
  const ticketed = typeof voice?.ticket === 'string' && voice.expires * 1000 > Date.now();
  if (!voiceSupported || !ticketed) return null;
  const follow = createFollowAlong(text, voice.transcript);
  const idleLabel = t('Nghe Misaki');
  const activeLabel = t('Dừng giọng Misaki');
  const button = el('button', { class: 'mk-voice', type: 'button', disabled: isMuted() });
  const start = (buffer, elapsed) => { setMood(mood, animation); follow.start(buffer, elapsed); };
  const setState = (active) => {
    if (!active) follow.stop();
    const label = active ? activeLabel : idleLabel;
    button.setAttribute('aria-label', label);
    button.title = label;
    button.replaceChildren(icon(active ? 'volume-x' : 'volume', { size: 16 }));
  };
  setState(false);
  button.addEventListener('click', () => {
    playbackScreen = screen;
    voicePlayer.toggle(voice, setState, start, follow.align)
      .catch(() => toast(t('Giọng Misaki chưa sẵn sàng. Hãy thử lại.')));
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

function rowFor(m, voice = voiceKey(m)) {
  if (m.role === 'user') {
    const bubble = keycap({ topic: 'neutral', legend: '', legendClass: 'mk-me-text', cls: 'mk-bubble' });
    bubble.querySelector('.mk-me-text').textContent = m.text;
    return el('li', { class: 'mk-row mk-row-me' }, bubble);
  }
  return el('li', { class: 'mk-row mk-row-ai' },
    el('div', { class: 'tutor mk-msg' }, head(voice?.button),
      el('p', { class: 'tutor-body', lang: m.language, translate: m.language && 'no' },
        voice?.spans ?? richText(m.text))),
    m.action ? actionKey(m.action) : null);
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
    const c = keycap({ tag: 'button', topic: 'neutral', legend: text, legendClass: 'kb-label', variant: 'btn', cls: 'mk-chip' });
    c.type = 'button';
    c.addEventListener('click', () => action ? runAction(action, c) : send(t(text)));
    row.firstChild.append(c);
  }
  return row;
}

function typingRow(text) {
  return el('li', { class: 'mk-row mk-row-ai', dataset: { typing: '' } },
    el('div', { class: 'tutor mk-msg' }, head(),
      el('p', { class: 'tutor-body tutor-loading' }, text, el('span', { class: 'tutor-dots', 'aria-hidden': 'true' }, el('i'), el('i'), el('i')))));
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
  ui.record.disabled = on || !speechAvailable || !recordingSupported();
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

function setMood(m, animation = null) {
  stage?.setMood(m || 'neutral');
  stage?.setPerformance(animation);
}

// ---- chat --------------------------------------------------------------------------------------------------------
async function send(raw, puzzleRequest, checked = gameplayAttempt) {
  const text = String(raw || '').trim().slice(0, MAX_INPUT);
  if (!text || busy || recording) return;
  voicePlayer.stop();
  const requestVoice = true; // every server reply has speech, including while playback is muted
  // Use the send gesture to unlock audio, before the reply arrives.
  if (!isMuted()) prepareAudio();
  const previous = msgs.at(-1);
  append({ role: 'user', text });
  ui.input.value = '';
  grow();
  ui.input.focus({ preventScroll: true });
  setBusy(true);
  const wait = typing('Misaki đang nghĩ');
  setMood('loading');
  const language = lang();
  const offline = SAY[language].offline;
  let reply;
  try {
    const liveVoice = requestVoice;
    const rowsCompleted = Object.entries(store.loadRowsProgress())
      .filter(([, result]) => result?.stars >= 1)
      .map(([id]) => id);
    const context = { level: nav.level(), weak_topics: store.weakTopics(TOPICS, 4), rows_completed: rowsCompleted,
      recent_mistakes: store.recentMistakePuzzleIds(1).length > 0 }; // Misaki only offers "practise my mistakes" when there are some
    Object.assign(context, memory.context(msgs, store.loadGrammar()));
    const profile = loadProfile();
    if (profile) context.profile = profile;
    const activity = learning?.context();
    if (activity) context.activity = activity;
    else {
      if (checked) Object.assign(context, checked);
      else if (review?.attempts.length) context.puzzle_review = { set_id: review.set_id, attempts: review.attempts };
      if (puzzleRequest) context.puzzle_request = puzzleRequest;
      if (previous?.role === 'misaki' && previous.action && !['review', 'retry_puzzle'].includes(previous.action.type)) {
        context.previous_action = previous.action;
      }
    }
    reply = await api.misakiChat({
      messages: payload(), context,
      voice: liveVoice, voice_language: liveVoice ? voiceLanguage : undefined, defer_voice_translation: liveVoice,
    });
  } catch {
    reply = { text: offline, mood: 'worried', action: null, local: true };
  }
  if (reply?.source !== 'safety' && !reply?.local) memory.remember(text);
  const text2 = typeof reply?.text === 'string' && reply.text.trim() ? reply.text.trim().slice(0, 700) : offline;
  const message = { role: 'misaki', text: text2, mood: reply?.mood, action: cleanAction(reply?.action),
    voice: reply?.voice, animation: reply?.animation ? cleanPerformance(reply.animation) : null,
    language, local: !!reply?.local || text2 === offline };
  const voice = voiceKey(message);
  wait.remove();
  append(message, rowFor(message, voice));
  learning?.onReply(reply);
  setMood(reply?.mood, message.animation);
  setBusy(false);
  if (voice && canPlayVoice(ui.root)) void playVoice(voice);
}

async function runAction(a, key) {
  if (busy) return;
  voicePlayer.stop();
  if (a.type === 'make_puzzle') return makePuzzle(a, key);
  if (['retry_puzzle', 'practice_grammar', 'practice_review'].includes(a.type)) return practiceOne(a, key);
  if (a.type === 'open_grammar_card') return openGrammarCard(a.key, { opener: key }); // focus returns to her action key
  try {
    if (a.type === 'rows') {
      const referral = await nav.lockedLevelReferral(a.level_id);
      if (busy || ui.root.hidden) return;
      if (referral) {
        append({ role: 'misaki', ...referralReply(referral), language: lang() });
        setMood('happy');
        return;
      }
    }
    await nav.run[a.type]?.(a);
  } catch (e) {
    toast(e.message);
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
        } else {
          if (puzzle.grammar) store.recordGrammar(puzzle.grammar, result.correct);
          if (!result.correct) Reviews.noteGrammarMiss(result.review_focus, { puzzle_id: puzzle.id });
        }
        syncChanged();
      } });
    if (response && action.type === 'retry_puzzle') {
      const text = [response.message, response.explanation].filter(Boolean).join(' ');
      const mood = response.correct ? 'happy' : 'thinking';
      append({ role: 'misaki', text: text.slice(0, 600), language: lang(), mood, local: true });
      setMood(mood);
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
  const record = el('button', { type: 'button', class: 'btn mk-record', text: 'Ghi âm', 'aria-label': 'Ghi âm tiếng Đức',
    'aria-pressed': 'false', 'aria-describedby': 'mk-speech-status' });
  record.addEventListener('click', () => { voicePlayer.stop(); recorder?.toggle(); });
  const speechStatus = el('p', { id: 'mk-speech-status', class: 'tutor-foot mk-privacy', role: 'status',
    text: 'Ghi âm tối đa 15 giây. Âm thanh được gửi cho AI để chép lời; xem lại trước khi gửi tin nhắn.' });
  // chat text goes to an outside AI provider; learners may be minors
  const privacy = el('p', { id: 'mk-privacy', class: 'tutor-foot mk-privacy',
    text: 'Đừng nhập thông tin cá nhân (tên thật, số điện thoại, địa chỉ).' });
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
    remember.checked = false;
    // Also clear the active conversation so forgotten messages cannot return as recent context.
    newChat();
  });
  const memoryControls = el('div', { class: 'mk-memory tutor-foot' },
    el('label', {}, remember, 'Nhớ tin nhắn trên thiết bị này'), forget,
    el('span', { text: 'Tin nhắn liên quan được gửi cho AI khi trò chuyện.' }));
  const form = el('form', { class: 'mk-composer', novalidate: true }, input, record, send_, privacy, speechStatus);
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    send(input.value);
  });
  input.addEventListener('input', grow);
  input.addEventListener('keydown', (e) => {
    // Enter sends, Shift+Enter is a new line (not while an input method is composing)
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      form.requestSubmit();
    }
  });

  const bar = titleBar({ label: 'Misaki', meta: '' });
  bar.querySelector('.ed-tab').style.setProperty('--accent', 'var(--mustard)');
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
  const voiceControl = el('div', { class: 'mk-voice-language', hidden: !voiceSupported }, language);
  const fresh = el('button', { class: 'btn mk-new', type: 'button', text: 'Cuộc trò chuyện mới' });
  fresh.addEventListener('click', newChat);
  // hide / show Misaki's stage panel: a small keycap icon button, pressed while she is hidden
  const toggle = keycap({ tag: 'button', topic: 'neutral', legend: '', legendClass: 'mk-toggle-in', cls: 'mk-toggle' });
  toggle.type = 'button';
  toggle.setAttribute('aria-controls', 'mk-stage');
  toggle.querySelector('.mk-toggle-in').append(icon('panel-left', { size: 16 }), el('span', { class: 'mk-toggle-t' }));
  toggle.addEventListener('click', () => setSolo(!soloed));
  bar.querySelector('.ed-meta').replaceWith(el('div', { class: 'mk-bar-r' }, voiceControl, fresh, toggle));

  const log = el('ol', { class: 'mk-log', role: 'log', 'aria-live': 'polite', 'aria-relevant': 'additions', 'aria-label': 'Cuộc trò chuyện với Misaki' });
  const credits = el('p', { class: 'tutor-foot mk-foot-ai' }, 'Tài liệu tham khảo: ',
    el('a', { href: 'https://coerll.utexas.edu/gg/', target: '_blank', rel: 'noopener noreferrer', text: 'Grimm Grammar' }),
    ' — Zsuzsanna Abrams / UT Austin (',
    el('a', { href: 'https://creativecommons.org/licenses/by/4.0/', target: '_blank', rel: 'noopener noreferrer', text: 'CC BY 4.0' }),
    '). ', 'Ghi chú đã được rút gọn, dịch và thêm ví dụ.');
  const activities = el('div', { class: 'mk-learning' });
  const learningChoices = el('div', { class: 'mk-learning-bar' });
  const scroller = el('div', { class: 'mk-scroll' }, activities, log,
    el('p', { class: 'tutor-foot mk-foot-ai', text: DISCLAIMER }), credits, memoryControls);
  const win = el('div', { class: 'editor mk-win' }, bar, learningChoices, scroller, form);
  $('mk-chat').replaceChildren(win);
  return { root: $('screen-misaki'), log, scroller, input, send: send_, toggle, language, remember, forget,
    activities, learningChoices, record, speechStatus };
}

// ---- hide / show the stage ----------------------------------------------------------------------------------------
/** The WebGL loop only runs while the stage is on screen: the screen is open and the panel is not hidden. */
function syncStage() {
  if (!stage) return;
  if (onScreen && !soloed) stage.resume();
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
  ui.toggle.querySelector('.mk-toggle-t').textContent = label;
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
    learning = mountLearning({ host: ui.activities, controlsHost: ui.learningChoices,
      startFresh() { newChat(); ui.log.querySelector('[data-chips]')?.remove(); }, append, practice: practiceOne,
      onAvailability(available) {
        speechAvailable = available;
        if (!available || !recordingSupported()) ui.speechStatus.textContent = t('Ghi âm chưa khả dụng. Bạn vẫn có thể gõ câu để luyện nói.');
        setBusy(busy);
      } });
    recorder = createGermanRecorder({ transcribe: (body, signal) => api.misakiTranscribe(body, signal),
      onTranscript(text) {
        ui.input.value = text;
        grow();
        ui.input.focus({ preventScroll: true });
        ui.speechStatus.textContent = t('Xem lại bản chép, sửa nếu cần rồi bấm Gửi.');
      },
      onState(state) {
        recording = state !== 'idle';
        ui.record.textContent = t(state === 'recording' ? 'Dừng' : state === 'idle' ? 'Ghi âm' : 'Hủy');
        ui.record.setAttribute('aria-label', t(state === 'recording' ? 'Dừng ghi âm' : state === 'idle' ? 'Ghi âm tiếng Đức' : 'Hủy ghi âm'));
        ui.record.setAttribute('aria-pressed', String(recording));
        if (state !== 'idle') ui.speechStatus.textContent = t(state === 'recording' ? 'Đang ghi âm tiếng Đức…' : state === 'permission' ? 'Đang chờ quyền dùng mic…' : 'Đang chép lời…');
        setBusy(busy);
      },
      onError(code) {
        ui.speechStatus.textContent = t(code === 'permission' ? 'Chưa được phép dùng mic. Bạn có thể gõ câu thay thế.'
          : code === 'size' ? 'Đoạn ghi âm quá lớn. Hãy thử một câu ngắn hơn.'
          : code === 'empty' ? 'Chưa nghe rõ câu tiếng Đức. Thử lại hoặc gõ câu nhé.'
          : 'Không chép được lời nói. Bạn có thể thử lại hoặc gõ câu.');
      } });
    learning.load();
    $('mk-plate').replaceChildren(keycap({ topic: 'conditions', legend: 'MISAKI', legendClass: 'kb-label', cls: 'mk-plate-key' }));
    stage = mountStage($('mk-view'), { isPhone: () => !matchMedia('(min-width: 900px)').matches, bodySwitch: $('mk-body') });
    // no WebGL frames while the screen is hidden
    new IntersectionObserver(([e]) => {
      onScreen = e.isIntersecting || !ui.root.hidden;
      syncStage();
    }).observe($('mk-panel'));
    const voiceVisibility = new MutationObserver(() => {
      if (playbackScreen?.hidden) voicePlayer.stop();
      if (ui.root.hidden) recorder.cancel();
    });
    voiceVisibility.observe(ui.root, { attributeFilter: ['hidden'] });
    voiceVisibility.observe($('screen-custom'), { attributeFilter: ['hidden'] });
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) { voicePlayer.stop(); recorder.cancel(); }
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
