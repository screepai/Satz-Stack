# Frontend handoff: K / H / I / J

Historical backend-to-frontend handoff. The original backend slice did not edit frontend files.

**Status checked 2026-12-04:** the handoff is implemented in `puzzle-modal.js`, `api.js`, `storage.js`,
`grammar-card.js` and the Rows screens: Transform/Reply/Listen panels, spare tiles, four Listen hints,
no-penalty audio replacement, met-grammar tracking, local one-time tips, imperative punctuation and
server grammar-example audio are present. The committed bank has 74 Transform and 50 Reply puzzles;
all scenes d1–d19 and 26 grammar cards exist. The requirements below describe the shipped contract,
not a list of unassigned work. Live speech review and full visual acceptance remain in
[open-questions.md](open-questions.md).

- All new puzzle types use `lines: [{id, text}]` and the existing
  `POST /api/puzzle/{id}/answer` body `order: [{line_id, indent: 0}]`.
  Allow a subset of the tray, because it includes 2–3 spare chunks. Keep IDs unique.
  Score, streak and mistake-review behavior matches the existing tile puzzle flow.
- Transform: show `source`, localized `instruction`, and the meaning `prompt`.
  `unchanged_transform` is its own answer issue (“You haven't changed it yet”).
- Reply: show `bubble` in German, `bubble_translation` on tap, and `prompt` as
  the desired reply meaning. Grade only by the answer endpoint. A grammatical reply
  with a different meaning returns `wrong_meaning`. `speech_audio` plays the bubble
  (null when the server voice is unavailable: no button).
- Listen: show the generic `prompt` and shuffled `lines`, with play and slow-play
  controls using `speech_audio` (`GET /api/listen/{opaque-ticket}.wav`). Use client
  playback speed for slow playback; replays are unlimited. Never synthesize or
  reconstruct a canonical answer locally. There is no initial `speech`, gloss or
  canonical sentence. The answer response returns `listened_text`, localized `gloss`,
  and `speech_audio` after any answer. `solution_code` and explanation retain the
  usual correct/reveal rules.
- Listen hints: request levels 1–4 in order from `GET /api/puzzle/{id}/hint`:
  slow replay, word count, first word, verb. Each response also has `grammar`.
- On audio failure or “I can't listen now”, call
  `POST /api/puzzle/{id}/cant-listen` with the current next-puzzle filters (no scored
  credentials). Replace the current puzzle using its `puzzle` response, retain
  `listen_disabled: true` for the session, and send that flag on subsequent
  `POST /api/puzzle/next` calls. `no_penalty: true` means leave score and streak
  intact; do not submit an incorrect answer or a skipped scored move.
- Send `met_grammar: [card-key, ...]` with next-puzzle requests, recording grammar
  as the learner encounters it. Existing seen puzzle IDs also establish exposure.
  Explicit grammar practice and template selection count as deliberate exposure.
  The backend handles type weights and excludes Listen from ranked/races and duels.
- Store the one-time introductory tip for each new type in localStorage, as decided
  in triage. No backend tip state or new game mode is required.

- Imperative puzzles expose `exclamation: true`; append `!` to the assembled display sentence
  (there is no punctuation tile). The existing `question` flag still appends `?` for questions.
  A level may expose `sentence_exclamations: [boolean, …]` parallel to `sentence_questions`.
- New card keys / grammar filter values are `imperativ`, `praeteritum`, `hoeflichkeit`.
  `imperative_form` is the new mistake group, placed after `wrong_conjugation`.
  Past and polite mismatches reuse `wrong_meaning`, with their specific messages and card links.

Grammar-example audio: `GET /api/grammar/{key}/audio/{index}?alt=0` returns `{"speech_audio": "/api/listen/<token>.wav"}` for the German text of example `index` (`alt=1` for its `alt` sentence); 404 for an unknown key, index or missing alt, 503 when TTS is unavailable. Play the returned URL with an `<audio>` element.
