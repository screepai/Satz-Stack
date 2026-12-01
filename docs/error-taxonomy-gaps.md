# Error taxonomy gaps

Comparison of the checker's mistake groups (`PRIORITY` in `backend/app/checker.py`, names in
`backend/content/mistakes_de.yaml` and `mistake_labels.yaml`) with published German learner-error work.
Written 2026-12-01 as a research note, not a decision.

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

1. **Per-group history.** The mistakes review already records groups. Count repeats per group and switch the message
   from a short hint (group label) to the full rule after the second miss, and to the corrected form after the
   third. Content: one extra short-hint string per group. Code: a counter in the existing progress store.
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
| G_Art: missing article | `missing_element` | partly (no named "article missing" message) | *Ich habe Hund.* |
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
| G_Wo: middle field, time-manner-place | none | missing | *Ich gehe nach Hause heute.* |
| G_Wo: position of *nicht* | none | missing | *Ich nicht verstehe.* |
| G_Neg: *nicht* versus *kein* | none | missing | *Ich habe nicht Geld.* |
| G_Conj: connectors, conjunction type | `wrong_conjunction`, `joining_word` | covered | *Ich bleibe, weil es regnet nicht.* |
| G_Refl: reflexive pronoun | `missing_element` + reflexive slot | covered | *Ich freue mich auf Urlaub.* |
| G_Valency: missing or extra complement | `missing_element`, `extra_word` | covered | *Ich besuche.* |
| Omitted copula or subject (isolating-language transfer) | `missing_element` | partly (works, but message is generic) | *Ich Student.* |
| Tense choice: present for past, Perfekt for present | `wrong_meaning` | partly (one message for all) | *Gestern ich gehe ins Kino.* |
| Imperative forms | none yet | missing, planned H | *Du komm her!* |
| Modal past, *es gab* | none yet | missing, planned I | *Ich musste gestern arbeitst.* |
| P_Request, politeness | none yet | missing, planned J | *Ich will einen Kaffee.* |
| S_Form: address *du* vs *Sie* | none | missing | *Können du mir helfen?* to a stranger |
| Zero-article and quantity words (*viel/viele*, *ein bisschen*) | none | missing | *Ich habe viel Freunde.* |
| Questions: W-word, verb position | `question_word`, `question_verb_position` | covered | *Wo du wohnst?* |
| Comparison | `comparative_form`, `comparison_word` | covered | *Er ist größer wie ich.* |
| O_Capit: noun capitalisation | none | not applicable (tiles are fixed) | *ich habe einen hund* |
| O_Graph / O_Punct: spelling, commas | comma groups only | not applicable except commas | |
| V_: wrong word, collocation, false friend | `wrong_meaning` | partly (only inside a puzzle's goal) | *Ich mache einen Kaffee.* |
| Adverb and *es* placement, *gern*, *auch*, *schon* | none | missing | *Ich gern spiele Fußball.* |

## Vietnamese and isolating-language learners

The only German-specific source found (Nguyen 2018, B1) sorts errors into transfer from the first or another
foreign language and errors internal to German. Other work on isolating-language learners supports the pattern the
table assumes, though I did not confirm it for German in the sources I could open:

- no inflection in the first language, so endings (verb person, case, plural, adjective) are dropped or guessed;
- no articles, so articles are omitted or the wrong gender is used;
- no copula before an adjective or noun, so *Ich Student* and *Er müde* appear;
- no tense marking, so time words carry the tense and the verb stays in the present;
- topic-comment order, so the verb drifts from position two.

Most of this is already caught by `missing_element`, `wrong_conjugation` and `verb_position`. The gap is wording:
those groups give one message where a Vietnamese-specific hint ("German needs *sein*") would help.

## Ranked list of gaps worth adding

| Rank | Gap | Effort | Phase |
| --- | --- | --- | --- |
| 1 | Negation: *nicht* versus *kein*, and the place of *nicht* | Checker change (new group, goal flag) plus content | Later, a small own phase; the most frequent A1-A2 gap we lack |
| 2 | Tense choice message: split `wrong_meaning` into past, polite and mood variants | Content only (messages keyed by goal flag) | I and J as already planned; H for mood |
| 3 | Named messages for article-missing and copula-missing (Vietnamese hint) | Content only, small checker change to pass the role | Now |
| 4 | Middle-field order (time-manner-place, adverbs *gern*, *auch*, *schon*) | Checker change | Later |
| 5 | *du* versus *Sie* address | Content only if the goal carries the person | J, with the polite forms |
| 6 | Quantity words (*viel/viele*, *wenig*) | Content only, a few lexicon entries | Later |
| 7 | Per-group repeat counter that escalates hint to rule to answer | Frontend/progress change, content strings | Now or with K |
| 8 | Per-puzzle suppression and rank override | Checker change | Later |

Imperative (H), modal past and *es gab* (I) and polite forms (J) are already planned and match the MERLIN
pragmatics and verb-form tags. Orthography tags do not apply to a tile game.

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
