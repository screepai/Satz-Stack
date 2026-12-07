// Graded A1-A2 German Hören & Lesen Stories screen (backend/app/stories.py).
// Supports blind-listen Hören mode, sequential audio playback, tap-to-lookup German words,
// 1-tap Anki Word Vault saving, deterministic comprehension checks, and Misaki discussion handoff.
import * as api from './api.js';
import { el, toast } from './ui.js';
import { icon } from './icons.js';
import { keycap } from './keycap.js';
import { genderKey } from './gender.js';
import { lang, t } from './i18n.js';
import { showStrip, setMode, setStreak } from './strip.js';
import { isMuted, onMuteChange } from './sound.js';
import { createVoicePlayer, voiceSupported } from './misaki-voice.js';
import { vaultToggleButton } from './misaki-cards.js';
import * as vault from './misaki-vault.js';
import * as diary from './misaki-diary.js';
import { openGrammarCard } from './grammar-card.js';
import { changed as syncChanged } from './sync-ui.js';
import { loadStoryProgress, recordStoryResult } from './stories-store.js';
import { markDailyStep } from './daily-path.js';

const $ = (id) => document.getElementById(id);

const LEVEL_FILTERS = ['all', 'A1', 'A2'];
const KIND_LABELS = { dialogue: 'Hội thoại', story: 'Truyện ngắn' };
const SKILL_LABELS = { listen: 'Nghe hiểu', read: 'Đọc hiểu' };

let nav = { show: () => {}, home: () => {}, openMisaki: () => {} };
let ui = null;
let catalog = null;
let catalogLang = null;
let levelFilter = 'all';
let activeStory = null;
let activeLang = null;
let studyMode = 'listen'; // 'listen' (blind first) | 'read'
let showGerman = false;
let showTranslation = false;
let slowMode = false;
let pickedAnswers = {};
let checkResult = null;
let evidenceLine = null;
let playingLine = -1;
let playingAll = false;
let heardLines = new Set(); // lines played at least once in this story (Hören progress)
let view = 'list'; // phone only: the story list or the open story
let playGen = 0;
let loadGen = 0;
let checkingQuiz = false;
let catalogPromise = null;
let activeHtmlAudio = null;
let lexiconMap = null;
let lexiconPromise = null;
const lineAudioCache = new Map();

const voicePlayer = createVoicePlayer(() => {});

onMuteChange((muted) => {
  if (muted) stopAudio();
  syncAudioButtons();
});

let activeHtmlAudioCancel = null;
let quizGen = 0;

function stopAudio() {
  playGen++;
  playingAll = false;
  playingLine = -1;
  voicePlayer.stop();
  if (activeHtmlAudioCancel) {
    const cancel = activeHtmlAudioCancel;
    activeHtmlAudioCancel = null;
    cancel();
  }
  if (activeHtmlAudio) {
    try { activeHtmlAudio.pause(); } catch {}
    activeHtmlAudio = null;
  }
  try { globalThis.speechSynthesis?.cancel(); } catch {}
  paintPlaybackState();
}

function syncAudioButtons() {
  if (!ui?.root) return;
  const muted = isMuted();
  ui.root.querySelectorAll('.st-play-btn, .st-line-audio, .st-dot').forEach((btn) => {
    btn.disabled = muted;
  });
}

function paintPlaybackState() {
  if (!ui?.reader) return;
  ui.reader.querySelectorAll('.st-line').forEach((row) => {
    const idx = Number(row.dataset.line);
    row.classList.toggle('is-playing', idx === playingLine);
    row.classList.toggle('is-evidence', idx === evidenceLine);
  });
  ui.reader.querySelectorAll('.st-dot').forEach((dot) => {
    const idx = Number(dot.dataset.line);
    dot.classList.toggle('is-playing', idx === playingLine);
    dot.classList.toggle('is-heard', heardLines.has(idx));
  });
  const now = ui.reader.querySelector('.st-now');
  if (now && activeStory) now.textContent = playerCaption();
  const playBtn = ui.reader.querySelector('.st-play-all');
  if (playBtn) {
    const lbl = playBtn.querySelector('.kb-label') || playBtn;
    lbl.textContent = playingAll ? t('Dừng phát') : t('Nghe toàn bài');
    playBtn.setAttribute('aria-pressed', String(playingAll));
  }
}

