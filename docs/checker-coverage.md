# A1/A2 checker coverage

This release baseline covers German tile exercises built from the supported lexicon. It
includes goal-aware grading, learner feedback, and the custom-set input defined in the API
contract. The Goethe inventories guide the choice of examples. [Custom sets API](api-contract.md#post-apicustomsets)
[Goethe Start Deutsch 1 inventory](https://www.goethe.de/pro/relaunch/prf/de/Pruefungsziele_Testbeschreibung_A1_SD1.pdf#page=55)
· [Goethe Fit in Deutsch A2 grammar inventory](https://www.goethe.de/pro/relaunch/prf/de/Pruefungsziele_Testbeschreibung_A2_Fit2.pdf#page=105)

## What the tests exercise

Each row names constructions with regression coverage. A passing test proves the readings it
exercises.

| Area | Examples covered | Regression tests |
| --- | --- | --- |
| A1 verb forms and clause order | Present agreement, separable particles, modals, yes/no and W-questions, position of the finite verb and negation | `test_satz.py`, `test_word_order.py`, `test_questions.py`, `test_negation.py` |
| A1 noun phrases and prepositions | Definite, indefinite, negative and possessive articles, plural, nominative/accusative/dative, location vs. direction | `test_satz.py`, `test_checker_followup.py`, `test_taxonomy_gaps.py` |
| A1 dates, schedules and amounts | `Heute ist Montag`, `Heute ist der dritte April`, `am 5. Mai`, `um halb acht`, `um 18.30 Uhr`, `von Montag bis Freitag`, `nächste Woche`, `hundert Euro`, and corrections for invalid days, times and adjective endings | `test_taxonomy_gaps.py`, `test_everyday_german.py` |
| A1/A2 everyday constructions | `Mir ist kalt`, `Es geht mir gut`, `Ich gehe einkaufen`, `Ich habe nichts zu tun`, `Ich warte auf dem Bahnsteig auf den Zug`; goal-sensitive case and meaning | `test_taxonomy_gaps.py`, `test_everyday_german.py` |
| A2 verb forms and complements | Perfekt, selected Präteritum including `kam` and `sagte`, du/ihr/Sie imperatives, polite requests, and known verbs with fixed prepositions | `test_perfekt.py`, `test_past_modals.py`, `test_imperative.py`, `test_polite.py`, `test_everyday_german.py` |
| A2 noun and adjective phrases | Indefinites, demonstratives, `beide` and `jeder`, attributive endings, selected comparisons, and genitive phrases including `Annas Rucksack` and `Max’ Bruder` | `test_taxonomy_gaps.py`, `test_adjectives.py`, `test_genitive.py`, `test_everyday_german.py` |
| A2 connections and questions | `weil`, `dass`, `wenn`, `ob`, coordinated clauses, `deshalb`, `dann`, prepositional questions and `wie lange` | `test_weil.py`, `test_clauses.py`, `test_joining.py`, `test_everyday_german.py` |
| Custom sets | Sentence splitting and punctuation, preservation of the intended goal, verified wrong options, playable Rows, and distinct errors for unsupported constructions and unknown words | `test_custom_puzzles.py`, `test_taxonomy_gaps.py`, `test_everyday_german.py` |

## Vocabulary review

The review took distinct headword spellings extracted from the alphabetical sections and
ran them through the checker’s vocabulary validation. The totals measure recognition in this
extraction. Inflected sentences and the thematic sections require their own checks.
[Goethe A1 word list](https://www.goethe.de/pro/relaunch/prf/de/A1_SD1_Wortliste_02.pdf)
· [Goethe A2 word list](https://www.goethe.de/pro/relaunch/prf/de/Goethe-Zertifikat_A2_Wortliste.pdf)

| List | Single-word spellings recognized | Multiword entries with known tokens |
| --- | ---: | ---: |
| A1 | 659 of 665 | 9 of 12 |
| A2 | 1,129 of 1,144 | 18 of 24 |

The review added usage tests for `beide`, `jeder`, `besonders`, `mal` and the spelling `Klub`.
Remaining entries to review include everyday expressions such as `ein paar` and `recht haben`,
standalone greetings, abbreviations, and extraction artifacts such as `FahrRad`. The numbers
describe lexical recognition and give a starting point for sentence-level coverage.

Custom sets accept a main clause with an optional trailing `weil`, `dass`, `wenn` or `ob` clause.
They preserve the calendar date and a possessor’s name before its noun in the exercise goal.
Possessive names come from the supported lexicon. The tile checker handles additional clause shapes that the
custom generator still needs to preserve when it builds an exercise goal.

## Release check

Remaining vocabulary review and custom-generator goal preservation are tracked as Q6/Q7 in
[open-questions.md](open-questions.md). The recognition figures above describe the original review extraction;
this documentation reconciliation did not rerun that external word-list analysis.

Add a reviewed correct example and a plausible mistake for each gap to
[`test_everyday_german.py`](../backend/tests/test_everyday_german.py). Use the expected feedback
group and corrected tile when the error has a specific repair. For a custom-set change,
exercise the public endpoint and verify that the resulting puzzle and Rows solution pass.
Run the release checks in [Operations](operations.md#5-tests), which also check every authored
answer and distractor and compare the shipped bank with a fresh build.

Use this A1/A2 regression baseline when adding B1. Start by auditing B1 examples for
constructions such as the passive, future
with `werden`, and causative `lassen`. Give each supported construction its own correct and
incorrect examples and rerun the A1/A2 checks.
