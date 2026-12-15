# PROGRESS

**Updated:** 2026-12-15
**Branch:** `main`
**Baseline tag:** `pre-five-stars-enrichment-2026-12-15` (`f37d67d`)
**Release tag:** `v0.3.0` (on `main`)
**Last item:** workstream 7 merged to `main` and released as `v0.3.0` (checkpoint `enrich-export-done`)
**Next item:** none — the enrichment plan is finished. Waiting on the owner's pick for the next piece of work.
**Test:** `make check` — 53 passed; docs check — 212 local links, 0 problems
**Open decision:** none.

Plan (complete): [`docs/plans/2026-12-15-five-stars-enrichment.md`](docs/plans/2026-12-15-five-stars-enrichment.md)
Earlier plan (complete, archived): [`docs/archive/2026-12/2026-12-15-repo-housekeeping.md`](docs/archive/2026-12/2026-12-15-repo-housekeeping.md)

## Resume

```bash
git fetch
git switch feat/five-stars-enrichment
git pull
git log --oneline -10
cat PROGRESS.md
make check
gcloud auth list --filter=status:ACTIVE --format="value(account)"
gcloud storage ls gs://akbar-december-2024-backup/arabmaqamrock/datasets/five_stars/v1/derived/
ls -l work/run/ 2>/dev/null || true
```

For the full fresh-VM protocol, follow the plan's Housekeeping section: check
the `derived/` manifests and local PID/log/exit files, then continue at
**Next item**. Do not redo finished items.

## Log

- **2026-12-15 — item 0.** Created the branch, the baseline tag
  `pre-housekeeping-2026-12-15`, the housekeeping plan and this checkpoint.
  Push access confirmed by pushing the empty branch and the tag. Tests: 24
  passed.
- **2026-12-15 — item 1.** Moved docs into `reference/`, `runbooks/`, `plans/`
  and `archive/`; moved the stem run report to `results/`. Added
  `docs/README.md`, `docs/CONVENTIONS.md`, `docs/archive/README.md` and
  `results/README.md`. Repaired every local link and repo-relative path in the
  moved docs, the root README/PLAN, result notes and code docstrings. Tests: 24
  passed; links: 0 broken.
- **2026-12-15 — item 2.** Added the decision log: four accepted records for
  forced alignment, the two-stem cache, the production aligner and the docs
  layout, with evidence links and a template. Linked the log from
  `docs/README.md`. Tests: 24 passed; links: 0 broken.
- **2026-12-15 — item 3.** Rewrote the root README around the current state:
  167/167 corpus, shipped viewer, Track B unstarted, no gold anchors. Updated
  PLAN.md with a current-state table and explicit phase statuses; Track A is
  marked shipping, Track B not started. Replaced the stale 2026-10-21 status
  blocks instead of adding a second version. Tests: 24 passed; links: 0 broken.
- **2026-12-15 — item 4.** Added freeze banners to the seven archived snapshots.
  Added the standard status line to A0, A1, BENCH-PLAN, FEASIBILITY and
  PARENT-CONTEXT. Fixed the REVIEW-APP contradiction (it said "plan, nothing
  built" beside an implemented status), the FEASIBILITY verdict (it still called
  Route A unproven), and the PARENT-CONTEXT environment claim (it assumed a box
  with no `/content`). Added a cold-rebuild section to A1-RUNBOOK. Tests: 24
  passed; links: 0 broken.
- **2026-12-15 — item 5.** Added `scripts/check_docs.py` (local links, status
  lines, archive banners, PROGRESS fields, notice paths) and
  `tests/test_docs.py` (7 tests, including the real repo). Added `CHANGELOG.md`
  and `.github/PULL_REQUEST_TEMPLATE.md`; added status lines to the A0/B2
  findings and the stem runbook. Tests: 31 passed; docs check: 183 links, 0
  problems.
- **2026-12-15 — item 6.** Closed issue #1 with the fix commit and test
  evidence. Opened PR #2 (`chore/repo-housekeeping` → `main`) and merged it with
  a merge commit. Tagged and released `v0.2.0`; published the existing `v0.1.0`
  tag as a release too. Then moved the completed plan to
  `docs/archive/2026-12/` behind a freeze banner, so `docs/plans/` holds only
  open work. Tests: 31 passed; docs check: 185 links, 0 problems.
