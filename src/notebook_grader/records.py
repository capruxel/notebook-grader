"""Persistent grading records: `submission/<week>/scores.csv` and `selections.json`.

Both formats are shared with the course repository; keep them backward compatible.
"""

from __future__ import annotations

import csv
import fcntl
import json
import os
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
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


@contextmanager
def course_lock(course: Course) -> Iterator[None]:
    """Hold across every read-modify-write so the UI, CLI and agents cannot overwrite each other.

    Locks the course directory itself, so no lock file appears in the course. Not reentrant.
    """
    descriptor = os.open(course.root, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        os.close(descriptor)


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


def read_scores(course: Course, week: str) -> tuple[list[str], list[list[str]]]:
    """Header and raw rows of `scores.csv`; both empty when there is no file yet."""
    path = score_path(course, week)
    if not path.exists():
        return [], []
    with path.open(encoding="utf-8-sig", newline="") as file:
        header, *rows = list(csv.reader(file)) or [[]]
    return header, rows


def cell(header: list[str], row: list[str], column: str) -> str:
    index = header.index(column) if column in header else len(row)
    return row[index].strip() if index < len(row) else ""


def load_grades(course: Course, week: str) -> dict[str, dict[str, str]]:
    header, rows = read_scores(course, week)
    return {
        student_id: {"score": cell(header, row, SCORE_COLUMN), "note": cell(header, row, NOTE_COLUMN)}
        for row in rows
        if (student_id := cell(header, row, course.settings.id_column))
    }


def save_grade(course: Course, week: str, student_id: str, score: object, note: object | None = None) -> dict[str, str]:
    """Write one student's grade; `note=None` keeps the stored note.

    Everything else in the file stays as it is: other rows (blank and off-roster ones too), extra columns and
    row order. Roster students without a row are appended.
    """
    course.require_student(student_id)
    score = validate_score(score)
    name_column, id_column = course.settings.name_column, course.settings.id_column
    with course_lock(course):
        header, rows = read_scores(course, week)
        if not header:
            header = [name_column, id_column]
        elif id_column not in header:
            raise ValueError(f"{week} 的 scores.csv 缺少欄位：{id_column}")
        if missing := [column for column in (SCORE_COLUMN, NOTE_COLUMN) if column not in header]:
            header += missing
            for row in filter(None, rows):
                row += [""] * (len(header) - len(row))
        by_id = {cell(header, row, id_column): row for row in rows}
        for student in course.roster():
            if student["student_id"] not in by_id:
                known = {name_column: student["name"], id_column: student["student_id"]}
                by_id[student["student_id"]] = row = [known.get(column, "") for column in header]
                rows.append(row)
        target = by_id[student_id]
        grade = {"score": score, "note": cell(header, target, NOTE_COLUMN) if note is None else str(note).strip()}
        target += [""] * (len(header) - len(target))
        target[header.index(SCORE_COLUMN)] = grade["score"]
        target[header.index(NOTE_COLUMN)] = grade["note"]
        atomic_write(score_path(course, week), lambda file: csv.writer(file).writerows([header, *rows]), newline="")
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
    with course_lock(course):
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
