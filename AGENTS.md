# AGENTS.md

## How to talk to the owner

- Speak normal English. Short sentences. Everyday words.
- One idea at a time. Do not bundle questions.
- No corporate-speak, no committee language, no consultant jargon.
- If a term is needed, explain it in the same sentence. If a sentence needs a
  glossary, rewrite the sentence.
- The owner is not a musician. Say what the music does in plain ear terms
  ("the tune jumps up here"), not theory terms.
- If the owner asks for a plain version, match it and stay there.
- Keep answers short enough to read on a phone. Summarize anything longer.

The test: the owner should never have to ask what a sentence means.

## When you write a plan

- Every plan has a housekeeping section. This applies to docs-only plans too.
- It names the branch, the baseline tag, one checkpoint per workstream, and the
  release tag.
- Check push access once at the start. Never print a token or write it into a
  file, a commit message, `PROGRESS.md` or a remote URL.
- One commit per workstream item. Push after every commit. A step that is not
  pushed is not done.
- `PROGRESS.md` goes in the same commit: last item, next item, test result.
- Give the resume protocol: fetch, read the log and `PROGRESS.md`, run the
  tests, continue at `Next`. Do not redo finished items.
- No force-push, squash or rebase of a shared branch. Fix a wrong commit with a
  new commit.
- If a push fails, say so, keep committing, and write a `git bundle` after each
  step.
- Do not commit generated output.
- Do not ask between workstreams. Stop only for an open decision, a conflict
  with the plan, a push you cannot fix, or the release tag.
- If context runs low: finish the commit, run the tests, push, and write the
  next item into `PROGRESS.md`.

## Long-running jobs

- Run long jobs detached so they survive the OpenCode session closing:
  `setsid nohup <command> > <log> 2>&1 < /dev/null &` (plus `disown` where
  available). Write the process ID to `work/run/<name>.pid`. Write the final
  exit code to `work/run/<name>.exit` and print `EXIT=<code>` in the log.
- Do not run a full batch as a foreground tool call. Start it, return the
  process ID and log path, then check progress later.
- Use `python -u` so log lines show up as the job runs. When asked how a job is
  doing, check the process ID, log tail, exit file, and the durable
  checkpoint/manifest.
- Detaching protects against a closed session, not a dead or deleted VM. Save
  progress to durable storage after each item so a new VM can resume without
  redoing finished work.

## Before you push to GitHub

- You check the docs you changed in this session. Not every `.md` file, only
  the ones you worked on.
- Read them top to bottom for three things: **rot** (old text left beside the
  new text), **contradiction** (two sentences that cannot both be true) and
  **confusion** (a sentence the owner would have to ask about).
- Fix what you find before the push. Replace the old text; never add a second
  version.
- If a fix changes a settled decision, say so in the reply and add a row to the
  decision log.
- A clean diff is not proof. Read the prose.
