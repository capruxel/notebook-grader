# Notebook Grader

Local viewer for saved Jupyter notebook outputs and weekly grades. Runtime uses only the Python standard library; notebooks are displayed, never executed.

![Notebook Grader 批改工作台：學生名冊、分數輸入與 notebook 預覽](docs/assets/notebook-grader.png)

## Run

Install [uv](https://docs.astral.sh/uv/), then run from this repository:

```bash
uv run --locked nbgrader --course-root /path/to/course
```

The course directory must contain `homework/<week>/` (at least one week) and `docs/26_pattern-recognition_students-list.csv` with columns `姓名` and `學號`. For another roster filename, pass `--roster docs/other-roster.csv` (a path inside the course directory). The viewer opens at `http://127.0.0.1:8000`; open that address yourself if no browser opens automatically. Stop the server with Ctrl+C.

See [course data layout](homework/README.md) for a directory tree and CSV format.

## Review and grading

Choose a week, then select a student or expand the file list on the right. The file list includes notebooks and other files from every homework week; each retains its original source week. Notebooks can be previewed without execution. Other files, including archives, are listed as attachments but are not extracted or treated as notebooks. The roster order is retained; file names are sorted in the file list.

Automatic assignment requires exactly one roster ID (`D` followed by seven digits) in a notebook path **relative to its source week** and no *different* roster ID in its contents. Names and IDs found only in contents are hints, not assignments; another student's name does not invalidate an otherwise unique path ID. Multiple path IDs, a different roster ID in the contents, or multiple assigned notebooks for one student require manual review. Filename week labels are hints, not automatic routing to that grading week. A file ending in `_title.ipynb` is a reference, never a student submission or manual selection.

An automatically identified student starts with a blank score; a student with no uniquely reviewable notebook, or one that cannot be parsed, starts at `0`. Previously saved scores take precedence. Inspect candidate files and explicitly select the correct file for a student when needed, including a file from another homework week. Manual assignments for a grading week are saved in `submission/<week>/selections.json`; a file cannot be manually assigned to two students in that week, and a manual selection overrides an automatic owner. Canceling a selection removes that assignment without erasing the saved grade.

Enter a score from `0` to `100` (decimals accepted) and press **儲存**. Saving writes `submission/<week>/scores.csv` with `姓名,學號,成績,備註` rows for the entire roster; the default `0` is only displayed until a score is saved. Grades and selections belong to the chosen grading week even when the selected file comes from another week. To compare code with the reference, select a student with an assigned notebook and press **比對修改**. Comparison uses exactly one top-level `*_title.ipynb` in the chosen grading week's directory, not the selected file's source week; without it, or with several, comparison reports an error. Neither preview nor comparison executes notebook code.

## Check

```bash
uv run --locked nbgrader --course-root /path/to/course --self-test
uv run --locked python -m unittest discover -s tests -v
```

Keep student rosters, notebooks, and grades in the course repository or another appropriately protected data location, not in this repository.
