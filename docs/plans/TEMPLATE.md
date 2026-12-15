# <idea> — plan (YYYY-MM-DD)

Status: **template** · last reviewed YYYY-MM-DD

Replace every `<...>` and `YYYY-MM-DD` when you copy this. Delete the sections
that do not apply; a short plan is better than a filled one.

One sentence: what this would make possible.

## Why now

What changed, or what is cheap to test today. If the answer is "nothing", say
so and stop.

## Non-goals

What this plan will not touch. Name the files, paths or systems that stay out
of scope.

## The cheapest check

The smallest test that would prove the idea dead or alive. Say what it needs
(CPU, GPU, a file, a service) and roughly how long it takes.

If the cheap check cannot run on the current box, say that here. A plan that
needs a GPU should not pretend otherwise.

## Steps

1. ...
2. ...

## Evidence

What gets committed when the work is done: a note, a table, a small JSON, a
player. Audio, weights and run directories stay in `work/`, GCS or the model
cache.

## Stop rule

When to stop and bank the result. A negative result is a result.

## Housekeeping

- Branch: `feat/<short-name>` or `chore/<short-name>`
- Baseline tag: `<tag>` on `main`
- Checkpoint tags: one per workstream, named `<workstream>-done`
- Release tag: `vX.Y.Z` after merge
- `PROGRESS.md` is updated in every commit; push after every commit.
