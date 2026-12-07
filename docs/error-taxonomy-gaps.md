# Error taxonomy gaps

Comparison of the checker's mistake groups (`PRIORITY` in `backend/app/checker.py`, names in
`backend/content/mistakes_de.yaml` and `mistake_labels.yaml`) with published German learner-error work.
Written 2026-12-01 as a research note, not a decision. Coverage and the ranked list updated 2026-12-02, after phases
D to L; the rows that changed were tried with `check_sentence` (some examples shortened).

## Reading limits

Remaining evidence gaps are tracked as Q9 in [open-questions.md](open-questions.md); the implemented feedback work below (including habit decay after successful passes, Q8) is resolved.

The three downloaded papers were read on 2026-12-02, including the examples and tables in the Darmstadt paper.
The SFU thesis remains unreviewed. The MERLIN tag list below comes from the annotation scheme PDF. I found no study
I could open on Vietnamese A1-A2 learners of German, only one on B1; one A1-A2 study is cited but not found (see Sources).

## How Heift ranks and words feedback

- **Choosing a reading and a correction.** Heift & McFetridge (1999, pp. 58–60) first choose an interpretation,
  then select one error to report. Exercise focus and learner history can affect priority. Their most specific
  example identifies the affected article and explains which preposition governs its case. Our `focus` and
  `quiet` reorder the issues in an already selected reading.
- **Observed error frequencies.** Heift (2001, PDF pp. 10–12, Tables 1–3) reports 1,906 errors from 33 students
  practising 120 introductory exercises. Of the 1,352 grammar errors, 21.5% involved direct objects, 20.6%
  subject–verb agreement and 17.3% dative prepositional phrases. The paper notes that learners encountered some
  constructions more often. These figures describe that exercise set. Table 1 separately counts 150 task errors,
  including grammatical answers that change the intended person or number.
- **Learner history and help.** E-Tutor tracks successful and unsuccessful uses of each construction, leaves
  absent constructions unscored and links an error to the inflection table for the word involved. Prior
  submissions retain their help links. Later, exercise-specific error profiles informed hints shown before
  an attempt (Heift 2016, pp. 494–498).

What we could adopt:

1. **Stepped feedback** (built in phase L, per puzzle or scene row): the hint on the first miss of a group, the rule and
   card link on the second, a "Show answer" button on the third (`hints.stepped_feedback`). A learner's
   repeated groups (3 of the last 40 mistakes, kept in the browser) skip straight to the rule, and return to normal
   stepped feedback once the mapped grammar achieves 3 consecutive verified passes after the latest mistake
   (`frontend/js/step-feedback.js`).
2. **Pedagogic rank, not only structural rank.** Built: a goal may carry `focus`, a list of groups to report first. Perfekt,
   case, word-order and adjective blocks use it.
3. **Suppression.** Built in a weaker form: `quiet` reports the listed groups last but never hides them. Blocks that do
   not teach commas list `missing_comma`.

## Findings from the three downloaded papers

1. **Preserve subject number in the task.** The Berlin transformation previously gave full credit for
   both *Wohnt sie in Berlin?* and *Wohnen sie in Berlin?* despite the singular source *Sie wohnt in Berlin*.
   This mirrors the task error in Heift (2001, PDF p. 11, example 4). Its goal now names singular *sie*, and
   the second answer gets a meaning hint explaining that the question asks about one woman. Plural goals
   can name “they”. Both questions pass when the exercise leaves number open.
2. **Use the intended objects to select a repair.** For *Ich gebe ihn das Buch* with goal
   `{subj: ich, verb: geben, obj: ihm, obj2: {noun: Buch, det: def}}`, the checker previously suggested
   changing *das* to *dem*. When assigning the objects, the checker now prefers the goal's roles among
   readings with the same number of errors. It highlights *ihn*, expects *ihm* and accepts *Ich gebe ihm das Buch*.
   In the 1999 ambiguity example (p. 58), *Sie liebt er* still passes with *er* as subject. A goal asking
   for “she loves him” points to *er* and expects *ihn*.
