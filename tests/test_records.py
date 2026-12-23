import csv
import subprocess
import sys
import unittest

from helpers import CourseCase

from notebook_grader import records, review

# Each process repeatedly grades its own student in the same week.
WRITER = """
import sys
from notebook_grader import records, review
from notebook_grader.course import Course
course = Course.open(sys.argv[1])
for score in range(1, 31):
    review.grade(course, "w1", sys.argv[2], str(score))
    stored = records.load_grades(course, "w1")[sys.argv[2]]["score"]
    if stored != str(score):
        sys.exit(f"lost update: {stored!r} != {score}")
"""


class ScoreFileTest(CourseCase):
    def write_scores(self, text):
        path = self.root / "submission/w1/scores.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def rows(self):
        with (self.root / "submission/w1/scores.csv").open(encoding="utf-8", newline="") as file:
            return list(csv.reader(file))

    def test_grade_keeps_blank_and_off_roster_rows_extra_columns_and_order(self):
        self.write_scores(
            "姓名,學號,助教,成績,備註\n"
            "乙同學,D2345678,T1,,\n"
            ",,,,\n"
            "\n"
            "旁聽生,D8888888,T2,75,退選\n"
            "甲同學,D1234567,T1,80,舊備註\n"
            "小計,,,155,\n"
        )
        review.grade(self.course, "w1", "D1234567", "90")
        self.assertEqual(self.rows(), [
            ["姓名", "學號", "助教", "成績", "備註"],
            ["乙同學", "D2345678", "T1", "", ""],
            ["", "", "", "", ""],
            [],
            ["旁聽生", "D8888888", "T2", "75", "退選"],
            ["甲同學", "D1234567", "T1", "90", "舊備註"],
            ["小計", "", "", "155", ""],
            ["丙同學", "D9999999", "", "", ""],
        ])

    def test_new_file_lists_every_roster_student(self):
        review.grade(self.course, "w1", "D2345678", "70", "備註")
        self.assertEqual(self.rows(), [
            ["姓名", "學號", "成績", "備註"],
            ["甲同學", "D1234567", "", ""],
            ["乙同學", "D2345678", "70", "備註"],
            ["丙同學", "D9999999", "", ""],
        ])

    def test_grade_refuses_a_file_without_the_id_column(self):
        text = "name,成績\n甲同學,80\n"
        self.write_scores(text)
        with self.assertRaises(ValueError):
            review.grade(self.course, "w1", "D1234567", "90")
        self.assertEqual((self.root / "submission/w1/scores.csv").read_text(encoding="utf-8"), text)

    def test_parallel_processes_do_not_lose_grades(self):
        ids = ("D1234567", "D2345678", "D9999999")
        writers = [subprocess.Popen([sys.executable, "-c", WRITER, str(self.root), student]) for student in ids]
        self.assertEqual([writer.wait(timeout=60) for writer in writers], [0, 0, 0])
        grades = records.load_grades(self.course, "w1")
        self.assertEqual({student: grades[student]["score"] for student in ids}, dict.fromkeys(ids, "30"))


if __name__ == "__main__":
    unittest.main()
