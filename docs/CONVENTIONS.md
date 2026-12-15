# Documentation conventions

Status: **active** · last reviewed 2026-12-15

These rules keep the documentation from turning into a pile of near-duplicates.
They apply to every `.md` file in the repository, including the root files.

## 1. Put a document where its job is

| Folder | Use it for | Changes? |
|---|---|---|
| `docs/reference/` | explanations and contracts that are still true | yes, when the fact changes |
| `docs/runbooks/` | step-by-step procedures someone runs now | yes, when the procedure changes |
| `docs/plans/` | active or proposed work, with gates and scope | yes, while the work is live |
| `docs/decisions/` | one settled choice per numbered record | no; supersede it instead |
| `docs/archive/` | dated snapshots kept for the record | **no** |
| `prototypes/` | one small check per folder, with its own README | yes, while the question is open |
| `results/` | dated evidence that supports a claim | no; add a new dated result |
| root | orientation (`README`), roadmap (`PLAN`), live state (`PROGRESS`) and legal files | yes |

Do not keep two current copies of the same document. Move the old one to the
archive and leave one pointer, or replace the text in place.

## 2. Give every current document a status line

Put it directly under the title:

```markdown
Status: **active** · last reviewed 2026-12-15
```

Use one of these words:

| Status | Meaning |
|---|---|
| **active** | current, and expected to change |
| **complete** | the work it describes is finished; kept as the record |
| **proposed** | not started or not approved |
| **accepted** | a decision or contract that is in force |
| **template** | a form to copy, not a live document |
| **superseded** | replaced; the status line names the replacement |

Archived documents get a freeze banner instead (see §5). A date is required.
"Last reviewed" means a human read the prose, not that the file was touched.

## 3. Link so the link checker can follow it

- Use relative links: `[A1 runbook](runbooks/A1-RUNBOOK.md)`.
- Link to a heading with the anchor: `runbooks/A1-RUNBOOK.md#input-the-minimum-shape`.
- In prose or code comments, write repo-relative paths from the root:
  `docs/runbooks/A1-RUNBOOK.md`.
- Do not link to a file that does not exist yet. Add the link in the same
  commit that adds the file.
- Run `python3 scripts/check_docs.py` before a push. It checks local links,
  status lines and the files named in `THIRD_PARTY_NOTICES.md`.

## 4. Lifecycle

```
proposal (plans/) → cheap check (prototypes/)
                  → active work (runbooks/ + plans/)
                  → result (results/ or a report)
                  → decision (decisions/) if a choice is settled
                  → archive (archive/YYYY-MM/) when the snapshot is no longer current
```

A prototype is a trial, not a product. If it answers the question, the recipe
can stay in `prototypes/` and the proof goes to `results/`; if it becomes real
work, it graduates to `scripts/` and gets a runbook.

- A plan that finishes becomes a runbook, a result, a decision, or an archived
  plan. It does not stay in `plans/` pretending to be active.
- A runbook that is only kept for history moves to `archive/`.
- A result is never rewritten to match a later opinion. Add a new dated result.

## 5. Archive rules

- Move the file with `git mv`; do not delete the history.
- Add this banner at the top, under the title:

  ```markdown
  > **Archived 2026-12-15.** Frozen snapshot of 2026-10-28. Do not update.
  > Superseded by [PROGRESS.md](../PROGRESS.md).
  ```

- Add a row to `docs/archive/README.md` with the date, reason and replacement.
- Internal links may be repaired so the file still reads, but the prose and
  numbers are not updated.

## 6. Decision records

- One file per choice: `docs/decisions/NNNN-short-name.md`.
- Keep it short: **Status**, **Date**, **Context**, **Decision**,
  **Consequences**, **Evidence**.
- A later choice does not edit the old record. It gets a new number and the old
  record's status becomes **superseded by NNNN**.
- Add the record to `docs/decisions/README.md`.

## 7. Results and generated output

- `results/` is for small, cited proof: a findings note, a table, a plot, a
  player or a words JSON that a document points at.
- Audio, model weights, tokenizer files, stems and bulk run directories are
  never committed. They live in `work/` (ignored), GCS, or the HF cache.
- Generated HTML/JSON is committed only when it is the evidence a report cites.
  Say so in `results/README.md`.
- Do not commit a run directory just because it exists.

## 8. Before every push

Read the documents you changed, top to bottom, for three things:

- **rot** — old text left beside the new text;
- **contradiction** — two sentences that cannot both be true;
- **confusion** — a sentence the owner would have to ask about.

Fix what you find. Replace the old text; never add a second version. A clean
diff is not proof.

Then:

1. update the status date if the facts changed;
2. update `docs/README.md` if a document was added, moved or archived;
3. update `PROGRESS.md` with the last item, the next item and the test result;
4. run `python3 -m unittest discover -s tests`.

`make check` runs the docs check and the tests together. It needs only Python 3,
so it works on a small box with no venv and no models.

## 9. Commit shape

- One commit per work item. Push after every commit.
- `PROGRESS.md` goes in the same commit.
- A docs-only change still runs the tests, because the docs check is a test.
- Never rewrite a pushed commit. Fix it with a new commit.
