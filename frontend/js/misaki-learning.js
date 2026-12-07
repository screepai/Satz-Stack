import * as api from './api.js';
import * as store from './storage.js';
import * as Reviews from './reviews.js';
import { TOPICS } from './pieces.js';
import { el, toast } from './ui.js';
import { t, lang } from './i18n.js';
import { lessonPlan, lessonResult } from './misaki-lesson.js';
import { loadProfile } from './misaki-profile.js';
import { mountProfile } from './misaki-profile-ui.js';
import * as reinforcement from './misaki-reinforcement.js';
import { liveSupported } from './misaki-live.js';

// Activity buttons, in display order.
const ACTIVITY_LABELS = {
  roleplay: 'Nhập vai', clinic: 'Sửa câu', exam: 'Thi thử Goethe',
  teach_back: 'Giải thích lại', lesson: 'Bài học 5 phút', speaking: 'Luyện nói',
};

// Scripted activities: the catalogue lists scripts, each a list of steps { goal, cue, example }.
// The step count always comes from the script itself.
const SCRIPTED = {
  roleplay: {
    scripts: (catalog) => catalog.roleplays || [],
    contextField: 'scenario',
    selectLabel: 'Tình huống nhập vai',
    hint: 'Gợi ý câu trả lời',
    finish: 'Kết thúc nhập vai',
    done: 'Bạn đã luyện qua tất cả mục tiêu. Bạn có thể chọn tình huống khác để luyện tiếp.',
    custom: true,
    live: true,
  },
  exam: {
    scripts: (catalog) => catalog.exams || [],
    contextField: 'exam_id',
    selectLabel: 'Chọn đề thi thử Goethe',
    hint: 'Gợi ý câu mẫu',
    finish: 'Hoàn thành bài thi thử',
    done: 'Bạn đã hoàn thành tất cả các phần của bài thi thử Goethe. Hãy xem lại các thẻ kiểm tra câu để củng cố trước khi thi thật nhé!',
    showScenario: true,
  },
};
const CUSTOM_SCRIPT = '__custom__';

// The 5-minute lesson. The server's catalogue gives the order (lesson_steps); this table gives each step's UI.
// `puzzle` steps open a checked puzzle; `explain` asks the learner to explain the rule (sent as teach_back).
const LESSON_STEPS = {
  review: { name: 'Ôn một câu', puzzle: true, useReviewItem: true },
  explain: { name: 'Giải thích quy tắc', explain: true, contextMode: 'teach_back' },
  challenge: { name: 'Thử thách cuối', puzzle: true },
};

// Why the planner picked this lesson (lessonPlan's `basis`).
const LESSON_BASIS = {
  focus: 'Bài này theo ngữ pháp bạn ưu tiên.',
  regressed: 'Bài này ôn lại quy tắc từng đúng nhưng gần đây bị nhầm.',
  mistakes: 'Bài này tập trung vào lỗi lặp lại trong tiến độ của bạn.',
  transfer_due: 'Bài này giúp bạn chuyển từ trắc nghiệm sang tự viết câu.',
  due: 'Bài này theo nội dung đã đến hạn ôn.',
  goal: 'Bài này theo mục tiêu học tập của bạn.',
  progress: 'Bài này theo tiến độ hiện tại.',
};

// Opening line Misaki says when a free-form activity starts.
const INTROS = {
  clinic: 'Hãy viết 1–3 câu tiếng Đức ngắn về bất kỳ chủ đề nào, mình sẽ kiểm tra từng câu cho bạn nhé!',
  speaking: 'Kể cho mình một điều về ngày của bạn bằng tiếng Đức nhé.',
};

// Used until the catalogue says otherwise (older servers, the offline mock).
const DEFAULT_LIMITS = { custom_scenario: 120 };

