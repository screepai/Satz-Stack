import * as api from './api.js';
import * as store from './storage.js';
import * as Reviews from './reviews.js';
import { TOPICS } from './pieces.js';
import { el, toast } from './ui.js';
import { t, lang } from './i18n.js';
import { lessonPlan, lessonResult } from './misaki-lesson.js';
import { loadProfile } from './misaki-profile.js';
import { mountProfile } from './misaki-profile-ui.js';

export function mountLearning({ host, controlsHost, profileHost = host, startFresh, append, practice, onAvailability }) {
  let catalog = null;
  let loading = null;
  let session = null;
  let disabled = false;
  let answered = false;
  let revision = 0;
  let profileUI = null;
  const controls = el('div', { class: 'mk-learning-choices', role: 'group', 'aria-label': 'Luyện cùng Misaki' });
  const panel = el('section', { class: 'mk-learning-panel', hidden: true, 'aria-live': 'polite', 'aria-label': 'Hoạt động đang luyện' });
  const labels = { roleplay: 'Nhập vai', clinic: 'Sửa câu', teach_back: 'Giải thích lại', lesson: 'Bài học 5 phút', speaking: 'Luyện nói' };
  for (const [mode, text] of Object.entries(labels)) {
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
      onAvailability(!!value.speaking_available);
      return value;
    }).catch((error) => { loading = null; throw error; });
    return loading;
  }
  function reset() {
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
  const currentCard = () => catalog.cards.find((card) => card.key === session.grammar);
  function render() {
    controls.querySelectorAll('button').forEach((button) => {
      button.disabled = disabled;
      button.setAttribute('aria-pressed', String(session?.mode === button.dataset.mode));
    });
    panel.replaceChildren();
    panel.hidden = !session;
    if (!session) return;
    panel.append(el('strong', { text: t(labels[session.mode]) }));
    if (session.mode === 'roleplay') {
      const isCustom = !!session.customMode;
      const select = el('select', { 'aria-label': 'Tình huống nhập vai', disabled },
        [...catalog.roleplays.map((item) => el('option', { value: item.id, text: item.title })),
          el('option', { value: '__custom__', text: t('Tình huống tự chọn…') })]);
      select.value = isCustom ? '__custom__' : session.scenario;
      select.addEventListener('change', () => {
        if (select.value === '__custom__') {
          session = { mode: 'roleplay', customMode: true, customScenario: session.customScenario || '', step: 0 };
          answered = false;
          render();
          return;
        }
        session = { mode: 'roleplay', scenario: select.value, step: 0 };
        answered = false;
        announce(catalog.roleplays.find((item) => item.id === session.scenario).steps[0].cue, 'de');
        render();
      });
      panel.append(select);
      if (isCustom) {
        const input = el('input', {
          type: 'text', maxLength: 120, disabled, value: session.customScenario || '',
          'aria-label': t('Nhập tình huống nhập vai'),
          placeholder: t('Ví dụ: Gọi cà phê, đi khám bác sĩ…'),
        });
        const go = el('button', { type: 'button', class: 'btn', text: t('Đặt tình huống'), disabled });
        const applyCustom = () => {
          const text = input.value.trim().slice(0, 120);
          if (!text) return;
          session = { mode: 'roleplay', customMode: true, customScenario: text, step: 0 };
          answered = false;
          announce(t(`Bắt đầu nhập vai: ${text}. Hãy nói câu tiếng Đức đầu tiên của bạn nhé!`));
          render();
        };
        go.addEventListener('click', applyCustom);
        input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); applyCustom(); } });
        panel.append(el('div', { class: 'mk-custom-role' }, input, go));
        if (session.customScenario) {
          panel.append(line(`${t('Đang nhập vai')}: ${session.customScenario}`));
          addButton('Kết thúc nhập vai', () => {
            announce(t('Bạn đã hoàn thành lượt nhập vai tự chọn. Bạn có thể chọn tình huống khác để luyện tiếp.'));
            reset();
          }, true);
        }
      } else {
        const scenario = catalog.roleplays.find((item) => item.id === session.scenario);
        const step = scenario.steps[session.step];
        panel.append(line(`${session.step + 1}/3 · ${step.goal}`));
        addButton('Gợi ý câu trả lời', () => announce(step.example, 'de'));
        addButton(session.step === 2 ? 'Kết thúc nhập vai' : 'Mục tiêu tiếp theo', () => {
          if (session.step === 2) {
            announce(t('Bạn đã luyện qua ba mục tiêu. Bạn có thể chọn tình huống khác để luyện tiếp.'));
            reset();
          } else {
            session.step++;
            answered = false;
            announce(scenario.steps[session.step].cue, 'de');
            render();
            panel.scrollIntoView({ block: 'start' });
          }
        }, true);
      }
    } else if (session.mode === 'clinic') {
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
    } else if (session.mode === 'speaking') {
      panel.append(line(t('Nói một câu tiếng Đức, xem lại bản chép rồi gửi. Bạn cũng có thể gõ câu.')),
        line(t('Đây là luyện hội thoại, không chấm điểm phát âm.')));
    } else {
      const card = currentCard();
      panel.append(line(card.title));
      if (session.mode === 'lesson' && session.basis) panel.append(line(t({
        focus: 'Bài này theo ngữ pháp bạn ưu tiên.', mistakes: 'Bài này tập trung vào lỗi lặp lại trong tiến độ của bạn.',
        due: 'Bài này theo nội dung đã đến hạn ôn.', goal: 'Bài này theo mục tiêu học tập của bạn.', progress: 'Bài này theo tiến độ hiện tại.',
      }[session.basis])));
      if (session.mode === 'teach_back') {
        const select = el('select', { 'aria-label': 'Quy tắc muốn giải thích', disabled },
          catalog.cards.map((item) => el('option', { value: item.key, text: item.title })));
        select.value = card.key;
        select.addEventListener('change', () => {
          session.grammar = select.value;
          answered = false;
          announce(currentCard().question);
          render();
        });
        panel.append(select, line(card.question), line(t('Phản hồi về lời giải thích là gợi ý, không tính điểm kỹ năng.')));
        addButton('Xem quy tắc', () => announce(card.rule));
        addButton('Thử câu đố đã kiểm tra', () => void practice({ type: 'practice_grammar', grammar: card.key }), true);
      } else {
        const names = ['Ôn một câu', 'Giải thích quy tắc', 'Thử thách cuối'];
        panel.append(line(`${Math.min(session.step + 1, 3)}/3 · ${t(names[Math.min(session.step, 2)])}`));
        if (session.step === 3) {
          const result = lessonResult(session.results);
          panel.append(line(`${result.right}/${result.checked} ${t('câu đúng ở lần thử đầu')}`),
            line(t('Bài học đã xong. Kết quả câu đố đã cập nhật vào tiến độ; lời giải thích không được tính thành điểm.')));
        } else if (session.step === 1) {
          panel.append(line(card.question));
          addButton('Xem quy tắc', () => announce(card.rule));
          addButton('Tiếp tục đến thử thách', () => { session.step = 2; answered = false; render(); panel.scrollIntoView({ block: 'start' }); }, true);
        } else {
          panel.append(line(t('Khoảng 5 phút: một câu ôn, giải thích bằng lời của bạn, rồi một câu thử thách.')));
          addButton('Mở câu đố', () => void lessonPuzzle());
        }
      }
    }
    addButton(session.mode === 'lesson' && session.step === 3 ? 'Xong' : 'Dừng hoạt động', reset);
  }
  async function lessonPuzzle() {
    const active = session;
    const mine = revision;
    const item = active.step === 0 ? active.review : null;
    const result = await practice({ type: item ? 'practice_review' : 'practice_grammar', grammar: active.grammar,
      item, lesson: true, excludeIds: active.puzzles });
    if (mine !== revision || session !== active || !result?.response) return;
    active.results.push(result.response);
    active.puzzles.push(result.puzzleId);
    active.step++;
    answered = false;
    if (active.step === 1) announce(currentCard().question);
    render();
    panel.scrollIntoView({ block: 'start' });
  }
  async function start(mode) {
    if (disabled) return;
    if (session?.mode === mode && !(mode === 'lesson' && session.step === 3)) {
      panel.scrollIntoView({ block: 'start' });
      return;
    }
    const mine = ++revision;
    try {
      await load();
      if (mine !== revision || disabled) return;
      startFresh();
      const plan = lessonPlan(catalog.cards, store.loadGrammar(), Reviews.sessionItems(), store.weakTopics(TOPICS), loadProfile() || {});
      if (mode === 'roleplay') {
        session = { mode, scenario: catalog.roleplays[0].id, step: 0 };
        announce(catalog.roleplays[0].steps[0].cue, 'de');
      } else if (mode === 'clinic') {
        session = { mode, grammar: null };
        announce(t('Hãy viết 1–3 câu tiếng Đức ngắn về bất kỳ chủ đề nào, mình sẽ kiểm tra từng câu cho bạn nhé!'));
      } else if (mode === 'speaking') {
        session = { mode };
        announce(t('Kể cho mình một điều về ngày của bạn bằng tiếng Đức nhé.'));
      } else {
        session = { mode, grammar: plan.grammar, basis: plan.basis, step: 0, review: plan.review, results: [], puzzles: [] };
        if (mode === 'teach_back') announce(currentCard().question);
      }
      answered = false;
      render();
      panel.scrollIntoView({ block: 'start' });
    } catch (error) { toast(error.message); }
  }
  return {
    load() { void load().catch(() => {}); },
    reset,
    // Update disabled attributes in place so toggling busy/recording never wipes panel DOM, focus, or aria-live.
    setDisabled(value) { disabled = value; profileUI?.setDisabled(value); syncDisabled(); },
    context() {
      if (!session || (session.mode === 'lesson' && session.step === 3)) return null;
      if (session.mode === 'roleplay') {
        if (session.customMode) {
          return session.customScenario
            ? { mode: 'roleplay', custom_scenario: session.customScenario, step: session.step }
            : null;
        }
        return { mode: 'roleplay', scenario: session.scenario, step: session.step };
      }
      if (session.mode === 'clinic') {
        return { mode: 'clinic', ...(session.grammar ? { grammar: session.grammar } : {}) };
      }
      if (session.mode === 'speaking') return { mode: 'speaking' };
      return { mode: session.mode === 'lesson' && session.step === 1 ? 'teach_back' : session.mode,
        grammar: session.grammar, step: Math.min(session.step, 2) };
    },
    onReply(reply) {
      if (reply?.source === 'safety') reset();
      else if (session && !reply?.local && reply?.source === 'ai') { answered = true; render(); }
      else if (session && reply?.source === 'canned') { answered = true; render(); }
    },
  };
}
