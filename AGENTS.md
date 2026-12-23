# Agent guide: notebook-grader

Local, standard-library-only tool for reviewing saved Jupyter homework and recording weekly grades for
any course that follows the layout in `README.md`. Domain terms: `CONTEXT.md`.

## Hard rules

- **Never execute student notebooks.** Read stored sources and outputs only (`nbgrader show`).
- Course data (rosters, notebooks, grades) lives in the course root, never in this repository.
- `scores.csv` and `selections.json` formats are shared with course repositories: keep them backward
  compatible. Saving one grade must preserve everything else in the file: other rows (blank and
  off-roster ones too), extra columns and row order. Wrap every read-modify-write in `records.course_lock`.
- The student always comes from a unique roster ID in the path (or a manual selection); names and IDs found
  only in contents are hints. The *week* may be decided by 自動判定 (`placement.py`), but only for files marked
  補交 or competing with another upload, and never by moving a student's single unmarked upload or displacing
  a plain match. When evidence conflicts or is close, leave the file for a person.
- Late cap only warns; it never blocks or rewrites a score.

## Using the tool as an agent

Run from the course root (or pass `--course-root`). Data commands print JSON; errors go to stderr as
`{"error": ...}` with exit code 1.

```bash
nbgrader weeks                                   # newest first
nbgrader week <week> [--student ID] [--files]    # status, path, score, late flags per student
nbgrader inbox                                   # unclaimed notebooks + suggested weeks (find late work)
nbgrader show <path>                             # notebook as plain text (no images, no execution)
nbgrader diff <week> <path>                      # code diff against the week's reference notebook
nbgrader assign <week> <student_id> <path>       # manual selection; path may come from another week
nbgrader unassign <week> <student_id>
nbgrader grade <week> <student_id> <score> [--note TEXT]   # --note omitted keeps the existing note
nbgrader summary [--csv]                         # student × week; `*` marks late scores in CSV
```

Quick-start skill for agents: `.claude/skills/notebook-grader/SKILL.md` (keep it in step with this section).

Clear late work is already placed by 自動判定 (`status: "inferred"`, with `evidence`); check it with `week`.
For the rest: `inbox` → `show` the file → `assign` it to the original week →
`grade` (warning on stderr if above the cap). Re-read with `week --student` to confirm the write.

## Code map (`src/notebook_grader/`)

| Module | Responsibility |
|---|---|
| `config.py` | `nbgrader.toml` → `Settings` (roster path/columns, reference suffix, late cap/marks) |
| `course.py` | `Course`: course root, weeks (natural name order = time order), roster, safe homework paths |
| `records.py` | Read/write `scores.csv` and `selections.json` (atomic writes under a course-wide lock) |
| `notebooks.py` | Parse notebooks (cached by mtime/size), text rendering, code diff, similarity |
| `matching.py` | `Matcher`: roster-derived ID/name evidence, late marks, filename week marks |
| `placement.py` | 自動判定: pick one week from date/chapter/ordinal marks and reference similarity, or none |
| `review.py` | Operations used by UI and CLI: `week_data`, `grade`, `assign`, `inbox`, `summary`; late rules |
| `server.py` | HTTP JSON API + static files |
| `cli.py` | Argument parsing; thin wrappers over `review` |
| `static/` | UI (`index.html`, `app.js`, `style.css`); no build step |

Add behavior in `review.py` (or lower), then expose it in both `cli.py` and `server.py`. Keep the UI small:
the user prefers few controls over many panels.

UI conventions (`static/`): navy ink on cool paper; red (`--red`) only for the score (and editing it), late
tags, warnings and errors; amber (`--pending`) for items that still need a decision; one pinned grading strip (`#desk`) holds everything about the current student and file; show each
status as its own tag rather than joining strings; no web fonts or build step. Every keyboard shortcut is
handled in the single `keydown` listener at the end of `app.js`. Check UI changes in a browser against a
demo course with placeholder students, never with real course data.

## Checks

```bash
uv run --locked python -m unittest discover -s tests -v
node --check src/notebook_grader/static/app.js   # if Node is available
```

Tests build temporary course roots via `tests/helpers.py`; add scenarios there rather than using real data.
`tests/test_late.py` encodes the late-submission cases seen in real exports.

## Agent skills

- Issue tracker: GitHub Issues, see `docs/agents/issue-tracker.md`; triage labels: `docs/agents/triage-labels.md`.
- Domain docs: single-context layout, see `docs/agents/domain.md`.
