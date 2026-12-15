# 0005 — Do GCS I/O in bulk, not per track

Status: **accepted** · date 2026-12-15
Supersedes: none

## Context

The pilot showed that a single `gcloud storage` call costs about 6–7 seconds
almost regardless of file size. During the first minutes of the full alignment
run, three small output files and a manifest update cost about 14 seconds per
track on top of the roughly 9–10 second GPU alignment step. The bottleneck is
compute, not bandwidth.

## Decision

For the Five Stars alignment queue, fetch vocal stems with one recursive GCS
copy and align tracks locally first. Upload all new outputs with one recursive
GCS copy, verify them with one recursive listing, and update the manifest once
per run. Do not call `gcloud` for each track.

## Consequences

- Alignment compute is no longer interleaved with per-track upload latency.
- An interrupted run loses only alignment work still staged locally on that
  VM. Staged files and records let a rerun on the same VM skip finished
  tracks; a new VM resumes from the manifest and redoes the unuploaded tracks.
- A track is marked `done` only after the batch upload and remote size/MD5
  check pass, and the manifest is still uploaded last.
- Startup reconciliation also uses one recursive listing for all done rows.
- Separation already finished with per-track uploads (about 6.7 s each); it is
  not rerun. Future heavy batches should follow this bulk-I/O rule.

## Evidence

- [Five Stars enrichment report](../../results/five-stars-enrichment.md)
- [Five Stars enrichment plan](../plans/2026-12-15-five-stars-enrichment.md)
