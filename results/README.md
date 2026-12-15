# Results — dated evidence

Status: **active** index · last reviewed 2026-12-15

`results/` holds the small proof that a claim in the docs is true: a findings
note, a QA table, a plot, a player, a words JSON. It is not a build directory.

## What is committed, and what is not

| Committed | Not committed |
|---|---|
| findings and run reports | audio, stems and model weights |
| small QA tables and metrics JSON | bulk run directories |
| a player HTML and its words JSON when a doc cites it | lyric text that is only in `work/` |
| plots used in a findings note | the Hugging Face cache |

Audio, stems, full SRT collections and tokenizer files live in `work/`
(ignored), on GCS, or in the model cache. `.gitignore` blocks the common
extensions. Do not remove a file from `.gitignore` to make a result "complete".

## Index

| Path | Date | What it proves | Read with |
|---|---|---|---|
| [A0-FINDINGS.md](A0-FINDINGS.md) | 2026-10-15 | A0a passed on the Suno proxy: 120/120 words, monotone, no words in the silent intro | [A0-RUNBOOK](../docs/runbooks/A0-RUNBOOK.md) |
| `a0a.*` (VTT, words JSON, players, compare text) | 2026-10-15 | the raw A0a proof, including the model comparison | [A0-FINDINGS.md](A0-FINDINGS.md) |
| [BENCH-FINDINGS.md](BENCH-FINDINGS.md) | 2026-10-15 | 6 aligners × 8 real YuE2 renders; three survivors agree to ~0.02 s | [BENCH-PLAN](../docs/plans/BENCH-PLAN.md) |
| [bench/](bench/) | 2026-10-15 | benchmark tables, raw JSONL and the plots used in the findings | [BENCH-FINDINGS.md](BENCH-FINDINGS.md) |
| [bench_smoke/](bench_smoke/) | 2026-10-15 | a one-song smoke of the benchmark harness | [BENCH-PLAN](../docs/plans/BENCH-PLAN.md) |
| [duel/](duel/) | 2026-10-15 | the two-mirror head-to-head and its verdict | [BENCH-FINDINGS.md](BENCH-FINDINGS.md) |
| [a1/yue2-real/](a1/yue2-real/) | 2026-10-21 | a real 4-song YuE2 run: 4/4 songs, 570 words, 0 silent-intro violations | [A1-RUNBOOK](../docs/runbooks/A1-RUNBOOK.md) |
| [a1/suno-smoke/](a1/suno-smoke/) | 2026-10-21 | A1 reproduced A0a's first word at 21.481 s | [A1-RUNBOOK](../docs/runbooks/A1-RUNBOOK.md) |
| [a1/baghdad_moon/](a1/baghdad_moon/) | 2026-10-21 | one flat two-file run: 125/125 words, 24 line cues | [A1-RUNBOOK](../docs/runbooks/A1-RUNBOOK.md) |
| [a1/ready10-2026-10-28/](a1/ready10-2026-10-28/) | 2026-10-28 | the 10 `ready` tracks: metrics and gap audit only | [PROGRESS](../PROGRESS.md) |
| [a1/cleanup3-2026-10-28/](a1/cleanup3-2026-10-28/) | 2026-10-28 | the 3 `needs_cleanup` tracks: 129/129 words, coverage 1.0 | [PROGRESS](../PROGRESS.md) |
| [a1/triage-2026-10-28/](a1/triage-2026-10-28/) | 2026-10-28 | 148 triage tracks: 16,939/16,954 words, line mapping 148/148 | [PROGRESS](../PROGRESS.md) |
| [a1/corpus4-2026-10-29/](a1/corpus4-2026-10-29/) | 2026-10-29 | the 4 reviewer-sourced tracks aligned on CPU | [corpus/CORPUS.md](corpus/CORPUS.md) |
| [corpus/](corpus/) | 2026-10-29 | 167/167 matched in-scope tracks have an SRT; 0 missing | [PROGRESS](../PROGRESS.md) |
| [STEM-RUN-2026-10-28.md](STEM-RUN-2026-10-28.md) | 2026-10-28 | all 214 in-scope tracks separated once, 0 failed | [STEM-CACHE](../docs/reference/STEM-CACHE.md) |
| [five-stars-enrichment.md](five-stars-enrichment.md) | 2026-12-15 | Five Stars assets verified; enriched pickle has all timing columns plus 24,292 aligned words on 177/177 tracks; resumable queues, full separation and alignment, final export QA and viewer smoke all passed | [Enrichment plan](../docs/plans/2026-12-15-five-stars-enrichment.md) |

The full published artifacts are on GCS under
`gs://akbar-december-2024-backup/SRT/v1/` and
`gs://akbar-december-2024-backup/STEMS/htdemucs/v1/`. The manifests in the run
folders are the local index; the GCS objects are the durable copy.

## Adding a result

1. Put it in a dated folder or give it a dated name.
2. Keep only the small files that a document will cite.
3. Add a row to the table above.
4. Link it from the document that makes the claim.
5. Do not rewrite an old result. Add a new dated one.
