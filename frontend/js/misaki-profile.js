// Preferences are explicit and editable; only checked local game history supplies practice outcomes.
const KEY = 'syntaxstack.misaki.profile.v1';
const GRAMMAR = new Set('adjektivendungen akkusativ dativ fragen genitiv genus hoeflichkeit imperativ komparation konjugation konjunktionen modalverben nebensaetze negation perfekt plural possessiv praeteritum pronomen relativsaetze trennbare_verben v2 verb_praeposition wechselpraepositionen weil_dass zu_infinitiv'.split(' '));
export const DEFAULT_PROFILE = Object.freeze({ goal: 'foundations', practice: 'balanced', feedback: 'hint_first', focus_grammar: null });
export const CHOICES = Object.freeze({
  goal: ['foundations', 'conversation', 'travel', 'a2'],
  practice: ['balanced', 'grammar', 'speaking'],
  feedback: ['hint_first', 'concise', 'step_by_step'],
});
export function cleanProfile(value) {
  const result = { ...DEFAULT_PROFILE };
  for (const [key, choices] of Object.entries(CHOICES)) if (choices.includes(value?.[key])) result[key] = value[key];
  if (GRAMMAR.has(value?.focus_grammar)) result.focus_grammar = value.focus_grammar;
  return result;
}
export function loadProfile() {
  try {
    const value = JSON.parse(localStorage.getItem(KEY));
    return value?.version === 1 ? cleanProfile(value) : null;
  } catch { return null; }
}
export function saveProfile(value) {
  try { localStorage.setItem(KEY, JSON.stringify({ version: 1, ...cleanProfile(value) })); return true; }
  catch { return false; }
}
export function forgetProfile() {
  try { localStorage.removeItem(KEY); return true; } catch { return false; }
}
export const recommendedActivity = (profile) => profile?.practice === 'speaking' ? 'speaking'
  : profile?.practice === 'grammar' ? 'lesson' : profile?.goal === 'travel' || profile?.goal === 'conversation' ? 'roleplay' : 'lesson';
