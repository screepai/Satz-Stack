// Light / dark switch on the start screen (radios named "theme"). js/theme-init.js owns the state and storage.
import { icon } from './icons.js';

function wire() {
  const api = window.__satzTheme;
  const radios = document.querySelectorAll('input[name="theme"]');
  if (!api || !radios.length) return;
  document.querySelectorAll('.theme-switch [data-icon]').forEach((cap) => {
    cap.appendChild(icon(cap.dataset.icon, { size: 18 }));
  });
  const sync = () => radios.forEach((r) => { r.checked = r.value === api.get(); });
  sync();
  radios.forEach((r) => r.addEventListener('change', () => { if (r.checked) api.set(r.value); }));
  // the system flipped while no choice was saved: keep the pressed key honest
  new MutationObserver(sync).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
}

wire();
