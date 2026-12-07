"""Evidence linking a homework file to roster students. Hints never assign a file on their own.

Student IDs are matched literally from the roster (any format), case-insensitively and after
NFKC normalization, so full-width `Ｄ1234567` matches `D1234567`.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import PurePosixPath

from .notebooks import raw_text, summarize

# Filename tokens that often name the original week or chapter; shown to the grader, never interpreted.
WEEK_MARK_PATTERN = re.compile(
    r"第\s*[0-9一二三四五六七八九十]+\s*[週周]|(?<![A-Za-z])(?:W|Week|wk)\s*\d{1,2}(?!\d)|CH[_ ]?\d+|(?<!\d)\d{4}(?!\d)",
    re.IGNORECASE,
)


def normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value)


class Matcher:
    def __init__(self, roster: list[dict[str, str]], late_marks: tuple[str, ...] = ()):
        self.roster = roster
        self.by_id = {normalize(student["student_id"]).upper(): student["student_id"] for student in roster}
        ids = sorted(self.by_id, key=len, reverse=True)
        self.id_pattern = (
            re.compile(r"(?<![A-Za-z0-9])(" + "|".join(map(re.escape, ids)) + r")(?![A-Za-z0-9])", re.IGNORECASE)
            if ids else None
        )
        self.late_pattern = re.compile("|".join(map(re.escape, late_marks))) if late_marks else None

    def ids(self, value: str) -> set[str]:
        if not self.id_pattern:
            return set()
        return {self.by_id[match.upper()] for match in self.id_pattern.findall(normalize(value))}

    def names(self, value: str) -> set[str]:
        value = normalize(value)
        return {student["student_id"] for student in self.roster if student["name"] and normalize(student["name"]) in value}

    def has_late_mark(self, within_week: str) -> bool:
        return bool(self.late_pattern and self.late_pattern.search(normalize(within_week)))

    def week_marks(self, within_week: str) -> list[str]:
        """Week/chapter tokens below the exported student folder (the folder's own numbers are ignored)."""
        parts = PurePosixPath(within_week).parts
        tail = normalize("/".join(parts[1:]) if len(parts) > 1 else within_week)
        if self.id_pattern:
            tail = self.id_pattern.sub("", tail)
        return list(dict.fromkeys(match.group(0) for match in WEEK_MARK_PATTERN.finditer(tail)))

    def evidence(self, path, within_week: str) -> tuple[str | None, set[str], str]:
        """Return `(assigned_id, candidates, reason)` for a file, judged inside its own week.

        reason: assigned | conflict | late | hint | unresolved. A notebook is assigned only when
        exactly one roster ID appears in its path, no other student's ID appears in its contents,
        no other student's name appears in its path, and its path has no late mark.
        """
        path_ids = self.ids(within_week)
        path_names = self.names(within_week)
        if path.suffix.lower() != ".ipynb":
            candidates = path_ids | path_names
            return None, candidates, "hint" if candidates else "unresolved"
        summary = summarize(path)
        # Unparseable notebooks are still scanned as raw text so their owner can be hinted.
        contents = summary.searchable if summary.valid else raw_text(path)
        content_ids = self.ids(contents)
        candidates = path_ids | content_ids | path_names | self.names(contents)
        if len(path_ids) == 1 and not (content_ids | path_names) - path_ids:
            if self.has_late_mark(within_week):
                return None, candidates, "late"
            return next(iter(path_ids)), candidates, "assigned"
        if path_ids:
            return None, candidates, "conflict"
        return None, candidates, "hint" if candidates else "unresolved"