- **2026-12-15 — item 7.** Added `docs/plans/TEMPLATE.md`, a one-page plan
  template that asks for the cheapest check and the stop rule. Added
  `prototypes/` with its rules: one folder per question, a five-part README, no
  audio or weights. Added a `Makefile` so `make check` runs the docs check and
  the tests in about two seconds with no venv. README now has "Start something
  new" and a table of what a small box can actually run. `check_docs.py` also
  scans the prototypes index. Tests: 32 passed; docs check: 194 links, 0
  problems.
- **2026-12-15 — plan.** Added
  [`docs/plans/2026-12-15-five-stars-enrichment.md`](docs/plans/2026-12-15-five-stars-enrichment.md):
  a proposed plan to add Five Stars audio, SheetSage2 timing sidecars, and A1
  word timings to `/content/177_abc_lyrics_dataset.pkl`. It splits separation
  and alignment into resumable queues with per-track GCS manifests, a
  one-way scratch sync safety net, a clear disposable stems prefix, and a
  one-track GPU pilot gate. Listed the missing files and GCS locations; noted
  that `ABC_SCORE` already matches GCS byte-for-byte. Added a detached-run rule:
  long batches use `setsid`/`nohup`, PID/log/exit files under `work/run/` and
  `work/logs/`, and a `status` command, so closing the OpenCode session does
  not stop them. Tests: 32 passed; docs check: 196 links, 0 problems.
- **2026-12-15 — AGENTS rule.** Added a "Long-running jobs" rule to `AGENTS.md`:
  start full batches detached with `setsid`/`nohup`, write PID/log/exit files
  under `work/run/` and `work/logs/`, check progress from those files and the
  durable manifest, and remember that detaching survives a closed session but
  not a dead VM. Tests: 32 passed; docs check: 196 links, 0 problems.
- **2026-12-15 — workstream 1.** Created branch
  `feat/five-stars-enrichment` and baseline tag
  `pre-five-stars-enrichment-2026-12-15`; push access confirmed. Added
  `scripts/five_stars_pipeline.py` (`fetch-assets`, `unpack-assets`,
  `verify-assets`, `init-derived`, `bootstrap`) and
  `tests/test_five_stars_pipeline.py`. Downloaded the four audio tars,
  `transcripts.zip`, `SHA256SUMS` and the corpus manifest into
  `/content/five_stars_assets/`; unpacked and verified 4/4 tar hashes,
  177/177 MP3 sizes and hashes, 177 transcript folders, 177/177 `meta.json`
  status ok, 177/177 ABC byte matches, duration matches, and 1,593/1,593
  sidecars. Created `derived/` README and two 177-row pending manifests on GCS.
  Original pickle untouched. Added the metadata-only report
  `results/five-stars-enrichment.md`; tagged `enrich-assets-done`. Tests:
  38 passed; docs check: 199 links, 0 problems.
- **2026-12-15 — workstream 2.** Added `attach-symbolic` to
  `scripts/five_stars_pipeline.py` and tests for the `.lab` parsers and QA
  checks. Wrote `/content/177_abc_lyrics_dataset_enriched.pkl` (177 rows,
  6,693,494 bytes, SHA-256 `86241d…e36b4f0`), preserving the original 10
  columns and adding `duration_s`, `audio_uri`, `audio_sha256` and the seven
  `score_*` timing columns. All 177 tracks have non-empty timing columns; all
  times are in bounds, all ranged pairs have `start < end`, and the source
  pickle hash is unchanged. Updated the metadata-only report; tagged
  `enrich-symbolic-done`. Tests: 40 passed; docs check: 201 links, 0 problems.
- **2026-12-15 — workstream 3.** Added `separate`, `align`, `sync-scratch`,
  `status`, and `launch` to `scripts/five_stars_pipeline.py`; added fake-file
  tests for reconciliation, skip/resume, QA capture, launch PID/log/exit files,
  status counts, and one-way sync filtering. Tests: 47 passed; docs check:
  201 links, 0 problems. Tagged `enrich-workers-done`.
