import json
import tempfile
import unittest
from pathlib import Path

from notebook_grader.course import Course
from notebook_grader import review

CONFIG = """
roster = "docs/roster.csv"

[late]
cap = 70
"""


class CourseCase(unittest.TestCase):
    """A temporary course root. The prefix contains a roster-like ID to prove the root path is ignored."""

    roster_csv = "姓名,學號\n甲同學,D1234567\n乙同學,D2345678\n丙同學,D9999999\n"
    weeks = ("w1", "w2", "w3")
    config = CONFIG

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="D9999999-course-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        if self.config is not None:
            (self.root / "nbgrader.toml").write_text(self.config, encoding="utf-8")
        roster = self.root / "docs/roster.csv"
        roster.parent.mkdir()
        roster.write_text(self.roster_csv, encoding="utf-8")
        for week in self.weeks:
            (self.root / "homework" / week).mkdir(parents=True)

    @property
    def course(self):
        return Course.open(self.root)

    def notebook(self, week, name, source="print(1)", raw=None):
        path = self.root / "homework" / week / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if raw is not None:
            path.write_text(raw, encoding="utf-8")
        else:
            path.write_text(json.dumps({"cells": [{"cell_type": "code", "source": source}]}), encoding="utf-8")
        return str(path.relative_to(self.root))

    def students(self, week):
        return {row["student_id"]: row for row in review.week_data(self.course, week)["students"]}

    def files(self, week):
        return {row["path"]: row for row in review.week_data(self.course, week)["files"]}
