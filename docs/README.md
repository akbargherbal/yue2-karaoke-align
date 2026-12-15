# Documentation map

Status: **active** · last reviewed 2026-12-15

Start here when you need to find a document, or decide where a new one goes.
The folder is split by what a document is *for*, not by date.

- **reference/** — explainers and contracts that stay true.
- **runbooks/** — how to run a procedure now.
- **plans/** — work that is active or proposed.
- **decisions/** — settled choices and the reasons behind them.
- **archive/** — frozen dated snapshots. Do not update these.

Small checks live outside `docs/`, in [`prototypes/`](../prototypes/README.md).
Each folder there is one narrow question, not a second pipeline.

## Start here by task

| If you want to... | Read |
|---|---|
| know what the project is and what works | [README.md](../README.md) |
| see the roadmap and its gates | [PLAN.md](../PLAN.md) |
| see where work stopped and what is next | [PROGRESS.md](../PROGRESS.md) |
| run the batch alignment | [A1-RUNBOOK.md](runbooks/A1-RUNBOOK.md) |
| reproduce the first one-track trial | [A0-RUNBOOK.md](runbooks/A0-RUNBOOK.md) |
| pick or re-check the acoustic model | [BENCH-PLAN.md](plans/BENCH-PLAN.md) and [BENCH-FINDINGS.md](../results/BENCH-FINDINGS.md) |
| understand the forced-alignment route | [ROUTE-A.md](reference/ROUTE-A.md) |
| understand the native-extraction route | [FEASIBILITY.md](reference/FEASIBILITY.md) |
| use the two-stem cache | [STEM-CACHE.md](reference/STEM-CACHE.md) and [STEM-BATCH-RUNBOOK.md](runbooks/STEM-BATCH-RUNBOOK.md) |
| review the title map in a browser | [REVIEW-APP.md](runbooks/REVIEW-APP.md) |
| use the score + karaoke viewer | [SCORE-PLAYER.md](reference/SCORE-PLAYER.md) |
| plan the cross-repo timed transcript | [CROSS-PROJECT.md](plans/CROSS-PROJECT.md) |
| see the 2026-10-28/29 corpus result | [results/README.md](../results/README.md) (evidence index) |
| start a new idea | [plans/TEMPLATE.md](plans/TEMPLATE.md) and the [prototype rules](../prototypes/README.md) |
| see why a choice was made | [decisions/README.md](decisions/README.md) |
| see how this relates to the sibling repo | [PARENT-CONTEXT.md](reference/PARENT-CONTEXT.md) |

## Current documents

### Project level

| Path | Kind | Status |
|---|---|---|
| [README.md](../README.md) | orientation | current |
| [PLAN.md](../PLAN.md) | roadmap | active |
| [PROGRESS.md](../PROGRESS.md) | live checkpoint | updated every commit |
| [CHANGELOG.md](../CHANGELOG.md) | release history | current |
| [AGENTS.md](../AGENTS.md) | agent rules | active |
| [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) | legal | active |
| [prototypes/README.md](../prototypes/README.md) | small checks | active index |

### reference/

| Path | Status | What it answers |
|---|---|---|
| [FEASIBILITY.md](reference/FEASIBILITY.md) | current; Route A result added 2026-12-15 | can the feature be done, and which route is cheaper? |
| [ROUTE-A.md](reference/ROUTE-A.md) | current | why forced alignment works here, and what it risked |
| [PARENT-CONTEXT.md](reference/PARENT-CONTEXT.md) | current | scope boundary with the sibling training repo |
| [STEM-CACHE.md](reference/STEM-CACHE.md) | accepted contract (2026-10-28) | two-stem cache layout, keys, manifest, writes |
| [SCORE-PLAYER.md](reference/SCORE-PLAYER.md) | current (viewer shipped 2026-11-27) | score + karaoke viewer inputs, commands, limits |

### runbooks/

| Path | Status | What it runs |
|---|---|---|
| [A0-RUNBOOK.md](runbooks/A0-RUNBOOK.md) | complete protocol (2026-10-21) | the first one-track forced-alignment trial |
| [A1-RUNBOOK.md](runbooks/A1-RUNBOOK.md) | active | batch songs → words JSON + VTT/SRT + player |
| [REVIEW-APP.md](runbooks/REVIEW-APP.md) | implemented; browser pass pending | local title-map review app |
| [STEM-BATCH-RUNBOOK.md](runbooks/STEM-BATCH-RUNBOOK.md) | complete (2026-10-28) | resumable Demucs pass over 214 tracks |

### plans/

| Path | Status | What it covers |
|---|---|---|
| [BENCH-PLAN.md](plans/BENCH-PLAN.md) | method; B2 done, gold anchors open | how to compare acoustic models |
| [A1-EXPANDER.md](plans/A1-EXPANDER.md) | proposed, not implemented | compact lyric sheets → expander design |
| [CROSS-PROJECT.md](plans/CROSS-PROJECT.md) | planning note, not started | timed transcripts across three repos |
| [2026-12-15-five-stars-enrichment.md](plans/2026-12-15-five-stars-enrichment.md) | complete (2026-12-15) | added Five Stars audio, `.lab` timing, and A1 word timings to the 177-row pickle with resumable GCS checkpoints |
| [TEMPLATE.md](plans/TEMPLATE.md) | template | copy this to start a new plan |

### decisions/

| Path | Status | What it settles |
|---|---|---|
| [0001-forced-alignment-over-asr.md](decisions/0001-forced-alignment-over-asr.md) | accepted 2026-10-15 | forced alignment, not ASR |
| [0002-two-stem-cache.md](decisions/0002-two-stem-cache.md) | accepted 2026-10-28 | two stems, content-addressed, once |
| [0003-one-production-aligner.md](decisions/0003-one-production-aligner.md) | accepted 2026-10-15 | the base Arabic XLSR mirror |
| [0004-documentation-layout.md](decisions/0004-documentation-layout.md) | accepted 2026-12-15 | this folder layout and the live checkpoint |

### Data and evidence

| Path | Status | What it holds |
|---|---|---|
| [index/lyrics/README.md](../index/lyrics/README.md) | committed snapshot (2026-10-28) | the 236-row inventory, title map and readiness tables |
| [results/README.md](../results/README.md) | evidence index | dated findings, reports and small proof outputs |

## Archive

Old snapshots live in [archive/](archive/). They are kept for the record and
are not updated. [archive/README.md](archive/README.md) lists each one and what
replaced it.

## Rules

How to write, move, label and check a document is in
[CONVENTIONS.md](CONVENTIONS.md).
