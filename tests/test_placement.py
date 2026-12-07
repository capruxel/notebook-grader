"""Week decisions for notebooks (自動判定); cases mirror real exports with placeholder week names."""

import unittest

from notebook_grader.placement import ordinal, place, week_date

WEEKS = [
    "26-09-15_ch1-regression",       # reference
    "26-09-22_ch1-classification",   # reference
    "26-09-29_ch2-image",            # reference
    "26-10-20_ch3-detection",        # no reference
    "26-11-03_ch3-detection(2)",     # no reference
    "26-11-10_ch4-semantic",         # reference
    "26-11-17_ch4-instance",         # no reference
]
R1, R2, R3, D1, D2, S1, S2 = WEEKS


def decide(source, marks=(), **scores):
    named = {week: scores.get(week.split("_")[0].replace("-", ""), 0.1) for week in (R1, R2, R3, S1)}
    found = place(WEEKS, source, list(marks), named)
    return found.week if found else None


class PlacementTest(unittest.TestCase):
    def test_helpers(self):
        self.assertEqual(week_date("26-11-03_ch3"), "1103")
        self.assertEqual([ordinal(m) for m in ("第三週", "第十二周", "W4", "Week 10", "CH2")], [3, 12, 4, 10, None])

    def test_date_mark_decides(self):
        self.assertEqual(decide(S2, ["1020"]), D1)
        found = place(WEEKS, S2, ["1103"], None)
        assert found
        self.assertEqual((found.week, found.evidence), (D2, ("檔名 1103",)))

    def test_date_mark_contradicted_by_code_is_left_to_a_person(self):
        # Seen in real exports: a file named with the previous week's date holding this week's work.
        self.assertIsNone(decide(S1, ["0929"], **{"261110": 0.96, "260929": 0.77}))

    def test_date_mark_never_points_forward(self):
        self.assertIsNone(decide(D1, ["1117"]))

    def test_clear_similarity_decides_between_measured_weeks(self):
        self.assertEqual(decide(D1, ["CH1"], **{"260922": 0.93, "260915": 0.46}), R2)
        self.assertEqual(decide(R2, **{"260922": 0.92, "260915": 0.45}), R2)

    def test_close_similarity_is_left_to_a_person(self):
        self.assertIsNone(decide(R3, **{"260929": 0.66, "260922": 0.58}))

    def test_week_without_reference_blocks_similarity(self):
        # A ch4-instance upload looks like the ch4-semantic reference; 11-17 has no reference to compare.
        self.assertIsNone(decide(S2, ["ch4"], **{"261110": 0.81}))

    def test_ruling_out_measured_weeks_leaves_own_week(self):
        found = place(WEEKS, S2, ["Ch4"], {R1: 0.1, R2: 0.1, R3: 0.1, S1: 0.2})
        assert found
        self.assertEqual((found.week, found.evidence), (S2, ("Ch4", "其他可能週次都不像")))

    def test_elimination_never_moves_a_file_to_another_week(self):
        # Unlike both references; w2 has none, so it is merely what is left, not evidence.
        self.assertIsNone(place(["w1", "w2", "w3"], "w3", [], {"w1": 0.1, "w3": 0.2}))

    def test_chapter_mark_keeps_only_matching_weeks(self):
        self.assertEqual(decide(S2, ["CH_2"], **{"260929": 0.81, "260922": 0.71}), R3)

    def test_ordinal_mark_needs_similarity_to_confirm(self):
        found = place(WEEKS, D1, ["第一周"], {R1: 0.82, R2: 0.36, R3: 0.1, S1: 0.1})
        assert found
        self.assertEqual((found.week, found.evidence), (R1, ("第一周", "像 26-09-15 82%")))
        self.assertIsNone(decide(D1, ["第二周"], **{"260915": 0.82, "260922": 0.36}))
        self.assertIsNone(decide(S2, ["W6"]))  # students count weeks differently; never decides alone
        self.assertIsNone(decide(S2, ["W4"], **{"260929": 0.6}))

    def test_unreadable_notebook_needs_a_person(self):
        self.assertIsNone(place(WEEKS, S2, [], None))

    def test_weeks_without_chapter_names_ignore_chapter_marks(self):
        found = place(["week1", "week2"], "week2", ["CH9"], {"week1": 0.9, "week2": 0.2})
        assert found
        self.assertEqual(found.week, "week1")


if __name__ == "__main__":
    unittest.main()
