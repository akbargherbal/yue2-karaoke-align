# Five Stars dataset enrichment — plan (2026-12-15)

Status: **proposed** · last reviewed 2026-12-15

Attach the existing Five Stars audio, SheetSage2 timing sidecars, and optional
word-level karaoke timings to `/content/177_abc_lyrics_dataset.pkl`, so
downstream work gets one verified table with a musical time axis alongside the
lyrics and ABC scores.

## What the dataset has, and what it is missing

The pickle has **177 rows** and 10 columns: `track_id`, `maqam`,
`lyric_group_id`, `sections`, `plain`, `style_prompt`, `exclude_styles`, `id0`,
`ABC_SCORE`, and `mp3`. All 177 `track_id` values match the Five Stars manifest
and transcript tree under
`gs://akbar-december-2024-backup/arabmaqamrock/datasets/five_stars/v1/`.

Already in the pickle; **no GCS copy is needed**:

- `ABC_SCORE` is byte-identical to GCS `transcripts/<track_id>/score.abc` for
  all 177 tracks. The GCS copy adds nothing.
- Lyrics (`sections`, `plain`), style prompts, maqam labels, and lyric groups
  are present. `plain` is the flat lyric sheet with repeated lines kept;
  flattening `sections` and stripping the trailing `...` matches it for all 177
  rows.

Missing from the pickle; **needed from GCS**:

- **Audio:** 177 MP3 files, **1.042 GB**, **12.73 hours** total. They are in
  `.../v1/audio/{Ajam,Hijaz,Kurd,Nahawand}.tar`, one path per track:
  `audio/<Maqam>/<track_id>.mp3`. The pickle's `mp3` column is a legacy
  filename, not the GCS name; join by `track_id`. Needed for alignment and the
  waveform/player.
- **Timing sidecars:** `downbeat.lab`, `beat.lab`, `chord.lab`,
  `structure.lab`, `key.lab`, `melody_vocal.lab`, and
  `melody_instrumental.lab` (plus useful `melody_full.lab` and
  `rhythm_events.lab`). All 177 tracks are in `.../v1/transcripts.zip`
  (**15.6 MB** compressed, **136.8 MB** unpacked). The ABC score has no
  seconds; these `.lab` files supply the time axis for bars, chords, sections,
  and notes.
- **Optional extras in the same zip:** `events.json`, `events.tsv`,
  `tokens.json`, `tokens.txt`, `playback.json`, `result.json`, `meta.json`,
  MIDI files, and `notation/*.txt`. Not required for the core timing columns.

Missing because **it has not been generated for these tracks yet**:

- **Word timings and subtitles:** no `<track>.words.json`, `.srt`, `.vtt`, or
  `.player.html` exists for these 177 tracks. The repo's A1 pipeline can make
  them from audio plus `plain` lyrics. It needs the pinned aligner
  (~1.2 GB) and Demucs weights (~80 MB) in the model cache. CPU only is
  possible, but a full batch takes roughly **8–12 hours** on a small box.
- **Vocal stems:** the GCS stem cache has 214 Elissa/Fadl Shaker tracks and
  **0 of these 177**. A1's Demucs step will create local vocal stems under
  `work/stems/`. Allow ~5 GB of free disk for audio, stems, and logs.
- **MusicXML:** not in GCS or the dataset. The optional viewer's score pages
  need MusicXML and MuseScore; the `.lab` files drive bars, chords, sections,
  and piano roll without it. Score pages are out of scope here.

## Why now

The join is already clean and cheap to verify. During planning, the 15.6 MB
transcript zip checked out as **177/177 `status: ok`**, all 177
`source_wav_sha256` values matching the manifest audio hashes, all 177
durations matching, and all 177 `score.abc` files byte-matching `ABC_SCORE`.
The missing piece is mostly plumbing plus an optional, time-boxed CPU alignment
pass. No GPU, sibling-repo change, or GCS write is required.

## Non-goals

- No edits to `/content/arabmaqamrock` or the sibling training repo.
- No writes, moves, or deletions in GCS. GCS stays read-only.
- No GPU work, Track B native extraction, Demucs 4-stem split, or MusicXML /
  MuseScore score pages.
- Do not overwrite `/content/177_abc_lyrics_dataset.pkl`; write a new enriched
  file beside it.
- Do not commit audio, model weights, stems, lyric text, or generated run
  directories. Downloads and outputs stay under `/content/` or `work/`.

## The cheapest check

The symbolic half is already proven by the transcript check above: download the
15.6 MB zip, join on `track_id`, and verify all 177 tracks before touching
audio or models.

The remaining gate is **one-track A1 alignment on CPU**. Put one downloaded MP3
and its `plain` lyrics in a folder, run the existing A1 command
([A1 runbook](../runbooks/A1-RUNBOOK.md)) with `--device cpu --sep-device cpu`,
and inspect the report. After the ~1.3 GB model cache is warm, expect roughly
3–10 minutes for one song. It passes if the report shows all words aligned,
healthy coverage (~0.95–1.0), a clean intro, `on/off > 1`, no suspected extra
rendition, and an acceptable wall time. If it fails those checks or is too slow
on this box, stop at the symbolic enrichment and bank it.

