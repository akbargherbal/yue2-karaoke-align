# PLAN.md — phased plan

Status: **active** · last reviewed 2026-12-15

Goal: produce **word-level timestamps** for the known lyrics of a YuE2 song
(line/phrase-level is an acceptable fallback), good enough to drive a browser
highlight player, **without** modifying the sibling project.

Non-goals: changing training, datasets, `INFERENCE/run_one.sh`, `generate.py`,
GCS, or the production inference path. Nothing here is wired into production
unless Phase 6 is explicitly opened.

The live checkpoint is [`PROGRESS.md`](PROGRESS.md). The document map is
[`docs/README.md`](docs/README.md).

## Current state (2026-12-15)

| Track | State |
|---|---|
| **A — forced alignment after separation** | **shipping.** A0a, B2 and A1 are done; the 167-track matched corpus is complete |
| **B — native extraction** | **not started.** Phase 0 (the tokenizer check) has not been run |
| Accuracy | word-level validated; **no gold human timings**, so the aligner choice is a cost tie |
| Player / viewer | A1 player done; score + karaoke viewer shipped 2026-11-27 |
| Next cheap slice | Track B Phase 0 (CPU, ~30 min), or Track A gold anchors if accuracy must decide the model |

## The two solution families

| | A — post-hoc forced alignment | B — native extraction (this spike) |
|---|---|---|
| Idea | Separate the vocal stem, then **force-align the known lyrics**. Use a *forced* aligner (MFA / Charsiu / aeneas), **not** an ASR aligner (WhisperX) — see [docs/reference/ROUTE-A.md](docs/reference/ROUTE-A.md) | Tap the AR stream during generation; the lyric→frame attention *is* the alignment |
| Cost | ~2–4 days spent; **done** | ~3–5 days (demo) … ~1–2 weeks (production-faithful) |
| Certainty | **Validated at word level** on 8 real YuE2 renders; one aligner family; no gold MAE yet | Unproven; one hard gate (monotonicity) and one parity gate |
| Fidelity to our tracks | Exact (runs on our WAVs) — *if* the vocal stem separates cleanly | Depends on runtime parity (Phase 3) |
| Extra deps | Vocal separator (Demucs/MDX) + a forced aligner + a G2P lexicon for diacritized Arabic | The YuE2 Python reference + hooks, or a C++ patch |
| Status | **Shipping.** A0 + B2 + A1 done; 167/167 matched tracks have SRT + VTT + words JSON | **Not started.** Phase 0 is the first step |

The honest headline: **Track A works but is not the effortless win it looked
like.** The ASR family already failed here; the forced-alignment family was
tested, passed, and is now a CPU pipeline — with a speech-trained model on sung
audio and no gold-anchor accuracy number. B is native but pays for it in
instrumentation and runtime parity. Phase 0–2 of B remains the cheapest
high-information slice that has not been run, and its Phase 2 readout also
answers a separate question (where the pronunciation knowledge is applied).

## Hardware

- **CPU:** Phase 0, Phase 4, Phase 5 (and the probe training in 2b), plus **Track
  A0** (separation + forced alignment can run on CPU, slowly).
- **GPU:** Phase 1, 2, 3. This is unavoidable — the readout *is* a forward pass
  over the model.
- **Rule (inherited):** one shared/rented GPU. Before any GPU work run
  `nvidia-smi`; never overlap with a training run; this is out-of-project work,
  so it runs in its own session. See the sibling `AGENTS.md` §8.

---

## Phase 0 — Tokenizer reality check  *(CPU, ~30 min)*

**Status: not run (2026-12-15).**

**Question:** does the model's tokenizer preserve the harakat as distinct
tokens, or does it merge/drop them?

**Why it's first:** it decides whether the "handle" exists. If `سِ` and `سٍ`
tokenize identically, then "diacritic-level knowledge" is really the model
*reconstructing* the vowel from the undiacritized skeleton — which changes both
the mechanism and how fine an alignment is even possible.

**Steps**
1. `pip install tiktoken` (and, if needed, `transformers`).
2. Get the model's tokenizer: `sidecars/yue2-qwen.tiktoken` from the sibling's
   model dir (`/content/audiocpp_inference/models/Yue2-3B-GGUF/sidecars/`, or
   `hf download audio-cpp/Yue2-3B-GGUF`).
3. `python scripts/tokenizer_check.py --tokenizer <path>`
   (smoke-test the script itself with `--encoding cl100k_base`).

**Artifact / proof:** a printed table of token IDs + decoded pieces for the
diacritic pairs, checked into `results/`.

**Gate:** harakat survive ⇒ continue. Harakat dropped ⇒ document it, and treat
every later "alignment" as word-level at best.

---

## Phase 1 — Stand up the reference and prove we can capture  *(GPU, ~½–1 day)*

