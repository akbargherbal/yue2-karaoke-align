# Five Stars dataset enrichment — plan (2026-12-15)

Status: **complete** · last reviewed 2026-12-15

Done 2026-12-15: all seven workstreams finished and each was tagged; evidence
is in
[`results/five-stars-enrichment.md`](../../results/five-stars-enrichment.md).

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

Missing from the pickle; **needed from GCS source assets**:

- **Audio:** 177 MP3 files, **1.042 GB**, **12.73 hours** total. They are in
  `.../v1/audio/{Ajam,Hijaz,Kurd,Nahawand}.tar`, one path per track:
  `audio/<Maqam>/<track_id>.mp3`. The pickle's `mp3` column is a legacy
  filename, not the GCS name; join by `track_id`.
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

- **Vocal stems:** the old GCS stem cache has 214 Elissa/Fadl Shaker tracks and
  **0 of these 177**. These are temporary processing artifacts: save them under
  the new scratch prefix described below, not in the old `STEMS/htdemucs/v1/`
  cache.
- **Word timings and subtitles:** no `<track>.words.json`, `.srt`, `.vtt`, or
  `.player.html` exists for these 177 tracks. A1 can make them from the saved
  vocal stem plus `plain` lyrics. It needs the pinned aligner (~1.2 GB) and
  Demucs weights (~80 MB) in the model cache.
- **MusicXML:** not in GCS or the dataset. Score pages need MusicXML and
  MuseScore; the `.lab` files drive bars, chords, sections, and piano roll
  without it. Score pages are out of scope.

## Durable workflow across free/paid T4 VMs

A VM can disappear at any time. Local `/content` and `work/` are scratch only.
GCS is the durable checkpoint store. The work is split into two queues so a
failed or interrupted alignment never reruns separation, and a new VM can pick
up the unfinished tracks.

### GCS layout

Write only under a **new derived prefix**; leave source assets and the old
Elissa/Fadl stem cache untouched:

```text
gs://akbar-december-2024-backup/arabmaqamrock/datasets/five_stars/v1/derived/
  scratch_stems_delete_after_alignment/
    README.txt
    htdemucs-v1/
      <track_id>/
        vocals.flac
  a1/
    <track_id>/
      words.json
      song.srt
      song.vtt
  manifests/
    stems.jsonl
    a1.jsonl
```

- `README.txt` says: “Temporary processing stems. Safe to delete after every
  track has `align_status = done`.”
- The whole `scratch_stems_delete_after_alignment/` folder is disposable after
  alignment is complete and verified. Deleting it removes stems only; the A1
  outputs and manifests stay outside it.
- Default stem format is **FLAC**: lossless, about half WAV size, and already
  accepted by A1. No WAV is kept between sessions. MP3 at high bitrate is only
  a fallback if upload/storage is a proven bottleneck; test one track against
  FLAC first and convert on fetch because A1 expects `.flac` or `.wav`.
- Only `vocals.flac` is needed by alignment. Instrumental is optional; if kept,
  it goes in the same scratch folder and is also disposable.

### Manifests are the resume authority

Use one JSONL row per `track_id` in each stage manifest. Key it by `track_id`
and record `audio_sha256` so a changed source file cannot reuse stale work.
Rows carry `status` = `pending | done | failed`, artifact URI, bytes, SHA-256,
timestamps, and error text. Alignment rows also record core QA fields.

Rules:

1. Write the finished file locally under a temp name, then rename it to its
   final name. Never sync a file that is still being written.
2. Upload the artifact to GCS and verify its size/hash there **before** marking
   the row `done`.
3. Upload the updated manifest last.
4. On every start, read the remote manifest and reconcile it with GCS. A row
   saying `done` with a missing or wrong-size object becomes stale and is
   redone. A `running` row left by a dead VM counts as `pending`.
5. Skip only verified `done` rows. Retry `failed` rows. Never silently drop a
   track; every track has a row even when it fails.
6. Do GCS I/O in bulk, not per track ([decision 0005](../decisions/0005-bulk-gcs-io-per-batch.md)):
   fetch stems with one recursive copy, align locally, upload new outputs with
   one recursive copy, verify with one recursive listing, then update the
   manifest once. A staged local output is not `done` until the remote check
   passes.

### Queue order and device policy

- **Queue 1 — separation (GPU):** run Demucs on one track at a time, convert
  vocals to final FLAC, upload, then update `stems.jsonl`. Use free T4s first;
  paid T4s pick up the remaining tracks. Same prefix and manifest for both. Use
  a soft time budget and failure limit on paid sessions; per-track checkpointing
  means even an abrupt stop loses at most the current track.
