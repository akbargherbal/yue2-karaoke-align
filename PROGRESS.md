# PROGRESS

**Updated:** 2026-12-15
**Branch:** `chore/repo-housekeeping`
**Baseline tag:** `pre-housekeeping-2026-12-15` (`088d483`)
**Last item:** 6 — GitHub close-out started; issue #1 closed after verifying the repeat gate
**Next item:** 6 — open and merge the PR, then tag and release `v0.2.0`
**Test:** `python3 -m unittest discover -s tests` — 31 passed; `python3 scripts/check_docs.py` — 183 local links, 0 problems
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
python3 scripts/check_docs.py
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
- **2026-12-15 — item 6 (started).** Closed issue #1 with the fix commit and the
  test evidence. The gate was already in `scripts/a1_repeats.py`; the issue was
  stale, not the code. Next: merge the branch and publish the release.
