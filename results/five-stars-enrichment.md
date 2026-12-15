# Five Stars dataset enrichment — result report

Status: **complete** · last reviewed 2026-12-15

Live plan: [`docs/plans/2026-12-15-five-stars-enrichment.md`](../docs/plans/2026-12-15-five-stars-enrichment.md).

## Workstream 1 — assets fetched and verified (2026-12-15)

Checkpoint: `enrich-assets-done`. Script:
[`scripts/five_stars_pipeline.py`](../scripts/five_stars_pipeline.py).

Local scratch root: `/content/five_stars_assets/` (not committed). Source prefix:
`gs://akbar-december-2024-backup/arabmaqamrock/datasets/five_stars/v1/`.
Derived root created under `.../v1/derived/`:

- `scratch_stems_delete_after_alignment/README.txt` — exact disposable-stems note;
- `manifests/stems.jsonl` — 177 rows, all `pending`;
- `manifests/a1.jsonl` — 177 rows, all `pending`.

| Asset | Size (bytes) | SHA-256 |
|---|---|---|
| `audio/Ajam.tar` | 258,078,720 | `30da57d93dca2965272337270734cd0590b4911f1f592707e99883ae3a241e04` |
| `audio/Hijaz.tar` | 290,426,880 | `aed6a0cc5614cf650748eb933c0c2793371abfc76106d3328e69a8471b099648` |
| `audio/Kurd.tar` | 251,269,120 | `86b2d2e2d51969a02a4f727c1d28fb5cb9403eb5308bea94b38acc6dc1a778d6` |
| `audio/Nahawand.tar` | 242,421,760 | `d8980199256d5cdd788257326537bdf14b0bd1fde29ee214fca8b892fd32e0b3` |
| `audio/SHA256SUMS` | 313 | `bb771a2613e8111e5f87d4eb1fd60cfcb70c9ff4044a6206be231715a08d0a2c` |
| `transcripts.zip` | 15,566,832 | `f97a90b1c7e756bd3b2aee076deb7c5cc8efe94958bf593e7c070425e6d176aa` |
| `corpus/manifest.jsonl` | 170,827 | `648f5dcbd4ee8b84827bda47d0609aa146bdab41351cd0e3437b7249ce683401` |

Verification results:

- Four audio tars match `audio/SHA256SUMS`; unpacked layout is
  `audio/<Maqam>/<track_id>.mp3`.
- 177/177 MP3 files match the manifest byte size and SHA-256; total
  1,042,048,992 bytes.
- 177 transcript folders exist. All 177 `meta.json` files have
  `status: ok`; `transcribe_manifest.json` reports `n_ok: 177` and
  `n_failed: 0` (three reused rows are marked `skipped` but have `meta.json`
  `status: ok`). All source hashes match the manifest and all durations match
  exactly.
- 177/177 `score.abc` files are byte-identical to the pickle's `ABC_SCORE`.
- All nine timing sidecars (`downbeat.lab`, `beat.lab`, `chord.lab`,
  `structure.lab`, `key.lab`, `melody_vocal.lab`,
  `melody_instrumental.lab`, `melody_full.lab`, `rhythm_events.lab`) are
  present and non-empty for every track: 1,593/1,593 files.

The original `/content/177_abc_lyrics_dataset.pkl` was not modified
(SHA-256 `0aaa68485e6c81c9e935f02972a726cdd9b1d6e9ba5860aee394354710809b1e`).

## Workstream 2 — symbolic metadata attached (2026-12-15)

Checkpoint: `enrich-symbolic-done`. Output:
`/content/177_abc_lyrics_dataset_enriched.pkl` (6,693,494 bytes; SHA-256
`86241dacea968f6746bea8fb7213dc8330c28a749cfd21b3d69207769e36b4f0`; not
committed).

- 177 rows. All 10 original columns are unchanged and equal to the source
  pickle; the source pickle hash did not change.
- Added 10 columns: `duration_s`, `audio_uri`, `audio_sha256`, `score_key`,
  `score_beats`, `score_downbeats`, `score_chords`, `score_structure`,
  `score_melody_vocal`, `score_melody_instrumental`.
- Timing sidecars are stored as compact JSON-friendly lists: ranged labels are
  `[start_s, end_s, label]`, beats are
  `[time_s, beat_in_bar, beats_per_bar, beat_unit]`, melody notes are
  `[start_s, end_s, midi_pitch]`, and downbeats are `time_s` floats.

| Column | Non-empty tracks | Total entries |
|---|---|---|
| `score_key` | 177/177 | 178 |
| `score_beats` | 177/177 | 67,058 |
| `score_downbeats` | 177/177 | 22,610 |
| `score_chords` | 177/177 | 25,069 |
| `score_structure` | 177/177 | 2,510 |
| `score_melody_vocal` | 177/177 | 84,609 |
| `score_melody_instrumental` | 177/177 | 28,959 |

QA: every track has non-empty data in all timing columns; every parsed time is
inside `[0, duration_s]` with a 0.05 s tolerance; every ranged pair has
`start < end`; chord, section, key and note labels/pitches parse.