- **Queue 2 — CTC alignment:** fetch verified vocal stems from the scratch
  prefix in one bulk copy, run A1 with `--skip-separation` one track at a time
  and stage `words.json`, `.srt`, and `.vtt` locally, then upload all staged
  outputs to `a1/<track_id>/`, verify them, and update `a1.jsonl` once per run.
  Alignment can run on CPU while waiting for a GPU, or on a GPU when one is
  free. The source MP3 is not needed again after separation.

### Detached runs and progress checks

All long operations (full separation queue, alignment queue, watcher, export)
must run detached from the OpenCode call so closing the session does not stop
them:

- Start with `setsid nohup <command> > work/logs/<stage>-<timestamp>.log 2>&1
  < /dev/null &`, and `disown` where the shell has jobs. Write the PID to
  `work/run/<stage>.pid`; run Python unbuffered (`python -u`).
- The wrapper writes `EXIT=<code>` to the log and `work/run/<stage>.exit` when
  it finishes, including on failure.
- Never run the full batch as a foreground tool call. Start it, return the PID
  and log path, and check progress later with the PID (`kill -0`), `tail` of the
  log, the exit file, and the GCS manifest counts.
- Provide a `status` helper/command that shows active PID, last log lines, and
  done/pending/failed counts from both remote manifests.
- Detaching survives closing the OpenCode session, but not VM deletion or a VM
  shutdown. Per-track GCS checkpoints remain the durable fallback if the VM
  itself disappears.

## Why now

The join is already clean and cheap to verify. During planning, the 15.6 MB
transcript zip checked out as **177/177 `status: ok`**, all 177
`source_wav_sha256` values matching the manifest audio hashes, all 177
durations matching, and all 177 `score.abc` files byte-matching `ABC_SCORE`.
The missing piece is a resumable pipeline, not new data. No sibling-repo
change or modified source asset is required.

## Non-goals

- No edits to `/content/arabmaqamrock` or the sibling training repo.
- No writes to existing Five Stars source assets (`audio/`, `corpus/`,
  `transcripts/`) or the old `STEMS/htdemucs/v1/` cache. New GCS writes are
  limited to `five_stars/v1/derived/`.
- No two-way sync, no GPU requirement for alignment, no Track B native
  extraction, no 4-stem split, and no MusicXML/MuseScore score pages.
- Do not overwrite `/content/177_abc_lyrics_dataset.pkl`; write a new enriched
  file beside it.
- Do not commit audio, model weights, stems, lyric text, or generated run
  directories. Downloads and outputs stay under `/content/` or `work/`.

## The cheapest check

The symbolic half is already proven by the transcript check above.

Before proving anything with the six-hour GPU question, run **one track through
both queues** on a fresh GPU VM: separate, upload, read the manifest back,
align from the saved stem with `--skip-separation`, upload outputs, then stop
and confirm a second run skips both stages. Expected cost: a few minutes after
the ~1.3 GB model cache is warm. Record separation seconds, upload seconds,
alignment seconds, stem bytes, and A1 QA. If the pilot fails QA, is too slow on
this box, or resume does not skip completed work, stop and bank the symbolic
enrichment from workstream 2.

## Steps

Each workstream is one commit and one push. Do not ask between workstreams
unless the stop rule fires.

### 1. Bootstrap, fetch and verify assets

- Create the work branch and baseline tag; check push access once without
  printing or storing a token.
- Add the enrichment script (for example `scripts/five_stars_pipeline.py`) for
  asset verification, manifests, queues, and export.
- Download `transcripts.zip` and the four audio tars into
  `/content/five_stars_assets/`; unpack audio to the pinned layout.
- Verify tar SHA-256 against `audio/SHA256SUMS`; verify every MP3 byte size and
  SHA-256 against the manifest; verify 177 transcript folders, statuses, ABC
  matches, and sidecar presence.
- Create the `derived/` layout, the scratch `README.txt`, and initial stage
  manifests with every track `pending`.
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

### 3. Add resumable stages and tests

- Implement `separate` and `align` queue commands plus the optional one-way
  scratch sync helper. Reuse the proven upload/verify/manifest-last pattern
  from `scripts/gcs_stems.py`, the A1 pipeline in `scripts/a1_align_run.py`,
  and the pinned model lock.
- `separate`: fetch source MP3, skip verified done, run Demucs one track at a
  time, convert vocals to final FLAC, seal/upload/verify, update `stems.jsonl`.
  Flags: `--device`, `--limit`, `--max-minutes`, `--max-failures`, `--force`.
- `align`: fetch verified vocal stem from scratch, run A1 with
  `--skip-separation` from a temporary `plain` lyric file, seal/upload/verify
  `words.json`/`.srt`/`.vtt`, update `a1.jsonl`. Record QA and repeat-gate
  fields.
