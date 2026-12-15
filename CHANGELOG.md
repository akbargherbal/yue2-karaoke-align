# Changelog

Status: **active** · last reviewed 2026-12-15

Notable changes, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); tags are repository
tags, not package releases.

## [Unreleased]

### Added

- `docs/plans/TEMPLATE.md`, a one-page plan template with a cheapest-check and
  stop-rule section.
- `prototypes/`, a home for small checks: one folder per question, five-part
  README, no audio or weights.
- `make check`, which runs the docs check and the tests with Python 3 only.
- README sections "Start something new" and "What runs on a small box".

### Changed

- `scripts/check_docs.py` also scans the prototypes index for a status line.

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