3. **Explain the article ending.** For *Ich helfe keinen Mann*, the rule now identifies *helfen* as the
   reason for dative and links to the dative card. On reveal the expected form is *keinem*. In
   *Der Zeit ist gut*, the rule explains both the feminine gender of *Zeit* and its role as the
   nominative subject. The unrevealed hint leaves the learner to choose the ending.
4. **Give a specific first hint.** On the Berlin puzzle, *Wohnen du in Berlin?* now gets a short
   cue to check the verb ending for *du* in the learner's language. The second miss gives the agreement
   rule and card. Successful skill uses now clear habit acceleration again: once the mapped grammar point
   reaches 3 consecutive verified passes after the latest mistake for that group (`step-feedback.js`),
   stepped feedback resets from starting at the rule back to the gentle first hint.

As a coverage check, the 1999 multi-error example (p. 59), adapted to fixed tiles with the correctly spelled
*gespielt*, yields four issues: finite verb position, participle position, the form of *Kindern* as subject,
and the article after *mit*. Correcting all four gives *Heute haben die Kinder mit dem Auto gespielt*, which
passes. These examples support improving goal matching and feedback before adding more top-level error groups.

## Coverage table

External categories are MERLIN's top-level tags (`G_` grammar, `O_` orthography, `V_` vocabulary, `P_`
pragmatics, `S_` style) plus the Heift classes. Falko was not read directly.

