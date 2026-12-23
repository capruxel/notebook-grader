---
name: notebook-grader
description: Use the ngrad CLI to review and grade weekly Jupyter homework in a course root (student status per week, late submissions 補交, inbox 待分派, scores). Use when asked to grade, check, assign or summarize homework with notebook-grader, or to find where a student's late work went.
---

# notebook-grader

Run every command from the course root (the directory with `homework/` and usually `ngrad.toml`); prefix with
`uv run` when the course installs the tool as a dependency. Data commands print JSON; errors print `{"error": …}` to stderr and exit 1.

## Rules

- Never execute student notebooks; read them with `ngrad show`.
- Student names and IDs are personal data: keep them out of anything published or sent elsewhere.
- Only write grades or selections the user asked for, and keep existing notes (`grade` without `--note` keeps them).
- After any write, re-read with `ngrad week <week> --student <id>` and report what changed.

## Grade one week

```bash
ngrad weeks                                  # newest first
ngrad week <week>                            # every student: status, path, score, late flags
ngrad show <path>                            # the notebook as text
ngrad diff <week> <path>                     # code compared with the week's reference notebook
ngrad grade <week> <id> <score> [--note TEXT]
```

Status: `ready` (plain match) · `inferred` (自動判定, see `evidence`) · `manual` (人工指定) are gradable;
`multiple`, `conflict`, `unresolved`, `invalid`, `missing` need a person or an `assign`.

## Late work (補交)

1. Clear late work is already placed: look for `status: "inferred"` with `late: true` in `ngrad week`.
   Check its `evidence` and content before grading.
2. The rest is in `ngrad inbox` with week marks and similarity suggestions. `show` the file, then
   `ngrad assign <original week> <id> <path>` once the week is clear; otherwise ask the user.
3. Late scores above the cap (`late_cap` from `ngrad.toml`) only warn on stderr; tell the user, do not change the score.

`ngrad summary --csv` gives student × week, with `*` on late scores.

More, in the notebook-grader repository: `AGENTS.md` (rules, code map), `CONTEXT.md` (terms),
`homework/README.md` (course layout, matching and late rules).
