# Misaki's starter teaching library

The shipped library contains 20 short English/Vietnamese notes grounded in
[Grimm Grammar](https://coerll.utexas.edu/gg/), a reference for beginning German learners by
Zsuzsanna Abrams and contributors at The University of Texas at Austin / COERLL.
COERLL lists it as [CC BY](https://coerll.utexas.edu/coerll/materials/license/cc-by/), and the source
pages link to [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Full contributor credits are on the [original credits page](https://coerll.utexas.edu/gg/gr/credits.html).

Selected on 2026-12-04 for Misaki's beginner German scope. These are condensed adaptations with
Vietnamese translations and new neutral examples. Exercises, answer keys, media, navigation and
fairy-tale narratives were omitted. The adaptations use CC BY 4.0; no endorsement by UT Austin or
the original authors is implied. The notes are teaching references, not a complete course or a
CEFR-certified syllabus. The deterministic checker still decides game correctness.

| Teaching note | Original reference |
| --- | --- |
| Noun gender | [Genus der Substantive](https://coerll.utexas.edu/gg/gr/no_02.html) |
| Plurals | [Der Plural](https://coerll.utexas.edu/gg/gr/no_03.html) |
| Articles | [Bestimmte und Unbestimmte Artikel](https://coerll.utexas.edu/gg/gr/det_01.html) |
| Accusative | [Der Akkusativ](https://coerll.utexas.edu/gg/gr/cas_03.html) |
| Dative | [Der Dativ](https://coerll.utexas.edu/gg/gr/cas_07.html) |
| Location versus destination, im/ins | [Wechselpräpositionen](https://coerll.utexas.edu/gg/gr/cas_09.html) |
| Nicht and kein | [Negation](https://coerll.utexas.edu/gg/gr/con_02.html) |
| Und, aber, oder, denn, sondern | [Koordinierende Konjunktionen](https://coerll.utexas.edu/gg/gr/con_03.html) |
| Weil, dass, wenn, ob | [Subordinierende Konjunktionen](https://coerll.utexas.edu/gg/gr/con_04.html) |
| Present-tense conjugation | [Das Präsens](https://coerll.utexas.edu/gg/gr/v_02.html) |
| Separable verbs | [Trennbare Verben](https://coerll.utexas.edu/gg/gr/v_04.html) |
| Modal verbs and negated obligations | [Modalverben](https://coerll.utexas.edu/gg/gr/vm_01.html) |
| Perfect tense | [Das Perfekt](https://coerll.utexas.edu/gg/gr/vcp_01.html) |
| Regular past participles | [Regelmäßige Verben](https://coerll.utexas.edu/gg/gr/vcp_02.html) |
| Perfect with sein | [Unregelmäßige Verben mit Sein](https://coerll.utexas.edu/gg/gr/vcp_04.html) |
| Questions | [Fragen](https://coerll.utexas.edu/gg/gr/con_05.html) |
| Main-clause and question word order | [Wortstellung](https://coerll.utexas.edu/gg/gr/con_06.html) |
| Clock time and day periods | [Die Uhrzeiten](https://coerll.utexas.edu/gg/gr/cas_04.html) |
| Weekdays and recurrence | [Die Tage der Woche](https://coerll.utexas.edu/gg/gr/cas_05.html) |
| Months and dates | [Monate und die Jahreszeiten](https://coerll.utexas.edu/gg/gr/cas_06.html) |

The reviewable source of truth is `backend/content/misaki_library.json`; there is no runtime web
scraper. Each chunk's `source` maps to an entry in `sources`, with shared attribution in `attribution`.
When changing a note, check its reference, preserve its source ID and attribution, and run
`python -m pytest tests/test_misaki_rag.py` from `backend`. Retrieval checks cover representative
German, English and Vietnamese queries, including unaccented Vietnamese. Source citation in an AI
reply is model-generated; the original links and attribution remain available in this document and
the chat footer.

Your own PDF/DOCX/TXT/Markdown imports stay separate in the writable data directory and are combined
with the starter notes. Import and deployment instructions are in [Misaki chat](misaki-chat.md#owner-managed-teaching-library).
Removing an owner import cannot remove these shipped references. No live Gemini validation or
production deployment is implied by adding the library.