export function mountLearning({ host, controlsHost, profileHost = host, startFresh, append, practice, onAvailability, onToggleLive, isLiveActive, onLeave }) {
  let catalog = null;
  let loading = null;
  let session = null;
  let disabled = false;
  let answered = false;
  let revision = 0;
  let profileUI = null;
  const controls = el('div', { class: 'mk-learning-choices', role: 'group', 'aria-label': 'Luyện cùng Misaki' });
  const panel = el('section', { class: 'mk-learning-panel', hidden: true, 'aria-live': 'polite', 'aria-label': 'Hoạt động đang luyện' });
  for (const [mode, text] of Object.entries(ACTIVITY_LABELS)) {
    const button = el('button', { type: 'button', class: 'btn', text });
    button.dataset.mode = mode;
    button.addEventListener('click', () => void start(mode));
    controls.append(button);
  }
  controlsHost.append(controls);
  host.append(panel);

  async function load() {
    if (!loading) loading = api.misakiActivities().then((value) => {
      if (!Array.isArray(value.cards) || !value.cards.length || !Array.isArray(value.roleplays) || !value.roleplays.length) throw new Error('Invalid activity catalogue');
      catalog = value;
      if (!profileUI) profileUI = mountProfile(profileHost, catalog.cards, start);
      profileUI.setDisabled(disabled);
      onAvailability({
        speaking: !!value.speaking_available,
        photo: !!value.photo_available,
        live: !!value.live_available,
      });
      return value;
    }).catch((error) => { loading = null; throw error; });
    return loading;
  }
  function reset() {
    if (session) onLeave?.();
    revision++;
    session = null;
    answered = false;
    panel.hidden = true;
    panel.replaceChildren();
    render();
  }
  function line(text, language) {
    return el('p', { text, lang: language, translate: language ? 'no' : undefined });
  }
  function addButton(text, handler, needsAnswer = false) {
    const button = el('button', { type: 'button', class: 'btn', text: t(text) });
    if (needsAnswer) button.dataset.needsAnswer = '1';
    button.disabled = disabled || (needsAnswer && !answered);
    button.addEventListener('click', handler);
    panel.append(button);
  }
  function syncDisabled() {
    controls.querySelectorAll('button').forEach((button) => { button.disabled = disabled; });
    panel.querySelectorAll('select, input, button').forEach((field) => {
      field.disabled = disabled || (field.dataset.needsAnswer === '1' && !answered);
    });
  }
  function announce(text, language = lang()) {
    append({ role: 'misaki', text, language, local: true, mood: 'thinking' });
  }
  function limit(key) {
    return catalog?.limits?.[key] ?? DEFAULT_LIMITS[key];
  }
  /** Move to a fresh session and re-render (every activity change goes through here). */
  function enter(next, cue) {
    // A new activity or scenario ends whatever ran for the old one (a Live call was set up for the old scenario).
    if (session) onLeave?.();
    session = next;
    answered = false;
    if (cue) announce(cue.text, cue.language);
    render();
  }
  /** Advance one step inside the current session. */
  function advance(cue) {
    session.step++;
    answered = false;
    if (cue) announce(cue.text, cue.language);
    render();
    panel.scrollIntoView({ block: 'start' });
  }
  const currentCard = () => catalog.cards.find((card) => card.key === session.grammar);
  const lessonOrder = () => (Array.isArray(catalog?.lesson_steps) && catalog.lesson_steps.every((id) => LESSON_STEPS[id])
    ? catalog.lesson_steps : Object.keys(LESSON_STEPS));
  const lessonDone = () => session?.mode === 'lesson' && session.step >= lessonOrder().length;
  const scriptFor = (mode, id) => {
    const scripts = SCRIPTED[mode].scripts(catalog);
    return scripts.find((item) => item.id === id) || scripts[0] || null;
  };
  const firstCue = (script) => ({ text: script.steps[0].cue, language: 'de' });

  /** Live voice toggle for activities that allow it (only where the server and the browser both support it). */
  function appendLiveButton() {
    if (!catalog?.live_available || !liveSupported || typeof onToggleLive !== 'function') return;
    const active = !!isLiveActive?.();
    const b = el('button', {
      type: 'button',
      class: `btn mk-live-btn${active ? ' is-live' : ''}`,
      text: t(active ? 'Dừng nói trực tiếp' : 'Nói trực tiếp (Live)'),
    });
    b.addEventListener('click', () => onToggleLive());
    panel.append(b);
  }

  function renderCustomScript(def) {
    const input = el('input', {
      type: 'text', maxLength: limit('custom_scenario'), disabled, value: session.customScenario || '',
      'aria-label': t('Nhập tình huống nhập vai'),
      placeholder: t('Ví dụ: Gọi cà phê, đi khám bác sĩ…'),
    });
    const go = el('button', { type: 'button', class: 'btn', text: t('Đặt tình huống'), disabled });
    const applyCustom = () => {
      const text = input.value.trim().slice(0, limit('custom_scenario'));
      if (!text) return;
      enter({ mode: session.mode, customMode: true, customScenario: text, step: 0 },
        { text: t(`Bắt đầu nhập vai: ${text}. Hãy nói câu tiếng Đức đầu tiên của bạn nhé!`) });
    };
    go.addEventListener('click', applyCustom);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); applyCustom(); } });
    panel.append(el('div', { class: 'mk-custom-role' }, input, go));
    if (session.customScenario) {
      panel.append(line(`${t('Đang nhập vai')}: ${session.customScenario}`));
      addButton(def.finish, () => {
        announce(t('Bạn đã hoàn thành lượt nhập vai tự chọn. Bạn có thể chọn tình huống khác để luyện tiếp.'));
        reset();
      }, true);
    }
  }

  function renderScripted() {
    const def = SCRIPTED[session.mode];
    const scripts = def.scripts(catalog);
    const script = session.customMode ? null : scriptFor(session.mode, session.scriptId);
    if (!session.customMode && !script) { reset(); return; }
    const options = scripts.map((item) => el('option', { value: item.id, text: item.title }));
    if (def.custom) options.push(el('option', { value: CUSTOM_SCRIPT, text: t('Tình huống tự chọn…') }));
    const select = el('select', { 'aria-label': t(def.selectLabel), disabled }, options);
    select.value = session.customMode ? CUSTOM_SCRIPT : script.id;
    select.addEventListener('change', () => {
      if (select.value === CUSTOM_SCRIPT) {
        enter({ mode: session.mode, customMode: true, customScenario: session.customScenario || '', step: 0 });
        return;
      }
      const picked = scriptFor(session.mode, select.value);
      enter({ mode: session.mode, scriptId: picked.id, step: 0 }, firstCue(picked));
    });
    panel.append(select);
    if (session.customMode) {
      renderCustomScript(def);
    } else {
      const step = script.steps[session.step];
      const lastStep = session.step === script.steps.length - 1;
      if (def.showScenario) panel.append(line(script.scenario));
      panel.append(line(`${session.step + 1}/${script.steps.length} · ${step.goal}`));
      addButton(def.hint, () => announce(step.example, 'de'));
      addButton(lastStep ? def.finish : 'Mục tiêu tiếp theo', () => {
        if (lastStep) {
          announce(t(def.done));
          reset();
        } else {
          advance({ text: script.steps[session.step + 1].cue, language: 'de' });
        }
      }, true);
    }
    if (def.live) appendLiveButton();
  }

  function renderClinic() {
    const select = el('select', { 'aria-label': t('Chủ điểm ngữ pháp muốn tập'), disabled },
      [el('option', { value: '', text: t('Tự do (mọi chủ điểm A1–A2)') }),
        ...catalog.cards.map((item) => el('option', { value: item.key, text: item.title }))]);
    select.value = session.grammar || '';
    select.addEventListener('change', () => {
      session.grammar = select.value || null;
      render();
    });
    panel.append(select,
      line(t('Viết 1–3 câu tiếng Đức ngắn. Bộ kiểm tra sẽ chấm từng câu và Misaki gợi ý cách sửa.')));
  }

  function renderSpeaking() {
    panel.append(line(t('Nói một câu tiếng Đức, xem lại bản chép rồi gửi. Bạn cũng có thể gõ câu.')),
      line(t('Đây là luyện hội thoại, không chấm điểm phát âm.')));
    appendLiveButton();
  }

  function renderTeachBack() {
    const card = currentCard();
    panel.append(line(card.title));
    const select = el('select', { 'aria-label': 'Quy tắc muốn giải thích', disabled },
      catalog.cards.map((item) => el('option', { value: item.key, text: item.title })));
    select.value = card.key;
    select.addEventListener('change', () => {
      enter({ ...session, grammar: select.value }, { text: catalog.cards.find((c) => c.key === select.value).question });
    });
    panel.append(select, line(card.question), line(t('Phản hồi về lời giải thích là gợi ý, không tính điểm kỹ năng.')));
    addButton('Xem quy tắc', () => announce(card.rule));
    addButton('Thử câu đố đã kiểm tra', () => void practice({ type: 'practice_grammar', grammar: card.key }), true);
  }

  function renderLesson() {
    const card = currentCard();
    panel.append(line(card.title));
    if (session.basis && LESSON_BASIS[session.basis]) panel.append(line(t(LESSON_BASIS[session.basis])));
    const order = lessonOrder();
    const shown = Math.min(session.step, order.length - 1);
    panel.append(line(`${shown + 1}/${order.length} · ${t(LESSON_STEPS[order[shown]].name)}`));
    if (lessonDone()) {
      const result = lessonResult(session.results);
      panel.append(line(`${result.right}/${result.checked} ${t('câu đúng ở lần thử đầu')}`),
        line(t('Bài học đã xong. Kết quả câu đố đã cập nhật vào tiến độ; lời giải thích không được tính thành điểm.')));
      if (session.basis === 'transfer_due' || result.right > 0) {
        const targetGrammar = session.grammar;
        addButton('Tự viết câu trong Sửa câu', () => void start('clinic', { grammar: targetGrammar }));
      }
      return;
    }
    const step = LESSON_STEPS[order[session.step]];
    if (step.explain) {
      panel.append(line(card.question));
      addButton('Xem quy tắc', () => announce(card.rule));
      addButton('Tiếp tục đến thử thách', () => advance(), true);
    } else {
      panel.append(line(t('Khoảng 5 phút: một câu ôn, giải thích bằng lời của bạn, rồi một câu thử thách.')));
      addButton('Mở câu đố', () => void lessonPuzzle());
    }
  }

  async function lessonPuzzle() {
    const active = session;
    const mine = revision;
    const step = LESSON_STEPS[lessonOrder()[active.step]];
    const item = step?.useReviewItem ? active.review : null;
    const result = await practice({ type: item ? 'practice_review' : 'practice_grammar', grammar: active.grammar,
      item, lesson: true, excludeIds: active.puzzles });
    if (mine !== revision || session !== active || !result?.response) return;
    active.results.push(result.response);
    active.puzzles.push(result.puzzleId);
    const next = LESSON_STEPS[lessonOrder()[active.step + 1]];
    advance(next?.explain ? { text: currentCard().question } : null);
  }

  // One row per activity: how it starts, how its panel looks, and what it tells the server each turn.
  const ACTIVITIES = {
    roleplay: {
      begin() {
        const script = scriptFor('roleplay');
        return [{ mode: 'roleplay', scriptId: script.id, step: 0 }, firstCue(script)];
      },
      render: renderScripted,
      context(s) {
        if (s.customMode) return s.customScenario ? { mode: 'roleplay', custom_scenario: s.customScenario, step: s.step } : null;
        return { mode: 'roleplay', [SCRIPTED.roleplay.contextField]: s.scriptId, step: s.step };
      },
    },
    exam: {
      begin() {
        const script = scriptFor('exam');
        return script ? [{ mode: 'exam', scriptId: script.id, step: 0 }, firstCue(script)] : null;
      },
      render: renderScripted,
      context: (s) => ({ mode: 'exam', [SCRIPTED.exam.contextField]: s.scriptId, step: s.step }),
    },
    clinic: {
      begin(options) {
        const focused = options.grammar && catalog.cards.some((c) => c.key === options.grammar) ? options.grammar : null;
        return [{ mode: 'clinic', grammar: focused }, { text: t(INTROS.clinic) }];
      },
      render: renderClinic,
      context: (s) => ({ mode: 'clinic', ...(s.grammar ? { grammar: s.grammar } : {}) }),
    },
    speaking: {
      begin: () => [{ mode: 'speaking' }, { text: t(INTROS.speaking) }],
      render: renderSpeaking,
      context: () => ({ mode: 'speaking' }),
    },
    teach_back: {
      begin(_options, plan) {
        const next = { mode: 'teach_back', grammar: plan.grammar, step: 0 };
        return [next, { text: catalog.cards.find((c) => c.key === plan.grammar).question }];
      },
      render: renderTeachBack,
      context: (s) => ({ mode: 'teach_back', grammar: s.grammar, step: s.step }),
    },
    lesson: {
      begin: (_options, plan) => [{ mode: 'lesson', grammar: plan.grammar, basis: plan.basis, step: 0, review: plan.review, results: [], puzzles: [] }],
      render: renderLesson,
      context(s) {
        if (lessonDone()) return null;
        const step = LESSON_STEPS[lessonOrder()[s.step]];
        return { mode: step.contextMode || 'lesson', grammar: s.grammar, step: s.step };
      },
    },
  };

  function render() {
    controls.querySelectorAll('button').forEach((button) => {
      button.disabled = disabled;
      button.setAttribute('aria-pressed', String(session?.mode === button.dataset.mode));
    });
    panel.replaceChildren();
    panel.hidden = !session;
    if (!session) return;
    panel.append(el('strong', { text: t(ACTIVITY_LABELS[session.mode]) }));
    ACTIVITIES[session.mode].render();
    if (session) addButton(lessonDone() ? 'Xong' : 'Dừng hoạt động', reset);
  }

  async function start(mode, options = {}) {
    if (disabled) return;
    if (session?.mode === mode && !lessonDone() && !options.grammar) {
      panel.scrollIntoView({ block: 'start' });
      return;
    }
    const mine = ++revision;
    try {
      await load();
      if (mine !== revision || disabled) return;
      startFresh();
      const plan = lessonPlan(
        catalog.cards,
        store.loadGrammar(),
        Reviews.sessionItems(),
        store.weakTopics(TOPICS),
        loadProfile() || {},
        reinforcement.buildSnapshot(),
      );
      const begun = ACTIVITIES[mode].begin(options, plan);
      if (!begun) return;
      const [next, cue] = begun;
      enter(next, cue);
      panel.scrollIntoView({ block: 'start' });
    } catch (error) { toast(error.message); }
  }

  return {
    load() { void load().catch(() => {}); },
    start,
    reset,
    refreshLive() {
      if (!session) return;
      // Live state changes re-render the panel; keep keyboard focus on the toggle the learner just pressed.
      const hadFocus = document.activeElement?.classList?.contains('mk-live-btn') && panel.contains(document.activeElement);
      render();
      if (hadFocus) panel.querySelector('.mk-live-btn')?.focus({ preventScroll: true });
    },
    liveScenario() {
      if (session?.mode === 'roleplay') return session.customMode ? (session.customScenario || '') : (session.scriptId || '');
      return '';
    },
    // Update disabled attributes in place so toggling busy/recording never wipes panel DOM, focus, or aria-live.
    setDisabled(value) { disabled = value; profileUI?.setDisabled(value); syncDisabled(); },
    context() {
      return session ? ACTIVITIES[session.mode].context(session) : null;
    },
    onReply(reply) {
      if (reply?.source === 'safety') reset();
      else if (session && !reply?.local && reply?.source === 'ai') { answered = true; render(); }
      else if (session && reply?.source === 'canned') { answered = true; render(); }
    },
  };
}
