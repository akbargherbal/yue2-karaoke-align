# Repo housekeeping — plan (2026-12-15)

> **Archived 2026-12-15.** Frozen completed plan. Do not update.
> Outcome: [v0.2.0](https://github.com/akbargherbal/yue2-karaoke-align/releases/tag/v0.2.0) and
> [decision 0004](../../decisions/0004-documentation-layout.md).

Status: **complete** · 2026-12-15 · archived after the `v0.2.0` release
Baseline tag: `pre-housekeeping-2026-12-15` (commit `088d483`)
Release tag: `v0.2.0`, on `main`, after the branch is merged.

## Goal

Make the repository easy to walk into. A reader should know:

1. what this project is and what is done;
2. which document is current and which is history;
3. where the next piece of work starts;
4. how to change a document without creating a second version of it.

No alignment code, model choice, results or GCS data change in this plan.

## What is wrong today

- `docs/` is flat. Twenty files mix runbooks, plans, reports, one-off Colab
  prompts and contracts. Nothing on disk says which is which.
- Several status lines are stale. `A1-STATUS.md` says the triage manifest is
  pending, then says it was backfilled. `A1-READY-RUN.md` says alignment is
  moving to the GPU; that work finished the same day.
- The root `README.md` status stops at 2026-10-21. It does not mention the
  closed 167-track corpus or the shipped viewer.
- There is no live checkpoint. `AGENTS.md` requires `PROGRESS.md`; the file does
  not exist.
- There is no doc index, no decision log, no link check and no changelog.
- `THIRD_PARTY_NOTICES.md` is correct, but the README never points at it.

## Target layout

```
README.md                     orientation and quick start
PLAN.md                       project roadmap: phases, gates, effort
PROGRESS.md                   live checkpoint (last item, next item, test)
CHANGELOG.md                  release-level history
AGENTS.md                     rules for agents working here
THIRD_PARTY_NOTICES.md        legal attribution (stays at root)
LICENSE
docs/
  README.md                   the map: current docs, by task and by type
  CONVENTIONS.md              doc types, status header, lifecycle, review
  decisions/                  numbered decision records (ADR style)
  reference/                  explainers and contracts that stay true
  runbooks/                   how to run a procedure now
  plans/                      active or proposed work
  archive/                    frozen dated snapshots; do not update
results/                      dated evidence; see results/README.md
```

## Workstreams

### 0. Baseline, plan and live checkpoint

- Tag `pre-housekeeping-2026-12-15` on `main` before any move.
- Create the branch.
- Add this plan and `PROGRESS.md`.
- Commit: `docs: plan repo housekeeping and add the live checkpoint`
- Checkpoint tag: `checkpoint-0-plan`.

### 1. Move docs, write the rules and build the map

- `git mv` each doc to its type folder (reference, runbooks, plans, archive).
- Add `docs/README.md`: a table of every current doc, plus "start here by task"
  and a pointer to the archive.
- Add `docs/archive/README.md`: what is frozen, why, and what replaced it.
- Add `docs/CONVENTIONS.md`: doc types, required status line, lifecycle, link
  rules, review before push, and what "done" means.
- Add `results/README.md`: what is evidence, what is generated, what is not
  committed, and where the full outputs live.
- Repair every local link and every repo-relative path in docs, code comments,
  `bench/models.txt` and the root README.
- Commit: `docs: organise docs by type and add the documentation map`
- Checkpoint tag: `checkpoint-1-doc-map`.

### 2. Write the decision log

- Add `docs/decisions/README.md` and four short records:
  - `0001-forced-alignment-over-asr.md`
  - `0002-two-stem-cache.md`
  - `0003-one-production-aligner.md`
  - `0004-documentation-layout.md`
- Link the records from `docs/README.md`.
- Commit: `docs: add the decision log`
- Checkpoint tag: `checkpoint-2-decisions`.

### 3. Refresh the front door

- Update `README.md`: current status, start-here links, new layout, licensing
  pointer, no stale phase claims.
- Update `PLAN.md`: explicit current state, Track A done, Track B not started,
  Phase 0 marked unrun.
- Update `PROGRESS.md`.
- Commit: `docs: refresh README and PLAN to the 2026-12-15 state`
- Checkpoint tag: `checkpoint-3-front-door`.

### 4. Freeze history and fix the current docs

- Add a dated banner to each archived doc. No copy is deleted.
- Fix stale status lines in current docs (A1-RUNBOOK, BENCH-PLAN, REVIEW-APP,
  FEASIBILITY, PARENT-CONTEXT).
- Update `docs/README.md` and `results/README.md` with the final statuses.
- Commit: `docs: freeze archived snapshots and fix current status lines`
- Checkpoint tag: `checkpoint-4-history`.

### 5. Make the rules checkable

- Add `scripts/check_docs.py`: checks local Markdown links, required status
  lines on current docs, and the file names cited by `THIRD_PARTY_NOTICES.md`.
- Add `tests/test_docs.py` so the check runs with the rest of the tests.
- Add `CHANGELOG.md` with `v0.1.0` and `v0.2.0`.
- Add `.github/PULL_REQUEST_TEMPLATE.md` with the doc-review checklist.
- Commit: `docs: add link/status checks, changelog and PR checklist`
- Checkpoint tag: `checkpoint-5-checks`.

### 6. GitHub close-out

- Close issue #1 with a comment naming the fix commit and its tests. The gate is
  already implemented.
- Open a pull request from `chore/repo-housekeeping` to `main` and merge it with
  a merge commit. No squash, no rebase.
- Update `PROGRESS.md` and `CHANGELOG.md` on `main` with the release and the next
  project item.
- Commit: `docs: record the v0.2.0 housekeeping release`
- Tag `v0.2.0` on that release commit and push the tag.
- Publish a GitHub release for `v0.2.0`; also publish the existing `v0.1.0` tag
  as a release so the project history has no gap.
- Checkpoint tag: `checkpoint-6-release`.

## Housekeeping

- **Branch:** `chore/repo-housekeeping`.
- **Baseline:** `pre-housekeeping-2026-12-15` = `088d483`.
- **Checkpoints:** one annotated tag per workstream: `checkpoint-0-plan` …
  `checkpoint-6-release`.
- **Release:** `v0.2.0` on `main` after the merge.
- **Push access:** checked once at the start by pushing the empty branch and
  the baseline tag. The token is never printed or written to a file.
- **Commits:** one commit per workstream item. Push after every commit. A step
  that is not pushed is not done.
- **Checkpoint file:** `PROGRESS.md` goes in every commit with last item, next
  item and test result.
- **Tests:** `python3 -m unittest discover -s tests` after every commit that
  touches runnable code. Docs-only commits still record the test result.
- **Resume protocol:** `git fetch`, switch to the branch and pull, read
  `git log` and `PROGRESS.md`, run the tests, continue at **Next**. Do not redo
  finished items.
- **No rewrite of shared history:** no force-push, squash or rebase. Fix a wrong
  commit with a new commit.
- **Push failure:** say so, keep committing locally, and write a `git bundle`
  after each step until the remote is reachable again.
- **Generated output:** never commit it. `results/` holds small, cited evidence
  snapshots only; audio and bulk run output stay ignored or on GCS.
- **Stop only for:** an open decision, a conflict with this plan, a push that
  cannot be fixed, or the release tag.

## Done when

- `docs/README.md` maps every current doc and links the archive.
- Every current doc has a status line; every archived doc has a freeze banner.
- `README.md`, `PLAN.md` and `PROGRESS.md` agree on the current state.
- `python3 -m unittest discover -s tests` passes, including the docs check.
- The branch is merged, `v0.2.0` is tagged and released, and issue #1 is closed
  with evidence.
- `PROGRESS.md` names the next project item.
