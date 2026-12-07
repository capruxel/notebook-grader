"""Late submissions (補交), modeled on cases seen in real course exports."""

import json
import unittest

from helpers import CourseCase

from notebook_grader import review

FOLDER_A = "甲同學_8000001_assignsubmission_file"
FOLDER_B = "乙同學_8000002_assignsubmission_file"


def code(*lines):
    return "\n".join(lines)


class LateSubmissionTest(CourseCase):
    def test_marked_late_folder_does_not_block_current_week(self):
        # 11-24 export: D7654321/ holds this week's work, D7654321_補交/ holds CH1/CH2 for earlier weeks.
        current = self.notebook("w3", f"{FOLDER_A}/D1234567/CH3_D1234567.ipynb")
        late = self.notebook("w3", f"{FOLDER_A}/D1234567_補交/完成/CH_1_D1234567.ipynb")
        self.assertEqual(self.students("w3")["D1234567"]["path"], current)
        self.assertEqual(self.files("w3")[late]["reason"], "late")
        review.assign(self.course, "w1", "D1234567", late)
        student = self.students("w1")["D1234567"]
        self.assertEqual((student["status"], student["late"], student["late_reason"]), ("manual", True, "later_week"))

    def test_unmarked_late_files_stop_blocking_once_assigned(self):
        # 11-24 export: CH4 + CH2 resubmissions next to this week's CH5, none marked 補交.
        ch1 = self.notebook("w3", f"{FOLDER_B}/D2345678/D2345678_CH_1.ipynb")
        ch2 = self.notebook("w3", f"{FOLDER_B}/D2345678/D2345678_CH_2.ipynb")
        ch3 = self.notebook("w3", f"{FOLDER_B}/D2345678/D2345678_CH_3.ipynb")
        self.assertEqual(self.students("w3")["D2345678"]["status"], "multiple")
        review.assign(self.course, "w1", "D2345678", ch1)
        review.assign(self.course, "w2", "D2345678", ch2)
        student = self.students("w3")["D2345678"]
        self.assertEqual((student["status"], student["path"], student["late"]), ("ready", ch3, False))
        self.assertNotIn(ch1, student["files"])
        self.assertEqual(self.files("w3")[ch1]["reason"], "elsewhere")
        self.assertEqual(self.files("w3")[ch1]["selected_in"], ["w1"])

    def test_late_score_over_cap_warns_but_saves(self):
        late = self.notebook("w2", "D1234567_第一週.ipynb")
        review.assign(self.course, "w1", "D1234567", late)
        result = review.grade(self.course, "w1", "D1234567", "85", "補交")
        self.assertEqual((result["score"], result["late"]), ("85", True))
        self.assertEqual(result["warnings"], ["補交作業最高 70 分，目前為 85"])
        self.assertEqual(self.students("w1")["D1234567"]["warnings"], result["warnings"])
        self.assertEqual(review.grade(self.course, "w1", "D1234567", "70")["warnings"], [])

    def test_on_time_work_is_not_capped(self):
        self.notebook("w1", "D1234567.ipynb")
        result = review.grade(self.course, "w1", "D1234567", "95")
        self.assertEqual((result["late"], result["warnings"]), (False, []))
        own = self.notebook("w1", "甲同學_8000001_assignsubmission_file/HW.ipynb")
        review.assign(self.course, "w1", "D2345678", own)  # manual pick inside the same week stays on time
        self.assertFalse(self.students("w1")["D2345678"]["late"])

    def test_legacy_copies_back_in_original_week_are_late(self):
        # Older workflow copied late files back into the original week's folder.
        source = self.notebook("w2", f"{FOLDER_A}/D1234567_W1.ipynb", "x = 1")
        copy = self.root / "homework/w1" / FOLDER_A / "D1234567_W1.ipynb"
        copy.parent.mkdir(parents=True)
        copy.write_bytes((self.root / source).read_bytes())
        student = self.students("w1")["D1234567"]  # auto-matched: the copy is the only w1 notebook
        self.assertEqual((student["status"], student["late_reason"]), ("ready", "copy"))
        result = review.grade(self.course, "w1", "D1234567", "90")
        self.assertEqual(len(result["warnings"]), 1)
        review.assign(self.course, "w1", "D1234567", str(copy.relative_to(self.root)))
        self.assertEqual(self.students("w1")["D1234567"]["late_reason"], "copy")

    def test_identical_work_of_another_student_is_not_a_copy(self):
        # Two students handing in the same untouched notebook must not make the earlier one late.
        self.notebook("w2", f"{FOLDER_B}/D2345678.ipynb", "x = 1")
        self.notebook("w1", f"{FOLDER_A}/D1234567.ipynb", "x = 1")
        student = self.students("w1")["D1234567"]
        self.assertEqual((student["late"], student["late_reason"]), (False, None))

    def test_late_mark_in_own_week_is_on_time(self):
        # Late work is always for an earlier week; a 補交 label on this week's upload changes nothing.
        marked = self.notebook("w1", f"{FOLDER_B}/D2345678_作業修改補交.ipynb")
        review.assign(self.course, "w1", "D2345678", marked)
        student = self.students("w1")["D2345678"]
        self.assertEqual((student["late"], student["late_reason"]), (False, None))
        self.assertEqual(review.grade(self.course, "w1", "D2345678", "95")["warnings"], [])

    def references(self):
        reference = code("import torch", "model = resnet18()", "train(model)", "evaluate(model)")
        self.notebook("w1", "w1_title.ipynb", reference)
        self.notebook("w3", "w3_title.ipynb", code("import cv2", "pose = keypoints()", "draw(pose)", "save(pose)"))
        return reference

    def test_clear_late_work_is_placed_in_its_week(self):
        reference = self.references()
        on_time = self.notebook("w3", f"{FOLDER_A}/D1234567.ipynb", code("import cv2", "pose = keypoints()", "draw(pose)"))
        late = self.notebook("w3", f"{FOLDER_A}/D1234567_補交/第一週.ipynb", reference + "\nprint(acc)")
        w1 = self.students("w1")["D1234567"]
        self.assertEqual((w1["status"], w1["path"], w1["late_reason"]), ("inferred", late, "later_week"))
        self.assertIn("第一週", w1["evidence"])
        self.assertEqual(len(review.grade(self.course, "w1", "D1234567", "90")["warnings"]), 1)
        w3 = self.students("w3")["D1234567"]
        self.assertEqual((w3["status"], w3["path"]), ("ready", on_time))
        placed = {f["path"]: f for f in review.week_data(self.course, "w3")["files"]}[late]
        self.assertEqual((placed["reason"], placed["placed_in"]), ("placed", "w1"))
        self.assertEqual(review.inbox(self.course), [])

    def test_second_upload_placed_elsewhere_resolves_multiple(self):
        reference = self.references()
        self.notebook("w2", "w2_title.ipynb", code("import pandas", "frame = load()", "frame.describe()"))
        on_time = self.notebook("w3", f"{FOLDER_A}/D1234567.ipynb", code("import cv2", "pose = keypoints()", "draw(pose)", "save(pose)"))
        self.notebook("w3", f"{FOLDER_A}/D1234567_1.ipynb", reference)  # no late mark: used to make w3 "multiple"
        w3 = self.students("w3")["D1234567"]
        self.assertEqual((w3["status"], w3["path"]), ("inferred", on_time))
        self.assertEqual(self.students("w1")["D1234567"]["status"], "inferred")

    def test_single_upload_is_never_moved(self):
        reference = self.references()
        only = self.notebook("w3", f"{FOLDER_A}/D1234567_第一週.ipynb", reference)  # looks like w1, but it is all w3 has
        self.assertEqual(self.students("w3")["D1234567"]["path"], only)
        self.assertEqual(self.students("w1")["D1234567"]["status"], "unresolved")

    def test_plain_match_wins_over_placed_file(self):
        reference = self.references()
        own = self.notebook("w1", f"{FOLDER_A}/D1234567.ipynb", reference)
        resent = self.notebook("w3", f"{FOLDER_A}/D1234567_補交/第一週.ipynb", reference + "\nprint(acc)")
        self.assertEqual((self.students("w1")["D1234567"]["status"], self.students("w1")["D1234567"]["path"]), ("ready", own))
        items = {item["path"]: item for item in review.inbox(self.course)}
        self.assertEqual(items[resent]["placement"]["week"], "w1")

    def test_manual_selection_overrides_placement(self):
        reference = self.references()
        late = self.notebook("w3", f"{FOLDER_A}/D1234567_補交/第一週.ipynb", reference)
        review.assign(self.course, "w2", "D1234567", late)
        self.assertEqual(self.students("w2")["D1234567"]["status"], "manual")
        self.assertEqual(self.students("w1")["D1234567"]["status"], "unresolved")

    def test_inbox_lists_notebooks_without_a_clear_week(self):
        self.references()
        unclear = self.notebook("w3", f"{FOLDER_A}/D1234567_補交/CH_1.ipynb", code("print('acc')", "plot()"))
        unknown = self.notebook("w2", "untitled.ipynb", "print('hi')")
        items = {item["path"]: item for item in review.inbox(self.course)}
        self.assertEqual(set(items), {unclear, unknown})
        self.assertTrue(items[unclear]["late_mark"])
        self.assertEqual(items[unclear]["week_marks"], ["CH_1"])
        self.assertEqual((items[unclear]["candidates"], items[unclear]["placement"]), (["D1234567"], None))
        self.assertEqual(items[unknown]["candidates"], [])
        review.assign(self.course, "w1", "D1234567", unclear)
        self.assertNotIn(unclear, {item["path"] for item in review.inbox(self.course)})
        self.assertEqual(review.week_data(self.course, "w2")["reference_weeks"], ["w3", "w1"])

    def test_summary_marks_late_cells(self):
        late = self.notebook("w2", "D1234567_W1.ipynb")
        review.assign(self.course, "w1", "D1234567", late)
        review.grade(self.course, "w1", "D1234567", "80")
        review.grade(self.course, "w2", "D2345678", "90")
        data = review.summary(self.course)
        self.assertEqual(data["weeks"], ["w1", "w2", "w3"])
        rows = {row["student_id"]: row for row in data["students"]}
        self.assertEqual(rows["D1234567"]["weeks"]["w1"]["late"], True)
        self.assertEqual(len(rows["D1234567"]["weeks"]["w1"]["warnings"]), 1)
        self.assertEqual(rows["D2345678"]["weeks"]["w2"], {"score": "90", "note": "", "late": False, "late_reason": None, "warnings": []})
        self.assertEqual(rows["D9999999"]["weeks"]["w1"]["score"], "")



class NaturalWeekOrderTest(CourseCase):
    """Week names without dates: numbers inside names compare numerically (week9 < week10)."""

    weeks = ("week9", "week10")

    def test_later_week_is_detected_numerically(self):
        self.assertEqual(self.course.weeks(), ["week10", "week9"])
        late = self.notebook("week10", "D1234567_week9.ipynb")
        review.assign(self.course, "week9", "D1234567", late)
        self.assertEqual(self.students("week9")["D1234567"]["late_reason"], "later_week")
        self.assertEqual(review.summary(self.course)["weeks"], ["week9", "week10"])
        early = self.notebook("week9", "D2345678.ipynb")
        review.assign(self.course, "week10", "D2345678", early)
        self.assertIsNone(self.students("week10")["D2345678"]["late_reason"])


if __name__ == "__main__":
    unittest.main()