/** Play a signed Misaki voice ticket and wait until playback actually finishes (not just stream/enqueue). */
function playVoiceUntilEnded(voice, gen) {
  return new Promise((resolve, reject) => {
    let settled = false;
    const done = (ok) => {
      if (settled) return;
      settled = true;
      resolve(ok && gen === playGen);
    };
    let started = false;
    voicePlayer.play(
      voice,
      (active) => {
        if (active) started = true;
        else if (started) done(true);
      },
      () => {},
      () => {},
    ).then(() => {
      if (!started) done(false);
    }, (err) => {
      if (!settled) {
        settled = true;
        reject(err);
      }
    });
  });
}

function speakWebFallback(text, rate, gen) {
  return new Promise((resolve) => {
    const synth = globalThis.speechSynthesis;
    if (!synth || typeof SpeechSynthesisUtterance === 'undefined') {
      resolve(false);
      return;
    }
    try {
      synth.cancel();
      const utt = new SpeechSynthesisUtterance(text);
      utt.lang = 'de-DE';
      utt.rate = rate;
      utt.onend = () => resolve(gen === playGen);
      utt.onerror = () => resolve(false);
      synth.speak(utt);
    } catch {
      resolve(false);
    }
  });
}

function playHtmlAudioUrl(url, rate, gen) {
  return new Promise((resolve) => {
    const audio = new Audio(url);
    audio.playbackRate = rate;
    activeHtmlAudio = audio;
    let done = false;
    const finish = (ok) => {
      if (done) return;
      done = true;
      if (activeHtmlAudio === audio) activeHtmlAudio = null;
      if (activeHtmlAudioCancel === cancel) activeHtmlAudioCancel = null;
      resolve(ok && gen === playGen);
    };
    const cancel = () => {
      try { audio.pause(); } catch {}
      finish(false);
    };
    activeHtmlAudioCancel = cancel;
    audio.onended = () => finish(true);
    audio.onerror = () => finish(false);
    audio.play().catch(() => finish(false));
  });
}

async function fetchLineAudio(storyId, idx) {
  const key = `${storyId}:${idx}`;
  const cached = lineAudioCache.get(key);
  if (cached && (!cached.voice || Number(cached.voice.expires) * 1000 > Date.now() + 5000)) {
    return cached;
  }
  const data = await api.storyLineAudio(storyId, idx);
  lineAudioCache.set(key, data);
  return data;
}

async function playSingleLine(storyId, idx, text, gen) {
  if (isMuted() || gen !== playGen) return false;
  playingLine = idx;
  heardLines.add(idx);
  paintPlaybackState();
  const rate = slowMode ? 0.8 : 1.0;
  try {
    const data = await fetchLineAudio(storyId, idx);
    if (gen !== playGen) return false;
    // Prefer Piper WAV when slow mode is enabled so playbackRate 0.8x applies cleanly; otherwise prefer signed Misaki PCM.
    if (slowMode && data?.speech_audio) {
      const ok = await playHtmlAudioUrl(data.speech_audio, rate, gen);
      if (ok || gen !== playGen) return ok;
    }
    if (!slowMode && data?.voice && voiceSupported) {
      const ok = await playVoiceUntilEnded(data.voice, gen);
      if (ok || gen !== playGen) return ok;
    }
    if (data?.speech_audio) {
      const ok = await playHtmlAudioUrl(data.speech_audio, rate, gen);
      if (ok || gen !== playGen) return ok;
    }
    if (data?.voice && voiceSupported) {
      return await playVoiceUntilEnded(data.voice, gen);
    }
  } catch {
    /* fall through to browser speechSynthesis */
  }
  if (gen !== playGen) return false;
  return speakWebFallback(text, rate, gen);
}

async function togglePlayAll() {
  if (!activeStory) return;
  if (playingAll) {
    stopAudio();
    return;
  }
  if (isMuted()) return;
  stopAudio();
  const gen = ++playGen;
  playingAll = true;
  paintPlaybackState();
  for (const line of activeStory.lines) {
    if (gen !== playGen) break;
    await playSingleLine(activeStory.id, line.index, line.de, gen);
  }
  if (gen === playGen) {
    playingAll = false;
    playingLine = -1;
    paintPlaybackState();
  }
}