| External category | Our group(s) | Coverage | Example (A1-A2) |
| --- | --- | --- | --- |
| G_Art: article choice, gender | `wrong_article`, `wrong_gender` | covered | *Ich sehe der Mann.* |
| G_Art: missing article | `missing_element` (article message for Vietnamese speakers) | covered | *Ich habe Hund.* |
| G_Inflect_noun: plural, weak noun, dative -n | `wrong_case` (`plural_form`, `weak_noun`, `dat_plural_n` messages) | covered | *Ich spiele mit den Kinder.* |
| G_Inflect_adj: adjective endings | `adjective_ending` + weak/mixed/strong | covered | *Ich habe ein klein Hund.* |
| G_Inflect_verb: person, stem change, irregular | `wrong_conjugation`, `wrong_person` | covered | *Er fahrt nach Hanoi.* |
| G_Agr: subject-verb, noun-adjective | `wrong_conjugation`, `plural_verb`, `adjective_ending` | covered | *Wir geht heim.* |
| Case government, nominative/accusative/dative | `wrong_case` | covered | *Ich helfe dich.* |
| G_Prep: wrong preposition, case after preposition | `wrong_preposition`, `wrong_case` | covered (a wrong preposition mostly with a goal; *warten für* plus a vehicle also without) | *Ich warte für den Bus.* |
| G_Verb_compl: auxiliary, participle form, position | `wrong_auxiliary`, `participle_form`, `participle_position` | covered | *Ich habe nach Hause gegangen.* |
| G_Verb_compl: modal + infinitive | `verb_position` | covered | *Ich kann schwimmt.* |
| G_Wo main clause: V2, inversion | `verb_position` | covered | *Heute ich gehe zur Schule.* |
| G_Wo subordinate clause: verb last | `sub_verb_position` | covered | *Ich weiß, dass er kommt heute.* |
| G_Wo: middle field, time-manner-place | `word_order` | covered (clear A1 mistakes only) | *Ich gehe nach Hause heute.* |
| G_Wo: position of *nicht* | `negation` | covered | *Ich nicht verstehe.* |
| G_Neg: *nicht* versus *kein* | `negation` | covered | *Ich habe nicht Geld.* |
| G_Conj: connectors, conjunction type | `wrong_conjunction`, `joining_word` | covered | *Ich bleibe, weil es regnet nicht.* |
| G_Refl: reflexive pronoun | `missing_element` + reflexive slot | covered | *Ich freue mich auf Urlaub.* |
| G_Valency: missing or extra complement | `missing_element` (`object_required`), `extra_word` | covered for verbs that always need an object; others when the goal names it | *Ich besuche.* |
| Omitted copula or subject (isolating-language transfer) | `missing_element` (`missing_sein` message) | covered (*sein*, and a missing subject has its own message) | *Ich Student.* |
| Tense choice: present for past, Perfekt for present | `wrong_meaning` (`past_tense` message) | covered when the goal names the past | *Gestern ich gehe ins Kino.* |
| Imperative forms | `imperative_form`, `verb_position` | covered | *Du komm her!* |
| Modal past, *es gab* | `wrong_conjugation`, `verb_position`, `wrong_case`, `wrong_meaning` (`es_gab`) | covered | *Es gab gestern ein Unfall.* |
| P_Request, politeness | `wrong_meaning` (`polite_form`, `polite_scope`) | covered when the goal is polite | *Ich will einen Kaffee.* |
| S_Form: address *du* vs *Sie* | `wrong_meaning` (`address`), `imperative_form` | covered (`address` message) when the goal names the person | *Kannst du mir helfen?* to a stranger |
| Quantity words (*viel/viele*, *ein bisschen*) | `adjective_ending` (`quantity` message) | covered | *Ich habe viel Freunde.* |
| Questions: W-word, verb position | `question_word`, `question_verb_position` | covered | *Wo du wohnst?* |
| Comparison | `comparative_form`, `comparison_word` | covered | *Er ist größer wie ich.* |
| O_Capit: noun capitalisation | none | not applicable (tiles are fixed) | *ich habe einen hund* |
| O_Graph / O_Punct: spelling, commas | comma groups only | not applicable except commas | |
| V_: wrong word, collocation, false friend | `wrong_meaning` | partly (only inside a puzzle's goal) | *Ich mache einen Kaffee.* |
| Adverb placement: *gern*, *auch*, *schon* | `verb_position`, `word_order` | covered for clear mistakes: *gern*, *auch*, *schon*, and object *es* after a time word | *Ich gern spiele Fußball.* |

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

Also done (2026-12-02): *ein bisschen* and *wenig* before a noun, *auch* and *schon* after the object (clear mistakes
only), the *du*/*ihr*/*Sie* message, `focus` and `quiet` lists on a goal (reporting order only; they never accept a wrong
sentence), and a per-learner history of mistake groups kept in the browser.

Then done (2026-12-02): *ein bisschen* before an adjective or alone, object *es* after a time word, number words *zwei* to
*zwanzig*, the tens to *fünfzig* and *hundert* (with clock times and ages), own messages for noun endings, a missing
subject and a missing object, *auch*/*schon* around a closing verb part (clear mistakes only), and `focus` and `quiet` on
the blocks that use them.

### Resolved on 2026-12-02

- **Vocabulary and context.** The checker distinguishes *kennen* for acquaintance with a named person from *wissen*
  for facts. Generated exercises capture vocabulary, tense, polite verb forms, quantities and explicit forms of
  address from their source sentence. A context-free sentence can have several valid meanings or registers.
  Prompts and source sentences supply the intended choice when the exercise grades one.
- **Learner history.** In solo practice, a recurring mistake can select between equally small inflection repairs
  for the same object. For *Ich helfe der Mädchen*, the default is plural *den Mädchen*. A history of article
  errors can select singular *dem Mädchen*. An authored plural goal still selects *den Mädchen*. Both readings
  reject the original submission. Existing hint steps still use recent mistakes to decide when to show the rule.
- **Everyday expressions.** The checker accepts *um halb acht*, *hundert Euro*, *alles* and *viel zu tun*, including
  half-hour phrases in first position, the dative in *mit hundert Euro*, and *viel zu tun* in a subordinate clause.
  The four expressions are now in tile and listening exercises.

### A1/A2 follow-up

- **Dates, times, and amounts.** The checker accepts weekdays, *im Mai*, *am ersten Mai*, and *am 5. Mai*.
  It handles spoken quarter-hours, hours with minutes, and digital times. It rejects invalid times such as
  *um hundert Uhr* and out-of-range dates such as *am 31. Februar*. Numeric and spelled prices can satisfy
  the same goal.
- **Everyday constructions.** *Es geht mir gut*, *Wie geht es Ihnen?*, *Es tut mir leid*, and *Ich spreche
  gut Deutsch* pass. *Ich weiß Anna in guten Händen* passes, and *Ich weiß Anna* gets the acquaintance cue.
  The *viel zu tun* object is licensed with *haben* and *es gibt*.
- **Pronouns, connectors, and questions.** The checker handles *man*, *jemand*, *etwas*, common plural
  quantifiers, and *dieser/diese/dieses*. It checks verb-second order after *deshalb* and *trotzdem*, and
  checks the preposition and case in *Worauf wartest du?* and *Auf wen wartet ihr?*.
- **Scheduling and everyday phrases.** The checker accepts *von Montag bis Freitag*, *bis morgen*,
  *nächste Woche*, *letztes Jahr*, *nichts zu tun* with *haben* or *es gibt*, and *dann* as a clause connector.
  It checks *kam* and *sagte* for agreement and tense. Custom sets preserve dates and clock times
  containing a period and accept one trailing *wenn* or *ob* clause.
- **Questions.** The checker accepts *Wie lange bleibst du?* and recognizes both statements and
  indirect yes/no questions after *wissen*. Authored goals can still require *dass* or *ob*.
- **Calendar predicates and name possessives.** *Heute ist Montag*, *Heute ist der dritte April*,
  and *Das ist Annas Rucksack* pass in the checker and in custom sets. Date goals accept spoken
  and written ordinals for the same day. Named possessives support both apostrophe forms in
  *Max' Bruder* and give a correction for a missing ending or apostrophe.

The [A1/A2 coverage baseline](validator-and-safety.md#9-a1a2-checker-coverage-and-goethe-vocabulary-baseline) tracks regression tests and the vocabulary review.

Orthography tags do not apply to a tile game.

## Sources

- Heift research page: https://www.sfu.ca/~heift/research.html
- Heift (2016), [Web Delivery of Adaptive and Interactive Language Tutoring: Revisited](https://doi.org/10.1007/s40593-015-0061-0).
- Heift (2001), [Intelligent Language Tutoring Systems for Grammar Practice](https://tuprints.ulb.tu-darmstadt.de/12151/1/zif-2860-heift.pdf).
- Heift & McFetridge (1999), [Exploiting the Student Model to Emphasize Language Teaching Pedagogy in Natural Language Processing](https://aclanthology.org/W99-0409/).
- Heift, Multiple Learner Errors and Meaningful Feedback (CALICO), abstract only:
  https://journal.equinoxpub.com/Calico/article/view/17072
- MERLIN annotation scheme: https://lt.eurac.edu/merlin/docs/MERLIN-annotation-scheme.pdf
- Boyd et al. 2014, MERLIN and Falko error annotation (LREC): https://ufal.mff.cuni.cz/~hana/bib/boyd-etal-2014-lrec.pdf
  (read by Codex 2026-12-02: 2,290 texts, German A1-C1, no first-language breakdown for the beginner texts noted)
- Nguyen Thi Oanh 2018, Intralingual interferences, Vietnamese learners of German at B1:
  https://so03.tci-thaijo.org/index.php/jletters/article/download/158844/118784 (full text read by Codex 2026-12-02: it
  separates first-language transfer from overgeneralisation, regularisation and simplification)
- Hồ 2019, connector errors of Vietnamese students at A1 and A2 (ULIS-VNU): the one A1-A2 study found, known only
  from a citation in https://js.vnu.edu.vn/FS/article/download/4680/4253 (full text not found)
- Errors with inflected adjectives, VNU-ULIS students: https://vjol.info.vn/NCNN/article/view/113556 (abstract only)