**Status: not started.** It waits for Phase 0.

**Goal:** run *one* generation through the **Python reference**
(`m-a-p/YuE` / the `yue2` package) and prove attention (or hidden states) can be
captured at all.

**Why the reference:** `audio.cpp` (our production runtime) exposes no attention
dump. The reference is where hooking/instrumentation is tractable.

**Steps**
1. Install the reference in an isolated venv; download `m-a-p/YuE2-3B` + VAE.
2. Reproduce a minimal `cot=off` generation (short lyrics, small cap).
3. Hook the AR stream and dump, for a few generated semantic positions, the
   attention over the lyric prefix (or the hidden states, which is the cheaper,
   more portable capture).

**Artifact / proof:** a saved tensor + a short note on what was captured and
how.

**Gate:** capture is possible ⇒ continue. If the reference exposes nothing and
cannot be patched within a day ⇒ **stop or switch to a C++ patch (Phase 3)
early.**

**Big unknown already visible:** the reference may not load our *converted,
unfused* LoRA the way `audio.cpp` does. That tension is deferred to Phase 3;
Phase 1–2 deliberately work on the **base model** to isolate the harder
question first.

---

## Phase 2 — Monotonicity test  *(GPU, ~½ day)*  ← **KILL GATE**

**Status: not started.** It needs the Phase 1 capture.

**Question:** is the AR attention from generated semantic frames back to lyric
tokens *monotonic* (a readable left-to-right trace), or diffuse?

**Steps**
1. Extract the semantic→lyric attention for the short Phase 1 run.
2. Score it: fraction of frames whose argmax lyric position is ≥ the previous
   frame's (monotone fraction), plus a diagonalness/DTW-cost measure.
3. Visualise: frame index (x) vs lyric token index (y), one point per frame.

**Decision**
- Clear monotone band ⇒ continue to Phase 3.
- Diffuse / non-monotone ⇒ the attention route fails. Options:
  - **Phase 2b (contingency, GPU training):** train a small alignment probe
    (linear or CTC) on the captured hidden states, leveraging the fact that the
    semantic tokenizer was itself CTC-trained against lyrics. This is where the
    work stops being cheap.
  - Or stop, and bank the negative result.

**Artifact / proof:** the alignment plot + the two numbers, checked in.

---

## Phase 3 — Parity decision  *(GPU, ~1–4 days)* ← **SCOPE GATE**

**Status: not started.** It comes after a monotone Phase 2 result.

**Question:** do the timings have to be for *our* LoRA renders, or is a
base-model render acceptable as a proof?

- **Accept base-model scope** ⇒ done instrumenting; go to Phase 4. (Cheap.)
- **Require our renders** ⇒ the alignment must come from the runtime that
  produced them (`audio.cpp`), which means patching C++/CUDA to dump attention
  and rebuilding for the target GPU arch (~21 min cold build per the sibling's
  `docs/audiocpp_gpu_arch_builds.md`). This is the real cost and the real risk.

**Artifact / proof:** a decision, recorded here and in
[`docs/decisions/`](docs/decisions/README.md).

---

## Phase 4 — Trace → timestamps  *(CPU, ~½ day)*

**Status: Track B not started.** Track A already has an equivalent step.

**Steps**
1. Collapse the (possibly soft) frame→token path into per-token frame ranges.
2. Frames → seconds at **25 fps**.
3. Map tokenizer tokens back onto the user-facing lyric string (tiktoken
   offsets), then merge sub-word tokens into words/phrases.
4. Emit `WebVTT` + `SRT` + a small JSON.

**Artifact / proof:** a subtitle file that plays in sync.

> **Track A status (2026-12-15):** implemented end-to-end by
> `scripts/a1_align_run.py` — word JSON (with lyric-line indices), line-level
> VTT/SRT, player HTML, QA report. Track A uses the aligner's 20 ms CTC frames,
> not Track B's 25 fps semantic frames; the frame→seconds step is already in
> `a0_align.py`. Protocol: [docs/runbooks/A1-RUNBOOK.md](docs/runbooks/A1-RUNBOOK.md).

---

## Phase 5 — Browser player  *(CPU, ~½ day; parallelisable)*

**Status: done.** `scripts/a0_player.py` renders a self-contained page (inline
timings, relative audio path, line breaks) and is called by A1. The optional
score + karaoke viewer shipped on 2026-11-27; see
[`docs/reference/SCORE-PLAYER.md`](docs/reference/SCORE-PLAYER.md).

A single HTML page: audio element + lyrics with `<span>`s, a `timeupdate`
handler that toggles a highlight class. It is independent of alignment, which is
why it could be built and tested early.

---

## Phase 6 — Integration  *(optional, do not start without a decision)*

**Status: not started.**