async function playOneLine(idx) {
  if (!activeStory || isMuted()) return;
  const line = activeStory.lines[idx];
  if (!line) return;
  stopAudio();
  const gen = ++playGen;
  await playSingleLine(activeStory.id, idx, line.de, gen);
  if (gen === playGen) {
    playingLine = -1;
    paintPlaybackState();
  }
}

// ---- Tap-to-lookup dictionary index (reuses the cached 1,296-entry lexicon catalog) ---------------------------------

function normToken(word) {
  return String(word || '').replace(/^[^\p{L}]+|[^\p{L}]+$/gu, '').toLowerCase().replace(/ß/g, 'ss');
}

async function ensureLexiconIndex() {
  if (lexiconMap) return lexiconMap;
  if (!lexiconPromise) {
    lexiconPromise = api.lexiconCatalog().then((cat) => {
      const map = new Map();
      for (const item of cat.items || []) {
        const keys = [item.word, ...(item.forms || [])];
        for (const k of keys) {
          const nk = normToken(k);
          if (nk && !map.has(nk)) map.set(nk, item);
        }
      }
      lexiconMap = map;
      return map;
    }).catch(() => {
      lexiconPromise = null;
      return null;
    });
  }
  return lexiconPromise;
}

function renderInteractiveGerman(text, onTapWord) {
  const frag = document.createDocumentFragment();
  const parts = String(text || '').split(/(\s+)/);
  for (const part of parts) {
    if (!part || /^\s+$/.test(part)) {
      frag.append(part);
      continue;
    }
    const clean = normToken(part);
    if (clean.length < 2) {
      frag.append(part);
      continue;
    }
    const btn = el('button', { type: 'button', class: 'st-word', lang: 'de', translate: 'no', text: part });
    btn.addEventListener('click', () => void onTapWord(part));
    frag.append(btn);
  }
  return frag;
}

async function showWordLookup(rawWord) {
  const storyAtTap = activeStory?.id;
  const host = ui?.reader?.querySelector('.st-lookup');
  if (!host || !storyAtTap) return;
  const nk = normToken(rawWord);
  if (!nk) return;
  const map = await ensureLexiconIndex();
  if (activeStory?.id !== storyAtTap || !host.isConnected) return;
  const item = map?.get(nk);
  if (!item) {
    host.hidden = false;
    host.replaceChildren(
      el('span', { class: 'st-lookup-miss', text: `${rawWord.replace(/[.,!?;:«»"()]/g, '')}: ${t('Chưa có trong từ điển A1–A2.')}` }),
      el('button', { type: 'button', class: 'mk-vault-del', 'aria-label': t('Đóng'), text: '×', onclick: () => { host.hidden = true; } }),
    );
    return;
  }
  const g = item.kind === 'noun' ? genderKey(item.gender) : null;
  const gloss = vault.glossOf(item, lang());
  const extra = item.kind === 'noun' && item.plural ? `Pl. die ${item.plural}`
    : item.kind === 'verb' && item.perfekt ? `Perfekt: ${item.perfekt}`
    : item.kind === 'preposition' && item.case ? item.case.toUpperCase()
    : '';
  host.hidden = false;
  host.replaceChildren(
    el('span', { class: `mk-wc-badge${g ? ` g-${g}` : ''}`, text: item.article || item.kind }),
    el('strong', { lang: 'de', translate: 'no', text: item.word }),
    gloss ? el('span', { class: 'st-lookup-gloss', text: gloss }) : null,
    extra ? el('span', { class: 'mk-wc-chip', lang: 'de', translate: 'no', text: extra }) : null,
    vaultToggleButton(item, { saveLabel: 'Lưu vào Sổ từ', savedLabel: 'Đã lưu' }),
    el('button', { type: 'button', class: 'mk-vault-del', 'aria-label': t('Đóng'), text: '×', onclick: () => { host.hidden = true; } }),
  );
  const saveBtn = host.querySelector('.mk-wc-save');
  if (saveBtn) {
    saveBtn.dataset.vaultKey = vault.vaultKey(item);
    saveBtn.dataset.saveLabel = 'Lưu vào Sổ từ';
    saveBtn.dataset.savedLabel = 'Đã lưu';
  }
}

