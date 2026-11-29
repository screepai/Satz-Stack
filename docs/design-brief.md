# Satz Stack: design brief v2 ("Keycap")

Replaces v1. Read with `docs/api-contract.md` and [frontend.md](frontend.md).
UI language: Vietnamese (English with the VI | EN switch). Plain HTML/CSS + vanilla JS ES modules, no framework, no build step.

**Status: superseded.** The current look is "Bauhaus blocks" (flat blocks, thick outlines, warm paper, light
and dark themes, gender colours after an answer), specified in [satz-redesign-spec.md](satz-redesign-spec.md)
and implemented in `css/base.css`. This brief is kept as the record of the Keycap look (commit `b1b2408`);
its structure, behaviour and motion timings still apply, its tokens, keycap and type sections do not.

The game used to teach Python and the brief used a code editor metaphor (file tabs, a terminal, syntax
colours, a blinking caret in the wordmark). That metaphor is removed. Nothing on screen looks like code
or a terminal any more.

## Why v1 looked generic

| v1 | Problem |
| --- | --- |
| Navy + pastel purple/blue/mint, pills everywhere | The default "AI dark dashboard" palette; nothing owned |
| Emoji as icons | Reads as placeholder, renders differently on every OS |
| Flat rounded squares with a centred faint glyph | Blocks have no material, no reason to exist |
| Every panel is the same rounded card | No hierarchy; the board doesn't feel like the hero |
| Motion = generic fades and pulses | Nothing tells you the game *heard* you |

## The idea: word blocks you press like keys

Every block is a **keycap**: a word piece with a real top face and skirt. The board is a **plate** with
empty sockets, and placing a word is pressing a key. A German sentence is built from word blocks, so the
metaphor fits: in Satz Rows the tiles are **1u / 2u / 3u keys**, sized by word length (a long noun like
*Lehrerin* is a 3u key).

When in doubt, ask "what would a key do?" Do not add anything that looks like code, a terminal or an
editor.

## Tokens (defined on `:root` in `css/base.css`)

### Surfaces (warm graphite, not navy)
| Token | Value | Use |
| --- | --- | --- |
| `--bg` | `#141518` | page |
| `--bg-grain` | subtle SVG noise at 3% opacity over `--bg` | kills the flat-digital look |
| `--case` | `#1D1F24` | the board case / main panels |
| `--case-hi` | `#2A2D34` | case top-edge highlight (1px inset) |
| `--plate` | `#0F1013` | socket well colour |
| `--line` | `rgba(236,232,223,.07)` | hairlines |
| `--text` | `#ECE8DF` | warm off-white body text |
| `--muted` | `#8E8A80` | secondary |
| `--faint` | `#5C5952` | tertiary, disabled |

### Keycap colourways (cap = top face, skirt = side, legend = text)
The four colours are the four **topics** of the German game. They mark what a block is about, not its
grammatical gender: a gender colour on a block would give the answer to der / die / das away.

| Topic key | Name in the game | Colour | `--cap` | `--skirt` | `--legend` |
| --- | --- | --- | --- | --- | --- |
| variables | Mạo từ (articles) | Matcha | `#9BCF9F` | `#5F9467` | `#14261A` |
| conditions | Cách & giới từ (cases and prepositions) | Mustard | `#F2C14E` | `#B98C1F` | `#33240A` |
| loops | Động từ (verbs) | Coral | `#F2876A` | `#B95A3F` | `#3A140A` |
| functions | Trật tự câu (word order) | Ice | `#86C9E6` | `#4F92B1` | `#0C2633` |
| neutral (UI keys, articles in Satz Rows) | Alpha | `#E6E0D2` | `#A9A291` | `#24231F` | |
| danger | Error | `#2E2729` | `#1C1718` | `#FF5D5D` | |

Legends on the Wort Rescue pieces are short German words: `der` (articles), `mit` (cases and
prepositions), `V` (verbs) and `SVO` (word order).

Status lights: ok `#7EE081`, warn `#FFC447`, crash `#FF5D5D`, each with a 6px glow of the same colour at 60%.

### Type
- **Display:** Bricolage Grotesque 800 (the wordmark, titles, screen headers). Vietnamese subset.
- **UI:** Be Vietnam Pro 400/600. **German sentences and words are set in the UI face**, 19 to 20px, normal
  case, never uppercased (German is case-sensitive).
- **Small labels and numbers:** JetBrains Mono 500/700, only for short uppercase labels, key legends and numbers
  (`font-variant-numeric: tabular-nums` for score and counters). No monospace body text anywhere.
- Scale: 12 / 14 / 16 / 20 / 28 / 44 / 64. Tight tracking (-0.02em) on display sizes only.

### Radii and spacing
Keycap radius 7px (top face 6px inset), case 18px, panels 14px, small controls 8px. **No pill shapes** except the status light housing. 4px spacing grid.

## The keycap (core component, build it once, use it everywhere)