- **2026-12-15 — workstream 4.** Ran `scripts/setup.sh --doctor` on the Tesla
  T4 and piloted track `016ff6c5-d575-4c39-88a9-c6052fabc68c` through both
  queues. Separation 21.517 s, vocal FLAC 21,893,155 bytes, upload 7.901 s;
  alignment A1 9.2 s (queue wall 20.545 s), upload 12.534 s; 137/137 words,
  coverage 0.971, on/off 2.69, intro ok, line mapping, 26 cues, repeat gate 0.
  Second calls skipped both stages. Fixed source audio lookup to use the
  unpacked local asset (with tar-member fallback) since GCS keeps MP3s only
  inside the maqam tars. Updated report; tagged `enrich-pilot-done`. Tests:
  47 passed; docs check: 201 links, 0 problems.
- **2026-12-15 — workstream 5.** Ran the detached separation queue on the T4
  from 14:45:38Z to 16:21:24Z; 176 new tracks plus the pilot = 177 done,
  0 failed. Separation mean 18.33 s, upload mean 6.67 s; vocal FLAC total
  4,029,955,449 bytes (3.75 GiB). Verified 177/177 manifest rows done and
  177/177 GCS objects present with matching sizes (0 missing, 0 mismatch).
  Updated report; tagged `enrich-separation-done`. Tests: 47 passed; docs
  check: 201 links, 0 problems.
- **2026-12-15 — workstream 6.** Aligned all 177 tracks on the T4 using local
  staging and bulk GCS I/O (decision 0005). Alignment 4,003.7 s total, mean
  22.62 s per track; 173 new tracks uploaded in one 71.976 s bulk pass, with one
  recursive listing verifying all 531 objects and one manifest save. 177/177
  done, 0 failed; 24,292/24,292 words aligned, mean coverage 0.974, 0 overlaps,
  0 zero-length words, 2 tracks flagged by the repeat gate. Wrote a 10-track
  protocol-4 sample at `/content/sample_177_abc_lyrics_dataset_enriched.pkl`.
  Updated report; tagged `enrich-alignment-done`. Tests: 50 passed; docs
  check: 204 links, 0 problems.
- **2026-12-15 — workstream 7.** Added `export` to the pipeline: it fetches the
  A1 prefix with one recursive copy, re-checks every file's size and SHA-256
  against `a1.jsonl`, then merges `alignment_words`, `alignment_lines`,
  `alignment_qa` and `alignment_uris` into the enriched pickle. Result: 177/177
  done, 0 failed, 24,292 words, 4,992 lines, protocol 4, 8,960,851 bytes,
  SHA-256 `8bb1ee94…`. Base 20 columns unchanged; aligned lines match `plain`
  line counts for all 177 tracks; 531 A1 URIs resolve with matching sizes.
  Viewer smoke on one 242 s track: 137 words, 26 lines, 110 bars. Deleted the
  scratch stems prefix (177 objects, 3.75 GiB); `a1/` and `manifests/` kept.
  Recorded the `audio_uri` choice as decision 0006. Updated report; tagged
  `enrich-export-done`. Tests: 53 passed; docs check: 209 links, 0 problems.
- **2026-12-15 — release.** Merged `feat/five-stars-enrichment` into `main`
  with a merge commit (`804715e`), added the 0.3.0 changelog entry, fixed the
  stale `docs/README.md` plan status, and tagged `v0.3.0`. The plan is complete;
  the lasting evidence is `results/five-stars-enrichment.md`.
- **2026-12-15 — backup before shutdown.** Copied the final enriched pickle,
  the 10-track sample and the unchanged source pickle to
  `gs://…/five_stars/v1/derived/exports/` with one `gcloud storage cp`; read
  back one listing and confirmed size and MD5 match all three local files.
  Nothing else on this VM is needed: `a1/` (531 objects) and `manifests/` are
  on GCS, and the local stem cache, model cache and logs are disposable.
