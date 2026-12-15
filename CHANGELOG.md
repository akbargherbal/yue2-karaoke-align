# Changelog

Status: **active** · last reviewed 2026-12-15

Notable changes, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); tags are repository
tags, not package releases.

## [Unreleased]

### Added

- Nothing yet.

## [0.3.0] - 2026-12-15

Five Stars enrichment. The 177-track lyric dataset now carries audio
references, SheetSage2 timing and word-level karaoke timings. Alignment
behaviour is unchanged. This release also ships the small-idea front door that
landed after v0.2.0.

### Added

- `docs/plans/TEMPLATE.md`, a one-page plan template with a cheapest-check and
  stop-rule section.
- `prototypes/`, a home for small checks: one folder per question, five-part
  README, no audio or weights.
- README sections "Start something new" and "What runs on a small box".
- `scripts/five_stars_pipeline.py`: asset fetch, unpack and verify; the
  `derived/` layout with stage manifests; resumable `separate` and `align`
  queues; a detached launcher, `status`, and `export`.
- `tests/test_five_stars_pipeline.py`: queue, bulk-publish, reconciliation,
  detached-launch and export tests on tiny fake files, with no models or audio.
- `results/five-stars-enrichment.md`, seven workstreams of counts, QA and
  hashes.
- `docs/decisions/0005-bulk-gcs-io-per-batch.md` and
  `docs/decisions/0006-audio-uri-archive-path.md`.

### Changed

- `/content/177_abc_lyrics_dataset_enriched.pkl` now has 24 columns: the
  original 10 unchanged, 10 timing columns, and `alignment_words`,
  `alignment_lines`, `alignment_qa`, `alignment_uris`. 177/177 tracks carry
  24,292 aligned words and 4,992 lines.
- Alignment queues fetch and publish in bulk instead of per track, which cut
  upload overhead from about 14 s to 0.4 s per track.
- After the export was verified, the disposable
  `scratch_stems_delete_after_alignment/` prefix (177 vocal stems, 3.75 GiB) was
  deleted on GCS. `a1/` and `manifests/` are kept.

## [0.2.0] - 2026-12-15

Repository and documentation housekeeping. No alignment behaviour changed.

### Added

- `PROGRESS.md`, the live checkpoint required by `AGENTS.md`.
- `docs/README.md`, the document map, and `docs/CONVENTIONS.md`, the rules for
  status lines, lifecycle, links and archiving.
- `docs/decisions/`, with four records: forced alignment over ASR, the two-stem
  cache, the production aligner, and the docs layout.
- `results/README.md`, the evidence policy and index.
- `docs/archive/`, with dated freeze banners and an index.
- `scripts/check_docs.py` and `tests/test_docs.py`: local links, status lines,
  archive banners, `PROGRESS.md` fields and the files named in the notices.
- `.github/PULL_REQUEST_TEMPLATE.md` and this changelog.

### Changed

- Moved the flat `docs/` folder into `reference/`, `runbooks/`, `plans/` and
  `archive/`. Every local link and repo-relative path was repaired.
- Moved the stem run report to `results/`, where the evidence lives.
- Rewrote `README.md` and `PLAN.md` around the 2026-12-15 state: Track A
  shipping, the 167/167 matched corpus, the shipped viewer, Track B unstarted.
- Added a cold-rebuild section to the A1 runbook.

### Fixed

- Removed stale status lines from `A1-STATUS.md`, `A1-READY-RUN.md` and the root
  README/PLAN. The old snapshots are archived, not deleted.
- Fixed the REVIEW-APP contradiction ("plan, nothing built" beside an
  implemented status), the FEASIBILITY verdict (Route A called unproven after
  A0/B2/A1), and the PARENT-CONTEXT environment claim.
- Closed issue #1 after verifying the repeat gate. The gate itself shipped in
  v0.1.0; the many-to-one fix is still a design.

## [0.1.0] - 2026-11-27

First tagged checkpoint. The work below predates the tag; it is listed once so
the history is readable.

### Added

- Track A0: one-track forced-alignment trial, with a CPU separation and
  alignment path.
- B2: a six-model benchmark on 8 real YuE2 renders, and the pinned production
  aligner.
- A1: batch alignment to word JSON, line-level VTT/SRT and a karaoke player.
- The two-stem GCS cache and the 214-track separation pass.
- The 167-track matched corpus, with published SRT/VTT/words JSON.
- The score + karaoke viewer, adapted from the MIT `score-lab` project.
- `scripts/a1_repeats.py`, the gate for untexted repeated lines.

### Changed

- Redesigned the score + karaoke viewer as a tiled desktop workspace, verified
  at four viewports.
- Replaced `colab_setup.sh` with `scripts/setup.sh` (`--cpu`, `--cuda`,
  `--doctor`, `--warm`).

[Unreleased]: https://github.com/akbargherbal/yue2-karaoke-align/compare/v0.2.0...main
[0.2.0]: https://github.com/akbargherbal/yue2-karaoke-align/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/akbargherbal/yue2-karaoke-align/releases/tag/v0.1.0
