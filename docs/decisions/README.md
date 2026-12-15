# Decision log

Status: **active** · last reviewed 2026-12-15

One settled choice per numbered record. A record is not a plan and not a
runbook: it says what was decided, why, and what follows from it.

## Rules

- Add a new number; do not rewrite an old record.
- If a choice changes, set the old record to **superseded by NNNN** and write
  the new one.
- Keep it short. Evidence is a link, not a copy.
- Add the row to the table below in the same commit.

## Records

| No. | Decision | Status | Date |
|---|---|---|---|
| [0001](0001-forced-alignment-over-asr.md) | Use forced alignment, not ASR alignment, for Track A | accepted | 2026-10-15 |
| [0002](0002-two-stem-cache.md) | Cache two stems, content-addressed, once | accepted | 2026-10-28 |
| [0003](0003-one-production-aligner.md) | Use the base Arabic XLSR mirror as the production aligner | accepted | 2026-10-15 |
| [0004](0004-documentation-layout.md) | Split docs by type and keep a live checkpoint | accepted | 2026-12-15 |
| [0005](0005-bulk-gcs-io-per-batch.md) | Do GCS I/O in bulk, not per track | accepted | 2026-12-15 |
| [0006](0006-audio-uri-archive-path.md) | Keep `audio_uri` as the archive path, not the tar member | accepted | 2026-12-15 |

## Template

```markdown
# NNNN — short title

Status: **accepted** · date 2026-12-15
Supersedes: none

## Context

What forced a choice. Two or three sentences.

## Decision

The choice, in one sentence.

## Consequences

What becomes easier, what becomes harder, and what is still unknown.

## Evidence

Links to the result, runbook or contract that supports the choice.
```
