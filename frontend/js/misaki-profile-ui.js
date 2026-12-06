import { el, toast } from './ui.js';
import { t } from './i18n.js';
import { CHOICES, DEFAULT_PROFILE, loadProfile, saveProfile, forgetProfile, recommendedActivity } from './misaki-profile.js';
import { changed as syncChanged } from './sync-ui.js';

export function mountProfile(host, cards, start) {
  const labels = {
    goal: ['Nền tảng A1', 'Hội thoại hằng ngày', 'Du lịch', 'Củng cố A2'],
    practice: ['Cân bằng', 'Ưu tiên ngữ pháp', 'Ưu tiên luyện nói'],
    feedback: ['Gợi ý trước', 'Ngắn gọn', 'Giải thích từng bước'],
  };
  const box = el('section', { class: 'mk-profile', 'aria-labelledby': 'mk-profile-h' });
  host.prepend(box);
  function render() {
    const profile = loadProfile() || DEFAULT_PROFILE;
    box.replaceChildren(el('h4', { id: 'mk-profile-h', class: 'mk-sheet-sh', text: 'Hồ sơ học tập' }),
      el('p', { class: 'tutor-foot', text: 'Mục tiêu và sở thích chỉ lưu trên thiết bị này. Tiến độ câu đố giúp chọn bài tiếp theo; lời nhận xét của AI không tạo điểm.' }));
    const fields = {};
    for (const [key, name] of [['goal', 'Mục tiêu'], ['practice', 'Cách luyện'], ['feedback', 'Cách phản hồi']]) {
      const select = el('select', { 'aria-label': name }, CHOICES[key].map((value, index) => el('option', { value, text: t(labels[key][index]) })));
      select.value = profile[key]; fields[key] = select;
      box.append(el('label', {}, t(name), select));
    }
    const focus = el('select', { 'aria-label': 'Ngữ pháp ưu tiên' },
      el('option', { value: '', text: 'Tự chọn theo tiến độ' }), cards.map(card => el('option', { value: card.key, text: card.title })));
    focus.value = profile.focus_grammar || '';
    box.append(el('label', {}, t('Ngữ pháp ưu tiên'), focus));
    const readSelection = () => ({
      ...Object.fromEntries(Object.entries(fields).map(([key, field]) => [key, field.value])),
      focus_grammar: focus.value || null,
    });
    const save = el('button', { type: 'button', class: 'btn', text: 'Lưu hồ sơ' });
    save.addEventListener('click', () => {
      const value = readSelection();
      if (!saveProfile(value)) return toast(t('Không lưu được hồ sơ trên thiết bị này.'));
      syncChanged();
      toast(t('Đã lưu hồ sơ học tập.')); render();
    });
    const forget = el('button', { type: 'button', class: 'btn', text: 'Xóa hồ sơ học tập' });
    forget.addEventListener('click', () => {
      if (!forgetProfile()) return toast(t('Không lưu được hồ sơ trên thiết bị này.'));
      syncChanged();
      render();
    });
    const next = el('button', { type: 'button', class: 'btn', text: 'Bắt đầu bài được gợi ý' });
    next.addEventListener('click', () => {
      const value = readSelection();
      if (saveProfile(value)) syncChanged();
      void start(recommendedActivity(value));
    });
    box.append(el('div', { class: 'mk-profile-actions' }, next, save, forget));
  }
  render();
  return { setDisabled(value) { box.querySelectorAll('select,button').forEach(field => { field.disabled = value; }); } };
}
