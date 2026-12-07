import unittest

from helpers import CourseCase

from notebook_grader import review
from notebook_grader.course import Course


class MatchingTest(CourseCase):
    def test_week_assignment_and_ambiguity(self):
        self.notebook("w1", "w1_title.ipynb", "D9999999")
        valid = self.notebook("w1", "D1234567_甲同學.ipynb", "乙同學")
        conflict = self.notebook("w1", "D2345678.ipynb", "D1234567")
        hint = self.notebook("w1", "untitled.ipynb", "D9999999 甲同學")
        multiple = self.notebook("w1", "D1234567_D2345678.ipynb")
        files, students = self.files("w1"), self.students("w1")
        self.assertEqual(files[valid]["assigned_id"], "D1234567")
        self.assertIn("D2345678", files[valid]["candidates"])
        self.assertEqual((files[conflict]["assigned_id"], files[conflict]["reason"]), (None, "conflict"))
        self.assertEqual((files[hint]["assigned_id"], files[hint]["reason"]), (None, "hint"))
        self.assertEqual(files[multiple]["reason"], "conflict")
        self.assertEqual(files["homework/w1/w1_title.ipynb"]["reason"], "reference")
        self.assertEqual((students["D1234567"]["status"], students["D1234567"]["score"]), ("ready", ""))
        self.assertEqual(students["D2345678"]["status"], "conflict")
        self.assertEqual((students["D9999999"]["status"], students["D9999999"]["score"]), ("unresolved", "0"))
        self.assertEqual(review.grade(self.course, "w1", "D2345678", "87")["score"], "87")
        self.assertEqual(self.students("w1")["D2345678"]["score"], "87")
        self.notebook("w1", "D1234567_copy.ipynb")
        changed = self.students("w1")["D1234567"]
        self.assertEqual((changed["status"], changed["path"], changed["score"]), ("multiple", None, "0"))

    def test_full_width_id_and_student_id_folder(self):
        path = self.notebook("w1", "甲同學_8000001_assignsubmission_file/Ｄ1234567.ipynb")
        nested = self.notebook("w1", "乙同學_8000002_assignsubmission_file/D2345678/D2345678/HW.ipynb")
        students = self.students("w1")
        self.assertEqual(students["D1234567"]["path"], path)
        self.assertEqual(students["D2345678"]["path"], nested)

    def test_export_folder_of_another_student_is_conflict(self):
        # 甲同學's export folder contained a file named with 乙同學's ID.
        path = self.notebook("w1", "乙同學_8000002_assignsubmission_file/D1234567.ipynb")
        file = self.files("w1")[path]
        self.assertEqual((file["assigned_id"], file["reason"]), (None, "conflict"))
        self.assertEqual(set(file["candidates"]), {"D1234567", "D2345678"})

    def test_hidden_and_macos_metadata_files_are_ignored(self):
        self.notebook("w1", "D1234567.ipynb")
        self.notebook("w1", "__MACOSX/._D1234567.ipynb", raw="\x00")
        self.notebook("w1", ".ipynb_checkpoints/D1234567-checkpoint.ipynb")
        self.assertEqual(self.students("w1")["D1234567"]["status"], "ready")
        self.assertEqual(len(self.files("w1")), 1)

    def test_attachment_is_candidate_not_assignment(self):
        attachment = self.root / "homework/w1/甲同學.zip"
        attachment.write_bytes(b"not extracted")
        student = self.students("w1")["D1234567"]
        self.assertIn("homework/w1/甲同學.zip", student["files"])
        self.assertEqual((student["status"], student["score"], student["path"]), ("unresolved", "0", None))


class GenericRosterTest(CourseCase):
    """Another course: different roster file, columns and ID format; no config for late cap."""

    roster_csv = "Name,ID\nAlice,s0012\nBob,B07902001\n"
    config = 'roster = "docs/roster.csv"\nreference_suffix = "_ref.ipynb"\n[roster_columns]\nname = "Name"\nid = "ID"\n'

    def test_any_id_format_and_columns(self):
        alice = self.notebook("w1", "S0012_hw1.ipynb")
        self.notebook("w1", "hw1_ref.ipynb")
        bob = self.notebook("w2", "b07902001-late.ipynb")
        students = self.students("w1")
        self.assertEqual(students["s0012"]["path"], alice)
        self.assertEqual(self.files("w1")["homework/w1/hw1_ref.ipynb"]["reason"], "reference")
        review.assign(self.course, "w1", "B07902001", bob)
        result = review.grade(self.course, "w1", "B07902001", "95")
        self.assertTrue(result["late"])
        self.assertEqual(result["warnings"], [])  # no cap configured
        header = (self.root / "submission/w1/scores.csv").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(header, "Name,ID,成績,備註")

    def test_missing_roster_column_is_reported(self):
        (self.root / "docs/roster.csv").write_text("姓名,學號\n甲,D1\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "名冊缺少欄位"):
            Course.open(self.root)


if __name__ == "__main__":
    unittest.main()
