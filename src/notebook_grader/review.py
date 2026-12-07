"""Grading operations shared by the web UI and the CLI.

A *late submission* (補交) is always work for an earlier week. The file used for a grading week is late when it
  - was uploaded to a later week's directory (`later_week`; only possible through a manual selection), or
  - is byte-identical to the same student's file in a later week's directory (`copy`; older workflows copied late files back,
    and such a copy may be matched automatically).
A late mark such as 補交 in a file's path only stops automatic assignment; a file uploaded in its own week is
on time. Nothing extra is stored. With `late.cap` configured, a late score above the cap only warns.

*自動判定* (`inferred`): a notebook naming exactly one student may be placed in another (earlier) week, or kept
in its own week despite a late mark or a second upload, when `placement.place` finds one clear week. Each
(week, student) still needs exactly one automatic file; anything else stays for a person.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from . import records
from .course import Course
from .matching import Matcher
from .notebooks import cached_similarity, is_valid, notebook_diff, read_notebook, reference_notebook
from .placement import Placement, place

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
    owner_id: str | None = None  # the single roster ID in the path (assigned, or held back by a late mark)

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
            owner = assigned or (next(iter(self.matcher.ids(within))) if reason == "late" else None)
            found.append(FileRecord(path, relative, within, week, assigned, candidates, reason, owner))
        return found

    @cached_property
    def selected(self) -> set[str]:
        return {relative for chosen in self.selections.values() for relative in chosen.values()}

    @cached_property
    def references(self) -> dict[str, Path]:
        return {week: path for week in self.weeks if (path := reference_notebook(self.course, week))}

    def scores(self, record: FileRecord) -> dict[str, float] | None:
        """Similarity to every reference week up to the record's upload week; None if unreadable."""
        scores = {}
        for week, reference in self.references.items():
            if not self.course.is_later(week, record.source_week):
                score = cached_similarity(reference, record.path)
                if score is None:
                    return None
                scores[week] = score
        return scores

    @cached_property
    def direct(self) -> dict[tuple[str, str], list[FileRecord]]:
        """Notebooks matched by the plain rule (one roster ID, no late mark) per (upload week, student)."""
        groups: dict[tuple[str, str], list[FileRecord]] = defaultdict(list)
        for record in self.files:
            if record.is_notebook and record.reason == "assigned" and record.owner_id and record.relative not in self.selected:
                groups[record.source_week, record.owner_id].append(record)
        return groups

    def contested(self, record: FileRecord) -> bool:
        """Needs 自動判定: marked late, or one of several plain matches for the student in its week."""
        if not record.is_notebook or not record.owner_id or record.relative in self.selected:
            return False
        return record.reason == "late" or len(self.direct.get((record.source_week, record.owner_id), [])) > 1

    @cached_property
    def placements(self) -> dict[str, Placement]:
        """自動判定 decisions for contested notebooks. A student's single unmarked upload is never moved."""
        chronological = list(reversed(self.weeks))
        found = {}
        for record in self.files:
            if self.contested(record):
                marks = self.matcher.week_marks(record.within_week)
                decision = place(chronological, record.source_week, marks, self.scores(record))
                if decision:
                    found[record.relative] = decision
        return found

    @cached_property
    def automatic(self) -> dict[tuple[str, str], list[FileRecord]]:
        """Automatic notebooks per (week, student); exactly one means the student is matched.

        A plain match in its own week wins over files 自動判定 placed there; those stay in the inbox with
        their placement as a hint.
        """
        groups: dict[tuple[str, str], list[FileRecord]] = defaultdict(list)
        for record in self.files:
            if not record.is_notebook or not record.owner_id or record.relative in self.selected:
                continue
            decision = self.placements.get(record.relative)
            if decision:
                groups[decision.week, record.owner_id].append(record)
            elif record.reason == "assigned":
                groups[record.source_week, record.owner_id].append(record)
        for (week, _), group in groups.items():
            plain = [r for r in group if not self.contested(r) and r.source_week == week]
            if plain:
                group[:] = plain
        return groups

    def used_for(self, record: FileRecord) -> str | None:
        """The week this record is the single automatic file of, if any."""
        decision = self.placements.get(record.relative)
        week = decision.week if decision else record.source_week
        return week if self.automatic.get((week, record.owner_id or ""), []) == [record] else None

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
    attachments: dict[str, list[str]] = defaultdict(list)
    conflicts: set[str] = set()
    files = []
    for record in snap.files:
        assigned, candidates, reason = record.assigned_id, set(record.candidates), record.reason
        target = snap.used_for(record) if record.is_notebook and record.owner_id else None
        decision = snap.placements.get(record.relative)
        if record.relative in owners:
            assigned, reason = owners[record.relative], "manual"
            candidates.add(assigned)
        elif record.relative in elsewhere and reason != "reference":
            assigned, reason = None, "elsewhere"
        elif target and target != record.source_week:
            assigned, reason = None, "placed"
        elif target and reason == "late":
            assigned, reason = record.owner_id, "inferred"
        if record.source_week == week:
            if reason not in ("elsewhere", "placed"):
                for candidate in candidates:
                    attachments[candidate].append(record.relative)
            if reason == "conflict":
                conflicts.update(snap.matcher.ids(record.within_week))
        files.append({
            "path": record.relative,
            "kind": record.path.suffix.lower() or "file",
            "assigned_id": assigned,
            "candidates": sorted(candidates),
            "reason": reason,
            "source_week": record.source_week,
            "selected_in": elsewhere.get(record.relative, []),
            "placed_in": target if reason == "placed" else None,
            "evidence": list(decision.evidence) if decision else [],
        })
    grades = records.load_grades(course, week)
    homework = course.homework.resolve()
    students = []
    for student in snap.roster:
        student_id = student["student_id"]
        group = snap.automatic.get((week, student_id), [])
        paths = [record.path for record in group]
        evidence: list[str] = []
        if len(group) == 1:
            status, path, default = ("inferred" if group[0].relative in snap.placements else "ready"), paths[0], ""
            if status == "inferred":
                evidence = list(snap.placements[group[0].relative].evidence)
        elif len(paths) > 1:
            status, path, default = "multiple", None, "0"
        else:
            status = "conflict" if student_id in conflicts else "unresolved"
            path, default = None, "0"
        selected = current.get(student_id)
        if selected:
            chosen = (course.root / selected).resolve()
            if chosen.is_file() and chosen.is_relative_to(homework) and not course.is_reference(chosen):
                status, path, evidence = "manual", chosen, []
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
            "evidence": evidence,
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
    """Notebooks no grading week uses yet: late work 自動判定 could not place, misnamed or duplicate uploads.

    Each item carries filename week marks, the most similar reference notebooks and, when 自動判定 found a week
    but another file competes for it, that `placement`. Nothing here is assigned.
    """
    snap = Snapshot(course)
    claimed = set(snap.selected) | {
        group[0].relative
        for (week, student_id), group in snap.automatic.items()
        if len(group) == 1 and student_id not in snap.selections.get(week, {})
    }
    items = []
    for record in snap.files:
        if not record.is_notebook or record.reason == "reference" or record.relative in claimed:
            continue
        scores = snap.scores(record)
        ranked = sorted(((score, week) for week, score in (scores or {}).items()), reverse=True)
        decision = snap.placements.get(record.relative)
        items.append({
            "path": record.relative,
            "source_week": record.source_week,
            "reason": record.reason,
            "candidates": sorted(record.candidates),
            "late_mark": snap.matcher.has_late_mark(record.within_week),
            "week_marks": snap.matcher.week_marks(record.within_week),
            "suggestions": [{"week": week, "similarity": score} for score, week in ranked[:2] if score >= SUGGESTION_THRESHOLD],
            "placement": {"week": decision.week, "evidence": list(decision.evidence)} if decision else None,
            "invalid": scores is None,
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
