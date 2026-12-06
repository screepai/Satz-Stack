// "Nghe" (Listen) button for a correct German sentence. The backend sends a `sentence_voice` ticket
// ({ ticket, expires, transcript, lang: 'de' }) only when voice is configured; without one nothing is shown.
// Playback reuses the Misaki voice player (ticket -> /api/misaki/voice), so there is one audio path.
import { createVoicePlayer, voiceSupported } from './misaki-voice.js';
import { isMuted, onMuteChange } from './sound.js';
import { icon } from './icons.js';
import { el } from './ui.js';
import { t } from './i18n.js';

const player = createVoicePlayer(() => {}); // no Live2D stage here: the viseme sampler is ignored
onMuteChange((muted) => {
  if (muted) player.stop();
  document.querySelectorAll('.sv-btn').forEach((button) => { button.disabled = muted; });
});
if (typeof document !== 'undefined') {
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) player.stop();
  });
}

export const usableVoice = (voice) => Boolean(voiceSupported && voice && typeof voice.ticket === 'string'
  && !(Number(voice.expires) * 1000 < Date.now()));

/** @returns {HTMLElement|null} a button plus a quiet status line, or null when there is nothing to play. */
export function sentenceListen(voice, sentence) {
  if (!usableVoice(voice)) return null;
  const text = sentence || voice.transcript || '';
  const idle = t('Nghe');
  const status = el('span', { class: 'sv-status', role: 'status' });
  const button = el('button', { class: 'btn sv-btn', type: 'button', disabled: isMuted() });
  const paint = (mode) => { // idle | loading | playing
    const label = mode === 'playing' ? t('Dừng') : mode === 'loading' ? t('Đang tải…') : idle;
    button.setAttribute('aria-label', `${label}: ${text}`);
    button.setAttribute('aria-busy', mode === 'loading' ? 'true' : 'false');
    button.setAttribute('aria-pressed', mode === 'idle' ? 'false' : 'true');
    button.title = isMuted() ? t('Âm thanh đang tắt') : label;
    button.classList.toggle('is-loading', mode === 'loading');
    button.replaceChildren(icon(mode === 'playing' ? 'volume-x' : 'volume', { size: 16 }), el('span', { text: label }));
  };
  paint('idle');
  button.addEventListener('click', () => {
    status.textContent = '';
    player.toggle(voice, (active) => paint(active ? 'loading' : 'idle'), () => paint('playing'), () => {})
      .catch(() => {
        paint('idle');
        status.textContent = t('Chưa nghe được, thử lại sau.');
      });
  });
  return el('span', { class: 'sv' }, button, status);
}