Pure CSS, no images:
- Outer element = skirt colour, radius 7px, `padding-bottom: 4px` (the skirt visible below the top face).
- Inner `.cap-top` = cap colour, radius 6px, a soft radial highlight so the top looks slightly dished, and a 1px top inner highlight.
- Drop shadow under the key: `0 2px 0 rgba(0,0,0,.35), 0 6px 14px rgba(0,0,0,.25)`.
- **Legend:** top-left aligned, mono 700, legend colour, 6px inset. In Satz Rows the token text is the content, so it is centred and set as a word.
- **Pressed state** (`:active`, and the "thock" after placement): top face translates down 2px, skirt shrinks from 4px to 2px, shadow tightens. 90ms down, 140ms up.
- Width in units: `--u` = one socket. 2u/3u keys span sockets plus the gaps between them.
- Empty socket: `--plate`, radius 6px, inset shadow, and a tiny stem cross (`+`, 8px, `--line` colour) in the centre.
- **Danger tile (✕):** the Error colourway, legend `✕` in red, a 1px red hairline crack across the top face, and it sits 1px lower than normal keys (feels dead). It marks a row that was answered wrongly. The old `ERR` legend is gone.

UI buttons are keycaps too: primary actions use the Alpha colourway. **"Kiểm tra" (check) and "Chốt" (lock in the answer) are styled as Enter keys** (wide cap, `↵` bottom-right). Secondary actions are flat text buttons, not boxed.

## Icons

No emoji anywhere. Inline SVG, 1.75px stroke, 20px, `currentColor`, rounded joins, in the `js/icons.js` map: bomb, shuffle, undo, search, flame (streak), lock, check, x, lightbulb (hint), speaker (the "Nghe" button), chevrons. Items are small Alpha keycaps with the icon as legend and a count `×2`. The four items are **Bom**, **Xáo khối**, **Hoàn tác** and **Soi lỗi** (the free second hint for the next puzzle).

## Layout

### Header = indicator strip
A slim bar (52px):
- Left: the wordmark "Satz Stack" in Bricolage Grotesque 800. No caret, no blinking.
- Centre (desktop): the mode label in small caps.
- Right: three **status lights** with tiny labels. In Wort Rescue they read **ỔN** (stable), **NGUY** (warning) and **SẬP** (crash); in Satz Rows **KIỂM** (checking), **SAI** (wrong) and **ĐÚNG** (right). The lit one glows, the others are dim `#3A3833`. Then the score in big tabular mono, and the streak as a flame with `×3`, Mustard when 2 or more.

### Desktop (>= 1024px)
Two columns, board left (the hero, max 600px square for Wort Rescue), side column right (max 380px): tray, items, legend. The puzzle panel **docks into the side column** and slides over it, so the board and its locked row stay visible. The board dims to 55% except the locked cells.

### Phone (< 1024px)
The strip collapses to wordmark, lights (dots only) and score. Board full width with a 16px gutter. Tray below, items below that. The puzzle opens as a bottom sheet (max 88vh) with a grab handle. Touch targets 44px or more. No horizontal scroll at 375px.

### The case
The board sits in a "case": `--case` background, 18px radius, 14px padding, a 1px `--case-hi` top inner edge and a long soft shadow. Socket gap 6px. The Satz Rows board has a left gutter with row numbers; there are **no indent columns** (German sentences do not indent). The verb of each row is given: it starts on its row and can slide only along that row.

## Screens

1. **Start.** The title as two rows of keycaps: **SATZ** over **STACK**, one letter per key (4 keys over 5; four random letters take a topic colour). On first load the keys press in a wave, once. Under it the line "Học tiếng Đức bằng cách xếp khối từ" and two mode cards: **Wort Rescue** ("Xếp khối, giải đố từ vựng để dọn hàng. Sai 2 lần là sập.") and **Satz Rows** ("Mỗi hàng là một câu tiếng Đức. Động từ có sẵn; thêm giới từ, mạo từ và danh từ cho đúng."). Each card has a tiny live preview. Below: level keys (Beginner / Intermediate / Advanced) and a Rescue / Luyện tập / Xếp hạng switch. The hub groups the other features: Học, Thi đấu, Giáo viên.
2. **Wort Rescue game.**
3. **Satz Rows level select:** the five scenes as wide keycaps with number, title and stars; locked scenes show a lock.
4. **Satz Rows game:** goal, board, tray and a side panel with the built sentences, hints, the sentence breakdown and the result.
5. **End / result screens:** big score, the run's numbers as a "receipt" with dotted leaders, the "Báo cáo lỗi" list (red left rule, topic chip, prompt, explanation), and keycap buttons.

## Puzzle panel (Wort Rescue) and sentence panel (Satz Rows)

