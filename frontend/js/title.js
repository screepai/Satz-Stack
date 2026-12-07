// Per-screen document.title (tiny helper; no game logic).
const BASE = 'Satz Stack — Học tiếng Đức bằng cách xếp khối từ';
const TITLES = {
  'screen-start': BASE,
  'screen-game': 'Wort Rescue — Satz Stack',
  'screen-rows-select': 'Satz Rows — Satz Stack',
  'screen-practice': 'Luyện tập — Satz Stack',
  'screen-skills': 'Bản đồ kỹ năng — Satz Stack',
  'screen-drill': 'Luyện der/die/das — Satz Stack',
  'screen-sync': 'Đồng bộ thiết bị — Satz Stack',
  'screen-custom': 'Tạo câu đố từ câu — Satz Stack',
  'screen-misaki': 'Trò chuyện với Misaki — Satz Stack',
  'screen-lexicon': 'Từ điển & Sổ từ Anki — Satz Stack',
  'screen-stories': 'Nghe & Đọc A1–A2 — Satz Stack',
  'screen-room-new': 'Lớp học trực tiếp — Satz Stack',
  'screen-room-teach': 'Bảng điều khiển lớp — Satz Stack',
  'screen-room-join': 'Vào phòng — Satz Stack',
  'screen-tournament': 'Giải đấu — Satz Stack',
  'screen-end': 'Kết quả — Satz Stack',
  'screen-leaderboard': 'Bảng xếp hạng — Satz Stack',
  'screen-race-new': 'Đấu tốc độ — Satz Stack',
  'screen-race': 'Đấu tốc độ — Satz Stack',
  'screen-pvp': 'Đối kháng 1v1 — Satz Stack',
  'screen-pvp-end': 'Kết quả đối kháng — Satz Stack',
  'screen-pvp-replay': 'Thử lại nước đi — Satz Stack',
};

export function setScreenTitle(id) {
  if (TITLES[id]) document.title = TITLES[id];
}

export function setLevelTitle(order, title) {
  document.title = `Màn ${order} · ${title} — Satz Stack`;
}
