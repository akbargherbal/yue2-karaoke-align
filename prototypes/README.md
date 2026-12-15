# Prototypes

Status: **active** index · last reviewed 2026-12-15

A prototype is a small check with one narrow question. It is allowed to be
rough. It is not allowed to be a second copy of the pipeline.

Use this folder when you want to try an idea without touching `scripts/` or the
current docs. Use `work/` instead when the thing is truly throwaway.

## Rules

- One folder per idea: `prototypes/YYYY-MM-DD-short-name/`.
- Each folder has a `README.md` with **Question**, **Needs**, **Run**,
  **Result**, **Next**.
- Commit the code, a tiny input if it is text, and the small output. Never
  commit audio, weights, tokenizer files, stems or a run directory.
- A prototype that proves something cited elsewhere also leaves its proof in
  `results/`. The prototype folder holds the recipe; `results/` holds the
  evidence.
- Add a row to the index below when you add a folder.
- When the question is answered, write the result down. Keep the recipe only if
  someone would run it again; otherwise delete the folder. A result that another
  document cites also goes to `results/` as dated proof. Do not leave dead
  experiments in place.

## What not to put here

- A full alignment run. That is `docs/runbooks/A1-RUNBOOK.md`.
- A candidate model. That is `bench/`.
- A finished result. That is `results/`.
- A plan. That is `docs/plans/`.

## Index

Add a row when you add a folder.

| Folder | Question | Result |
|---|---|---|
