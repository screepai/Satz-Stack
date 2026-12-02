import { Board } from './board.js';
import { el, toast } from './ui.js';
import { misakiAvatar } from './misaki.js';
import { projectReplay, restoreReplay } from './pvp-replay-state.js';

function compare(played, tried, suggested) {
  const amounts = (result) => [result.lines, result.remaining ? `${result.fits}/${result.remaining}` : '–', result.square ? 'Có' : 'Không'];
  const row = (name, result) => el('tr', {}, el('th', { scope: 'row', text: name }),
    ...amounts(result).map((value) => el('td', { text: String(value) })));
  return el('table', { class: 'pe-tbl replay-compare' },
    el('caption', { class: 'sr-only', text: 'So sánh các nước đi' }),
    el('thead', {}, el('tr', {}, el('th', { scope: 'col', text: 'Nước đi' }),
      el('th', { scope: 'col', text: 'Hàng đã gỡ' }), el('th', { scope: 'col', text: 'Khối còn đặt vừa' }), el('th', { scope: 'col', text: 'Chỗ 3×3' }))),
    el('tbody', {}, row('Trong trận', played), row('Lần thử', tried), row('Misaki', suggested)));
}

function observation(lesson, played, proposed) {
  if (lesson.suggestedSteps > lesson.playedSteps) {
    return `Với nước này, mình tìm được cách đặt ${lesson.suggestedSteps} khối trong khay. Nước trong trận chỉ đặt được ${lesson.playedSteps} khối theo phương án mình tìm thấy.`;
  }
  if (proposed.square && !played.square) return 'Nước này giữ được một khoảng trống cho khối 3×3 ở lượt sau.';
  if (proposed.fits > played.fits) return 'Nước này giúp nhiều khối còn lại trong khay đặt vừa ngay.';
  if (proposed.lines > played.lines) return 'Nước này dọn được nhiều hàng hơn khi bạn trả lời đúng.';
  if (lesson.played.every((value, i) => value === lesson.suggested[i])) return 'Mình cũng chọn nước bạn đã chơi. Hãy thử một cách đặt khác để so sánh.';
  return 'Hai nước có kết quả gần nhau ngay lúc này. Hãy nhìn khoảng trống còn lại trước khi chọn khối tiếp theo.';
}

function retryObservation(played, attempt) {
  if (attempt.fits > played.fits) return 'Lần thử này có thêm khối trong khay đặt vừa.';
  if (attempt.square && !played.square) return 'Bạn đã mở được chỗ cho khối 3×3.';
  if (attempt.fits < played.fits) return 'Lần thử này có ít khối đặt vừa hơn. Thử giữ một khoảng trống rộng hơn.';
  if (attempt.lines > played.lines) return 'Bạn đã tạo được một khóa dọn nhiều hàng hơn.';
  return 'Hãy so sánh xem mỗi nước để lại khoảng trống nào.';
}

export function openPvpReplay(lesson, { show, back }) {
  const screen = document.getElementById('screen-pvp-replay');
  let state = restoreReplay(lesson);
  let selected = null;
  const played = projectReplay(lesson, lesson.played);
  const suggested = projectReplay(lesson, lesson.suggested);
  if (!played || !suggested) return;

  const boardEl = el('div', { class: 'board', role: 'grid', tabindex: '0', 'aria-label': 'Lưới 8×8' });
  const trayEl = el('div', { class: 'tray', 'aria-label': 'Khay khối' });
  const title = el('h1', { tabindex: '-1', text: 'Thử lại nước đi' });
  const note = el('p', { role: 'status', text: `Đây là bàn ở lượt ${lesson.turn}. Hãy thử đặt một khối.` });
  const result = el('div', { class: 'replay-result', tabindex: '-1' });
  const button = (text, onclick) => el('button', { class: 'btn', type: 'button', text, onclick });

  const board = new Board({ boardEl, trayEl, itemsEl: el('div'), handlers: {
    getState: () => state,
    getUi: () => ({ selected }),
    onSelect: (i, focusBoard, force) => {
      if (state.phase !== 'play' || !state.tray[i]) return;
      selected = force || i !== selected ? i : null;
      paint();
      if (focusBoard) boardEl.focus({ preventScroll: true });
    },
    onPlace: (i, r, c) => {
      if (state.phase !== 'play') return;
      const attempt = projectReplay(lesson, [i, r, c]);
      if (!attempt) return;
      state = attempt.state;
      selected = null;
      paint();
      note.textContent = retryObservation(played, attempt);
      result.replaceChildren(compare(played, attempt, suggested),
        el('p', { class: 'replay-explanation', text: observation(lesson, played, suggested) }));
      result.focus();
    },
    onHint: (text) => toast(text, 1800),
    onBugTap: () => {},
  } });
  function paint() {
    board.render(state, { selected });
  }
  function reset() {
    state = restoreReplay(lesson);
    selected = null;
    result.replaceChildren();
    note.textContent = `Đây là bàn ở lượt ${lesson.turn}. Hãy thử đặt một khối.`;
    paint();
  }
  function reveal() {
    reset();
    const [i, r, c] = lesson.suggested;
    const piece = state.tray[i];
    selected = i;
    paint();
    for (const [dr, dc] of piece.cells) board.cell(r + dr, c + dc).classList.add('replay-target');
    board.kb = { r: r + Math.floor(piece.h / 2), c: c + Math.floor(piece.w / 2) };
    note.textContent = observation(lesson, played, suggested);
    boardEl.focus();
  }

  screen.replaceChildren(el('main', { class: 'game replay-game' },
    el('div', { class: 'board-col' }, el('div', { class: 'board-case' }, boardEl)),
    el('aside', { class: 'side' },
      el('div', { class: 'replay-guide' },
        el('div', { class: 'replay-guide-head' }, misakiAvatar(), el('div', {}, el('span', { class: 'lbl', text: 'Misaki' }), title)),
        note,
        lesson.pending.length ? el('p', { class: 'board-hint', text: `Hàng lỗi đang chờ: ${lesson.pending.length}` }) : null,
        el('p', { class: 'replay-context', text: 'Hàng hoàn chỉnh sẽ dọn như khi bạn trả lời đúng.' })),
      el('div', { class: 'tray-zone' }, trayEl),
      result,
      el('div', { class: 'replay-actions' }, button('Xem nước của Misaki', reveal), button('Đặt lại', reset), button('Về kết quả', back)))));
  show('screen-pvp-replay');
  paint();
  title.focus({ preventScroll: true });
}