function syncVaultButtons() {
  if (!ui?.reader) return;
  ui.reader.querySelectorAll('.mk-wc-save[data-vault-key]').forEach((btn) => {
    const saved = vault.hasWord({ id: btn.dataset.vaultKey });
    btn.textContent = t(saved ? (btn.dataset.savedLabel || 'Đã lưu') : (btn.dataset.saveLabel || 'Lưu'));
    btn.setAttribute('aria-pressed', saved ? 'true' : 'false');
    btn.classList.toggle('is-saved', saved);
  });
}

/** Under the player: which line is playing, or how many of them you have heard so far. */
function playerCaption() {
  const total = activeStory?.lines?.length || 0;
  return playingLine >= 0
    ? t(`Đang phát câu ${playingLine + 1}/${total}`)
    : t(`Đã nghe ${heardLines.size}/${total} câu`);
}

/** Phone layout shows the list or the open story, never both stacked (CSS ignores this on wide screens). */
function setView(next) {
  view = next;
  if (!ui?.body) return;
  ui.body.dataset.view = next;
  if (!window.matchMedia('(max-width: 879px)').matches) return;
  if (next === 'reader') {
    ui.body.scrollIntoView({ block: 'start' });
  } else {
    stopAudio();
    ui.list.querySelector('.st-card.is-selected')?.scrollIntoView({ block: 'center' });
  }
}

// ---- Rendering ------------------------------------------------------------------------------------------------------

function renderCatalog() {
  if (!ui?.list) return;
  const progress = loadStoryProgress().items;
  const items = (catalog?.items || []).filter((s) => levelFilter === 'all' || s.level === levelFilter);
  const passedCount = (catalog?.items || []).filter((s) => progress[s.id]?.passed).length;
  ui.count.textContent = `${passedCount}/${catalog?.total || 0} ${t('bài đã hoàn thành')}`;

  if (!items.length) {
    ui.list.replaceChildren(el('p', { class: 'st-empty', text: 'Chưa có bài đọc/nghe nào cho trình độ này.' }));
    return;
  }

  const cards = items.map((item) => {
    const p = progress[item.id];
    const done = Boolean(p?.passed);
    const tried = Boolean(p) && !done;
    const btn = el('button', {
      type: 'button',
      class: `st-card${activeStory?.id === item.id ? ' is-selected' : ''}${done ? ' is-done' : ''}${tried ? ' is-tried' : ''}`,
      dataset: { story: item.id },
    },
      el('div', { class: 'st-card-top' },
        el('span', { class: `st-lvl is-${item.level.toLowerCase()}`, text: item.level }),
        el('strong', { class: 'st-card-de', lang: 'de', translate: 'no', text: item.title_de }),
        p ? el('span', {
          class: `st-score${done ? ' is-pass' : ' is-retry'}`,
          title: t(done ? 'Điểm cao nhất' : 'Chưa đạt, thử lại nhé'),
          text: `${done ? '✓ ' : ''}${p.bestScore}/${p.total}`,
        }) : null,
      ),
      el('span', { class: 'st-card-sub' },
        el('span', { class: 'st-card-title', text: item.title }),
        el('span', { class: 'st-kind', text: t(KIND_LABELS[item.kind] || 'Truyện ngắn') }),
        el('span', { class: 'st-min', text: `~${item.estimated_min} ${t('phút')}` }),
      ),
      el('span', { class: 'st-card-sum', text: item.summary }),
    );
    btn.addEventListener('click', () => {
      setView('reader');
      if (activeStory?.id !== item.id) void loadAndOpenStory(item.id);
    });
    return btn;
  });

  ui.list.replaceChildren(...cards);
}

async function submitQuiz(btn) {
  if (!activeStory || checkingQuiz || checkResult) return;
  const storyId = activeStory.id;
  const answeredCount = Object.keys(pickedAnswers).length;
  if (answeredCount < activeStory.questions.length) {
    toast(t('Hãy chọn đáp án cho tất cả câu hỏi trước khi kiểm tra nhé.'));
    return;
  }
  const myQuiz = ++quizGen;
  checkingQuiz = true;
  if (btn) btn.disabled = true;
  renderReader();
  try {
    const res = await api.checkStory(storyId, pickedAnswers);
    if (myQuiz !== quizGen || activeStory?.id !== storyId) return;
    checkResult = res;
    recordStoryResult(storyId, { score: res.score, total: res.total, passed: res.passed });
    markDailyStep('story');
    diary.recordDiaryEntry({
      mode: 'chat',
      grammar: res.grammar_focus?.[0] || null,
      passed: res.score,
      total: res.total,
      note: `story:${storyId}`,
    });
    syncChanged();
    // Reveal transcript automatically after checking so learners can inspect the highlighted evidence lines.
    showGerman = true;
    checkingQuiz = false;
    renderCatalog();
    renderReader();
  } catch (err) {
    if (myQuiz !== quizGen) return;
    checkingQuiz = false;
    renderReader();
    toast(err?.message || t('Không kiểm tra được đáp án lúc này.'));
  } finally {
    if (myQuiz === quizGen) checkingQuiz = false;
  }
}

