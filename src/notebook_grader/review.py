"""Grading operations shared by the web UI and the CLI.

A *late submission* (補交) is always work for an earlier week. The file used for a grading week is late when it
  - was uploaded to a later week's directory (`later_week`; only possible through a manual selection), or
  - is byte-identical to the same student's file in a later week's directory (`copy`; older workflows copied late files back,
    and such a copy may be matched automatically).
A late mark such as 補交 in a file's path only stops automatic assignment; a file uploaded in its own week is
on time. Nothing extra is stored. With `late.cap` configured, a late score above the cap only warns.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from . import records
from .course import Course
from .matching import Matcher
from .notebooks import code_lines, is_valid, notebook_diff, read_notebook, reference_notebook, similarity

SUGGESTION_THRESHOLD = 0.2


@dataclass
class FileRecord:
    path: Path
    relative: str
    within_week: str
    source_week: str
    assigned_id: str | None
    candidates: set[str] = field(default_factory=set)
    reason: str = "unresolved"

    @property
    def is_notebook(self) -> bool:
        return self.path.suffix.lower() == ".ipynb"


class Snapshot:
    """Course state read once per request: roster, selections and automatic file evidence."""

    def __init__(self, course: Course):
        self.course = course
        self.roster = course.roster()
        self.matcher = Matcher(self.roster, course.settings.late_marks)
        self.weeks = course.weeks()
        self.selections = {week: records.load_selections(course, week) for week in self.weeks}

    @cached_property
    def files(self) -> list[FileRecord]:
        found = []
        for path in self.course.homework_files():
            relative, within, week = self.course.relative(path), self.course.within_week(path), self.course.source_week(path)
            if self.course.is_reference(path):
                found.append(FileRecord(path, relative, within, week, None, set(), "reference"))
                continue
            assigned, candidates, reason = self.matcher.evidence(path, within)
            found.append(FileRecord(path, relative, within, week, assigned, candidates, reason))
        return found

    @cached_property
    def by_size(self) -> dict[int, list[FileRecord]]:
        index: dict[int, list[FileRecord]] = defaultdict(list)
        for record in self.files:
            if record.is_notebook:
                index[record.path.stat().st_size].append(record)
        return index

    def late_reason(self, week: str, relative: str, student_id: str) -> str | None:
        path = self.course.root / relative
        if not path.is_file():
            return None
        if self.course.is_later(self.course.source_week(relative), week):
            return "later_week"
        content = None
        for other in self.by_size.get(path.stat().st_size, []):
            if self.course.is_later(other.source_week, week) and other.relative != relative and student_id in other.candidates:
                content = path.read_bytes() if content is None else content
                if other.path.read_bytes() == content:
                    return "copy"
        return None

    def selected_elsewhere(self, week: str) -> dict[str, list[str]]:
        used: dict[str, list[str]] = defaultdict(list)
        for other, chosen in self.selections.items():
            if other != week:
                for relative in chosen.values():
                    used[relative].append(other)
        return used


def grade_warnings(course: Course, late: bool, score: str) -> list[str]:
    cap = course.settings.late_cap
    try:
        value = float(score)
    except ValueError:
        return []
    if late and cap is not None and value > cap:
        return [f"補交作業最高 {cap:g} 分，目前為 {score}"]
    return []


def week_data(course: Course, week: str, snapshot: Snapshot | None = None) -> dict[str, object]:
    """Roster-wide review state for one grading week (students + every homework file)."""
    course.require_week(week)
    snap = snapshot or Snapshot(course)
    current = snap.selections.get(week, {})
    owners = {selected: owner for owner, selected in current.items()}
    elsewhere = snap.selected_elsewhere(week)
    matches: dict[str, list[Path]] = defaultdict(list)
    attachments: dict[str, list[str]] = defaultdict(list)
    conflicts: set[str] = set()
    files = []
    for record in snap.files:
        assigned, candidates, reason = record.assigned_id, set(record.candidates), record.reason
        if record.relative in owners:
            assigned, reason = owners[record.relative], "manual"
            candidates.add(assigned)
        elif record.relative in elsewhere and reason != "reference":
            assigned, reason = None, "elsewhere"
        if record.source_week == week:
            if reason != "elsewhere":
                for candidate in candidates:
                    attachments[candidate].append(record.relative)
            if assigned and record.is_notebook:
                matches[assigned].append(record.path)
            elif reason == "conflict":
                conflicts.update(snap.matcher.ids(record.within_week))
        files.append({
            "path": record.relative,
            "kind": record.path.suffix.lower() or "file",
            "assigned_id": assigned,
            "candidates": sorted(candidates),
            "reason": reason,
            "source_week": record.source_week,
            "selected_in": elsewhere.get(record.relative, []),
        })
    grades = records.load_grades(course, week)
    homework = course.homework.resolve()
    students = []
    for student in snap.roster:
        student_id = student["student_id"]
        paths = matches[student_id]
        if len(paths) == 1:
            status, path, default = "ready", paths[0], ""
        elif len(paths) > 1:
            status, path, default = "multiple", None, "0"
        else:
            status = "conflict" if student_id in conflicts else "unresolved"
            path, default = None, "0"
        selected = current.get(student_id)
        if selected:
            chosen = (course.root / selected).resolve()
            if chosen.is_file() and chosen.is_relative_to(homework) and not course.is_reference(chosen):
                status, path = "manual", chosen
            else:
                status, path, default = "missing", None, "0"
        if path and path.suffix.lower() == ".ipynb" and not is_valid(course, path):
            status, default = "invalid", "0"
        relative = course.relative(path) if path else None
        late_reason = snap.late_reason(week, relative, student_id) if relative else None
        stored = grades.get(student_id, {})
        students.append({
            **student,
            "status": status,
            "score": stored.get("score") or default,
            "note": stored.get("note", ""),
            "path": relative,
            "source_week": course.source_week(relative) if relative else None,
            "late": late_reason is not None,
            "late_reason": late_reason,
            "warnings": grade_warnings(course, late_reason is not None, stored.get("score", "")),
            "selection": selected,
            "files": attachments[student_id],
        })
    return {
        "week": week,
        "weeks": snap.weeks,
        "reference_weeks": [w for w in snap.weeks if reference_notebook(course, w)],
        "late_cap": course.settings.late_cap,
        "students": students,
        "files": files,
    }


def student_row(course: Course, week: str, student_id: str) -> dict[str, object]:
    """One student's entry from `week_data`."""
    course.require_student(student_id)
    return next(s for s in week_data(course, week)["students"] if s["student_id"] == student_id)


