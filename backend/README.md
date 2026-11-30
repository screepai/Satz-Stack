# Satz Stack backend

German learning for Vietnamese A1–A2 learners: Wort Rescue, Satz Rows, Misaki chat and voice,
classroom rooms, ranked runs, races and PvP, plus grammar-point practice, a der/die/das drill, listening
practice and sync codes. The game is live at https://satz.screepai.moe. Vietnamese and English are display languages;
the checked learning content is always German.

Use Python 3.12 or newer. From this directory:

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe scripts/generate_bank_de.py
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider
.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000
```

The generator expands the 16 authored templates in content/templates_de/, checks every sentence and
distractor, and requires at least 20 primary variants per template and per topic/tier cell. Every template
block names one of the 14 grammar points in content/grammar_points.yaml (`grammar`), and the bank stores it.
The committed bank has 1,360 playable puzzles and 376 debug-only forms.
It writes a temporary bank and atomically replaces data/puzzles_de.sqlite only after coverage passes.
See [the template format](content/templates_de/README.md) for authoring instructions.

SYNTAX_STACK_DB selects a German bank. SYNTAX_STACK_LEVELS selects scenes, which must have
kind: satz. Only d1–d5 ship with the application. All SYNTAX_STACK_* environment names remain stable.
Ranked and room files retain their names and locations, including the directory fallback from
SYNTAX_STACK_CUSTOM_DB. Custom German sets use that variable for their database (default
data/custom.sqlite), retain sentences for 30 days, and allow 10 creations per client per hour.
POST /api/custom/sets accepts {text, level}: one to five German main clauses (one per line or separated by
full stops, at most 120 characters each and 600 in all, each optionally followed by one weil/dass clause
after a comma, the Perfekt allowed), made only of words in the lexicon. The grammar
checker verifies every generated puzzle and wrong option without code execution or AI; the set also gets a
Satz Rows scene served as c-<set_id> through the normal /api/rows/levels endpoints. Shared
GET /api/custom/sets/{set_id}?level=intermediate hides the source text; old Python sets return 404.
See ../docs/api-contract.md.
POST /api/misaki/puzzle lets Misaki write such a set (or build one from recent mistakes with from_puzzles);
every sentence still goes through the same checker and the same rate limit.

New in this tree: GET /api/grammar-points and the `grammar` filter of POST /api/puzzle/next;
GET /api/drill/articles; `listen` on POST /api/puzzle/next with `speech` and `speech_audio` and
GET /api/listen/{token}.wav (app/listen_tts.py: Piper 1.8.0, GPL-3.0-or-later, run on the server only, with the
CC0 Thorsten medium voice; needs SATZ_LISTEN_SECRET, SATZ_TTS_VOICE and SATZ_TTS_CACHE, see
../docs/operations.md); sync codes under /api/sync (app/sync.py, database SATZ_SYNC_DB, default sync.sqlite
beside the custom database); rooms from a custom set (`set_id`) and CSV exports (app/room_exports.py, header
X-Teacher-Key). The level switch has two choices (Dễ = beginner, Chuẩn = intermediate); the API still accepts
`advanced`, and ranked boards merge it into Chuẩn.

The optional tutor uses SYNTAX_STACK_TUTOR_URL and SYNTAX_STACK_TUTOR_TOKEN for n8n, or
SYNTAX_STACK_GEMINI_API_KEY for the direct provider. Both use the same German prompts and native chat
tools. Checked game evidence determines correctness; Misaki explains it. Existing cache, quota,
voice tickets, speech translation and pronunciation features remain available.

Tests use the German bank and isolate player databases. In Windows impersonation environments where
pytest's private temp-directory permissions prevent access, opt into the test-only workaround:

```powershell
$env:PYTEST_ADDOPTS='-p scripts.test_temp'
.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider
```

The workaround creates ordinary temporary directories inside backend/.test-temp/; production never
loads it. It does not change existing directory permissions.

## More documentation

- [../README.md](../README.md): project overview and quick start.
- [../docs/architecture.md](../docs/architecture.md): components, state ownership, trust boundaries.
- [../docs/validator-and-safety.md](../docs/validator-and-safety.md): the grammar checker, error groups, Misaki's safety rules and quotas.
- [../docs/puzzle-bank.md](../docs/puzzle-bank.md) and [content/templates_de/README.md](content/templates_de/README.md): the German bank and how to author templates.
- [../docs/syntax-rows.md](../docs/syntax-rows.md): Satz Rows scenes (the file keeps its old name).
- [../docs/operations.md](../docs/operations.md): environment variables, tests, deployment, listening audio.
- [../docs/api-contract.md](../docs/api-contract.md): the HTTP contract.
- [MIGRATION_REPORT.md](MIGRATION_REPORT.md) and [GREP_REPORT.md](GREP_REPORT.md): what step 5 removed and why a few old names remain.