function renderReader() {
  if (!ui?.reader) return;
  if (!activeStory) {
    ui.reader.replaceChildren(el('p', {
      class: 'st-empty',
      text: 'Chọn một bài Hören / Lesen bên trái để bắt đầu luyện nghe hiểu và đọc hiểu theo trình độ A1–A2.',
    }));
    return;
  }

  const s = activeStory;
  const modeListen = el('button', {
    type: 'button', class: 'lx-chip', 'aria-pressed': String(studyMode === 'listen'),
    text: 'Nghe trước (Hören)',
    onclick: () => { studyMode = 'listen'; showGerman = false; showTranslation = false; renderReader(); },
  });
  const modeRead = el('button', {
    type: 'button', class: 'lx-chip', 'aria-pressed': String(studyMode === 'read'),
    text: 'Đọc kèm tra từ (Lesen)',
    onclick: () => { studyMode = 'read'; showGerman = true; renderReader(); },
  });

  const backBtn = el('button', {
    type: 'button', class: 'btn st-back', text: '← Tất cả bài nghe & đọc',
    onclick: () => setView('list'),
  });

  const playAllBtn = keycap({
    tag: 'button', topic: 'neutral',
    legend: playingAll ? t('Dừng phát') : t('Nghe toàn bài'),
    legendClass: 'kb-label', variant: 'btn', enter: true, cls: 'st-play-btn st-play-all',
  });
  playAllBtn.type = 'button';
  playAllBtn.disabled = isMuted();
  playAllBtn.addEventListener('click', () => void togglePlayAll());

  const slowBtn = el('button', {
    type: 'button', class: 'lx-chip', 'aria-pressed': String(slowMode), text: 'Chậm 0.8×',
    onclick: () => { slowMode = !slowMode; renderReader(); },
  });
  const toggleDeBtn = el('button', {
    type: 'button', class: 'lx-chip', 'aria-pressed': String(showGerman), text: showGerman ? 'Ẩn lời Đức' : 'Hiện lời Đức',
    onclick: () => { showGerman = !showGerman; renderReader(); },
  });
  const toggleTrBtn = el('button', {
    type: 'button', class: 'lx-chip', 'aria-pressed': String(showTranslation), text: showTranslation ? 'Ẩn bản dịch' : 'Hiện bản dịch',
    onclick: () => { showTranslation = !showTranslation; renderReader(); },
  });

  const grammarChips = (s.grammar_focus || []).map((key) => {
    const b = el('button', { type: 'button', class: 'st-gram-chip', text: key.replace(/_/g, ' ') });
    b.addEventListener('click', () => openGrammarCard(key, { opener: b }));
    return b;
  });

  const dots = el('div', { class: 'st-dots', role: 'group', 'aria-label': t('Chọn câu để nghe') }, ...s.lines.map((line) => {
    const dot = el('button', {
      type: 'button',
      class: `st-dot${line.index === playingLine ? ' is-playing' : ''}${heardLines.has(line.index) ? ' is-heard' : ''}`,
      dataset: { line: String(line.index) },
      'aria-label': `${t('Nghe câu')} ${line.index + 1}`,
      disabled: isMuted(),
    });
    dot.addEventListener('click', () => void playOneLine(line.index));
    return dot;
  }));
  const player = el('div', { class: 'st-player' },
    playAllBtn,
    el('div', { class: 'st-player-track' },
      el('p', { class: 'st-now', 'aria-live': 'polite', text: playerCaption() }),
      dots,
    ),
  );

  const header = el('div', { class: 'st-r-head' },
    backBtn,
    el('div', { class: 'st-r-meta' },
      el('span', { class: `st-lvl is-${s.level.toLowerCase()}`, text: s.level }),
      el('span', { class: 'st-kind', text: t(KIND_LABELS[s.kind] || 'Truyện ngắn') }),
      ...grammarChips,
    ),
    el('h3', { class: 'st-r-de', lang: 'de', translate: 'no', text: s.title_de }),
    el('p', { class: 'st-r-sub', text: `${s.title} — ${s.summary}` }),
    el('div', { class: 'st-mode-bar', role: 'group', 'aria-label': t('Chế độ luyện nghe hoặc đọc') }, modeListen, modeRead),
    player,
    el('div', { class: 'st-player-bar' }, slowBtn, toggleDeBtn, toggleTrBtn),
  );

  const lookupBar = el('div', { class: 'st-lookup', hidden: true, role: 'status', 'aria-live': 'polite' });

  // Blind Hören shows only the player; the per-line rows appear once German or the translation is on.
  const linesEl = !showGerman && !showTranslation ? null : el('div', { class: 'st-lines' }, ...s.lines.map((line) => {
    const audioBtn = el('button', {
      type: 'button', class: 'btn st-line-audio', disabled: isMuted(),
      'aria-label': `${t('Nghe câu')} ${line.index + 1}`,
    }, icon('volume', { size: 15 }));
    audioBtn.addEventListener('click', () => void playOneLine(line.index));

    const content = showGerman
      ? el('p', { class: 'st-line-de' }, renderInteractiveGerman(line.de, showWordLookup))
      : el('p', { class: 'st-line-masked', text: `${t('Câu')} ${line.index + 1} · ${t('Bấm loa để nghe (ẩn lời Đức)')}` });

    return el('div', {
      class: `st-line${line.index === playingLine ? ' is-playing' : ''}${line.index === evidenceLine ? ' is-evidence' : ''}`,
      dataset: { line: String(line.index) },
    },
      audioBtn,
      el('div', { class: 'st-line-body' },
        s.kind === 'dialogue' ? el('span', { class: 'st-speaker', lang: 'de', translate: 'no', text: line.speaker }) : null,
        content,
        showTranslation ? el('p', { class: 'st-line-tr', text: line.translation }) : null,
      ),
    );
  }));

  const tapHint = showGerman
    ? el('p', { class: 'mk-note', text: 'Mẹo: Bấm trực tiếp vào bất kỳ từ tiếng Đức nào để tra nghĩa và lưu vào Sổ từ Anki.' })
    : el('p', { class: 'mk-note', text: 'Chế độ Nghe trước (Goethe Hören): nghe hết đoạn hội thoại rồi trả lời câu hỏi bên dưới.' });

  // Key story vocabulary cards with 1-tap Save to Anki
  let vocabSection = null;
  if (Array.isArray(s.vocab_cards) && s.vocab_cards.length) {
    vocabSection = el('div', { class: 'st-vocab' },
      el('h4', { class: 'st-sec-h', text: 'Từ vựng trọng tâm trong bài' }),
      el('div', { class: 'st-vocab-grid' }, ...s.vocab_cards.map((card) => {
        const g = card.kind === 'noun' ? genderKey(card.gender) : null;
        const saveBtn = vaultToggleButton(card, { saveLabel: 'Lưu', savedLabel: 'Đã lưu' });
        saveBtn.dataset.vaultKey = vault.vaultKey(card);
        saveBtn.dataset.saveLabel = 'Lưu';
        saveBtn.dataset.savedLabel = 'Đã lưu';
        return el('div', { class: `st-vocab-item${g ? ` is-${g}` : ''}` },
          el('span', { class: `mk-wc-badge${g ? ` g-${g}` : ''}`, text: card.article || card.kind }),
          el('strong', { lang: 'de', translate: 'no', text: card.word }),
          el('span', { class: 'st-vocab-gloss', text: vault.glossOf(card, lang()) }),
          saveBtn,
        );
      })),
    );
  }

  // Deterministic Comprehension Quiz
  const resByQ = new Map((checkResult?.results || []).map((r) => [r.id, r]));
  const quizItems = s.questions.map((q, qi) => {
    const qRes = resByQ.get(q.id);
    const opts = el('div', { class: 'st-q-opts', role: 'radiogroup', 'aria-label': q.prompt }, ...q.options.map((opt) => {
      const picked = pickedAnswers[q.id] === opt.id;
      const cls = ['st-opt'];
      if (picked) cls.push('is-picked');
      if (qRes) {
        if (opt.id === qRes.correct) cls.push('is-right');
        else if (picked && !qRes.ok) cls.push('is-wrong');
      }
      const btn = el('button', {
        type: 'button',
        class: cls.join(' '),
        'aria-pressed': String(picked),
        disabled: Boolean(checkResult || checkingQuiz),
        text: `${opt.id.toUpperCase()}. ${opt.text}`,
      });
      btn.addEventListener('click', () => {
        if (checkResult || checkingQuiz) return;
        pickedAnswers[q.id] = opt.id;
        renderReader();
      });
      return btn;
    }));

    const expEl = qRes
      ? el('div', { class: `st-q-exp ${qRes.ok ? 'is-ok' : 'is-bad'}` },
          el('span', { text: `${qRes.ok ? '✓' : '✕'} ${qRes.explanation}` }),
          el('button', {
            type: 'button', class: 'btn st-ev-btn', text: `${t('Xem câu')} ${qRes.evidence_line + 1}`,
            onclick: () => {
              showGerman = true;
              evidenceLine = qRes.evidence_line;
              renderReader();
              ui.reader.querySelector(`.st-line[data-line="${qRes.evidence_line}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
            },
          }),
        )
      : null;

    return el('div', { class: 'st-q' },
      el('div', { class: 'st-q-head' },
        el('span', { class: 'st-q-tag', text: `${t(`Câu hỏi ${qi + 1}`)} · ${t(SKILL_LABELS[q.skill] || 'Đọc hiểu')}` }),
        el('p', { class: 'st-q-prompt', text: q.prompt }),
      ),
      opts,
      expEl,
    );
  });

  const quizActions = [];
  if (!checkResult) {
    const checkBtn = keycap({ tag: 'button', topic: 'neutral', legend: 'Kiểm tra đáp án', legendClass: 'kb-label', variant: 'btn', enter: true });
    checkBtn.type = 'button';
    checkBtn.disabled = checkingQuiz;
    checkBtn.addEventListener('click', () => void submitQuiz(checkBtn));
    quizActions.push(checkBtn);
  } else {
    const summary = el('p', {
      class: `st-score-banner ${checkResult.passed ? 'is-pass' : 'is-retry'}`,
      text: `${t('Kết quả')}: ${checkResult.score}/${checkResult.total} ${checkResult.passed ? `— ${t('Tuyệt vời! Bạn đã nắm nội dung bài này.')}` : `— ${t('Hãy nghe lại và thử thêm một lần nhé!')}`}`,
    });
    const retryBtn = el('button', {
      type: 'button', class: 'btn', text: 'Làm lại bài kiểm tra',
      onclick: () => { pickedAnswers = {}; checkResult = null; evidenceLine = null; renderReader(); },
    });
    const discussBtn = keycap({
      tag: 'button', topic: 'neutral', legend: 'Thảo luận bài này với Misaki', legendClass: 'kb-label', variant: 'btn', enter: true,
    });
    discussBtn.type = 'button';
    discussBtn.addEventListener('click', () => {
      const prompt = lang() === 'en'
        ? `I just finished the ${s.level} story "${s.title_de}". Ask me 1 short question in German about it so I can practice answering!`
        : `Mình vừa học xong bài ${s.level} "${s.title_de}". Misaki hỏi mình 1 câu ngắn bằng tiếng Đức về bài này để mình tập trả lời nhé!`;
      stopAudio();
      nav.openMisaki({ prompt });
    });
    const list = catalog?.items || [];
    const curIdx = list.findIndex((x) => x.id === s.id);
    const nextItem = curIdx >= 0 && curIdx + 1 < list.length ? list[curIdx + 1] : null;
    const nextBtn = nextItem
      ? el('button', { type: 'button', class: 'btn', text: `${t('Bài tiếp theo')}: ${nextItem.title_de}`, onclick: () => { setView('reader'); void loadAndOpenStory(nextItem.id); } })
      : null;
    quizActions.push(summary, el('div', { class: 'st-done-actions' }, discussBtn, nextBtn, retryBtn));
  }

  const quizSection = el('div', { class: 'st-quiz' },
    el('h4', { class: 'st-sec-h', text: 'Kiểm tra Nghe hiểu & Đọc hiểu' }),
    ...quizItems,
    ...quizActions,
  );

  ui.reader.replaceChildren(...[header, tapHint, lookupBar, linesEl, vocabSection, quizSection].filter(Boolean));
}

async function loadAndOpenStory(storyId, { mode = null } = {}) {
  const mine = ++loadGen;
  quizGen++;
  stopAudio();
  checkingQuiz = false;
  pickedAnswers = {};
  checkResult = null;
  evidenceLine = null;
  heardLines = new Set();
  if (mode === 'read' || mode === 'listen') {
    studyMode = mode;
    showGerman = mode === 'read';
  } else {
    showGerman = studyMode === 'read';
  }
  showTranslation = false;
  ui.reader.replaceChildren(el('p', { class: 'st-empty', text: 'Đang tải bài học…' }));
  try {
    const loaded = await api.storyDetail(storyId);
    if (mine !== loadGen) return;
    activeStory = loaded;
    activeLang = lang();
    renderCatalog();
    renderReader();
  } catch (err) {
    if (mine !== loadGen) return;
    ui.reader.replaceChildren(el('p', { class: 'msg-err', role: 'alert', text: err?.message || t('Không tải được bài học này.') }));
  }
}

function build() {
  const filters = el('div', { class: 'st-filters', role: 'group', 'aria-label': t('Lọc theo trình độ') });
  for (const lvl of LEVEL_FILTERS) {
    const b = el('button', {
      type: 'button', class: 'lx-chip', 'aria-pressed': String(levelFilter === lvl),
      text: lvl === 'all' ? t('Tất cả (A1–A2)') : lvl,
    });
    b.addEventListener('click', () => {
      levelFilter = lvl;
      filters.querySelectorAll('.lx-chip').forEach((n) => n.setAttribute('aria-pressed', String(n === b)));
      renderCatalog();
    });
    filters.append(b);
  }
  const count = el('span', { class: 'lx-count', role: 'status' });
  const bar = el('div', { class: 'st-bar' }, filters, count);

  const list = el('div', { class: 'st-list', role: 'list' });
  const reader = el('article', { class: 'st-reader' });
  const split = el('div', { class: 'st-split' }, list, reader);

  const body = $('st-body');
  body.replaceChildren(bar, split);
  body.dataset.view = view;

  const root = $('screen-stories');
  if (root) {
    new MutationObserver(() => {
      if (root.hidden) stopAudio();
    }).observe(root, { attributeFilter: ['hidden'] });
  }
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stopAudio();
  });
  window.addEventListener(vault.VAULT_EVENT, syncVaultButtons);

  return { root, body, count, list, reader };
}

async function ensureCatalog(curLang) {
  if (catalog && catalogLang === curLang) return catalog;
  if (!catalogPromise || catalogLang !== curLang) {
    catalogLang = curLang;
    catalogPromise = api.storiesCatalog().then((data) => {
      catalog = data;
      return data;
    }).catch((err) => {
      catalogPromise = null;
      catalogLang = null;
      throw err;
    });
  }
  return catalogPromise;
}

export function initStories(n) {
  nav = { ...nav, ...n };
}

export async function openStories({ storyId = null, mode = null } = {}) {
  nav.show('screen-stories');
  showStrip(true, { back: nav.home, backLabel: 'Về màn hình chính' });
  setMode('NGHE & ĐỌC A1–A2');
  setStreak(null);
  if (!ui) ui = build();
  $('st-title')?.focus({ preventScroll: true });

  const curLang = lang();
  if (!catalog || catalogLang !== curLang) {
    ui.list.replaceChildren(el('p', { class: 'st-empty', text: 'Đang tải danh sách truyện A1–A2…' }));
    try {
      await ensureCatalog(curLang);
    } catch (err) {
      if (ui.root.hidden) return;
      ui.list.replaceChildren(el('p', { class: 'msg-err', role: 'alert', text: err?.message || t('Không tải được danh sách truyện lúc này.') }));
      return;
    }
    if (ui.root.hidden) return;
  }
  renderCatalog();
  setView(storyId ? 'reader' : 'list');
  const targetId = storyId || (activeStory && activeLang === curLang ? activeStory.id : catalog.items?.[0]?.id);
  if (targetId && (!activeStory || activeStory.id !== targetId || activeLang !== curLang || mode)) {
    await loadAndOpenStory(targetId, { mode });
  } else {
    renderReader();
  }
}
