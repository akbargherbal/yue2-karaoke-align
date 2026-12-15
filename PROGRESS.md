# PROGRESS

**Updated:** 2026-12-15
**Branch:** `chore/repo-housekeeping`
**Baseline tag:** `pre-housekeeping-2026-12-15` (`088d483`)
**Last item:** 3 — refresh the root README and roadmap
**Next item:** 4 — freeze archived snapshots and fix stale status lines
**Test:** `python3 -m unittest discover -s tests` — 24 passed; local Markdown links — 0 broken
**Open decision:** none

Plan: [`docs/plans/2026-12-15-repo-housekeeping.md`](docs/plans/2026-12-15-repo-housekeeping.md)

## Resume

```bash
git fetch
git switch chore/repo-housekeeping
git pull
git log --oneline -10
cat PROGRESS.md
python3 -m unittest discover -s tests
```

Continue at **Next item**. Do not redo finished items.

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
