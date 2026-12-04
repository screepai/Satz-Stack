# Satz Stack redesign: "Bauhaus blocks"

Owner decision (2026-11-29): full frontend redesign in the Bauhaus blocks direction, plus a new share
image and icons. This spec is the director's brief. Structure and behaviour stay the same; the look changes.

Status checked 2026-12-04: Bauhaus CSS, theme selection, post-answer gender marks and Bauhaus social
artwork are implemented. Full screenshot-tour/accessibility acceptance and director sign-off are not
established by this documentation pass (V3 in [open-questions.md](open-questions.md)). The token table is
the design reference; `frontend/css/base.css` is the implementation source of truth, including contrast fixes.

## Idea in one line

Words are flat, solid blocks with thick ink outlines and hard shadows, stacked on warm paper. Primary
colours carry meaning: the four topics on the board, and noun gender after an answer. There is no code
look anywhere: no terminal chrome, no monospace, no film grain and no glow.

## Tokens (replace the `:root` block in css/base.css)

Light is the default. Dark mode is `:root[data-theme="dark"]`, set before first paint by `js/theme-init.js`:
the saved choice (`localStorage` `satz-theme`), else the system `prefers-color-scheme`, followed live until a
choice is saved. A light | dark switch sits beside VI | EN on the start screen (`js/theme.js`).

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `--bg` | `#F2ECE0` | `#16140F` | page (warm paper / warm black) |
| `--case` | `#FBF8F1` | `#221F19` | cards, panels, board plate |
| `--case-hi` | `#E8E1D3` | `#2E2A22` | hover, inset wells, empty cells |
| `--plate` | `#E4DCCB` | `#100E0B` | sunken areas (board well) |
| `--ink` | `#141210` | `#0A0908` | outlines and hard shadows (dark: still near-black, so the blocks keep their edges) |
| `--text` | `#141210` | `#F2ECE0` | body text |
| `--muted` | `#5E584E` | `#A9A193` | secondary text |
| `--faint` | `#938B7D` | `#6B645A` | hints, disabled |
| `--line` | `rgba(20,18,16,.12)` | `rgba(242,236,224,.10)` | hairlines |
| `--line-2` | `rgba(20,18,16,.28)` | `rgba(242,236,224,.22)` | stronger hairlines |
| `--red` | `#D93A2B` | `#EE4B3B` | Bauhaus red |
| `--blue` | `#2049B8` | `#4A78E8` | Bauhaus blue |
| `--yellow` | `#F3B70C` | `#F5C21E` | Bauhaus yellow |
| `--green` | `#23845A` | `#3BAA76` | only for "das" and success |
| `--on-red/blue/green` | `#FFFFFF` | `#0A0908` | text on those fills; dark text maintains contrast on brighter dark-theme fills |
| `--on-yellow` | `#141210` | same | text on yellow |

Mappings (keep the existing token names so the current CSS still resolves):
- Topics: `--cap-variables` (Mạo từ) = blue, `--cap-conditions` (Cách & giới từ) = yellow,
  `--cap-loops` (Động từ) = red, `--cap-functions` (Trật tự câu) = ink fill with paper text.
  `--matcha/--mustard/--coral/--ice` become aliases of these.
- Status: `--ok` = green, `--warn` = yellow, `--crash` = red, `--led-off` = `--case-hi`.
- Gender (new): `--g-m` = blue (der), `--g-f` = red (die), `--g-n` = green (das), `--g-pl` = yellow (Pl.).
- Radii: `--r-key 4px`, `--r-cap 3px`, `--r-case 6px`, `--r-panel 6px`, `--r-ctl 4px`. Bauhaus is almost square.
- New: `--bw: 2.5px` (block border), `--shadow-block: 0 4px 0 var(--ink)`,
  `--shadow-card: 6px 6px 0 var(--ink)`, `--shadow-press: 0 1px 0 var(--ink)`.
- `html { color-scheme: light }` (the dark block sets `color-scheme: dark`), `<meta name="color-scheme"
  content="light dark">`, two `theme-color` metas with media queries (`#F2ECE0` / `#16140F`); once a theme is
  saved, `theme-init.js` gives both metas that theme's colour.

## Type

- One family: **Be Vietnam Pro** (Vietnamese and German umlauts), weights 400, 600, 800.
  The app self-hosts that family in `frontend/vendor/fonts/be-vietnam-pro/`; it makes no Google Fonts
  request. Bricolage Grotesque and JetBrains Mono were removed. The social-card build tool still uses Google Fonts.
- `--f-display` and `--f-ui` = Be Vietnam Pro. Point `--f-mono` at it too, so every former monospace
  label stops looking like code. Numbers use `font-variant-numeric: tabular-nums`.
- Display (wordmark, screen titles, scores): 800, tracking -0.02em, tight leading 1.0–1.1.
- Small labels (former mono caps such as "CẤP ĐỘ", "ĐIỂM"): 800, 11–12px, uppercase, tracking 0.08em.
- German words on tiles: 600, normal case, never uppercase-transformed. German is case-sensitive.

