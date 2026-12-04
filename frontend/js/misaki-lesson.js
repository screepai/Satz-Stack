// Lesson choices use local practice history. Only first checked puzzle attempts enter the recap.
export function lessonPlan(cards, progress, due, weakTopics, profile = null) {
  const known = new Set(cards.map((card) => card.key));
  const review = due.find((item) => known.has(item.focus?.grammar)) || null;
  const priority = {
    foundations: ['genus', 'konjugation', 'v2', 'akkusativ', 'dativ'],
    conversation: ['fragen', 'konjugation', 'modalverben', 'perfekt', 'pronomen'],
    travel: ['fragen', 'hoeflichkeit', 'modalverben', 'dativ', 'wechselpraepositionen'],
    a2: ['perfekt', 'weil_dass', 'nebensaetze', 'relativsaetze', 'adjektivendungen'],
  }[profile?.goal || 'foundations'];
  const need = card => {
    const recent = progress[card.key]?.recent || [];
    return recent.filter(value => value === 0).length / Math.max(1, recent.length)
      + (recent.at(-1) === 0 ? 0.2 : 0) + (priority.includes(card.key) ? 0.1 : 0);
  };
  const missed = cards.filter(card => {
    const recent = progress[card.key]?.recent || [];
    return recent.includes(0) && !(recent.length >= 3 && recent.slice(-3).every(value => value === 1));
  })
    .sort((a, b) => need(b) - need(a) || (progress[b.key].updatedAt || 0) - (progress[a.key].updatedAt || 0))[0];
  const explicit = cards.find(card => card.key === profile?.focus_grammar);
  const goal = profile && priority.map(key => cards.find(card => card.key === key && !(progress[key]?.recent?.length >= 3 && progress[key].recent.slice(-3).every(value => value === 1)))).find(Boolean);
  const focus = explicit || missed || cards.find((card) => card.key === review?.focus.grammar)
    || goal || cards.find((card) => weakTopics.includes(card.topic))
    || cards.find((card) => card.key === review?.focus.grammar)
    || cards.find((card) => card.key === 'dativ') || cards[0];
  return focus ? { grammar: focus.key, review,
    ...(profile ? { basis: explicit ? 'focus' : missed ? 'mistakes' : review ? 'due' : goal ? 'goal' : 'progress' } : {}) } : null;
}

export function lessonResult(results) {
  const checked = results.filter((result) => typeof result?.correct === 'boolean');
  return { checked: checked.length, right: checked.filter((result) => result.correct).length };
}