def diff(course: Course, week: str, relative_path: str) -> dict[str, object]:
    """Code diff between a homework notebook and the grading week's reference notebook."""
    course.require_week(week)
    path = course.homework_file(relative_path)
    if path.suffix.lower() != ".ipynb":
        raise ValueError("只能比對 notebook")
    reference = reference_notebook(course, week)
    if reference is None:
        raise ValueError("此週沒有唯一的作業說明 notebook，無法比對")
    if path == reference.resolve():
        raise ValueError("作業說明不能與自己比對")
    return notebook_diff(course, reference, path)


def notebook(course: Course, relative_path: str) -> dict[str, object]:
    """Stored cells and outputs of a homework file; non-notebooks are reported as attachments."""
    path = course.homework_file(relative_path)
    if path.suffix.lower() != ".ipynb":
        return {"path": course.relative(path), "cells": [], "attachment": True}
    return read_notebook(course, path)


def grade(course: Course, week: str, student_id: str, score: object, note: object | None = None) -> dict[str, object]:
    """Save a score. `note=None` keeps the stored note; pass "" to clear it."""
    if note is None:
        note = records.load_grades(course, week).get(student_id, {}).get("note", "")
    saved = records.save_grade(course, week, student_id, score, note)
    reason = student_row(course, week, student_id)["late_reason"]
    return {**saved, "late": reason is not None, "late_reason": reason, "warnings": grade_warnings(course, reason is not None, saved["score"])}


def assign(course: Course, week: str, student_id: str, relative_path: str) -> None:
    records.save_selection(course, week, student_id, relative_path)


def inbox(course: Course) -> list[dict[str, object]]:
    """Notebooks no grading week uses yet: likely late submissions, misnamed or duplicate uploads.

    Each item carries filename week marks and the most similar reference notebooks as hints for
    which week it belongs to. Nothing is assigned automatically.
    """
    snap = Snapshot(course)
    selected = {relative for chosen in snap.selections.values() for relative in chosen.values()}
    notebooks = [record for record in snap.files if record.is_notebook and record.reason != "reference"]
    automatic: dict[tuple[str, str], list[FileRecord]] = defaultdict(list)
    for record in notebooks:
        if record.assigned_id and record.relative not in selected:
            automatic[record.source_week, record.assigned_id].append(record)
    claimed = set(selected) | {
        found[0].relative
        for (week, student_id), found in automatic.items()
        if len(found) == 1 and student_id not in snap.selections.get(week, {})
    }
    references: dict[str, list[str]] = {}
    for week in snap.weeks:
        reference = reference_notebook(course, week)
        if reference:
            references[week] = code_lines(reference)
    items = []
    for record in notebooks:
        if record.relative in claimed:
            continue
        try:
            lines: list[str] | None = code_lines(record.path)
        except (OSError, UnicodeDecodeError, ValueError, AttributeError):
            lines = None
        ranked: list[tuple[float, str]] = sorted(
            ((round(similarity(expected, lines), 2), week) for week, expected in references.items()),
            reverse=True,
        ) if lines is not None else []
        items.append({
            "path": record.relative,
            "source_week": record.source_week,
            "reason": record.reason,
            "candidates": sorted(record.candidates),
            "late_mark": snap.matcher.has_late_mark(record.within_week),
            "week_marks": snap.matcher.week_marks(record.within_week),
            "suggestions": [{"week": week, "similarity": score} for score, week in ranked[:2] if score >= SUGGESTION_THRESHOLD],
            "invalid": lines is None,
        })
    return sorted(items, key=lambda item: (str(item["source_week"]), str(item["path"])))


def summary(course: Course) -> dict[str, object]:
    """Stored grades for every student × week (oldest week first), with late flags and cap warnings."""
    snap = Snapshot(course)
    weeks = list(reversed(snap.weeks))
    grades = {week: records.load_grades(course, week) for week in weeks}
    resolved = {
        week: {row["student_id"]: row for row in week_data(course, week, snap)["students"]}
        for week in weeks
    }
    rows = []
    for student in snap.roster:
        cells = {}
        for week in weeks:
            stored = grades[week].get(student["student_id"], {})
            reason = resolved[week][student["student_id"]]["late_reason"]
            score = stored.get("score", "")
            cells[week] = {
                "score": score,
                "note": stored.get("note", ""),
                "late": reason is not None,
                "late_reason": reason,
                "warnings": grade_warnings(course, reason is not None, score),
            }
        rows.append({**student, "weeks": cells})
    return {"weeks": weeks, "late_cap": course.settings.late_cap, "students": rows}
