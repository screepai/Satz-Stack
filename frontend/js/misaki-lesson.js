// Lesson choices use local practice history and Level 2 reinforcement transfer state.
// Only first checked puzzle attempts enter the recap.
export function lessonPlan(cards, progress, due, weakTopics, profile = null, reinforce = null) {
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
  const skills = Array.isArray(reinforce?.transfer_skills) ? reinforce.transfer_skills : [];
  const regressedSkill = skills.find((s) => s?.stage === 'regressed' && known.has(s.grammar));
  const transferSkill = skills.find((s) => s?.stage === 'transfer_due' && known.has(s.grammar));
  const regressed = regressedSkill ? cards.find((card) => card.key === regressedSkill.grammar) : null;
  const transferDue = transferSkill ? cards.find((card) => card.key === transferSkill.grammar) : null;
  const explicit = cards.find(card => card.key === profile?.focus_grammar);
  const goal = profile && priority.map(key => cards.find(card => card.key === key && !(progress[key]?.recent?.length >= 3 && progress[key].recent.slice(-3).every(value => value === 1)))).find(Boolean);
  const focus = explicit || regressed || missed || transferDue || cards.find((card) => card.key === review?.focus.grammar)
    || goal || cards.find((card) => weakTopics.includes(card.topic))
    || cards.find((card) => card.key === 'dativ') || cards[0];
  const basis = explicit ? 'focus' : regressed ? 'regressed' : missed ? 'mistakes'
    : transferDue ? 'transfer_due' : review ? 'due' : goal ? 'goal' : 'progress';
  return focus ? { grammar: focus.key, review,
    ...((profile || regressed || transferDue) ? { basis } : {}) } : null;
}

export function lessonResult(results) {
  const checked = results.filter((result) => typeof result?.correct === 'boolean');
  return { checked: checked.length, right: checked.filter((result) => result.correct).length };
}
