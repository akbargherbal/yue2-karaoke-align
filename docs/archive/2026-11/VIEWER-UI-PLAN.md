# VIEWER-UI-PLAN.md — redesign the score + karaoke viewer

> **Archived 2026-12-15.** Frozen shipped design record of 2026-11-27. Do not update.
> Current reference: [SCORE-PLAYER.md](../../reference/SCORE-PLAYER.md).

Status: **shipped, 2026-11-27.** Implemented after loading the
`frontend-design` and `ux-designer` skills; verified in headless Chromium at
all four target viewports against the real four-take run. The rest of this file
is the original design brief, kept as the record of the acceptance criteria.
See [Shipped result](#shipped-result) for what actually went out.

## Shipped result

Rebuilt `scripts/score_player-template.html`, the `view_run.py` index and this
run's generated viewers in place:
`/content/20261127-181403_wolf_random4_a015/karaoke/score/` (4 takes, 259/239/
279/214 s, 131 words each). A1 `.player.html`, alignment, audio and the
`words.json` schema were not touched.

| Viewport | `scrollWidth` vs `innerWidth` | Page height | Wave / chords / sections width | Piano roll |
|---|---|---|---|---|
| 2560×1440 | 2560 / 2560 | 1440 | 1546 | 898×460 |
| 1920×1080 | 1920 / 1920 | 1080 | 1143 | 661×346 |
| 1440×900 | 1440 / 1440 | 900 | 840 | 484×260 |
| 390×844 | 390 / 390 | 1735 | 332 | 332×260 |

All four widths: no horizontal scroll, no clipped controls, no console errors,
no network requests (only local `file://` HTML/audio), and the line navigator
highlights the active lyric. The index grid is 4/4/3/1 columns at those widths.

Also verified with headless Chromium: `Space` play/pause, `←`/`→` seek ±2 s,
`z` zoom and `f` follow toggles (both persisted in `localStorage` across
reload), line-list click-to-seek, visible `:focus-visible` rings on all controls,
DPR-2 backing store (1143 CSS px → 2285 device px) and clean resize via
`ResizeObserver`. Words-only and lab-only takes collapse all empty lanes;
`python3 -m unittest discover tests -q` passes 24 tests.

Decisions: `--no-pages` is the target (no MuseScore on the VM); the right column
carries a click-to-seek line navigator instead of a decorative filler; an
experiment that stretched lanes to fill the viewport was reverted because it
created a hollow panel on words-only takes. The A1 `.player.html` is unchanged
and remains a later pass.

## Why this exists

The score + karaoke viewer (`scripts/score_viewer.py`,
`scripts/score_player-template.html`, `scripts/view_run.py`) is functionally
complete: word-level karaoke, waveform, bars, chords, sections, piano roll with
vocal + instrumental (piano) roles, and an index gallery. It was ported from
`score-lab` as an inspection surface, not designed as a desktop application.

On a 27" display the result reads as one long strip:

- With `--no-pages`, `.grid.nopages` collapses to a single column, so the
  waveform and piano roll stretch to the full ~2500 px content width while the
  canvas heights stay fixed at 130 px / 180 px (chords 34 px, sections 28 px).
- The lyric block, transport controls and readout are stacked above the lanes
  rather than forming a workspace; nothing is tiled.
- Base type is 14 px; the current lyric line is 27 px; the gallery index is a
  plain table.
- There is no content max-width, no visual hierarchy between primary timeline
  and secondary lanes, and no screenshot-based visual QA.

A quick 12-column tiling attempt was made on 2026-11-27 (waveform + chords,
piano roll + sections) and **rejected as still ugly**. It was reverted; this
plan starts from the committed template, not from that attempt.

## Goal

Make the score + karaoke viewer a **desktop-first, tiled workspace** that looks
intentional at 2560×1440 and still works at 1920×1080, 1440×900 and phone width,
without changing the data contract or the self-contained `file://` output.

This is a **UI/UX + template/script** task. It is not an alignment task, not a
new data source, and not a reason to touch the model, audio or lyrics.

## Scope

In scope:

- `scripts/score_player-template.html` — layout, design tokens, typography,
  lane tiling, canvas sizing, responsive breakpoints, accessibility.
- `scripts/score_viewer.py` — only the data/HTML plumbing needed by the new
  template (lane metadata, optional page/score states, no schema change to
  `words.json`).
- `scripts/view_run.py` — the batch index: replace the table with a responsive
  gallery/card grid, keep the same inputs and links.
- `docs/reference/SCORE-PLAYER.md` — update the output/layout description and screenshots
  if any are added.

Out of scope unless explicitly re-opened:

- `scripts/a0_player.py` / A1 `.player.html` (lyrics-only player). It may share
  visual language later; do not redesign it in this pass.
- Alignment, Demucs, stems, model choice, `words.json` schema, QA gates.
- New frontend frameworks, bundlers, CDNs, webfonts or network requests. The
  viewer must stay a single self-contained HTML file that opens from
  `file://`.
- MusicXML/MuseScore score pages (`--no-pages` remains the supported path;
  MuseScore is not installed on the cheap VM).
- Committing audio or lyric text.

## Skill gate (do this first)

Before editing CSS/HTML, load the frontend/design skill for the session. It
must cover, at minimum:

1. layout systems (CSS grid/flex, responsive breakpoints, content max-width);
2. visual hierarchy, spacing scale, type scale, colour/contrast;
3. component states (hover/focus/active/disabled) and keyboard accessibility;
4. browser-based visual verification (screenshots at multiple viewports), or a
   documented substitute if no headless browser is available;
5. a review checklist for "does this look designed?" rather than "does it
   render?".

If the skill is not available, **stop and ask**; do not repeat the ad-hoc CSS
tiling attempt.

## Current inputs and reproduction

The functional output already exists for the 2026-11-27 run:

```text
/content/arabmaqamrock/out/20261127-181403_wolf_random4_a015/
├── *.wav                                  # source renders
├── prompts/*_lyrics.txt                   # source lyrics
├── abc_scores/<take>/                     # score.abc + *.lab (vocal + instrumental)
└── karaoke/                               # A1 words.json + SRT/VTT + players
    └── score/                             # score viewers + index (current UI)
```

On the GPU VM the run was aligned on CUDA (4/4 songs, 524 words, 0 silent-intro
violations). The generated `karaoke/` and `karaoke/score/` trees are outside
git and will disappear if the GPU VM is switched off.

The viewer build itself is **CPU-only** and needs no model:

- `ffmpeg`/`ffprobe` for duration and the waveform;
- the A1 `<take>.words.json`;
- `abc_scores/<take>/{score.abc,*.lab}`;
- an audio file per take.

Rebuild recipe for the next session (adapt paths):

```bash
RUN=/content/arabmaqamrock/out/20261127-181403_wolf_random4_a015
STAGE=/tmp/opencode/karaoke-view-src

# Stage one dir per take with words.json + score.abc + *.lab together.
rm -rf "$STAGE" && mkdir -p "$STAGE"
for lab in "$RUN"/abc_scores/*/; do
  take=$(basename "$lab")
  mkdir -p "$STAGE/$take"
  ln -s "$RUN/karaoke/$take.words.json" "$STAGE/$take/$take.words.json"
  for f in "$lab"score.abc "$lab"*.lab; do ln -s "$f" "$STAGE/$take/"; done
done

# Build/rebuild the viewers and index (no GPU).
.venv/bin/python scripts/view_run.py \
  --run "$STAGE" \
  --audio-dir /content/yue2-karaoke-align/data/20261127-181403_wolf_random4_a015 \
  --out "$RUN/karaoke/score" --no-pages --force
```

If the A1 `words.json` files are gone too, they can be regenerated on CPU with
`scripts/a1_align_run.py --device cpu --sep-device cpu` (slow, Demucs dominates)
from the staged MP3 directory, or the run can be copied from the GPU VM before
it is shut down.

## Design brief

Treat the page as a **player workspace**, not a document.

### Layout

- Sticky transport/header at the top: play/pause, seek, zoom, follow, clock,
  bar/chord/section/word readout. Compact, single row on wide screens.
- A tiled main area below it. Suggested desktop composition (pick after the
  skill's design pass, not before):
  - primary column: karaoke lyric block + waveform timeline;
  - secondary column: piano roll (vocal + instrumental roles);
  - narrow column/row: chords, sections, score page when present.
- Lanes must share rows. Do not put every canvas in one full-width column.
- Content max-width ~2400–2800 px, centred, with 16–24 px gutters.
- On ≤1500 px collapse to two columns; on ≤900 px collapse to one column.
- No horizontal page scroll at 1280×720.
- Empty lanes (no chords/sections/notes) collapse cleanly; do not leave holes.

### Typography and visual system

- Define tokens once in `:root`: background/surface/surface-2, text/dim,
  accent, vocal, instrumental, word-highlight, border, radius, spacing scale.
- Base text ≥15 px; lyric line ~clamp(26px, 1.6vw, 40px) with a max measure
  (~70–90 characters) and sensible line-height.
- Use weight/size/colour for hierarchy, not borders on every element.
- Contrast: WCAG AA for text and controls; visible `:focus-visible` rings.
- Keep the dark theme; it is appropriate for a music tool. Do not add a light
  theme in this pass.

### Canvases and timelines

- Size canvases from their container with `ResizeObserver` (plus DPR), not just
  a one-off `window.resize`; keep the existing `fit()`/DPR math but make the
  container the source of truth.
- Height rules by lane and breakpoint, e.g. waveform 180–280 px, piano roll
  280–460 px, chords/sections 60–120 px. No 2500×130 strips.
- Preserve the single shared time viewport and playhead across lanes.
- Keep click-to-seek and 8-bar zoom behaviour; ensure hit-testing still uses
  CSS pixels after any CSS resize.

### Interaction and accessibility

- Keyboard: Space play/pause, ←/→ ±2 s, focusable controls, no keyboard trap.
- Deep link `#t=75` and zoom/follow state should survive reload where cheap.
- Every control has an accessible name; the live word/readout is not the only
  way to follow the song.
- Reduced-motion: respect `prefers-reduced-motion` for any non-essential
  animation.

### Index gallery (`view_run.py`)

- Replace the table with a responsive card grid: take name, duration, words,
  lines, coverage, bars/chords, and an "open viewer" link.
- Cards should be scannable at 2560 px (3–4 per row) and stack at phone width.
- Keep the existing error rows visible and readable; no silent skips.
- Optional, only if cheap: a small waveform/coverage sparkline per card. Do not
  add a dependency for it.

## Acceptance criteria

A session is done only when all of these are true:

1. At 2560×1440, the main area is visibly tiled (at least two lanes share a
   row) and no secondary canvas is wider than ~1600 px.
2. Karaoke, waveform and piano roll are readable without zooming; the current
   lyric line is the clear focal point.
3. At 1920×1080, 1440×900 and 390×844 there is no horizontal overflow, no
   clipped controls, and no lane with a nonsensical aspect ratio.
4. Empty chords/sections/notes lanes collapse; no empty bordered boxes.
5. Canvas rendering is crisp on DPR 1 and 2; resizing the window does not blur
   or stretch stale pixels.
6. The page works from `file://` with **zero network requests** and no console
   errors.
7. Keyboard-only use is possible for play/pause, seek, zoom and follow.
8. The index gallery is responsive and every take links to its viewer.
9. `python -m unittest discover tests -q` passes; any new UI tests are added
   only if they do not require a browser install.
10. `docs/reference/SCORE-PLAYER.md` matches the shipped layout; screenshots (if used)
    are small and committed only if they contain no lyric text/audio.

## Implementation steps for the next session

1. **Load the frontend skill** (skill gate above). Read this plan and
   `docs/reference/SCORE-PLAYER.md`.
2. **Audit the current page**: open one generated viewer at 2560×1440,
   1920×1080 and phone width; note the worst three issues. Do not start CSS
   until this is written down.
3. **Design tokens + skeleton**: rebuild the template head/CSS around a
   tokenised surface system and a named grid (header / transport / main /
   lanes). Keep the existing JS data contract and element IDs where possible.
4. **Lane tiling**: wrap lane legend+canvas pairs in `.lane` containers; place
   them with grid areas/columns. Wire `ResizeObserver`.
5. **Karaoke + transport**: tighten the readout into the transport bar; make
   the lyric block the visual anchor; scale type.
6. **Gallery**: redesign `view_run.py`'s `INDEX` template as cards; keep
   escaping and error rows.
7. **Regenerate** all four viewers with `--force`; screenshot at the four
   widths; fix the obvious.
8. **Tests/docs**: run the suite, update `docs/reference/SCORE-PLAYER.md`, commit with
   before/after notes and the viewport sizes checked.
9. **Handoff note**: if anything remains, add it to this file rather than
   leaving it in chat.

## Verification checklist

```bash
# unit tests (no GPU, no browser)
.venv/bin/python -m unittest discover tests -q

# rebuild viewers (CPU only)
.venv/bin/python scripts/view_run.py \
  --run /tmp/opencode/karaoke-view-src \
  --audio-dir /content/yue2-karaoke-align/data/20261127-181403_wolf_random4_a015 \
  --out /content/arabmaqamrock/out/20261127-181403_wolf_random4_a015/karaoke/score \
  --no-pages --force
```

Then check, in a browser or headless screenshot tool:

- 2560×1440: tiled, no dead space, lyric focal point;
- 1920×1080: same hierarchy, no cramped labels;
- 1440×900: two-column or stacked, still readable;
- 390×844: one column, controls wrap, no horizontal scroll;
- DevTools Network: zero requests beyond the local `audio.*` and `viewer.html`;
- Console: no errors;
- Tab through the page: focus is always visible.

## Open questions (decide next session)

- Is a score page (`--musicxml` / MuseScore) required for the final look, or is
  `--no-pages` the only target? The cheap VM has no MuseScore.
- Should the A1 `.player.html` adopt the same design tokens in a later pass?
- Is a small waveform/coverage sparkline worth it in the gallery, or does it
  add too much code for an inspection surface?
- Target browser: current Chrome/Edge only, or also Firefox/Safari? The current
  page uses `:has`-free CSS and should stay broadly compatible.

## What not to do

- Do not change alignment output, `words.json`, QA numbers or the audio path.
- Do not add a framework, CDN, webfont, icon pack or network dependency.
- Do not commit audio, lyric text or the generated `karaoke/` tree.
- Do not repeat a CSS-only "make the canvases wider" patch; the problem is the
  layout system, not one property.
- Do not call the result done without checking at least the four viewport
  widths above.
