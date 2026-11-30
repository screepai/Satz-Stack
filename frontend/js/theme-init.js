// Sets <html data-theme="light|dark"> before first paint (classic script, loaded in <head> before the stylesheets).
// Saved choice (localStorage "satz-theme") wins; otherwise the system preference, followed live until a choice is saved.
// js/theme.js (module) wires the switch and calls window.__satzTheme.set().
(function () {
  var KEY = 'satz-theme';
  var COLORS = { light: '#F2ECE0', dark: '#16140F' };
  var root = document.documentElement;
  var mq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

  function saved() {
    try {
      var v = localStorage.getItem(KEY);
      return v === 'light' || v === 'dark' ? v : null;
    } catch (e) {
      return null;
    }
  }
  function system() {
    return mq && mq.matches ? 'dark' : 'light';
  }
  // With a saved choice both theme-color tags get that theme's colour; otherwise the media queries decide.
  function paintBar() {
    var metas = document.querySelectorAll('meta[name="theme-color"]');
    var choice = saved();
    for (var i = 0; i < metas.length; i++) {
      var isDarkTag = /dark/.test(metas[i].getAttribute('media') || '');
      metas[i].setAttribute('content', COLORS[choice || (isDarkTag ? 'dark' : 'light')]);
    }
  }
  function apply(theme) {
    root.setAttribute('data-theme', theme);
    paintBar(); // no-op on the first call (meta tags are not parsed yet); repeated on DOMContentLoaded
  }
  function set(theme) {
    if (theme !== 'light' && theme !== 'dark') return;
    try {
      localStorage.setItem(KEY, theme);
    } catch (e) {
      /* storage disabled: the choice lasts for this page load only */
    }
    explicit = true;
    apply(theme);
  }

  var explicit = saved() !== null;
  apply(saved() || system());
  document.addEventListener('DOMContentLoaded', paintBar);
  if (mq) {
    var onChange = function () {
      if (!explicit && saved() === null) apply(system());
    };
    if (mq.addEventListener) mq.addEventListener('change', onChange);
    else if (mq.addListener) mq.addListener(onChange);
  }
  window.__satzTheme = { set: set, get: function () { return root.getAttribute('data-theme'); } };
})();