## Steps

Each item is one commit and one push. Do not ask between workstreams unless the
stop rule fires.

### 1. Fetch and verify assets

- Add `scripts/enrich_five_stars.py` (or a focused helper beside it) for asset
  fetch/verify, transcript parsing, and pickle export.
- Download `transcripts.zip` and the four audio tars into
  `/content/five_stars_assets/`; unpack audio to the pinned layout so manifest
  paths resolve.
- Verify tar SHA-256 against `audio/SHA256SUMS`; verify every MP3 byte size and
  SHA-256 against the manifest; verify 177 transcript folders, statuses, ABC
  matches, and sidecar presence.
- Checkpoint: `enrich-assets-done`.

### 2. Attach metadata and symbolic timing

- Parse each track's `.lab` files into small JSON-friendly columns and write
  `/content/177_abc_lyrics_dataset_enriched.pkl` without changing the original
  pickle.
- Added columns (names can be adjusted once in code, but keep the grouping):
  `duration_s`, `audio_uri`, `audio_sha256`, `score_key`, `score_beats`,
  `score_downbeats`, `score_chords`, `score_structure`, `score_melody_vocal`,
  `score_melody_instrumental`.
- QA: 177 rows, original columns unchanged, all added timing rows parse, every
  time inside `[0, duration_s]` with a small tolerance, chords/sections have
  valid start/end pairs, no silently empty timing columns.
- Checkpoint: `enrich-symbolic-done`.

### 3. One-track A1 pilot

- Build the CPU environment with `scripts/setup.sh --cpu` and warm the aligner
  and Demucs weights.
- Prepare one song folder from its MP3 plus `plain` as `<name>.txt`; run A1
  with `--device cpu --sep-device cpu`. Do not commit the temporary lyric file
  or outputs.
- Inspect `A1-REPORT.md`, `<song>.words.json`, and the repeat gate. Record wall
  time, words aligned, coverage, `on/off`, intro, and warnings in a small
  metadata note.
- Gate: pass the cheapest check above before running the full batch. If the
  pilot fails, stop and deliver the work from steps 1–2.
- Checkpoint: `enrich-pilot-done`.

### 4. Full A1 batch alignment (conditional)

- Build the 177-track explicit song list (name = `track_id`, audio = extracted
  MP3, caption = `plain` written under `work/`), and run
  `scripts/a1_align_run.py` detached with CPU device flags.
- Run under `work/a1/five_stars/`; reuse existing `.words.json` and vocal stems
  on retry, so the batch is resumable. Keep only metadata/QA in git.
- Track a status row for every track, including failures. If a systematic
  failure or disk limit appears, stop, export what passed, and list failures in
  the report.
- Checkpoint: `enrich-alignment-done`.

### 5. Final export, QA, and viewer smoke test

- Merge successful alignment results into the enriched pickle: add
  `alignment_words`, `alignment_lines`, `alignment_qa`, and paths to the
  generated `.words.json` / `.srt` / `.vtt` files. Failed tracks keep null
  alignment fields and a clear QA status.
- Run one `scripts/score_viewer.py --audio ... --words ... --lab ... --no-pages`
  smoke test; no MusicXML or MuseScore needed.
- Validate the final pickle loads with pandas, has 177 rows, original columns
  intact, and the documented added columns. Record only counts, wall times, QA
  numbers, and file hashes in the evidence note; keep lyric text, audio, and
  stems out of git.
- Checkpoint: `enrich-export-done`.

## Evidence

Commit the enrichment script/test, a small metadata-only report such as
`results/five-stars-enrichment.md` (counts, timing coverage, QA, wall times,
hashes; no lyrics or audio), and updated `PROGRESS.md`. The enriched pickle,
audio, transcripts, stems, model cache, and A1 outputs stay under
`/content/` or `work/` and are not committed.

## Stop rule

Stop and bank the result when:

- asset verification has an unexplained mismatch (do not patch GCS);
- the one-track CPU pilot fails its QA checks or is too slow for this box;
- the full batch shows a systematic failure rate or runs out of disk; or
- the viewer smoke test fails while the pickle itself is complete.

A partial enrichment with clear per-track status is a valid result. Do not run
the multi-hour batch without passing the pilot gate.

## Housekeeping

- Branch: `feat/five-stars-enrichment`
- Baseline tag: `pre-five-stars-enrichment-2026-12-15` on `main` (create before
  the first workstream commit)
- Checkpoint tags: `enrich-assets-done`, `enrich-symbolic-done`,
  `enrich-pilot-done`, `enrich-alignment-done`, `enrich-export-done` (one per
  workstream)
- Release tag: `v0.3.0` after merge to `main`
- Push rule: one commit per workstream item, push after every commit. Check
  push access once at the start; never print or store a token. `PROGRESS.md`
  goes in the same commit with last item, next item, and test result.
- If a push fails, say so, keep committing, and write a `git bundle` after
  each step. Never force-push, squash, or rebase a shared branch.
- Never commit generated output, audio, stems, weights, or lyric text.
- Resume protocol: fetch, read `git log` and `PROGRESS.md`, run
  `make check`, and continue at `Next`. Do not redo finished items.