## Workstream 3 — resumable workers and tests (2026-12-15)

Checkpoint: `enrich-workers-done`.

Implemented in `scripts/five_stars_pipeline.py`:

- `separate` — one-track-at-a-time Demucs queue with `--device`, `--limit`,
  `--max-minutes`, `--max-failures`, and `--force`. Fetches the source MP3,
  checks `audio_sha256`, converts vocals to final FLAC, uploads and verifies
  size/MD5 before marking the row done, then uploads `stems.jsonl` last.
- `align` — reads verified vocal stems from the scratch prefix, verifies the
  stem hash/size against `stems.jsonl`, writes a temporary plain lyric file,
  runs `a1_align_run.py --skip-separation --no-player` with the pinned model
  lock, seals and verifies `words.json`/`song.srt`/`song.vtt`, records core QA
  and repeat-gate fields, and updates `a1.jsonl` last.
- Startup reconciliation resets stale `running` rows and turns `done` rows with
  missing, wrong-size, or hash-mismatched objects back into `pending`; failed
  rows are retried on the next run.
- `launch` starts a stage detached in a new session and writes
  `work/run/<stage>.pid`, `work/logs/<stage>-<timestamp>.log`, and
  `work/run/<stage>.exit` with an `EXIT=<code>` log line.
- `status` shows active PIDs, last log lines, and pending/running/done/failed
  counts from both manifests.
- `sync-scratch` is an optional one-way sweep of sealed local artifacts to GCS;
  it ignores `.tmp`/`.part`/log files, never deletes, and never touches the
  manifests.

Tests use tiny fake files with no models or audio. Tests: `make check` — 47
passed; docs check — 201 local links, 0 problems.

## Workstream 4 — one-track GPU pilot (2026-12-15)

Checkpoint: `enrich-pilot-done`. Environment: `scripts/setup.sh --doctor` on a
Tesla T4 (CUDA); pinned aligner model cached.

Pilot track: `016ff6c5-d575-4c39-88a9-c6052fabc68c` (Kurd, 242.112 s).

- **Separation:** 21.517 s on GPU; vocal FLAC 21,893,155 bytes, SHA-256
  `3e482f1e9d9ccbeb0a0e5e913fdd5f280822325f986651f17944117b296f0e6c`.
  Upload + remote size/MD5 verify: 7.901 s. A second `separate --limit 1`
  skipped the verified done row and exited 0.
- **Alignment:** A1 internal align time 9.2 s; queue wall 20.545 s including
  process/model setup. Upload + verify of `words.json` (24,688 bytes, SHA-256
  `505217d55ba96d7e75806380f3cd0677acbfdcb661014762b05c096bc5f78543`),
  `song.srt` (3,030 bytes), and `song.vtt` (2,969 bytes): 12.534 s. A second
  `align --limit 1` skipped the verified done row and exited 0.
- **QA:** 137/137 words aligned; coverage 0.971; on/off ratio 2.69; monotone
  starts; 0 overlaps; 0 zero-length words; intro ok; line mapping `line`;
  26 line cues; repeat gate 0 suspected extra renditions; one warning (16 gaps
  > 2.0 s, max 29.301 s). `A1-REPORT.md`, `words.json`, and the repeat gate
  were inspected; the pilot passed its checks.
- **Source audio fact:** GCS stores these MP3s only inside the maqam tars, not
  as standalone `audio/<Maqam>/<track_id>.mp3` objects. The separation queue
  now reads the verified unpacked local asset (with a tar-member fallback) and
  checks `audio_sha256`; a test covers this path.
- **Format:** FLAC kept. The 21.9 MB upload took 7.9 s, so stem size is not a
  proven bottleneck; small-file upload time is mostly per-command latency.

## Workstream 5 — separate all 177 tracks (2026-12-15)

Checkpoint: `enrich-separation-done`.

- Ran the detached separation queue on the Tesla T4 from
  2026-12-15T14:45:38Z to 2026-12-15T16:21:24Z (1 h 36 m), starting after the
  pilot and skipping its verified row. 176 new tracks plus the pilot = **177
  done, 0 failed**; no retries or failures in the log (`EXIT=0`).
- Separation time: 3,243.7 s total, mean 18.33 s, range 14.24–23.82 s per
  track. Upload + verify: 1,180.5 s total, mean 6.67 s, range 5.56–9.98 s.
- Vocal FLAC total: 4,029,955,449 bytes (3.75 GiB).
- Verification pass after the queue: `stems.jsonl` has 177/177 rows `done`;
  `gcloud storage ls --recursive` shows exactly 177 objects under
  `scratch_stems_delete_after_alignment/htdemucs-v1/`; every object exists and
  its size matches its manifest row (0 missing, 0 size mismatches). Each upload
  also checked remote size/MD5 before the row was marked done.
- All stems use `htdemucs` on `cuda`.

## Workstream 6 — align all 177 tracks (2026-12-15)

Checkpoint: `enrich-alignment-done`.