An opt-in producer that consumes the sibling's outputs (`out/<run>/*.wav` +
`prompts/*_lyrics.txt`) and writes a sidecar next to them. It must **read only**,
and must not alter `run_one.sh` / `generate.py`.

---

## Effort summary

| Path | Effort | Certainty |
|---|---|---|
| A — forced alignment (Track A) | **done** (A0 + B2 + A1; 167-track corpus); ~2–4 days spent | **works at word level**; accuracy ceiling unmeasured |
| B — native, base-model demo | ~3–5 days | medium; **not started** |
| B — native, our-LoRA faithful | ~1–2 weeks | low (C++/CUDA risk); **not started** |
| Player only | **done** (~½ day) | high |

**Verdict:** Track A is the shipping path. It answers the original question
(word-level karaoke timings on our renders) with a CPU-only pipeline, and the
matched corpus is closed. Track B is an optional fidelity experiment, not the
only route: its P0–P2 slice is still the cheap, high-information part and has
dual value (it reveals *where* the pronunciation knowledge is applied). Phases
3+ are where it becomes a project.

## Track A — post-hoc alignment (validated, shipping)

A0 asked: one rendered WAV → separate vocals → a *forced* aligner (MFA /
Charsiu / aeneas — **not** WhisperX) with the known diacritized lyrics →
inspect. It passed, and B2 then ran the same method over **8 real YuE2
renders** with 6 candidate models. Detail, risks and dual value:
[docs/reference/ROUTE-A.md](docs/reference/ROUTE-A.md).

A0 runs on CPU (separation + alignment, slower) — so it does not contend with a
training run, unlike every GPU phase of Track B. Protocol:
[docs/runbooks/A0-RUNBOOK.md](docs/runbooks/A0-RUNBOOK.md).

**Results**

- **A0a (2026-10-15): PASS on the objective screen** — 120/120 words, monotone,
  coverage 1.0, no words in the 21 s silent intro (Suno proxy). Full numbers:
  [results/A0-FINDINGS.md](results/A0-FINDINGS.md).
- **B2 (2026-10-15): the A0b gate, at scale** — 6 CTC models × 8 real YuE2
  renders. MMS-1b put words in the silent intro 8/8; the Egyptian model
  collapsed to one word/song; the phoneme model inverted energy tracking. Three
  survivors agreed to ~0.02 s. Decision:
  [results/BENCH-FINDINGS.md](results/BENCH-FINDINGS.md).
- **A1 (2026-10-21): batch pipeline** — `scripts/a1_align_run.py` consumes a run
  directory and emits word JSON + line-level VTT/SRT + player + QA report. It
  ran on a real 4-song YuE2 run: 4/4 songs, 570 words, 0 silent-intro
  violations (`results/a1/yue2-real/`). Protocol:
  [docs/runbooks/A1-RUNBOOK.md](docs/runbooks/A1-RUNBOOK.md).
- **Corpus (2026-10-29): complete** — 167/167 matched in-scope tracks have SRT
  + VTT + words JSON; 506 objects under `SRT/v1/` across five runs, verified
  against GCS. Catalog: [results/corpus/CORPUS.md](results/corpus/CORPUS.md).
- **Repeat gate (2026-11-18):** `scripts/a1_repeats.py` flags a line the singer
  repeats more often than the sheet lists it, instead of letting the aligner
  stretch neighbouring words silently.

**Remaining Track A work:** gold anchors if the model choice needs to be
settled by accuracy rather than cost, and a listen-through of the weakest real
song (song 4, on/off 1.73, coverage 0.912). A2 (a singing-trained acoustic
model) remains optional.

For choosing the acoustic model itself:
[docs/plans/BENCH-PLAN.md](docs/plans/BENCH-PLAN.md) (metric design, shortlist,
Colab procedure, decision rule).

## Risk register

| Risk | Where | Mitigation |
|---|---|---|
| Harakat not preserved by the tokenizer | P0 | Gate; reframes the question, doesn't block the plan |
| Vocal separation too poor to align | A0 | Gate; if the stem is mush, Route A is dead — pivot to Track B |
| No singing-trained Arabic acoustic model | A0–A2 | Accept coarse timing; A2 = train a domain model from our own audio+text pairs |
| Reference won't load our converted LoRA | P1/P3 | Deferred; base-model scope, or C++ patch |
| Attention is diffuse, not monotone | P2 | Kill gate → probe (2b) or stop |
| C++/CUDA patch + arch build cost | P3 | Scope decision; only if faithful timings are required |
| The two runtimes don't reproduce each other | P3 | Accepted limitation, documented |
| A repeated line is absorbed silently | A1 | `scripts/a1_repeats.py` flags it; the many-to-one fix is still a design ([A1-EXPANDER](docs/plans/A1-EXPANDER.md)) |
| Grabbing the GPU while training runs | any GPU phase | `nvidia-smi` first; own session |