## Components

**Block (the keycap)**: flat fill with no gradient, `var(--bw)` solid ink border, `--r-key`,
`--shadow-block`. Hover lifts 1px (shadow 5px). Press `translateY(3px)` with `--shadow-press`. Selected:
a 3px outline in `--text`, offset 2px. Disabled: `--case-hi` fill, `--faint` text, dashed border, no shadow.
Empty board cells: `--case-hi`, 1px `--line-2` border, no shadow, with a small centred dot instead of "+".

**Wordmark**: SATZ / STACK as square letter blocks. SATZ in red, blue, paper, yellow, and STACK in
paper, ink (paper letter), paper, red and blue. Ink text on paper and yellow blocks, white on red and blue.
Same block rules as above, with a 6px hard shadow.

**Buttons**: primary is a red fill with white 800 text, ink border and block shadow. Secondary is a
`--case` fill with an ink border. Segmented choices (level, mode) are joined blocks, and the active one
is yellow. The ↵ glyph on big CTAs stays.

**Cards/panels/modals**: `--case` fill, `--bw` ink border, `--r-case`, `--shadow-card`. A topic-coloured
header band (a 6px top border in the topic colour) where a card belongs to a topic. Modal backdrop:
`rgba(20,18,16,.45)` with no blur.

**Board**: the plate is `--plate` with an ink border. Pieces are blocks in topic colours, and their labels
(der, mit, V, SVO) are set in Be Vietnam Pro 800. The danger row uses red diagonal hatching
(`repeating-linear-gradient` 45°, red on `--case`), keeps its ✕ mark and drops the crack zig-zag.

**Status lights** (ỔN/NGUY/SẬP, KIỂM/SAI/ĐÚNG): 10px solid circles with an ink border. Off is
`--led-off`, and the lit one is filled green, yellow or red with no glow.

**Gender marks (new)**: after a correct or revealed Wort Rescue answer, the answer response carries
`gender_marks: [{word, gender: "m"|"f"|"n"|"pl"}]` (backend adds it). In the solved sentence, wrap each
matching word in order in `<span class="g g-m">`: a 4px underline bar in the gender colour plus a tiny
superscript article ("der/die/das/Pl.") in the same colour, 800 weight, 10px. Satz Rows results do the
same from each sentence's `phrases` (role noun, `gender`, `number`, tile `start/end`). The mark goes on the
noun tiles of passed rows only. Show a small legend once under the result: ■ der ■ die ■ das ■ Pl. Never
mark anything before an answer.

**Misaki**: chat bubbles become blocks. Misaki's bubbles are `--case` with an ink border, and the learner's
are blue with white text. The stage backdrop is flat `--case-hi` with one large pale geometric shape
(a circle) behind her. Her avatar fallback is a yellow circle block.

**Background decoration (home only)**: replace the floating keycap words with 3–4 large flat geometric
shapes at the page edges (a red circle, blue quarter-circle, yellow triangle and ink bar), partly off-screen,
at 100% opacity but behind content. Hide them under 720px, or keep one small shape. Remove the film-grain
`body::before` and the dotted grid.

**Motion**: keep the existing timings and easings. Block placement keeps its drop. Remove glow, pulse
and shimmer effects. All motion respects `prefers-reduced-motion`.

## Share image and icons (tools/social)

- `icon.html` shows three stacked horizontal blocks (yellow on top, red in the middle shifted right,
  blue at the bottom) with ink borders and hard shadows, on `#F2ECE0`. The maskable variant keeps the
  blocks inside the 80% safe zone. `favicon.svg` is the same shape drawn as an SVG and must stay legible
  at 16px, so use thicker borders there.
- `og-card.html` (1200×630): paper background, the block wordmark on the left, the tagline "Học tiếng
  Đức bằng cách xếp khối từ" in 800, and a sample row "Ich · warte · auf · den Bus ." as blocks with the
  gender mark under "Bus" (der, blue). Add two large geometric shapes at the right edge and the URL
  satz.screepai.moe in small caps.
- Regenerate with `tools/social/build.ps1`. It writes og-image.png, icon-192/512/maskable,
  apple-touch-icon.png and favicon.ico. Update manifest.json `theme_color`/`background_color` to `#F2ECE0`.

## Scope and non-goals

- Restyle every screen: home, Wort Rescue board and puzzle modal (fill, context, parsons, find-error),
  results/end screens, Satz Rows (select, board, pass/fail/trace), PvP, ranked, leaderboard, races, rooms,
  skills, practice and Misaki chat/stage.
- Don't change the game logic, API calls, i18n strings or DOM structure, except where a class or wrapper
  is needed for styling or for gender marks.
- No new dependencies, frameworks or font families.
- Every text and fill pair passes WCAG AA, including the dark mode.

## Done when

Both the light and dark themes have been screenshotted at 1440×900 and 390×844 for every step in the tour
script. There is no horizontal scroll, no console errors and no leftover monospace or old palette colours
(`grep` for the old hex values). og-image and icons are regenerated, and the director has signed off.
