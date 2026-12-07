# Frontend

The frontend is plain HTML, CSS and JavaScript ES modules. There is no framework, no bundler and no
build step: `frontend/index.html` loads `js/main.js` as `<script type="module">` and nine stylesheets.
FastAPI serves the folder as static files at `/` (`backend/app/main.py`).

Design reference: [satz-redesign-spec.md](satz-redesign-spec.md), the implemented Bauhaus blocks design.
The visual tokens, light/dark themes, and Bauhaus blocks spec live in [satz-redesign-spec.md](satz-redesign-spec.md). Source and content status were
reconciled on 2026-12-04; this does not establish completion of the spec's full visual acceptance tour.
Related: [architecture.md](architecture.md), [syntax-rows.md](syntax-rows.md), [misaki.md](misaki.md),
[api-contract.md](api-contract.md).

Contents: [1 Module map](#1-module-map) · [2 Screens and navigation](#2-screens-and-navigation) ·
[3 Wort Rescue state](#3-wort-rescue-state-machine-gamejs) · [4 Satz Rows state](#4-satz-rows-state-rows-gamejs-and-rows-screenjs) ·
[5 Rendering](#5-rendering-approach) · [6 Pointer drag](#6-pointer-drag-system) · [7 Puzzle modal](#7-puzzle-modal-flow) ·
[8 Panel components](#8-panel-components) · [9 Design system](#9-design-system-as-implemented) · [10 Motion](#10-motion-system) ·
[11 Accessibility](#11-accessibility) · [12 localStorage](#localstorage) · [13 Practice screen](#the-practice-screen) ·
[14 Mock mode and demo hooks](#14-mock-mode-and-demo-hooks) · [15 Open questions](#15-open-questions)

## 1. Module map

All files are in `frontend/js/`. Imports form a tree with `main.js` at the top.

| File | Role | Touches DOM | Touches network |
| --- | --- | --- | --- |
| `main.js` | Boot, screen switching, start screen, practice screen, and the Wort Rescue controller that glues `game.js`, `board.js`, `puzzle-modal.js` and the API. Also the `?demo=` hooks and the presenter shortcuts. | yes | via `api.js` |
| `game.js` | Pure Wort Rescue rules and state: grid, tray, lock detection, scoring, streak, items, error rows, Last Chance. | no | no |
| `pieces.js` | Block shapes (13 base shapes with weights, rotations), topic names and legends, puzzle type names, weighted random piece. | no | no |
| `board.js` | `Board` class for Wort Rescue: 8x8 grid, tray, items, keyboard and pointer input, drag ghost, and all board animations. | yes | no |
| `puzzle-modal.js` | `openPuzzle()`: the puzzle panel for the four puzzle types, hints, "Chốt" / "Kiểm tra", result, "why was I wrong", the "Nghe" button. | yes | `api.js` |
| `editor.js` | Panel pieces shared by Wort Rescue and Satz Rows: title bar with a label tab, the sentence list, label and note, `richText`, and `tutorNote` (AI versus canned). | yes | no |
| `sentence-voice.js` | `sentenceListen(voice, sentence)`: the "Nghe" button for a `sentence_voice` ticket. Plays through the Misaki voice player; shows nothing when there is no usable ticket. | yes | via `api.js` |
| `rows-game.js` | Pure Satz Rows rules: placement checks, sentence preview, payload, stars, score, error group labels, unlock logic. | no | no |
| `rows-board.js` | `RowsBoard` class: sockets, row numbers, one keycap per tile, tray, pointer and keyboard input, compile animation. | yes | no |
| `rows-screen.js` | Satz Rows scene select and game screen; the side panel (built sentences, trace, hints, result, "Hỏi Misaki"); `?demo=rows-*` hooks. It also plays a custom set's scene (`c-` id): label "SATZ ROWS · CÂU ĐỐ CỦA BẠN", chip TỰ TẠO, static hints, no stars, no saved progress, no "Hỏi Misaki" review. | yes | `api.js`, `storage.js` |
| `api.js` | The only module that calls `fetch`. Relative URLs; every request sends `X-Lang` and `X-Device-Id` (the device id from `identity.js`, so per-client limits count each device); a 15 s deadline, 30 s for tutor calls (`TUTOR_TIMEOUT_MS`), 45 s for the Misaki puzzle call (`MISAKI_PUZZLE_TIMEOUT_MS`); `?mock=1` routes to the mocks. | no | yes |
| `mock-api.js`, `mock-rows.js`, `mock-pvp.js`, `mock-rooms.js`, `mock-ranked.js`, `mock-tournament.js` | In-browser stand-ins for the API. Used only with `?mock=1`. | no | no |
| `storage.js` | `localStorage` wrappers (all in try/catch). | no | no |
| `skills.js` | The skill map: 4 topics x 7 puzzle types (below 720 px the types run down and the topics across), read from what `puzzle-modal.js` recorded; below it the **"Điểm ngữ pháp"** section: one row per grammar point (from `GET /api/grammar-points`, points with puzzles only) with the right answers of the last 10 and a "Luyện" button that runs 5 puzzles with the `grammar` filter. | yes | `api.js` |
| `puzzle-run.js` | `runPuzzles()`: runs a short sequence of puzzles in the standalone puzzle panel without penalties and counts right answers. Shared by the review session and the grammar practice run. | yes | via `puzzle-modal.js` |
| `drill.js` | The der/die/das drill (`screen-drill`): a 60-second round, 3 answer keys (keys 1/2/3 or D/I/A), streak bonus, a summary of missed nouns. Nouns come in batches of 20 from `GET /api/drill/articles`. Practice only: nothing is posted. | yes | `api.js` |
| `reviews.js` | Spaced review of mistakes ("Ôn tập"): the schedule and its storage (`syntaxstack.reviews`). A wrong answer in Wort Rescue or practice schedules the puzzle for tomorrow; each correct review moves it to 3, 7 and then 14 days, after which it is retired; a wrong review sends it back to tomorrow. At most 200 items, 10 reviews per day, a bank puzzle only (never a custom `c-` one, a mock, or a competition). Retired ids stay as tombstones for 60 days so a sync cannot bring them back. | no | no |
| `review-session.js` | The "N câu cần ôn hôm nay" badge on the home screen and the session: due items oldest first, one sibling variant of the same template each (`POST /api/puzzle/next` with `template_id`, else `GET .../rematch`), a summary card with the next review date. Misaki shows a local once-a-day nudge. | yes | `api.js` |
| `sync.js`, `sync-ui.js`, `mock-sync.js` | Sync codes ("Đồng bộ thiết bị"). `sync.js` is pure (runs under Node): the allowlist of storage keys, the merge rules, the code format. `sync-ui.js` is the screen and the automatic sync (a pull and merge at start, a push 5 s after a change and when the tab is hidden). | yes (`sync-ui.js`) | `api.js` |
| `speech.js` | Listening practice audio: plays the server's `speech_audio` clip ("Chậm" = 0.75 speed, pitch kept) and falls back to the browser's German `speechSynthesis` voice when there is no clip or it fails. | no | no (the clip is a same-origin request) |
| `custom.js` | "Tạo câu đố từ câu" (`screen-custom`): the form for 1 to 5 sentences (`Ctrl+Enter` creates, example chips), the result list (up to four puzzles per sentence, then the Satz Rows scene), the share link (`?set=<id>`) and the shared view. A puzzle opens in the standalone puzzle panel (3 tries, no penalties, nothing recorded, tag TỰ TẠO); "Chơi lần lượt" plays the unsolved cards in order. | yes | via `api.js` |
| `theme-init.js`, `theme.js` | The light \| dark theme. `theme-init.js` is a classic script in `<head>` that sets `html[data-theme]` before first paint from `localStorage` `satz-theme`, else the system preference (and follows system changes until a choice is saved), and updates the two `theme-color` metas. `theme.js` wires the two-key switch beside VI \| EN on the start screen. | yes | no |
| `misaki-chat.js` | "Chat with Misaki": history (module + `sessionStorage`), composer with a personal-data notice under the input ("Đừng nhập thông tin cá nhân (tên thật, số điện thoại, địa chỉ).", always visible, linked to the input with `aria-describedby`), quick replies, her one action keycap, hide/show of the stage. See [misaki.md](misaki.md). | yes | via `api.js` |
| `misaki-stage.js` | The stage: lazy-loads `vendor/` (PixiJS 6.5.10, `@pixi/unsafe-eval`, pixi-live2d-display 0.4.0) and Live2D Cubism Core, shows the model (mood to expression and motion, pointer follow, chibi/normal body via `Clothes2`), or a portrait, or the keycap avatar. | yes | model files, Cubism Core |
| `misaki-voice.js`, `misaki-pcm.js`, `misaki-follow-along.js`, `misaki-visemes.js` | Unified `stopAllVoice()` bus across chat TTS and `sentence-voice.js` clips, 6-clip LRU cache, 120 ms first-chunk PCM streaming with underrun fade-ins, `dt`-smoothed lip-sync visemes, and an Options Sheet autoplay toggle (`syntaxstack.misaki.autoplay`). | yes | via `api.js` |
| `pvp.js`, `pvp-screen.js`, `pvp-match.js` | 1v1 lobby, match UI and WebSocket client. See [pvp.md](pvp.md). | yes | via `api.js` |
| `ranked.js`, `race.js`, `leaderboard.js`, `runlog.js`, `runsave.js`, `rank-ui.js` | Ranked play, races and the leaderboard (`runsave.js`: resume an open run after a reload, preserving puzzles and opened hints). See [ranked-and-race.md](ranked-and-race.md). | yes | via `api.js` |
| `rooms.js`, `dashboard-watch.js`, `room-progress.js` | Live classroom (teacher and student), resilient long-poll watcher, and debounced progress reporter. | yes | via `api.js` |
| `tournament.js`, `tournament-teach.js`, `tournament-watch.js`, `tournament-logic.js`, `tournament-ui.js` | Classroom tournaments: student waiting/countdown/attempts/final flow, teacher dashboard stage (teams, results, podium, tie picker, fair play), live 1v1 projector spectator overlay, and pure helpers. See [tournament.md](tournament.md). | yes (`tournament-logic.js`: no) | via `api.js` |
| `state-machine.js` | Zero-dependency explicit finite-state machine primitive (`createMachine`) with monotonic async generation tokens. See [state-machines.md](state-machines.md). | no | no |
| `identity.js` | Generated nicknames and the device id. | yes | via `api.js` |
| `strip.js` | The header strip: wordmark, mode label, streak, status lights, score. | yes | no |
| `start.js`, `title.js` | Keycap title (SATZ / STACK) and one-time press wave, the two mini previews on the start screen; page titles per screen. | yes | no |
| `keycap.js` | The keycap factory, `keycap()` and `setLegend()`. | yes | no |
| `icons.js` | Inline SVG icon map (27 icons) and `icon()`. | yes | no |
| `ui.js` | `el()` element builder, `anim()` (WAAPI with reduced-motion rules), `EASE`, `rollNumber`, `floatText`, `toast`, `confirmDialog`, `wait`. | yes | no |
| `sound.js` | Sound effects, mute state and haptics. | yes | no |
| `i18n.js`, `i18n-core.js`, `i18n-en.js` | The VI | EN switch and the English dictionary. `tools/i18n-coverage.mjs` checks every Vietnamese UI string has an English one. | yes | no |
| `rng.js` | Seeded random (`mulberry`). | no | no |

CSS: `css/base.css` (tokens, reset, keycap, buttons, strip), `css/game.css` (start screen, Wort Rescue
board, tray, items, end screen), `css/rows.css` (Satz Rows), `css/modal.css` (puzzle panel, sentence
blocks, tutor note, dialogs), `css/features.css` (skills, practice), `css/rooms.css`, `css/tournament.css`
(classroom tournament stage, teams, podium, 1v1 final & projector watch), `css/ranked.css`, `css/pvp.css`,
`css/misaki.css`, `css/drill.css`, `css/grammar.css`, `css/lexicon.css`, `css/stories.css`.

API calls made by `api.js` for the two games:

| Function | Request |
| --- | --- |
| `nextPuzzle` | `POST /api/puzzle/next` (carries run and match tokens when a ranked run or a duel is on) |
| `submitAnswer` | `POST /api/puzzle/{id}/answer` (carries room, run and match tokens) |
| `getHint` | `GET /api/puzzle/{id}/hint?level=n[&coach=true]` |
| `explainChoice` | `POST /api/puzzle/{id}/explain[?coach=true&level=]` |
| `rematch` | `GET /api/puzzle/{id}/rematch?level=` |
| `debrief` | `POST /api/rescue/debrief` |
| `rowsLevels`, `rowsLevel` | `GET /api/rows/levels`, `GET /api/rows/levels/{id}` |
| `rowsRun` | `POST /api/rows/levels/{id}/run` |
| `rowsPractice` | `GET /api/rows/levels/{id}/practice` |
| `rowsHint` | `POST /api/rows/levels/{id}/hint?level=n` when an attempt exists, otherwise `GET .../hint?level=n[&error_group=g]` |
| `rowsReview` | `POST .../hint?level=1` with `review: true` and the earlier failed board |
| `createCustomSet`, `getCustomSet` | `POST /api/custom/sets` (30 s deadline; a 422 or 429 `detail` is shown under the form), `GET /api/custom/sets/{id}?level=` |
| `misakiChat`, `misakiChatStream`, `misakiVoice`, `misakiTranscribe` | `POST /api/misaki/chat`, `POST /api/misaki/chat/stream` (SSE), `POST /api/misaki/voice`, `POST /api/misaki/transcribe` |
| `misakiPuzzle` | `POST /api/misaki/puzzle` (longer deadline; 429 means rate limited) |
| `grammarPoints` | `GET /api/grammar-points` |
| `articleDrill` | `GET /api/drill/articles?level=&n=` (8 s deadline) |
| `createRoom`, `roomExport` | `POST /api/rooms` (with `set_id` for a custom-set room); `GET /api/rooms/{code}/export/{students,answers}.csv` with the teacher key in `X-Teacher-Key`, never in the URL |
| `syncCreate`, `syncGet`, `syncPut`, `syncDelete` | `POST /api/sync`, `GET`, `PUT` and `DELETE /api/sync/{code}`; a 409 body carries the server copy |

`nextPuzzle` also passes `grammar` and `listen`. `listen` is dropped when a ranked run, race, duel or classroom is on.

Errors: a non-2xx response throws `Error(detail)` using the server's `detail` string. A request that passes
its deadline throws "Máy chủ phản hồi quá lâu. Thử lại sau." There is no retry.

## 2. Screens and navigation

`index.html` contains every screen as a `<section class="screen" id="screen-...">`. `main.js: show(id)`
hides all but one (`hidden` attribute) and scrolls to the top. The strip (`#strip`) is shared and
shown or hidden by `strip.js: showStrip`.

| Screen id | What | Strip | Entered from |
| --- | --- | --- | --- |
| `screen-start` | VI \| EN and light \| dark switches, SATZ / STACK keycap title, two mode cards, level and mode keys, Học / Thi đấu / Giáo viên hub, high score | hidden | boot, any "Về màn hình chính" |
| `screen-practice` | Practice screen (section 13) | plain | start buttons |
| `screen-game` | Wort Rescue: board, tray, items, legend; the puzzle panel overlays it | shown, back = confirm exit | start card "Chơi Wort Rescue", end screen buttons |
| `screen-end` | Wort Rescue result: score, receipt, "Báo cáo lỗi", practice keys | hidden | `finish()` after crash or no-fit |
| `screen-rows-select` | Satz Rows scene list with stars, rules and the star table | shown, back = home | start card "Chơi Satz Rows" |
| `screen-rows` | Satz Rows game: goal, board, tray, side panel | shown, back = scene select (or the practice screen) | scene key, "Màn tiếp theo", practice items |
| `screen-skills` | Skill map | plain | hub "Bản đồ kỹ năng", Misaki's `skills` action |
| `screen-custom` | "Tạo câu đố từ câu": form, result list, share link (`custom.js`) | plain, back = home | hub "Tạo câu đố từ câu" (Giáo viên column), `Ctrl+Alt+2`, `?set=<id>` link |
| `screen-misaki` | Chat with Misaki: stage panel (Live2D model, portrait or keycap avatar) beside the chat. Two columns from 900 px; on phones the stage is on top (34svh). The stage can be hidden. | plain, back = home | hub "Trò chuyện với Misaki" |
| `screen-room-*`, `screen-leaderboard`, `screen-race*`, `screen-pvp*` | classroom, leaderboard, races, 1v1 | various | hub buttons, `?room=`, `?race=`, `?duel=` links |

```mermaid
flowchart LR
  Start["Start"] -->|"Chơi Wort Rescue"| RG["Wort Rescue game"]
  Start -->|"Chơi Satz Rows"| RS["Scene select"]
  Start -->|"Luyện theo lỗi"| PR["Practice screen"]
  RG -->|"crash or no fit"| End["Result + Báo cáo lỗi"]
  RG -->|"back + confirm"| Start
  End -->|"Chơi lại"| RG
  End -->|"Luyện lại: topic"| RG
  End -->|"Về màn hình chính"| Start
  RS --> RW["Satz Rows game"]
  RW -->|"back"| RS
  RW -->|"Màn tiếp theo"| RW
  PR -->|"Phân tích câu / Sửa lỗi trên bàn"| RW
  RW -->|"Về bài luyện"| PR
  PR -->|"Thử lại Wort Rescue"| Modal["Puzzle panel (standalone)"]
  End -->|"Thử lại lỗi này"| Modal
  PR --> Start
```

Level and mode (`rescue`, `practice`, `ranked`) are radio keys on the start screen, saved in `localStorage`. The level
has two choices, **Dễ** (`easy`: 3 options, first hint free) and **Chuẩn** (`standard`: 4 options, no free
hint). These settings apply to Wort Rescue. Satz Rows follows its own scene progression.

## 3. Wort Rescue state machine (`game.js`)

The file and the engine keep the old internal names (`bugLines`, `debugger`, `last_commit`); the game calls
them error rows (✕ tiles, "hàng lỗi"), "Soi lỗi" and "Cơ hội cuối" (Last Chance).

State is one plain object from `Game.newGame({mode, level, focusTopic, rng})`. The fields that drive
the flow:

| Field | Meaning |
| --- | --- |
| `phase` | `play`, `locked`, `puzzle`, `over` |
| `status` | `ok`, `warn`, `crash` (the lights ỔN, NGUY, SẬP), derived by `refreshStatus` |
| `mistakes` | Rescue only: 0 stable, 1 warning |
| `grid` | 8x8 of `null` or `{topic, bug, bugId}` |
| `tray` | 3 pieces (or `null` when placed); refilled when all three are used |
| `lock` | `{rows, cols, cells, count, tier, boss, topic}` while a row or column is full |
| `bugLines` | the error rows: `{id, cells, topic, templateId, placementsLeft}` |
| `score`, `streak`, `bestStreak`, `items{bomb,shuffle,undo,debugger}`, `bugsFixed` | scoring and items (each item capped at 3) |
| `seenIds`, `recentTemplates`, `wrongLog`, `topicMisses` | puzzle bookkeeping and the end report. `seenIds` starts from the stored seen list (`loadSeenPuzzles()`) at the start of each game, so puzzles from earlier games stay excluded |
| `snapshot` | state before the last placement, for Undo ("Hoàn tác") |

```mermaid
stateDiagram-v2
  [*] --> play: newGame()
  play --> play: place() without a full line, bomb, shuffle
  play --> locked: place() fills a row or column (main.js sets locked)
  locked --> play: Undo (snapshot restored)
  locked --> puzzle: Giải đố (runLock)
  puzzle --> play: correct, finishLock() clears the cells
  puzzle --> play: wrong, first mistake, the row becomes an error row
  puzzle --> over: wrong, second mistake (crash)
  play --> over: Sửa lỗi wrong in Rescue (crash)
  play --> over: Last Chance wrong, skipped, or already used (no fit)
  over --> [*]: end screen
```

`phase` only has these four values. "Sửa lỗi" puzzles (tapping an error row) and Last Chance puzzles are
shown while `phase` is still `play`; the `busy` flag in `main.js` blocks input meanwhile.

Notes on how `main.js` drives it:

- `place()` (in `game.js`) only *computes* the lock. `main.js` then sets `phase = 'locked'`. While
  locked, the tray is disabled and the lock banner offers "Giải đố" (and "Hoàn tác" if an Undo item
  and snapshot exist).
- A re-entrancy flag `busy` in `main.js` ignores input during animations and API calls. Every entry
  point checks `busy` and `phase`.
- Tier of the puzzle: `Math.min(count, 3)` where `count` = full rows + full columns. `count >= 4` is
  a Boss: two tier 3 puzzles in a row, both must be right.
- Topic of the puzzle: the majority topic among the cells of the lock; ties are broken with `rng`.
- Points: `Math.round(base * HINT_FACTOR[penaltyLevel] * streakFactor(newStreak))` with
  `BASE_POINTS = [0, 100, 250, 450, 700]`, `HINT_FACTOR = [1, 0.9, 0.75, 0.5]` (hint costs 10, 25, 50 %);
  streak factor 1 / 1.2 (streak 2) / 1.5 (3 to 4) / 2 (5+). A clean answer (no penalised hint)
  increases the streak; otherwise it restarts at 1 for the multiplier and the stored streak becomes 0.
  Beginner has hint 1 free; an active "Soi lỗi" item makes hint 2 free. +1 point per placed cell, +150 for
  fixing an error row.
- Items: Bom at streak 3, Xáo khối at streak 5, Hoàn tác for a 4+ clear, Soi lỗi for fixing an error row.
- Practice mode: no crash (a wrong Rescue answer only makes an error row, a wrong "Sửa lỗi" leaves it),
  3 attempts per puzzle, error rows vanish after 5 placements (`PRACTICE_BUG_LIFETIME`), pieces favour
  topics the player missed (`pieceWeights`), no high score. When nothing fits, the 3 fullest rows are
  cleared, then the whole grid.
- `Game.anyFit` decides "no space". The player is then offered Last Chance once per game.
- The same rules run on the server for ranked runs and duels (`rescue_engine.py`); a Node harness keeps the
  two in step ([ranked-and-race.md](ranked-and-race.md#8-tests)).

## 4. Satz Rows state (`rows-game.js` and `rows-screen.js`)

`rows-game.js: newState(level)`:

| Field | Meaning |
| --- | --- |
| `level` | the object from `GET /api/rows/levels/{id}` |
| `placed` | `{tokenId: {row, col}}`; the pinned verbs start placed |
| `runs` | number of checks including the passing one |
| `hintsMax` | highest number of hints opened (drives stars) |
| `ctxGroup`, `hintsShown` | the error group the visible hints belong to and their texts |
| `lastGroup`, `errorRow` | last diagnosis |
| `passed`, `result` | pass flag and `{stars, score, unused, runs, hints}` |

`rows-screen.js` holds a game object `G = {state, concept, busy, view, resp, parts, returnTo, next,
hintBusy, note, trace, traceIndex, lastAttempt, previousFailed, sentences}`. `view` is `idle`, `fail` or `pass`.

```mermaid
stateDiagram-v2
  [*] --> idle: openLevel()
  idle --> idle: place / remove tile
  idle --> running: run() (busy, light KIỂM)
  fail --> running: run()
  running --> fail: server says not passed (light SAI)
  running --> pass: server says passed (light ĐÚNG)
  fail --> fail: edit() clears red marks, message stays until next check
  pass --> [*]: result panel (next scene, replay, "Hỏi Misaki")
```

What a check does (`run()`): `POST /run` with `trace: true`. On failure: the failing row and tile are marked
red, the checker line (with the error group chip, for example "Sai mạo từ") appears, the breakdown panel
("Phân tích câu") is filled, and the error group becomes the hint context. On pass: stars and score are
computed, saved by `recordRowsResult` (not for practice boards), the rows "compile" animation plays, and each
correct sentence shows a "Nghe" button when its `sentence_voice` ticket is present. "Hỏi Misaki" after a pass
asks for a review (`review: true`, with the earlier failed board when there was one).

Any board edit (`edit()`) clears the trace and the red marks. The sentence list, row numbers and trace share
the same row numbers as the board.

The verb tile of each row is pinned: it starts on its row and can slide only along that row (`rows-game.js:
canPlace`); a tap does not return it to the tray. Modes inside the same screen: normal scene, and
**practice** (`returnTo` set: starts from `/practice` rows or from saved rows, records nothing). The old
prediction, twist and teach-back steps no longer exist.

## 5. Rendering approach

- No virtual DOM and no templating library. Every DOM node is created with `el(tag, props, ...children)`
  from `ui.js`, which sets text with `textContent`/text nodes (never `innerHTML`; the only
  `innerHTML` is the icon template in `icons.js`, built from the hard-coded icon map).
- **Retained elements, re-synced on state change.** `Board` builds its 64 cells and their keycaps once
  (`build()`), then `render(state, ui)` rewrites class names, legends and `aria-label`s from state.
  Tray slots are rebuilt only when the piece id changes. `RowsBoard.setLevel()` creates one keycap per
  tile once; `render()` moves each element between the grid and the tray by setting its
  `grid-row`/`grid-column` and re-parenting.
- **Rebuild small, keep scroll.** `puzzle-modal.js` rebuilds its body from the local state object on
  each interaction (`render()`), restoring `scrollTop`. The Satz Rows side panel updates its parts
  (`renderCode`, `renderPane`, `renderActions`, `renderTrace`).
- **Layout is CSS grid**: the 8x8 board uses `grid-template-columns: repeat(8, minmax(0,1fr))` and a
  CSS container (`container-type: inline-size`) so a keycap's unit `--u` is
  `(100cqw - 7 * gap) / 8`. Satz Rows tiles use `grid-column: <col+2> / span <w>`; column 1 is the
  row-number gutter.
- Breakpoints: 720 px (spacing) and 1024 px (two columns; the puzzle panel docks beside the board).
  Phone layout is a single column with a 16 px gutter.
- The state objects hold no DOM references, so game rules can be read in `game.js` and `rows-game.js`
  without any browser APIs.

## 6. Pointer drag system

Both boards use the same pattern (`board.js: onDown/onMove/onUp`, `rows-board.js` equivalents).

1. **Capture and guards.** `pointerdown` on a piece: ignore non-primary buttons (`e.button > 0`) and
   phases other than `play`. For a mouse, `preventDefault()` and clear the text selection, so the
   browser does not start a native drag-and-drop that would steal the pointer. If a previous drag
   never finished, `onUp(e, true)` cleans it up first. Then `setPointerCapture(pointerId)` and add
   `is-dragging` to `<html>` (CSS disables text selection everywhere while dragging).
2. **Listeners live on the piece element**: `pointermove`, `pointerup`, `pointercancel` and
   `lostpointercapture`. The last two both count as *cancel*. A local `done` flag makes cleanup run
   exactly once and removes all four listeners.
3. **Tap versus drag.** Movement under 6 px is a tap: on the tray it toggles the selected piece, on
   the Satz Rows board a tile returns to the tray. Beyond 6 px the drag starts.
4. **Ghost.** `startGhost()` appends a `.ghost` clone (copies of the keycaps, sized from the real cell
   metrics read once at drag start with `getBoundingClientRect`) to `document.body` with
   `aria-hidden`. It is moved with `transform: translate(x, y) scale(1.04)` only, so no layout runs
   per pointer move. The source piece gets `.dragging` (30 % opacity). On touch, the ghost is lifted
   64 px (Wort Rescue) or 52 px (Rows) above the finger so it is visible.
5. **Preview.** Wort Rescue computes the top-left cell with `Math.round((left - boardLeft) / step)`
   and, if `canPlace`, adds `pv-ok` to the target cells and sets `--pv` to the topic cap colour; if
   not, no preview and the ghost gets `.bad` (red tint). Satz Rows finds the row from the ghost's
   vertical centre and calls `fitCol(state, id, row, col, 2)`: the nearest valid column within 2
   columns. Hovering the tray area means "return to tray".
6. **Release.** Cancelled (pointer cancel or capture lost): nothing is placed and no feedback. Valid
   target: `onPlace`. Invalid Wort Rescue drop: the board shakes. A tile dropped on the tray from the
   board is removed.
7. **Touch behaviour.** Pieces and tiles have `touch-action: none` (`.piece`, `.rk`) so the page does
   not scroll while dragging; the boards use `touch-action: manipulation`.
8. **Alternatives to dragging**: tap a piece, then tap a cell (Wort Rescue) or a socket (Satz Rows),
   and keyboard (section 11).

The word-order widget in the puzzle panel has its own small horizontal drag (`startChunkDrag` in
`puzzle-modal.js`): it reorders the chunk tiles by comparing `clientX` with each sibling's midpoint and listens on
`window` for move, up and cancel. The same order can be changed with the arrow keys or the left and right keycaps.

## 7. Puzzle modal flow

`openPuzzle(opts)` returns a Promise that resolves to `{correct, maxHint, response, answer, timedOut}` when the
player presses "Tiếp tục". `main.js` awaits it for locks, "Sửa lỗi", Last Chance, rematch and practice.

Options: `puzzle`, `topic`, `title`, `boss`, `tag`, `maxAttempts` (1 in Rescue, 3 in practice),
`free` (free hint level), `penalties`, `awardText`, `onResult`, `onAttempt`, `standalone` (rematch and
practice), `intro`/`introSource` (tutor sentence), `coachLevel` (Misaki writes the hints), `closeLabel`,
`clock` and `closeOn` (the 1v1 time limit).

Internal phases: `answer`, `confirm`, `sending`, `result`.

1. **Open.** The layer is appended to `#modal-root`; `#app` gets `inert = true`, the game screen gets
   `dim`, `body.modal-open`. On desktop (>= 1024 px) the panel docks over the side column
   (`--dock-x/y/w` from the column's rect, recomputed on resize); on phones it is a bottom sheet.
   Focus moves to the panel (`role="dialog"`, `aria-modal`). Enter animation: 260 ms translateX(24px)
   on desktop, 340 ms `translateY(100%)` with the drawer easing on phones.
2. **Answer.** The title bar has a label tab with the topic name. Widgets per type, all showing German with
   `lang="de"`:
   - `fill_blank`: the sentence with a dashed inline blank that shows the chosen fragment, then option keycaps.
   - `predict_output` ("Chọn câu đúng"): option keycaps, each holding one whole sentence.
   - `parsons` ("Sắp xếp câu"): a wrapping row of word-chunk keycaps. Tap selects a chunk; the arrow keys, two
     small left and right keycaps, or a drag move it. Under it, "Câu của bạn" shows the sentence as it is now.
     There are no indent controls.
   - `find_bug` ("Sửa lỗi"): the wrong sentence, and option keycaps. Each option names the word it replaces
     ("thay ...") and gives the new word. Options cover at least two different words.
   Hints: "Gợi ý n/3 · penalty", fetched with `GET /hint`, shown as a quiet note, or as a labelled "MISAKI"
   block when `coachLevel` is set (then the button reads "Hỏi Misaki").
3. **Chốt.** If `maxAttempts === 1` pressing "Kiểm tra" shows the confirm row "Chốt câu trả lời này? Chỉ
   có 1 lần." with the keys "Chốt" and "Xem lại". With more attempts it submits directly. Enter (when focus is
   not on a button, input or link) triggers the current primary action.
4. **Submit.** `payload(reveal)` sends `reveal: true` on the final attempt. A network error restores the
   attempt and shows an inline error. A wrong answer with attempts left shakes the panel and shows the
   server's rule-only message; the final attempt or a correct answer goes to `result`.
5. **Result.** Correct: a check on the tab, a Matcha edge flash, the points text, the sentence with a "Nghe" button
   (from `sentence_voice`), and an optional "Vì sao mình sai?" if an earlier attempt was wrong. Wrong: the
   message, a two-line comparison (the learner's sentence in red, the correct one in Matcha), the "Nghe"
   button, the explanation as a note, and "Vì sao mình sai?" (calls `/explain`; the result is shown through
   `tutorNote`). `correctOptionId()` highlights the right option by rebuilding each option's sentence and
   comparing it with the solution.
6. **Close.** `finish()` resolves the Promise first (so the next animation starts immediately), then
   animates out in 180 ms, removes `inert`, `dim` and `modal-open`. Escape only closes standalone
   panels.

The puzzle panel posts `option_id` for fill, pick and fix puzzles and an `order` list (indent 0) for
word-order puzzles. The panel records skill outcomes (`recordSkill`) and, outside standalone mode, mistakes
(`recordMistake`).

## 8. Panel components

`editor.js` is a small set of building blocks shared by the puzzle panel, the Satz Rows panel and the chat.
It no longer draws anything that looks like an editor:

| Export | What it renders |
| --- | --- |
| `titleBar({label, meta, check})` | a label tab (topic name, "Câu của bạn" or "Misaki") with a 3 px topic-coloured top border, an optional check mark, and a small meta label (`tier 2/3`, `BOSS 1/2`, `lần kiểm tra 3`) |
| `sentenceList(lines, {label, extra})` | the built German sentences of a Satz Rows board, one per row, in the UI face; row states `err`, `ok` and `trace-active`; `extra(line)` may add a "Nghe" button |
| `label(text)`, `note(text)` | a small uppercase label and a short plain note |
| `richText(text)` | text with `` `German words` `` shown as emphasised text; always text nodes, never `innerHTML` |
| `tutorNote({text, source, context, loading, named})` | AI block or canned note (see [misaki.md](misaki.md#frontend-labeling-of-ai-vs-canned-text)) |

`puzzle-modal.js` has its own `sentence()` block and the two-line comparison (`sentenceDiff`).

## 9. Design system as implemented

Source of truth for values is `css/base.css` `:root`; rationale is in [satz-redesign-spec.md](satz-redesign-spec.md)
("Bauhaus blocks"). Values below describe the current implementation, not the historical Keycap palette.

| Area | Implementation |
| --- | --- |
| Surfaces | Light: `--bg #F2ECE0`, `--case #FBF8F1`, `--case-hi #E8E1D3`, `--plate #E4DCCB`, `--text #141210`. Dark: `#16140F`, `#221F19`, `#2E2A22`, `#100E0B`, text `#F2ECE0`. Flat fills, ink outlines and hard shadows; no film grain. |
| Status | `--ok` green, `--warn` yellow, `--crash` red; `--led-off` uses the inset surface. Solid indicator circles with ink borders. |
| Topic colours | `.t-variables` blue, `.t-conditions` yellow, `.t-loops` red, `.t-functions` ink; `.t-neutral` uses a paper block, `.t-bug` red hatching. Classes set cap/legend colours; gender marks use separate `--g-*` tokens after an answer. |
| Easing | `--ease-out`, `--ease-in-out`, `--ease-drawer` (same values as `EASE` in `ui.js`) |
| Radii and size | `--r-key 4px`, `--r-cap 3px`, `--r-case 6px`, `--r-panel 6px`, `--r-ctl 4px`, `--bw 2.5px`; blocks have a 4px hard shadow. |
| Fonts | `--f-display`, `--f-ui` and `--f-mono` all resolve to Be Vietnam Pro, each with a system fallback stack (`css/base.css`; the old mono labels use the UI face). Weights 400, 600 and 800, latin and vietnamese subsets, self-hosted in `frontend/vendor/fonts/be-vietnam-pro/` (`fonts.css`, `OFL.txt`); `index.html` preloads the 400 latin file and links `fonts.css`. No request goes to Google Fonts. |
| Ligatures | `*, *::before, *::after { font-variant-ligatures: none !important; ... }` |
| Numbers | `font-variant-numeric: tabular-nums` on `body` |
| Focus | `:focus-visible` gets a 3px `--focus` outline with 2px offset; the token changes with the theme. |
| Theme | Light is the default (`html { color-scheme: light }`); dark is `:root[data-theme="dark"]` in `base.css`, not a `prefers-color-scheme` query. `theme-init.js` sets the attribute before paint: the saved `satz-theme` choice, else the system preference. |

**The block** (`keycap.js` + `.key` in `base.css`): legacy component/class names remain, but `.cap-top`
is a flat block with an ink border and hard shadow. `.legend` is centered, uses Be Vietnam Pro 800 and scales
with `--u`; `.kb-label` is the inline UI label. Press moves the face down 3px and shrinks the shadow to 1px
(90ms down, 140ms up). Fine-pointer hover raises it 1px. Selected segments use yellow. Danger blocks use red
hatching with a paper-backed ✕; empty sockets use a centered dot. `enter: true` retains the ↵ key glyph.

**Topic legends** on Wort Rescue pieces: `der` (Mạo từ), `mit` (Cách & giới từ), `V` (Động từ), `SVO`
(Trật tự câu) (`pieces.js: TOPIC_GLYPH`). Board topic colours do not encode gender. After a correct or revealed
answer, `gender.js` marks nouns from `gender_marks`; passed Rows use phrase spans. Underlines and article labels
show blue der, red die, green das and yellow plural, with a legend. Nothing is marked before an answer.

**Icons** (`icons.js`): hand-written 24-grid paths, stroke 1.75, round joins, `currentColor`, no
emoji anywhere. `icon(name, {size, cls, fill})` throws on an unknown name.

**Chips** are squared (4 px radius); pills are not used except the light housing as in the brief.

Differences from the brief worth knowing: Satz Rows reuses the strip lights with the labels KIỂM, SAI and ĐÚNG;
the start screen has the "Luyện theo lỗi" entry and the practice screen; the tutor block and the sentence
breakdown panel are not in the brief.

## 10. Motion system

Three easing tiles (`--ease-out`, `--ease-in-out`, `--ease-drawer`) mirrored in `ui.js: EASE`.

**Which tool is used for what**

| Tool | Used for | Examples |
| --- | --- | --- |
| CSS transitions | State that the user can interrupt or repeat | keycap press and hover, LED colour, piece select lift, chunk reorder, sockets and row highlight opacity |
| WAAPI `el.animate()` via `anim()` | One-off sequences that are triggered by code | placing, clearing, error row conversion, crack, crash, tray refill, panel in/out, toast, dialog, compile, stars, checker line |
| CSS keyframes | Entrances and status feedback | `screen-in`, `led-blink`, tutor dots; historical caret and lock-glow effects are removed |
| `requestAnimationFrame` | Score roll (`rollNumber`, 400 ms, cubic ease-out) | strip score |

Only `transform`, `opacity`, `filter` and `clip-path` are animated. `transition: all` is not used.

**Timings in the code**

| Moment | Code | Timing |
| --- | --- | --- |
| Place | `board.animatePlace` | drop 120 ms ease-out, then 2 px press 90 ms (delay 100 ms), 12 ms stagger per cell |
| Tray refill | `renderTray` | 220 ms, delays 0 / 40 / 90 ms |
| Lock | `syncLock` | solid frame and depressed locked blocks; CSS hides the historical sweep and removes the breathing glow |
| Puzzle open / close | `openPuzzle` | desktop 260 ms translateX(24px); phone 340 ms drawer easing; close 180 ms |
| Clear (correct) | `animateClear` | 260 ms per cap, stagger `min(22, 560/n)` ms from the last placed piece; floating `+points` 700 ms |
| Error row | `animateBug` | shake 300 ms, blur crossfade 100 ms each way |
| Sửa lỗi fixed | `animateCrack` | two clipped halves drift 320 ms |
| Crash | `animateCrash` | 120 ms flicker, then caps fall 700 ms with `cubic-bezier(.5,0,.75,0)`, 30 ms stagger per row |
| Rows run fail | `flagError` | error row shakes 200 ms; checker line slides in 200 ms |
| Rows pass | `animateCompile` | per row: 120 ms flash then 260 ms lift, rows start 200 ms apart; stars settle 320 ms with scale 1.15 |

**Reduced motion** (`prefers-reduced-motion: reduce`): `anim()` removes every transform keyframe and
keeps only `opacity`/`filter` changes, capped at 150 ms, or does nothing if none remain; `rollNumber`
sets the value directly; clear and crack wait 100 to 150 ms so
state changes remain visible; the crash fall is replaced by the flicker; CSS turns `screen-in` into a
150 ms fade, removes the block press transform (colour and opacity remain).

## 11. Accessibility

- **Keyboard play.** Wort Rescue board (`role="grid"`, `tabindex="0"`): arrow keys move a cursor
  (shown with a `kb` class and a live preview), Enter or Space places the selected piece (or taps an
  error row, or detonates the bomb), keys `1`, `2`, `3` select tray pieces. Tray pieces are buttons
  (`aria-pressed`). Satz Rows board: arrows move, Enter or Space places the selected tile or
  removes the tile under the cursor, Escape deselects; tiles are buttons and a keyboard activation
  (`click` with `detail === 0`) selects or returns them. The trace panel steps with the left and right
  arrow keys (not when focus is in an input, the board or the tray). Word-order chunks have explicit
  left and right keycaps (and arrow keys on the chunk) with descriptive `aria-label`s.
- **Focus management.** Modals set `inert` on `#app` so focus cannot leave; the dialog card or panel
  takes focus on open; the result's "Tiếp tục" is focused when the result appears; the end screen and
  practice screen focus their `h1` (`tabindex="-1"`); buttons that start async work are re-focused
  afterwards. Focus ring is Mustard, keyboard only.
- **Live regions.** The strip LEDs (`role="status"`, `aria-live="polite"`, label changes per state), the
  toast root (`aria-live="polite"`), hint lists, the breakdown step,
  the result panels (`role="status"`), checker lines and inline errors (`role="alert"`), the tutor
  note (`role="group"`, labelled), the attempt dots (`role="img"` with the attempts
  left).
- **Labels.** Each board cell and socket has an `aria-label` ("Hàng 3, cột 4: Động từ"); pieces
  announce topic and size; stars have text alternatives. `<html lang="vi">`.
- **Targets and gestures.** Interactive controls have a 44 px minimum height (keys, `.btn`, icon
  buttons). Every drag has a tap-and-keyboard alternative.
- **Not covered by code:** there is no "skip to content" link and no screen-reader announcement of
  the Wort Rescue score changes beyond the strip. (Observation from the code; not audited with a
  screen reader.)

## localStorage

All access is wrapped in `try/catch` (`storage.js`); the game works with storage blocked. The key names
start with `syntaxstack.` from the Python version and were kept, so players keep their preferences.

| Key | Value | Written by |
| --- | --- | --- |
| `syntaxstack.rescue.highscore` | number as string; only updated when higher | `setHighScore` at the end of a Rescue run |
| `syntaxstack.rescue.prefs` | JSON `{"mode":"rescue\|practice","level":"easy\|standard"}` | start screen radio keys |
| `syntaxstack.rows.progress` | JSON `{ "d1": {"stars": 3, "score": 400}, ... }`, best values | `recordRowsResult` on a normal pass |
| `syntaxstack.skills`, `syntaxstack.skills.seen` | per-template outcomes for the skill map; which scenes the map has shown | `recordSkill` in `puzzle-modal.js` |
| `syntaxstack.grammar` | JSON `{ "v": 1, "points": { "<key>": { "recent": [1, 0, ...], "updatedAt": ms } } }`: the last 10 outcomes per grammar point | `recordGrammar` in `puzzle-modal.js` (not for custom puzzles) |
| `syntaxstack.grammar.met` | JSON array of the grammar keys met, oldest first, at most 80; sent as `met_grammar` | `recordMetGrammar` |
| `syntaxstack.tips.seen` | JSON array of the puzzle types whose first-time tip was shown | `markTipSeen` |
| `syntaxstack.reviews` | JSON `{ v: 1, items: { "<puzzleId>": { topic, templateId, tier, step, due, added, lastSeen } }, retired: { "<puzzleId>": "YYYY-MM-DD" }, day: { date, done }, misakiDay }`; dates are local `YYYY-MM-DD` | `reviews.js` |
| `syntaxstack.practice.listen` | `1` when the practice "Nghe" switch is on | `speech.js` via `storage.js` |
| `syntaxstack.sync` | JSON `{ code, version, at }`: the code this device is linked to (never part of what is synced) | `sync-ui.js` |
| `syntaxstack.sound` | `off` when muted | `sound.js` |
| `syntaxstack.misaki.body` | `chibi` (default) or `normal`: which body her model shows | `misaki-stage.js` |
| `syntaxstack.misaki.stage` | `hidden` or `shown` (default): the stage panel of the Misaki chat | `misaki-chat.js` |
| `syntaxstack.misaki.language` | `vi`, `en`, or `ja` for Misaki's voice. Defaults to the game language until a choice is saved. | `misaki-chat.js` via `storage.js` |
| `syntaxstack.misaki.autoplay` | `off` when Misaki voice auto-play is disabled in the Options Sheet | `misaki-chat.js` via `storage.js` |
| `syntaxstack.misaki.profile.v1` | JSON learner preferences (`goal`, `practice`, `feedback`, `focus_grammar`) | `misaki-profile.js` |
| `syntaxstack.misaki.reinforce.v1` | JSON Level 1 strategy bandit (`strategies`, `byGrammar`) & Level 2 cross-mode transfer graph (`skills`) | `misaki-reinforcement.js` |
| `satz-theme` | `light` or `dark`; absent until the learner uses the switch (then the system preference applies and is followed live) | `theme-init.js` (no `syntaxstack.` prefix) |
| `syntaxstack.puzzles.seen` | JSON array of the last 500 bank puzzle ids served, oldest first (a custom `c-` id is never stored). Sent as `exclude_ids`, so a puzzle seen in any game or in grammar practice is not repeated while others remain. | `recordSeenPuzzle` in `fetchPuzzle` (`main.js`) and `practiceGrammar` (`skills.js`); read by `loadSeenPuzzles` |
| `syntaxstack.practice.mistakes` | JSON array of the last 40 mistakes: `{topic, puzzleId, errorGroup}` from Wort Rescue wrong answers (non-standalone, non-mock) and `{topic, levelId, errorGroup, rows}` from Satz Rows failures (not practice, not `empty`) | `recordMistake` |

`sessionStorage` key `ss.wave` marks that the title key wave already played in this tab; `syntaxstack.misaki.chat`
holds the Misaki chat history (last 60 messages) for the tab.

The mistake history includes the player's board (`rows`) so "Sửa lỗi trên bàn" can restore it. Nothing in storage
is sent to the server, except the topic labels derived from it (`weak_topics`), the list of finished scenes
(`rows_completed`), the seen puzzle ids (`exclude_ids`, at most 500), the device id (the `X-Device-Id` header), the ids of recent mistakes (`from_puzzles`, only when the learner asks Misaki for a set from
their mistakes), and, once a sync code is linked, the allowlisted keys below as one opaque object. The sync
allowlist (`sync.js`) is: `skills`, `skills.seen`, `grammar`, `grammar.met`, `tips.seen`, `reviews`, `practice.mistakes`, `puzzles.seen`, `rows.progress`,
`rescue.highscore`, `pvp.rating`, `rescue.prefs`, `practice.listen`, `sound`, `satz-theme`, plus Misaki's structured non-PII settings & reinforcement (`misaki.profile.v1`, `misaki.reinforce.v1`, `misaki.language`, `misaki.autoplay`, `misaki.body`, `misaki.stage`). Device ids,
nicknames, tokens, tickets, room and run state, opened grammar cards (`grammar.seen`), free-text Misaki chat/memory, and the sync link itself are never in it.
Merge rules: newer entry per skill and per grammar point, the better stars and score per scene, the union of the
mistake history (last 40), the union of the met grammar keys (last 80) and of the seen tips (last 20), the union of the seen puzzle ids (remote order first and local last, a repeated id keeps its latest place, no `c-` ids, last 500), the larger high score, for reviews the entry seen later (a tombstone wins unless the
item was missed again after it), and the local value for plain settings.

## The practice screen

"Luyện theo lỗi" on the start screen opens `screen-practice` (`main.js: showPractice()`). It uses the
learner's history. `storage.practiceFocus(topics)` takes the last 40 mistakes, counts them by topic and picks
the most frequent; with no history the focus is Động từ. The scene is the saved scene id if it is one of
`d1` to `d5`, otherwise a default per topic (`PRACTICE_LEVEL`: Mạo từ `d2`, Cách & giới từ `d3`, Động từ `d1`,
Trật tự câu `d5`). Three items:

1. **Phân tích câu**: opens that scene with the authored mistake board (`GET .../practice`), checks it and opens
   the sentence breakdown.
2. **Sửa lỗi trên bàn**: opens the board the learner failed with if it is for the same scene, else the authored
   mistake board; the learner fixes it and checks.
3. **Thử lại Wort Rescue**: takes the remembered puzzle id (or a new Easy tier 1 puzzle of the topic), calls
   `GET /rematch`, and opens the verified variant in a standalone puzzle panel with the tutor sentence.

Practice sessions do not write stars, progress or mistake history (`returnTo` is set), and the standalone
puzzle panel does not record mistakes. The legacy `?demo=judge` URL opens this practice screen.

### Presenter keyboard shortcuts

From the home screen, while focus is outside an input:

| Shortcut | Opens |
| --- | --- |
| `Ctrl+Alt+1` | The ordinary classroom creation form; the presenter still opens a real room. |
| `Ctrl+Alt+2` | The "Tạo câu đố từ câu" screen. |
| `Ctrl+Alt+4` | Misaki's ordinary 1v1 menu, level 1 selected and training enabled; the presenter still starts the match. |

Shortcuts ignore held-key repeats, composition and editable fields, and only work from home, so they cannot
abandon a live match or reset work already on screen.

## 14. Mock mode and demo hooks

### Mock mode

`?mock=1` makes `api.js` import `mock-api.js`, `mock-rows.js` and the other `mock-*.js` files instead of
calling the server. It exists so the UI can be developed and screenshotted without the backend:

```bash
python -m http.server 5173 -d frontend     # then open http://localhost:5173/?mock=1
```

(`.claude/launch.json` has this as `frontend-mock`.) The mocks hold their own answers in the browser, so mock
mode is for UI work only, never for judging correctness. Coverage:

| Feature | In mock mode |
| --- | --- |
| Puzzles | 4 hand-written German puzzles, one per type (`nextPuzzle`, `submitAnswer`, `getHint`, `rematch`), no real checker; answers carry `gender_marks` |
| Explain | built from the mock answer's explanation, `source: "canned"` |
| Satz Rows | one scene, `d1`; run has no trace; hints and practice are mocked |
| Custom sets | `createCustomSet` and `getCustomSet` return the canned bank puzzles repeated for each sentence (up to 5), with a d1-shaped scene of one row per sentence; text containing `xyz` fails as an unknown word; the share link adds `&mock=1` |
| Misaki chat | canned keyword rules |
| Mistake history | not recorded |

### URL hooks

| Parameter | Effect |
| --- | --- |
| `mock=1` | use the in-browser mocks |
| `lang=en` | start in English |
| `diag=1` | adds a hidden `<pre id="errlog">` collecting runtime errors, unhandled rejections, `console.error` text and, after 3.5 s, `W <scrollWidth>/<innerWidth>` for overflow checks (used by headless checks) |
| `mode=rescue\|practice`, `level=easy\|standard` | used by the Wort Rescue demo hooks below |
| `demo=board` (or any value not listed below, such as `lock`) | start Wort Rescue with a prepared board: mixed topics, one error row, score 1240, streak 3, one Bom, one Hoàn tác, light NGUY; the random generator is seeded (`mulberry(7)`) so trays repeat |
| `demo=lock` | the same board with row 5 completed and the lock open |
| `demo=cross-clear` | solo-practice prototype. Put the single block at the intersection, then answer the question below or beside the board. The correct answer clears the cross and makes room for the 3×3 block. Use `mock=1` for a repeatable question. |
| `demo=all-clear` | start the All-clear challenge with a prepared board and one tray. The same challenge is available from the Wort Rescue setup. |
| `daily=YYYY-MM-DD` | open that date’s Daily All-clear. The date determines the board and tray. The home button starts the current day in Vietnam time, and sharing a result links to its date. |
| `demo=puzzle-fill-blank`, `puzzle-predict-output`, `puzzle-parsons`, `puzzle-find-bug` | as `lock`, then open a puzzle of that type immediately. With the real API the client keeps requesting puzzles until the type appears (up to 80 tries); with the mock it picks the matching mock puzzle |
| `demo=end` | the Wort Rescue result screen with two sample mistakes and a crash; also stores a high score of at least 1500 |
| `demo=skills` | the skill map with sample data (shown only, never saved) |
| `set=<id>` | open the shared view of a custom puzzle set (with `mock=1`, ids `mock0001` and `demo` exist) |
| `demo=custom` | opens the "Tạo câu đố từ câu" screen |
| `demo=drill` | opens the der/die/das drill |
| `reviews=demo` (with `mock=1`) | seeds a few due reviews so the "Ôn tập" badge shows |
| `demo=misaki` | opens the Chat with Misaki screen (`?mock=1` answers with canned keyword rules) |
| `demo=judge` | legacy alias for the ordinary practice screen |
| `demo=rows-select` | scene select with `d1` (2 stars) saved |
| `demo=rows-partial` | scene `d1` with the first sentence half built |
| `demo=rows-fail` | `d1` with a wrong article placed, checked, then hint 1 |
| `demo=rows-trace` | `d1` with the first row built, checked, breakdown panel opened |
| `demo=rows-pass` | `d1` solved and checked (pass animation) |

Caution: `demo=rows-select`, `demo=end` and, without `?mock=1`, `demo=rows-fail`, `rows-trace` and `rows-pass`
**write to `localStorage`** (scene progress, the mistake history, the high score). Use a private window or clear the
keys afterwards.

## 15. Open questions

- **Tutor latency (Q5).** The frontend timeout is 30 s (`TUTOR_TIMEOUT_MS`) and provider timeout is 20 s standard / 28 s multi-step agent. After about a week of traffic,
  calibrate to roughly 1.5 times measured p95. No completed measurement is recorded.
- **Visual acceptance (V3).** Bauhaus styling, both themes, gender marks, share image and icons are implemented.
  The full screenshot tour, accessibility/overflow checks and director sign-off specified in
  [the redesign criteria](satz-redesign-spec.md#done-when) still need completion evidence.

Intentional limits: Rows mock data contains only d1; other scenes use the real server. Practice without a
saved scene uses the fixed easy defaults d2/d3/d1/d5; using d6 for articles would be too hard. Transform/Listen/Reply
panels, listening opt-out, encountered-grammar tracking, one-time tips, imperative punctuation and grammar-example audio
are implemented ([validator-and-safety.md](validator-and-safety.md#11-transform-listen-reply-and-hj-checker-invariants)). Track remaining work in [open-questions.md](open-questions.md).

## SEO and sharing

Production domain: `https://satz.screepai.moe` (no trailing slash in the base; root URLs end with `/`).
It is used only where an absolute URL is required. To change it run
`python tools/social/set-site-url.py https://new-domain` (stdlib, idempotent, reads the old domain from the
canonical link). Places it appears:

- `frontend/index.html`: `canonical`, `og:url`, `og:image`, `twitter:image`, JSON-LD `url` and `image` (see the comment in the head).
- `frontend/robots.txt`: the `Sitemap:` line.
- `frontend/sitemap.xml`: the single `<loc>`.

Head: Vietnamese title and description ("Satz Stack — Học tiếng Đức bằng cách xếp khối từ"), Open Graph, Twitter
`summary_large_image`, JSON-LD `WebApplication` (`teaches: Tiếng Đức A1-A2`), `color-scheme` `light dark`, two `theme-color` metas, `<noscript>` notice.

Icons and manifest (all in `frontend/`): `favicon.svg`, `favicon.ico` (32px), `apple-touch-icon.png` (180),
`manifest.json` (named `.json`, not `.webmanifest`, because Python mimetypes may serve the latter with the wrong
type), `icon-192.png`, `icon-512.png`, `icon-maskable-512.png`.

Social card: `frontend/og-image.png` (1200x630) and the icons are generated from `tools/social/og-card.html` and
`tools/social/icon.html`. Regenerate with `powershell -File tools/social/build.ps1` (headless Edge, needs network
for Google Fonts); see `tools/social/README.md`. The checked-in social card and icons use the Bauhaus
blocks artwork. Their existence does not establish full visual acceptance of every app screen.

Dynamic titles: `js/title.js` sets `document.title` per screen. `show()` in `main.js` calls `setScreenTitle(id)`;
`rows-screen.js` calls `setLevelTitle(order, title)` when a scene opens (`Màn 3 · Đi đâu? — Satz Stack`).