- Implement startup reconciliation (missing/wrong-size objects, stale
  `running`, retry `failed`), the detached launcher/PID/log/exit-file helper,
  and the `status` command. Add tests using tiny fake files with no models or
  audio. Run `make check`.
- Checkpoint: `enrich-workers-done`.

### 4. One-track pilot

- On a GPU VM after `scripts/setup.sh --doctor`, run one track through both
  queues. Measure separation, upload, alignment, stem bytes, and QA. Confirm a
  second invocation skips separation and only aligns if needed.
- Inspect `A1-REPORT.md`, `words.json`, and the repeat gate. If upload is a
  bottleneck, run the MP3-vs-FLAC check on this track; otherwise keep FLAC.
- Checkpoint: `enrich-pilot-done`.

### 5. Separate all 177 tracks

- Start the separation queue detached (`setsid nohup`, PID/log/exit files) on
  free T4s when available and paid T4s when not. Use soft time/failure limits
  on paid sessions and the optional one-way watcher.
- Resume on any new VM by reading `stems.jsonl` and reconciling with GCS.
  Retry failures until every track is verified `done` or has a recorded
  persistent failure.
- Confirm every scratch stem exists and matches its manifest row.
- Checkpoint: `enrich-separation-done`.

### 6. Align all 177 tracks

- Start the alignment queue detached from the saved vocal stems, on CPU or GPU
  as available. Resume by reading `a1.jsonl`; never rerun separation.
- Align tracks locally, then upload outputs in bulk and update `a1.jsonl`
  once with QA ([decision 0005](../decisions/0005-bulk-gcs-io-per-batch.md)).
  Keep statuses for any failed tracks; do not silently drop them.
- Checkpoint: `enrich-alignment-done`.

### 7. Final export, QA, viewer smoke, cleanup

- Fetch the verified A1 outputs from GCS and merge into the enriched pickle:
  add `alignment_words`, `alignment_lines`, `alignment_qa`, and paths/URIs to
  `.words.json` / `.srt` / `.vtt`. Failed tracks keep null alignment fields and
  a clear QA status.
- Validate the final pickle loads with pandas, has 177 rows, original columns
  intact, and documented added columns. Run one
  `scripts/score_viewer.py --audio ... --words ... --lab ... --no-pages` smoke
  test; no MusicXML or MuseScore needed.
- Write a metadata-only report with counts, wall times, QA numbers, and hashes;
  no lyric text, audio, or stems in git.
- After export is verified, delete the whole
  `scratch_stems_delete_after_alignment/` prefix in one command. Keep `a1/`
  and `manifests/`.
- Checkpoint: `enrich-export-done`.

## Evidence

Commit the enrichment scripts and tests, a small metadata-only report such as
`results/five-stars-enrichment.md` (counts, timing coverage, QA, wall times,
hashes; no lyrics or audio), and updated `PROGRESS.md`. The enriched pickle,
audio, transcripts, stems, model cache, and local A1 run outputs stay under
`/content/` or `work/` and are not committed.

## Stop rule

Stop and bank the result when:

- asset verification has an unexplained mismatch (do not patch source assets);
- the one-track pilot fails its QA checks, resume skip check, or is too slow;
- the separation queue shows systematic failures or a paid session hits its
  budget/failure limit (resume later from the manifest); or
- alignment has systemic failures, or the viewer smoke test fails while the
  pickle itself is complete.

A partial enrichment with clear per-track status is a valid result. Do not run
the full GPU batch without passing the pilot gate.

## Housekeeping

- Branch: `feat/five-stars-enrichment`
- Baseline tag: `pre-five-stars-enrichment-2026-12-15` on `main` (create before
  the first workstream commit)
- Checkpoint tags: `enrich-assets-done`, `enrich-symbolic-done`,
  `enrich-workers-done`, `enrich-pilot-done`, `enrich-separation-done`,
  `enrich-alignment-done`, `enrich-export-done` (one per workstream)
- Release tag: `v0.3.0` after merge to `main`
- Push rule: one commit per workstream item, push after every commit. Check
  push access once at the start; never print or store a token. `PROGRESS.md`
  goes in the same commit with last item, next item, and test result.
- If a push fails, say so, keep committing, and write a `git bundle` after
  each step. Never force-push, squash, or rebase a shared branch.
- Never commit generated output, audio, stems, weights, or lyric text.
- Resume protocol for a fresh VM: pull the repo and branch, run
  `cat PROGRESS.md`, run `make check`, authenticate `gcloud`, check the
  `derived/` manifests, local PID/log/exit files from `work/run/`, and GCS
  objects, and continue at `Next item`. Do not redo finished items; download
  only the current track/stem needed.
- Do not print or save GCS credentials. Operator authenticates on the VM; the
  agent verifies access with `gcloud storage ls` before writing.