A calm panel for reading German, not an editor window:
- Title bar with a **label tab**: the topic name ("Mạo từ", "Cách & giới từ", "Động từ", "Trật tự câu"), or "Câu của bạn" in Satz Rows. The tab has a 3px top border in the topic colour; the right side shows the tier (`tier 2/3`), `BOSS 1/2` or the check count. A check mark appears on the tab when the answer is right.
- The German sentence is shown as one sentence in the UI face, with `lang="de"`, not as code. `___` is a dashed inline blank that shows the chosen fragment.
- Options are Alpha keycaps; the selected one is pressed and topic-coloured. "Put the words in order" chunks are wide keycaps in a row; they can be dragged, and left and right keys move the selected chunk (no indent keys).
- Hints: a lightbulb row "Gợi ý 1/3 · −10% điểm" that expands inline as a quiet muted note. When Misaki writes the hint, it appears as a labelled "MISAKI" block.
- **"Chốt"** is the Enter key that locks in the answer. In Rescue mode a confirm row replaces the footer: "Chốt câu trả lời này? Chỉ có 1 lần." with the keys "Chốt ↵" and a text button "Xem lại". With more attempts, "Kiểm tra" submits directly.
- Result: right = a check on the tab and the panel edge flashes Matcha once; the sentence appears with a **"Nghe"** button (the German voice) when voice is available. Wrong = a short comparison: the learner's sentence with `-` in red, the correct sentence with `+` in Matcha, then the explanation as a quiet note, and "Vì sao mình sai?".
- Soi lỗi: the item that makes hint 2 free for the next puzzle.

## Motion

Easing tokens on `:root`:
```css
--ease-out: cubic-bezier(0.23, 1, 0.32, 1);
--ease-in-out: cubic-bezier(0.77, 0, 0.175, 1);
--ease-drawer: cubic-bezier(0.32, 0.72, 0, 1);
```
Rules: animate only `transform`, `opacity`, `filter`, `clip-path`. Never `transition: all`. Never scale from 0 (min 0.9). Exits faster than entrances. Hover effects only inside `@media (hover: hover) and (pointer: fine)`. Nothing animates on keyboard-driven actions except state feedback. Interruptible UI uses transitions; one-off sequences use WAAPI (`el.animate`).

| Moment | Frequency | Motion |
| --- | --- | --- |
| Pick up a piece | very often | Lifts 1:1 with the pointer (pointer capture), scale 1.04, shadow grows. The sockets under the ghost light up in the topic colour at 35%; an invalid drop shows no ghost and tints the piece 10% red. |
| Place a piece | very often | Caps drop from `translateY(-6px) scale(1.03)` to rest in 120ms ease-out, then a 2px press and release in 90ms. Stagger 12ms across the cells. Total under 220ms. |
| Tray refill | every 3 placements | 3 pieces enter `translateY(8px)` + opacity, delays 0/40/90ms, 220ms ease-out. |
| Row locks | often | Locked caps press down 2px and stay; a light sweep runs under the row once via `clip-path`, 380ms; then a slow 2.4s breathing glow while the puzzle is open. |
| Puzzle opens | often | Desktop: the panel enters `translateX(24px)` + opacity, 260ms ease-out. Phone: sheet `translateY(100%)` to 0, 340ms drawer easing. Close: 180ms. |
| Correct: clear | often | Each cap pops: `translateY(-16px) rotate(±4–8deg) scale(.92)` + opacity 0, 260ms, stagger 22ms. `+375` floats up 24px, 700ms. The score rolls (400ms). |
| Wrong: danger row | rare | Caps shake (3 cycles, 6px, 300ms), then crossfade to ✕ danger tiles with a 2px blur masking the swap. The **NGUY** light blinks twice and stays lit. |
| Sửa lỗi fixed | rare | The ✕ tiles crack apart: each splits into two halves that drift ±10px and fade, 320ms. **ỔN** relights. |
| Crash | rare | **SẬP** lights, the board flickers once (120ms), then caps fall row by row from the bottom, 700ms, 30ms stagger. |
| Satz Rows pass | per scene | Rows flash Matcha (120ms) then lift away like a clear, 200ms apart; stars settle with a 1.15 to 1 scale. |
| Satz Rows fail | per check | The wrong row's caps shake once (200ms), its gutter number turns red, and the checker line slides down from the title bar (200ms). |
| Buttons and keys | always | Keycap press (2px down, skirt shrink), 90ms down, 140ms up. |
| Hover | desktop only | Keycaps rise 1px and brighten 4%, 150ms. |

Reduced motion: keep opacity and colour changes (lights, flashes, fades of 150ms), remove all translate, rotate and scale and the falling crash.

## Quality bar

- Looks intentional at 375px and at 1440px; nothing touches a screen edge on phone without the 16px gutter.
- No emoji, no code or terminal look, and no default browser focus rings (a 2px Mustard outline, offset 2px, keyboard focus only via `:focus-visible`).
- Numbers never jitter (tabular-nums).
- Every interactive element has a pressed state.
- Gender is never shown by colour before an answer. After an answer, gender may be marked on the noun (the answer response has `gender_marks`).
