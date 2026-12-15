# A1 status — resume point

> **Archived 2026-12-15.** Frozen snapshot of 2026-10-28. Do not update.
> Superseded by [PROGRESS.md](../../../PROGRESS.md).

**Updated:** 2026-10-28 ~21:55 UTC on a Colab T4 (ephemeral disk).
This file is the checkpoint. Update it and push it at the end of every step; a
recycled runtime then costs ~4 minutes of rebuild, not the work.

## Where we are

| step | state |
|---|---|
| index v2 (`index/lyrics/`) | 236 rows on disk. The 214 scope is the same file filtered to `duration_s <= 360`, so nothing was lost: 174-7=**167** matched, 57-10=**47** missing, 5-5=**0** ambiguous, 161-7=**154** expansion. The 22 long tracks are the entire gap (reconciled 2026-10-28, `docs/archive/2026-10/A1-COHORTS.md`) |
| stem cache | complete, 214 tracks / 428 FLAC, `status=ok`; never re-separated |
| staging (`work/ready-pack`) | done, 10 tracks, 181 MB, `EXIT=0` |
| smoke (1 track) | `EXIT=0`, 181/181 words, 54.8 s |
| A1 batch, 10 ready tracks | **10/10 accepted, 0 failed_qa**, 150.6 s, `EXIT=0` |
| gap audit vs vocal stem | done; two low-coverage tracks cleared as instrumental intros/outros |
| known defect | leading word of `10.Saharni...13. Ya Hayat El-Roh` anchored 34.9 s early → 43 s opening cue |
| fix for that defect | **done** — `--max-lead-gap` guard; re-run 10/10 ok, other nine bit-identical, opening cue 63.964 → 71.844 |
| 3 `needs_cleanup` tracks | **done: 3/3 accepted** (129/129 words, coverage 1.0); latin lines are dropped by the vocab filter, low wpm is tempo — nothing to clean for timing |
| publish (step 4) | **done 2026-10-28** — `SRT/v1/{ready10,cleanup3,exp2}-2026-10-28/` = 31/10/7 objects, `verify: ok` on all three; manifests committed (`f1ded0a`), SRTs no longer only in `work/` |
| triage (`needs_expansion`), align | **148/148 ok, 0 failed**, `EXIT=0`, 40m33s. 161 rows → 150 stageable; 7 are >360 s and have no stem in the 214 cache, 4 have no sheet for the title; 2 were already aligned in exp2 |
| triage, durability | `gs://…/SRT/v1/triage-2026-10-28/` — 444 objects, **manifest backfilled 2026-10-29** (444/444 with `track_id` and md5; sha256 is not recoverable once the local dir is gone). Text-side metrics in `results/a1/triage-2026-10-28/STATS.md` |
| expander | design draft in `docs/plans/A1-EXPANDER.md`; **not implemented**; triage-first, 161 rows on disk (154 in the brief) |
| **corpus** | **complete 2026-10-29: 167/167 matched in-scope tracks have SRT + VTT + words.json** (506 objects under `SRT/v1/` across 5 runs). The 4 reviewer-sourced tracks were aligned locally on CPU (`corpus4-2026-10-29`, 4/4 ok) after the corpus CSV was rebuilt. Catalog: `results/corpus/{corpus.jsonl,CORPUS.md}`, verified against GCS (`--check` = 0 missing) |

## Next action

The corpus is closed: every matched in-scope track has its SRT, published with a
manifest, and `python scripts/corpus_index.py --check` exits 0. What is left is
optional, in descending value:

1. **Quality, not coverage**: `scripts/a1_audit.py` over the 148 triage tracks
   (needs the stems; ~3 GB or run where they are) then classify **per sheet**.
   The 7-track sample showed the 50 s gaps are silent (instrumental), while four
   tracks carry 7-30 s of loud singing inside gaps — those are the expansion
   candidates. Text alone cannot separate a mawwal from a dropped verse; that
   needs a listen.
2. **Expansion** for the sheets that come out `compact` (`docs/plans/A1-EXPANDER.md`),
   which is what would move the 148 from "aligned" to "complete".
3. **Content work, no GPU**: 7 stub sheets, 5 ambiguous titles, 57 `missing` rows.

Not a defect, by design: the 4 reviewer-sourced tracks are `needs_expansion`
(9-47 wpm) like the rest, so their SRTs are correct but compact.

## Rebuild from a cold VM (~4 min)

See `docs/archive/2026-10/A1-READY-RUN.md` §10 for the full table. The short version:

```bash
cd /content/yue2-karaoke-align && git pull
nvidia-smi && python -c "import torch; print(torch.cuda.is_available())"
test -d /tmp/lyrics || git clone --depth 1 \
    https://github.com/akbargherbal/arabic-music-lyrics /tmp/lyrics
mkdir -p work/logs
python scripts/ready_pack.py --lyrics-root /tmp/lyrics/lyrics --out work/ready-pack --fetch
```

## Remaining cohorts

See `docs/archive/2026-10/A1-COHORTS.md`: 2 expansion tracks on a proven sheet (align now), 159
on unproven sheets (triage first, 143 unique sheets), 7 stubs and 57 missing +
5 ambiguous tracks that need lyrics work, not alignment.

## Durable vs ephemeral

- Durable: this repo, `results/a1/ready10-2026-10-28/{run.json,AUDIT.md}`
  (metrics only), `scripts/a1_audit.py`, the three `SRT/v1/…` prefixes
  (`ready10` 31 objects, `cleanup3` 10, `exp2` 7) and the triage checkpoint
  `SRT/v1/triage-2026-10-28/` (444 objects, manifest pending).
- Ephemeral: `work/` (SRTs, cue sheets, pack — lyric text, never pushed),
  `/tmp/lyrics`, the 1.2 GB HF model.
- Do not push `work/`; do not leave a passing step uncommitted.