- Prefetched all 177 vocal stems with one recursive GCS copy, then aligned on
  the T4 from 2026-12-15T16:42:52Z to about 17:55Z. Results: **177/177 done,
  0 failed**; `a1.jsonl` has no pending, running or failed rows.
- Alignment time: 4,003.7 s total, mean 22.62 s, range 17.03–32.96 s per track
  including the per-track aligner process and model load. No `gcloud` call ran
  between tracks ([decision 0005](../docs/decisions/0005-bulk-gcs-io-per-batch.md)).
- Upload: the four earlier tracks already had their files on GCS. The other
  173 tracks were uploaded with **one** recursive copy and checked with **one**
  recursive listing: 71.976 s for 519 files (0.416 s per track amortized).
  All 531 A1 objects exist and match their manifest sizes; the manifest was
  saved once, after verification.
- QA: 24,292 words aligned out of 24,292 (100%); per-track coverage 0.907 min,
  0.974 mean; monotone starts everywhere; 0 overlaps; 0 zero-length words.
  Two tracks tripped the repeat gate (`454a9971-…`: 5 suspected extra
  renditions; `5c95182f-…`: 4) and keep their rows `done` with that QA flag.
  Every track has one or more gap warnings, as expected for sung sections.
- A 10-track sample (`/content/sample_177_abc_lyrics_dataset_enriched.pkl`,
  protocol 4) was written for downstream review; it is generated output and is
  not committed.

## Workstream 7 — final export, QA and cleanup (2026-12-15)

Checkpoint: `enrich-export-done`.

- Fetched all A1 outputs with one recursive copy into
  `work/five_stars/a1-export/` (531 files), then ran
  `five_stars_pipeline.py export`. It checks each file's size and SHA-256
  against the `a1.jsonl` row before reading it, and fails loudly on a bad one.
- Output: `/content/177_abc_lyrics_dataset_enriched.pkl`, **177 rows,
  24 columns**, pickle protocol 4, 8,960,851 bytes, SHA-256
  `8bb1ee941f08d34230fa1c343cdc0d24ef139cfa85071d80c7a5f1e81efe468e`.
  Input hash `86241dac…` (workstream 2) is recorded in the run summary.
- **177/177 tracks exported, 0 failed.** The four new columns are
  `alignment_words`, `alignment_lines`, `alignment_qa`, `alignment_uris`; the
  twenty earlier columns are byte-for-byte unchanged in every row.
- Content: 24,292 words and 4,992 lines, all 177 rows `done`. Per-track aligned
  line count equals the `plain` lyric line count for all 177 tracks. Every
  word lies inside `[0, duration_s]`; starts are monotone; 0 overlaps; 0
  zero-length words.
- `alignment_qa` carries `status` plus the aligner's QA fields (coverage,
  timing, on/off ratio, intro check, warnings, repeat gate). Coverage range
  0.907–1.0, mean 0.9736. Two tracks keep a non-zero
  `suspected_extra_rendition` count (5 and 4) and stay `done` with that flag.
- `alignment_uris` holds `words_json`, `srt` and `vtt` URIs. One recursive GCS
  listing returned exactly 531 A1 objects; all 531 URIs resolve, 0 missing,
  0 size mismatches.
- Viewer smoke test on `016ff6c5-…` (Kurd, 242 s) with the real audio, A1
  `words.json` and the transcript `.lab` folder:
  `score_viewer.py --no-pages` wrote a 202,822-byte page with **137 words,
  26 lines, 110 bars**. No MusicXML or MuseScore needed.
- Cleanup: deleted `scratch_stems_delete_after_alignment/` in one recursive
  delete — 177 vocal stems, 4,029,955,449 bytes (3.75 GiB). `a1/` and
  `manifests/` are kept, and every stem had already been read for alignment.
- `audio_uri` still holds the archive-relative path
  `v1/audio/<Maqam>/<track_id>.mp3`; the MP3 itself is a member of
  `v1/audio/<Maqam>.tar`. That is recorded in
  [decision 0006](../docs/decisions/0006-audio-uri-archive-path.md) with the
  one-line fetch command.

The pickle stays generated output and is not committed. Its twenty-column
pre-export hash and the final hash are both in this report, so anyone can
rebuild and compare.

Copies of the generated files live on GCS under
`gs://…/five_stars/v1/derived/exports/`:

| File | Bytes | MD5 |
|---|---|---|
| `177_abc_lyrics_dataset_enriched.pkl` | 8,960,851 | `PCvLH3YrcczgKEappx6uyw==` |
| `sample_177_abc_lyrics_dataset_enriched.pkl` | 468,151 | `iA8kT94dPj+4vjqfCruF7w==` |
| `177_abc_lyrics_dataset.pkl` (source, unchanged) | 1,606,364 | `2fWDQI4tHvzWrixydjUMIA==` |

Sizes and MD5s were read back from one listing and match the local files, so
the export survives losing the VM. Rebuilding from scratch is also possible:
the scripts, the source assets and all 531 A1 timing files are on GCS.
