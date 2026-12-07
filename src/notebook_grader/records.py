"""Persistent grading records: `submission/<week>/scores.csv` and `selections.json`.

Both formats are shared with the course repository; keep them backward compatible.
"""

from __future__ import annotations

import csv
import json
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import IO

from .course import Course

SCORE_COLUMN, NOTE_COLUMN = "成績", "備註"


def atomic_write(path: Path, write: Callable[[IO[str]], None], newline: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline=newline, dir=path.parent, delete=False) as file:
        write(file)
        temporary = Path(file.name)
    temporary.replace(path)


def score_path(course: Course, week: str) -> Path:
    return course.submission_dir(week) / "scores.csv"


def selection_path(course: Course, week: str) -> Path:
    return course.submission_dir(week) / "selections.json"


def validate_score(value: object) -> str:
    value = str(value).strip()
    if not value:
        return ""
    try:
        score = float(value)
    except ValueError as error:
        raise ValueError("成績必須是 0 到 100 的數字") from error
    if not 0 <= score <= 100:
        raise ValueError("成績必須介於 0 到 100")
    return value


def load_grades(course: Course, week: str) -> dict[str, dict[str, str]]:
    path = score_path(course, week)
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        return {
            (row.get(course.settings.id_column) or "").strip(): {
                "score": (row.get(SCORE_COLUMN) or "").strip(),
                "note": (row.get(NOTE_COLUMN) or "").strip(),
            }
            for row in csv.DictReader(file)
        }


def save_grade(course: Course, week: str, student_id: str, score: object, note: object = "") -> dict[str, str]:
    """Write one student's grade; every other roster row keeps its stored value (including blanks)."""
    course.require_student(student_id)
    grade = {"score": validate_score(score), "note": str(note).strip()}
    grades = load_grades(course, week)
    grades[student_id] = grade

    def write(file: IO[str]) -> None:
        writer = csv.writer(file)
        writer.writerow([course.settings.name_column, course.settings.id_column, SCORE_COLUMN, NOTE_COLUMN])
        for student in course.roster():
            stored = grades.get(student["student_id"], {})
            writer.writerow([student["name"], student["student_id"], stored.get("score", ""), stored.get("note", "")])

    atomic_write(score_path(course, week), write, newline="")
    return grade


def load_selections(course: Course, week: str) -> dict[str, str]:
    """Manual assignments `{student_id: course-relative path}` for one grading week."""
    path = selection_path(course, week)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def all_selections(course: Course) -> dict[str, dict[str, str]]:
    return {week: load_selections(course, week) for week in course.weeks()}


def save_selection(course: Course, week: str, student_id: str, relative_path: str) -> None:
    """Assign a homework file (from any week) to a student for `week`; an empty path cancels it."""
    course.require_week(week)
    course.require_student(student_id)
    selections = load_selections(course, week)
    if relative_path:
        try:
            path = course.homework_file(relative_path)
        except ValueError as error:
            raise ValueError("不允許指定此檔案") from error
        if course.is_reference(path):
            raise ValueError("不允許指定此檔案")
        relative_path = course.relative(path)
        if any(owner != student_id and selected == relative_path for owner, selected in selections.items()):
            raise ValueError("此檔案已指定給其他學生，請先取消原指定")
        selections[student_id] = relative_path
    else:
        selections.pop(student_id, None)
    atomic_write(selection_path(course, week), lambda file: json.dump(selections, file, ensure_ascii=False, indent=2))
