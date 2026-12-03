import { toast } from './ui.js';

export function activityUrl(params, { keepIndex = false } = {}) {
  const path = keepIndex ? location.pathname : location.pathname.replace(/index\.html$/, '');
  const url = new URL(path, location.origin);
  url.search = new URLSearchParams(params);
  return url;
}

export function replaceActivityUrl(params = {}) {
  const mock = new URLSearchParams(location.search).get('mock') === '1';
  const { pathname, search } = activityUrl({ ...(mock && { mock: '1' }), ...params }, { keepIndex: true });
  try {
    history.replaceState(null, '', pathname + search);
  } catch {
    /* Navigation still works when history is unavailable. */
  }
}

export async function copyText(text, input) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const previous = document.activeElement;
    const field = input || document.createElement('textarea');
    if (!input) {
      field.value = text;
      field.readOnly = true;
      field.style.cssText = 'position:fixed;opacity:0;pointer-events:none';
      document.body.append(field);
    }
    try {
      field.focus({ preventScroll: true });
      field.select();
      return document.execCommand('copy');
    } catch {
      return false;
    } finally {
      if (!input) {
        field.remove();
        previous?.focus({ preventScroll: true });
      }
    }
  }
}

export async function copyLink(url, input) {
  toast((await copyText(url, input)) ? 'Đã sao chép liên kết.' : 'Hãy nhấn Ctrl+C để sao chép liên kết đang được chọn.');
}
