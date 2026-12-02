# Error taxonomy gaps

Comparison of the checker's mistake groups (`PRIORITY` in `backend/app/checker.py`, names in
`backend/content/mistakes_de.yaml` and `mistake_labels.yaml`) with published German learner-error work.
Written 2026-12-01 as a research note, not a decision. Coverage and the ranked list updated 2026-12-02, after phases
D to L; the rows that changed were tried with `check_sentence` (some examples shortened).

## Reading limits

Springer (Heift 2016), the Darmstadt PDF and the SFU thesis refused automated fetching, and the ACL PDF was a scan
with no text layer. What follows on Heift comes from the SFU research page and search-result abstracts, so treat
the details as second-hand. The MERLIN tag list below was read from the annotation scheme PDF. I found no study
specific to Vietnamese A1-A2 learners of German, only one on B1 (see Sources).

## How Heift ranks and words feedback

- **Error priority queue.** The German Tutor / E-Tutor parser can find several errors in one sentence. A filtering
  module sorts them by a priority queue of grammar constraints and reports only the top one (or a few). The order
  can be changed per exercise, and an instructor can suppress some error types. Our `PRIORITY` plus `_ordered` is the
  same idea: one ranked list, leftmost tile breaks ties.
- **Student model.** The system keeps a per-learner performance history per error type. That model decides which
  reading of an ambiguous sentence to pick, how many errors to show, and how much interaction to offer.
- **Feedback by expertise.** Messages go from least to most specific (guided discovery): a hint that something is
  wrong with the verb, then the rule, then the corrected form. Which step a learner gets depends on the model, so a
  novice gets the explicit rule sooner than an advanced learner.
- **Error classes** (from the abstracts): grammar (agreement, case, word order, verb forms), spelling, vocabulary,
  and missing or extra words. Nothing I could read gave their exact rank order.

What we could adopt:

1. **Stepped feedback** (built in phase L, per puzzle or scene row): the hint on the first miss of a group, the rule and
   card link on the second, a "Show answer" button on the third (`hints.stepped_feedback`). A per-learner history
   across puzzles, as in Heift's student model, is not built.
2. **Pedagogic rank, not only structural rank.** Heift ranks by what the learner can fix first. Ours already puts
   structure (commas, verb position) before agreement. Keep it, but let an exercise override the order, for example
   a Perfekt puzzle ranking `participle_form` first.
3. **Suppression.** Allow a puzzle or grammar point to mute groups it is not teaching (a case drill need not
   report a comma).

## Coverage table

External categories are MERLIN's top-level tags (`G_` grammar, `O_` orthography, `V_` vocabulary, `P_`
pragmatics, `S_` style) plus the Heift classes. Falko was not read directly.

