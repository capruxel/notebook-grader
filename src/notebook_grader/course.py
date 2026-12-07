"""Course directory layout: settings, roster, grading weeks and safe homework paths.

Layout (fixed): `homework/<week>/…` holds submissions, `submission/<week>/` holds grading records.
Week directory names must sort chronologically in natural order (numbers compare numerically, so
`26-09-15_x` < `26-09-22_y` and `week9` < `week10`); late detection relies on it.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings, load_settings


def week_key(name: str) -> tuple[tuple[int, int | str], ...]:
    """Natural sort key: digit runs compare as numbers, everything else as lowercase text."""
    return tuple((0, int(part)) if part.isdigit() else (1, part.lower()) for part in re.split(r"(\d+)", name) if part)


@dataclass(frozen=True)
class Course:
    root: Path
    settings: Settings = field(default_factory=Settings)

    @classmethod
    def open(cls, root: Path | str, roster: Path | str | None = None) -> Course:
        """Open a course root, reading `nbgrader.toml`; `roster` overrides its roster path."""
        resolved = Path(root).resolve()
        settings = load_settings(resolved)
        if roster is not None:
            settings = Settings(**{**settings.__dict__, "roster": Path(roster)})
        course = cls(resolved, settings)
        if settings.roster.is_absolute() or not course.roster_file.resolve().is_relative_to(resolved):
            raise ValueError("名冊必須是課程根目錄內的相對路徑")
        if not course.homework.is_dir():
            raise ValueError(f"課程根目錄缺少 homework/：{resolved}")
        if not course.roster_file.is_file():
            raise ValueError(f"找不到名冊 {settings.roster}；請用 --roster 或 nbgrader.toml 的 roster 指定")
        course.roster()  # validate columns early
        return course

    @property
    def homework(self) -> Path:
        return self.root / "homework"

    @property
    def roster_file(self) -> Path:
        return self.root / self.settings.roster

    def submission_dir(self, week: str) -> Path:
        return self.root / "submission" / self.require_week(week)

    def weeks(self) -> list[str]:
        """Grading weeks, newest first."""
        names = (path.name for path in self.homework.iterdir() if path.is_dir() and not path.name.startswith("."))
        return sorted(names, key=week_key, reverse=True)

    def is_later(self, week: str, than: str) -> bool:
        return week_key(week) > week_key(than)

    def require_week(self, week: str) -> str:
        if week not in self.weeks():
            raise ValueError(f"找不到作業週次：{week}")
        return week

    def roster(self) -> list[dict[str, str]]:
        name, student_id = self.settings.name_column, self.settings.id_column
        with self.roster_file.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            missing = {name, student_id} - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"名冊缺少欄位：{', '.join(sorted(missing))}")
            return [
                {"name": row[name].strip(), "student_id": row[student_id].strip()}
                for row in reader
                if row[student_id] and row[student_id].strip()
            ]

    def require_student(self, student_id: str) -> str:
        if student_id not in {student["student_id"] for student in self.roster()}:
            raise ValueError(f"學號不在名冊中：{student_id}")
        return student_id

    def is_reference(self, path: Path | str) -> bool:
        return str(path).endswith(self.settings.reference_suffix)

    def relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def source_week(self, path: Path | str) -> str:
        """The homework week directory a file was submitted to."""
        return (self.root / path).resolve().relative_to(self.homework.resolve()).parts[0]

    def within_week(self, path: Path | str) -> str:
        """Path below its week directory, e.g. `王小明_123_assignsubmission_file/D1234567.ipynb`."""
        resolved = (self.root / path).resolve()
        return resolved.relative_to(self.homework.resolve() / self.source_week(resolved)).as_posix()

    def homework_file(self, relative_path: str) -> Path:
        """Resolve a course-relative path, refusing anything outside `homework/`."""
        path = (self.root / relative_path).resolve()
        if not path.is_relative_to(self.homework.resolve()) or not path.is_file():
            raise ValueError("不允許讀取此檔案")
        return path

    def homework_files(self) -> list[Path]:
        homework = self.homework.resolve()
        return sorted(
            path.resolve() for path in self.homework.rglob("*")
            if path.is_file() and path.resolve().is_relative_to(homework)
            and not any(part.startswith(".") or part == "__MACOSX" for part in path.relative_to(self.homework).parts)
        )
