import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from notebook_grader import app


class ManualReviewTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="D9999999-course-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name).resolve()
        roster = self.root / "docs/26_pattern-recognition_students-list.csv"
        roster.parent.mkdir()
        roster.write_text("姓名,學號\n甲同學,D1234567\n乙同學,D2345678\n", encoding="utf-8")
        for week in ("w1", "w2"):
            (self.root / "homework" / week).mkdir(parents=True)
        self.patches = (
            patch.object(app, "ROOT", self.root),
            patch.object(app, "HOMEWORK", self.root / "homework"),
        )
        for context in self.patches:
            context.start()
            self.addCleanup(context.stop)

    def file(self, week, name, contents=""):
        path = self.root / "homework" / week / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"cells": [{"cell_type": "code", "source": contents}]}), encoding="utf-8")
        return str(path.relative_to(self.root))

    def students(self, week):
        return {row["student_id"]: row for row in app.week_data(week)["students"]}

    def files(self, week):
        return {row["path"]: row for row in app.week_data(week)["files"]}

    def test_candidate_attachment_is_not_assignment(self):
        attachment = self.root / "homework/w1/甲同學.zip"
        attachment.write_bytes(b"not an archive to extract")
        path = str(attachment.relative_to(self.root))
        student = self.students("w1")["D1234567"]
        self.assertIn(path, student["files"])
        self.assertEqual((student["status"], student["score"], student["path"]), ("unresolved", "0", None))
        self.assertIsNone(self.files("w1")[path]["assigned_id"])

    def test_late_unknown_notebook_does_not_route_by_filename_week(self):
        late = self.file("w2", "w1_甲同學.ipynb", "甲同學")
        self.assertIn(late, self.files("w1"))
        student = self.students("w1")["D1234567"]
        self.assertEqual((student["status"], student["score"], student["path"]), ("unresolved", "0", None))
        self.assertIsNone(self.files("w1")[late]["assigned_id"])

    def test_cross_week_selection_persists_and_keeps_target_score(self):
        late = self.file("w2", "late.ipynb")
        app.save_grade("w1", "D1234567", "83")
        app.save_grade("w2", "D1234567", "61")
        app.save_selection("w1", "D1234567", late)
        self.assertEqual(app.load_selections("w1")["D1234567"], late)
        selected = self.students("w1")["D1234567"]
        self.assertEqual((selected["path"], selected["status"], selected["score"]), (late, "manual", "83"))
        self.assertEqual(self.students("w2")["D1234567"]["score"], "61")
        self.assertEqual(self.files("w1")[late]["source_week"], "w2")
        self.assertTrue((self.root / "submission/w1/selections.json").is_file())
        app.save_selection("w1", "D1234567", "")
        self.assertNotIn("D1234567", app.load_selections("w1"))
        self.assertEqual(self.students("w1")["D1234567"]["score"], "83")

    def test_manual_owner_displaces_automatic_owner(self):
        path = self.file("w1", "D1234567.ipynb")
        app.save_selection("w1", "D2345678", path)
        students = self.students("w1")
        self.assertEqual(students["D2345678"]["path"], path)
        self.assertIsNone(students["D1234567"]["path"])
        self.assertEqual(self.files("w1")[path]["assigned_id"], "D2345678")
        with self.assertRaises(ValueError):
            app.save_selection("w1", "D1234567", path)
        self.assertEqual(app.load_selections("w1"), {"D2345678": path})

    def test_invalid_and_missing_selection_can_be_canceled_without_losing_score(self):
        path = self.file("w1", "broken.ipynb")
        (self.root / path).write_text("{bad json", encoding="utf-8")
        app.save_grade("w1", "D1234567", "82")
        app.save_selection("w1", "D1234567", path)
        student = self.students("w1")["D1234567"]
        self.assertEqual((student["status"], student["selection"], student["score"]), ("invalid", path, "82"))
        (self.root / path).unlink()
        student = self.students("w1")["D1234567"]
        self.assertEqual((student["status"], student["selection"], student["path"]), ("missing", path, None))
        app.save_selection("w1", "D1234567", "")
        student = self.students("w1")["D1234567"]
        self.assertIsNone(student["selection"])
        self.assertEqual(student["score"], "82")

    def test_selection_rejects_non_homework_and_references(self):
        reference = self.file("w2", "w2_title.ipynb")
        outside = self.root / "docs/other.ipynb"
        outside.write_text("{}", encoding="utf-8")
        for path in (reference, str(outside.relative_to(self.root)), "../elsewhere.ipynb", "homework/w1/missing.ipynb"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                app.save_selection("w1", "D1234567", path)
        self.assertEqual(app.load_selections("w1"), {})


if __name__ == "__main__":
    unittest.main()