| External category | Our group(s) | Coverage | Example (A1-A2) |
| --- | --- | --- | --- |
| G_Art: article choice, gender | `wrong_article`, `wrong_gender` | covered | *Ich sehe der Mann.* |
| G_Art: missing article | `missing_element` (article message for Vietnamese speakers) | covered | *Ich habe Hund.* |
| G_Inflect_noun: plural, weak noun, dative -n | `plural_form`, `weak_noun`, `dat_plural_n` | covered | *Ich habe zwei Kind.* |
| G_Inflect_adj: adjective endings | `adjective_ending` + weak/mixed/strong | covered | *Ich habe ein klein Hund.* |
| G_Inflect_verb: person, stem change, irregular | `wrong_conjugation`, `wrong_person` | covered | *Er fahrt nach Hanoi.* |
| G_Agr: subject-verb, noun-adjective | `wrong_conjugation`, `plural_verb`, `adjective_ending` | covered | *Wir geht heim.* |
| Case government, nominative/accusative/dative | `wrong_case` | covered | *Ich helfe dich.* |
| G_Prep: wrong preposition, case after preposition | `wrong_preposition`, `wrong_case` | covered | *Ich warte für den Bus.* |
| G_Verb_compl: auxiliary, participle form, position | `wrong_auxiliary`, `participle_form`, `participle_position` | covered | *Ich habe nach Hause gegangen.* |
| G_Verb_compl: modal + infinitive | `verb_position` | covered | *Ich kann schwimmt.* |
| G_Wo main clause: V2, inversion | `verb_position` | covered | *Heute ich gehe zur Schule.* |
| G_Wo subordinate clause: verb last | `sub_verb_position` | covered | *Ich weiß, dass er kommt heute.* |
| G_Wo: middle field, time-manner-place | `word_order` | covered (clear A1 mistakes only) | *Ich gehe nach Hause heute.* |
| G_Wo: position of *nicht* | `negation` | covered | *Ich nicht verstehe.* |
| G_Neg: *nicht* versus *kein* | `negation` | covered | *Ich habe nicht Geld.* |
| G_Conj: connectors, conjunction type | `wrong_conjunction`, `joining_word` | covered | *Ich bleibe, weil es regnet nicht.* |
| G_Refl: reflexive pronoun | `missing_element` + reflexive slot | covered | *Ich freue mich auf Urlaub.* |
| G_Valency: missing or extra complement | `missing_element`, `extra_word` | covered | *Ich besuche.* |
| Omitted copula or subject (isolating-language transfer) | `missing_element` (`missing_sein` message) | covered for *sein*; a missing subject is still generic | *Ich Student.* |
| Tense choice: present for past, Perfekt for present | `wrong_meaning` (`past_tense` message) | covered when the goal names the past | *Gestern ich gehe ins Kino.* |
| Imperative forms | `imperative_form`, `verb_position` | covered | *Du komm her!* |
| Modal past, *es gab* | `wrong_conjugation`, `verb_position`, `wrong_case`, `wrong_meaning` (`es_gab`) | covered | *Es gab gestern ein Unfall.* |
| P_Request, politeness | `wrong_meaning` (`polite_form`, `polite_scope`) | covered when the goal is polite | *Ich will einen Kaffee.* |
| S_Form: address *du* vs *Sie* | `wrong_meaning` (goal person), `imperative_form` | partly (no message of its own) | *Können du mir helfen?* to a stranger |
| Quantity words (*viel/viele*, *ein bisschen*) | `adjective_ending` (`quantity` message) | partly: *viel/viele* covered; *wenig* is not in the lexicon and *ein bisschen Zeit* is rejected as `extra_word` | *Ich habe viel Freunde.* |
| Questions: W-word, verb position | `question_word`, `question_verb_position` | covered | *Wo du wohnst?* |
| Comparison | `comparative_form`, `comparison_word` | covered | *Er ist größer wie ich.* |
| O_Capit: noun capitalisation | none | not applicable (tiles are fixed) | *ich habe einen hund* |
| O_Graph / O_Punct: spelling, commas | comma groups only | not applicable except commas | |
| V_: wrong word, collocation, false friend | `wrong_meaning` | partly (only inside a puzzle's goal) | *Ich mache einen Kaffee.* |
| Adverb placement: *gern*, *auch*, *schon* | `verb_position`, `word_order` | partly: *gern* covered; *auch* and *schon* only before the verb; *es* placement not checked | *Ich gern spiele Fußball.* |

## Vietnamese and isolating-language learners

The only German-specific source found (Nguyen 2018, B1) sorts errors into transfer from the first or another
foreign language and errors internal to German. Other work on isolating-language learners supports the pattern the
table assumes, though I did not confirm it for German in the sources I could open:

- no inflection in the first language, so endings (verb person, case, plural, adjective) are dropped or guessed;
- no articles, so articles are omitted or the wrong gender is used;
- no copula before an adjective or noun, so *Ich Student* and *Er müde* appear;
- no tense marking, so time words carry the tense and the verb stays in the present;
- topic-comment order, so the verb drifts from position two.

Most of this is already caught by `missing_element`, `wrong_conjugation` and `verb_position`. Phase L added messages
for Vietnamese speakers for a missing *sein* (`missing_sein`) and *nicht* before the verb (`negation_vietnamese`).

## Ranked list of gaps worth adding

Done (2026-12-02): negation and middle-field order (phase L), tense and polite messages (phases I and J), the missing
*sein* message, *viel/viele*, and stepped feedback (the old ranks 1, 2 and 7, and most of 3, 4 and 6). Imperative (H),
modal past and *es gab* (I) and polite forms (J), which match the MERLIN pragmatics and verb-form tags, are built too.

Still open:

| Rank | Gap | Effort | Phase |
| --- | --- | --- | --- |
| 1 | *ein bisschen* and *wenig* before a noun | Small checker change, lexicon entry, a few puzzles | Not planned |
| 2 | Placement of *auch* and *schon* in the middle field | Checker change | Not planned |
| 3 | A message of its own for *du* versus *Sie* | Content only if the goal carries the person | Not planned |
| 4 | Per-puzzle suppression and rank override | Checker change | Not planned |
| 5 | Per-learner history across puzzles | Frontend/progress change | Not planned |

Orthography tags do not apply to a tile game.

## Sources

- Heift research page: https://www.sfu.ca/~heift/research.html
- Heift, E-Tutor review (Springer): https://link.springer.com/10.1007/s40593-015-0061-0 (not readable)
- Heift, Darmstadt PDF: https://tuprints.ulb.tu-darmstadt.de/12151/1/zif-2860-heift.pdf (not readable)
- Heift, W99-0409: https://preview.aclanthology.org/author-url/W99-0409.pdf (not readable)
- Heift, Multiple Learner Errors and Meaningful Feedback (CALICO), abstract only:
  https://journal.equinoxpub.com/Calico/article/view/17072
- MERLIN annotation scheme: https://lt.eurac.edu/merlin/docs/MERLIN-annotation-scheme.pdf
- Boyd et al. 2014, MERLIN and Falko error annotation (LREC): https://ufal.mff.cuni.cz/~hana/bib/boyd-etal-2014-lrec.pdf
  (found, not read)
- Nguyen, Intralingual interferences, Vietnamese learners of German at B1:
  https://so03.tci-thaijo.org/index.php/jletters/article/view/158844 (abstract only)
- Errors with inflected adjectives, VNU-ULIS students: https://vjol.info.vn/NCNN/article/view/113556 (abstract only)
