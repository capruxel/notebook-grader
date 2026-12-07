# Notebook Grader

Local viewer and CLI for saved Jupyter notebook outputs and weekly grades, for any course using the
[course data layout](homework/README.md). Runtime uses only the Python standard library; notebooks are
displayed, never executed.

![Notebook Grader 批改工作台：補交標記與上限警告、跨週指定的檔案、待分派清單與 notebook 預覽（示範資料）](docs/assets/notebook-grader.png)

## Run

Install [uv](https://docs.astral.sh/uv/), then from the course root:

```bash
uv run --project /path/to/notebook-grader nbgrader              # serve UI at http://127.0.0.1:8000
uv run --project /path/to/notebook-grader nbgrader serve --port 8001 --no-browser
```

`--course-root DIR` (default: current directory) and `--roster PATH` (overrides `nbgrader.toml`) work
before or after any subcommand. Course settings (roster file and columns, reference suffix, late cap and
marks) live in an optional `nbgrader.toml`; see [course data layout](homework/README.md).

## Review in the browser

Choose a week at the top, then a student on the right. The grading strip stays pinned while you scroll
the notebook: student, status tags, score, note, the file being graded and its actions.

- **補交 ≤ N** marks a late submission; a score above the cap is saved with a red warning.
- When a file came from another week, the strip says where it was uploaded and which week the grade counts for.
- The file list's **顯示** picker switches between the current week, other weeks, all weeks, and
  **待分派（找補交）**: notebooks no week uses yet (late work the tool could place itself is already in its week,
  tagged **自動判定** with the evidence), with student hints, filename week marks and the most
  similar reference weeks. Open one, check **指定給** (preselected when there is a single candidate) and
  choose **設為本週作業**.
- **比對作業說明** compares code with the grading week's reference notebook.

Keys: `j`/`k` cells, `gg`/`G` first/last, `n`/`p` student, `i` edit score and note (or click a field),
`Tab` switch field, `Esc` stop editing, `Enter` or `Ctrl+S` save, `d` diff, `Ctrl+d`/`Ctrl+u` scroll.

## CLI (for scripts and agents)

```bash
nbgrader weeks | week <week> | inbox | summary [--csv]
nbgrader show <path> | diff <week> <path>
nbgrader assign <week> <student_id> <path> | unassign <week> <student_id>
nbgrader grade <week> <student_id> <score> [--note TEXT]
```

Data commands print JSON. See [AGENTS.md](AGENTS.md) for the workflow, invariants and code map.

## Check

```bash
uv run --locked python -m unittest discover -s tests -v
```

Keep student rosters, notebooks, and grades in the course repository or another appropriately protected
data location, not in this repository.
