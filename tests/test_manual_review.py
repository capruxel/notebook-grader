import json
import unittest

from helpers import CourseCase

from notebook_grader import records, review


class ManualReviewTest(CourseCase):
    def test_late_unknown_notebook_does_not_route_by_filename_week(self):
        late = self.notebook("w2", "w1_甲同學.ipynb", "甲同學")
        self.assertIn(late, self.files("w1"))
        student = self.students("w1")["D1234567"]
        self.assertEqual((student["status"], student["score"], student["path"]), ("unresolved", "0", None))
        self.assertIsNone(self.files("w1")[late]["assigned_id"])

    def test_cross_week_selection_persists_and_keeps_target_score(self):
        late = self.notebook("w2", "late.ipynb")
        records.save_grade(self.course, "w1", "D1234567", "83")
        records.save_grade(self.course, "w2", "D1234567", "61")
        review.assign(self.course, "w1", "D1234567", late)
        self.assertEqual(records.load_selections(self.course, "w1")["D1234567"], late)
        selected = self.students("w1")["D1234567"]
        self.assertEqual((selected["path"], selected["status"], selected["score"]), (late, "manual", "83"))
        self.assertEqual(self.students("w2")["D1234567"]["score"], "61")
        self.assertEqual(self.files("w1")[late]["source_week"], "w2")
        review.assign(self.course, "w1", "D1234567", "")
        self.assertNotIn("D1234567", records.load_selections(self.course, "w1"))
        self.assertEqual(self.students("w1")["D1234567"]["score"], "83")

    def test_manual_owner_displaces_automatic_owner(self):
        path = self.notebook("w1", "D1234567.ipynb")
        review.assign(self.course, "w1", "D2345678", path)
        students = self.students("w1")
        self.assertEqual(students["D2345678"]["path"], path)
        self.assertIsNone(students["D1234567"]["path"])
        self.assertEqual(self.files("w1")[path]["assigned_id"], "D2345678")
        with self.assertRaises(ValueError):
            review.assign(self.course, "w1", "D1234567", path)
        self.assertEqual(records.load_selections(self.course, "w1"), {"D2345678": path})

    def test_invalid_and_missing_selection_can_be_canceled_without_losing_score(self):
        path = self.notebook("w1", "broken.ipynb", raw="{bad json")
        records.save_grade(self.course, "w1", "D1234567", "82")
        review.assign(self.course, "w1", "D1234567", path)
        student = self.students("w1")["D1234567"]
        self.assertEqual((student["status"], student["selection"], student["score"]), ("invalid", path, "82"))
        (self.root / path).unlink()
        student = self.students("w1")["D1234567"]
        self.assertEqual((student["status"], student["selection"], student["path"]), ("missing", path, None))
        review.assign(self.course, "w1", "D1234567", "")
        student = self.students("w1")["D1234567"]
        self.assertIsNone(student["selection"])
        self.assertEqual(student["score"], "82")

    def test_selection_rejects_non_homework_and_references(self):
        reference = self.notebook("w2", "w2_title.ipynb")
        outside = self.root / "docs/other.ipynb"
        outside.write_text("{}", encoding="utf-8")
        for path in (reference, "docs/other.ipynb", "../elsewhere.ipynb", "homework/w1/missing.ipynb", "homework"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                review.assign(self.course, "w1", "D1234567", path)
        self.assertEqual(records.load_selections(self.course, "w1"), {})

    def test_grade_preserves_other_rows_and_blank_values(self):
        scores = self.root / "submission/w1/scores.csv"
        scores.parent.mkdir(parents=True)
        scores.write_text("姓名,學號,成績\n甲同學,D1234567,100\n乙同學,D2345678,\n", encoding="utf-8")
        review.grade(self.course, "w1", "D9999999", "50", "遲")
        rows = scores.read_text(encoding="utf-8").splitlines()
        self.assertEqual(rows, ["姓名,學號,成績,備註", "甲同學,D1234567,100,", "乙同學,D2345678,,", "丙同學,D9999999,50,遲"])

    def test_grade_without_note_keeps_existing_note(self):
        review.grade(self.course, "w1", "D1234567", "60", "缺輸出")
        self.assertEqual(review.grade(self.course, "w1", "D1234567", "65")["note"], "缺輸出")
        self.assertEqual(review.grade(self.course, "w1", "D1234567", "65", "")["note"], "")

    def test_rejects_unknown_week_student_and_bad_score(self):
        for args in (("nope", "D1234567", "1"), ("w1", "D0000000", "1"), ("w1", "D1234567", "101"), ("w1", "D1234567", "abc")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                review.grade(self.course, *args)


if __name__ == "__main__":
    unittest.main()
