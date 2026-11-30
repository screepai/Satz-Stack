// Keeps every keycap label inside its cap. Label sizes are set in px from the cap size, but a phone's text
// size setting (Android font scale, the Messenger/WebView text zoom) multiplies font sizes and not the cap,
// so "der" / "mit" / "Lehrerin" could outgrow their blocks. CSS cannot see that factor, so measure instead:
// when a label is wider or taller than its cap, shrink it with the `scale` property. `scale` does not change
// layout and composes with the labels' own translate/transform animations.
const PAD_X = 6; // px of cap face kept clear left + right together
const PAD_Y = 4;
// Every label class that sits directly on a cap face: block legends, button labels, skill-map row labels.
const LABEL = '.legend, .kb-label, .sk-lab';
const ON_CAP = ':scope > .legend, :scope > .kb-label, :scope > .sk-lab';

const dirty = new Set();
let queued = false;

function fit(lg) {
  const cap = lg.closest('.cap-top');
  if (!cap || !lg.isConnected) return;
  // Measure the label at its natural size, ignoring the previous fit.
  lg.style.scale = '';
  const w = lg.scrollWidth, h = lg.scrollHeight;
  const cw = cap.clientWidth - PAD_X, ch = cap.clientHeight - PAD_Y;
  if (!w || !h || cw <= 0 || ch <= 0) return; // hidden or not laid out yet: the ResizeObserver brings it back
  const s = Math.min(1, cw / w, ch / h);
  if (s < 0.995) lg.style.scale = s.toFixed(3);
}

function flush() {
  queued = false;
  for (const lg of dirty) fit(lg);
  dirty.clear();
}

function mark(lg) {
  dirty.add(lg);
  if (!queued) { queued = true; requestAnimationFrame(flush); }
}

const resizes = new ResizeObserver((entries) => {
  for (const e of entries) for (const lg of e.target.querySelectorAll(ON_CAP)) mark(lg);
});

function adopt(root) {
  const caps = root.matches?.('.cap-top') ? [root] : root.querySelectorAll?.('.cap-top') || [];
  for (const cap of caps) {
    resizes.observe(cap);
    for (const lg of cap.querySelectorAll(ON_CAP)) mark(lg);
  }
}

export function initFitLegends() {
  adopt(document.body);
  new MutationObserver((records) => {
    for (const r of records) {
      if (r.type === 'characterData') { const lg = r.target.parentElement?.closest(LABEL); if (lg) mark(lg); continue; }
      const lg = r.target.closest?.(LABEL);
      if (lg) mark(lg); // setLegend() replaced the text
      for (const n of r.addedNodes) if (n.nodeType === 1) adopt(n);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
  // The display font swaps in after first paint and changes every label's width.
  document.fonts?.ready.then(() => { for (const lg of document.querySelectorAll('.cap-top > :is(.legend, .kb-label, .sk-lab)')) mark(lg); });
}
