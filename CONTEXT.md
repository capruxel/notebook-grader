# Notebook grading

This context covers reviewing saved weekly homework notebooks against a course roster and recording student grades.

## Language

**週次 (grading week)**:
A directory `homework/<week>/` and its records in `submission/<week>/`. Week names sort chronologically in natural order (numbers compare numerically: week9 < week10).

**作業說明 (reference notebook)**:
The single notebook in a week whose name ends with the configured reference suffix (default `_title.ipynb`); used for code comparison and week suggestions, never as a submission.

**學生作業 (submission)**:
A notebook under a homework week that may belong to a roster student; its contents are reviewed without executing it.

**候選線索 (candidate hint)**:
A name or roster ID suggesting which student a file might belong to, without necessarily establishing an assignment.

**自動指派 (automatic assignment)**:
A student–notebook association made when exactly one roster ID appears in the file's path within its week, no other student's ID appears in its contents, no other student's name appears in its path, and the path has no late mark.

**人工指定 (manual selection)**:
An explicit student–file choice for one grading week, stored in `selections.json`. The file may come from any week's directory and overrides automatic assignment.

**待人工確認 (manual review)**:
A student or file without a single safely reviewable student–notebook pairing, including contradictory IDs or multiple notebooks for one student. The files remain available for inspection.

**補交 (late submission)**:
Work for an earlier week: the file a grading week uses was uploaded to a later week (manual selection), or is byte-identical to the same student's file in a later week (a copy made by an older workflow). A late mark such as 補交 only blocks automatic assignment; a file uploaded in its own week is on time. Derived, never stored. Scores above the configured late cap produce a warning only.

**待分派 (inbox)**:
Notebooks not used by any week: neither manually selected nor the unique automatic assignment of their own week. Where late submissions are found.
