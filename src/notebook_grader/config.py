"""Per-course settings read from `<course root>/nbgrader.toml`; every key is optional.

```toml
roster = "roster.csv"            # course-relative CSV path
reference_suffix = "_title.ipynb"  # reference notebook name ending inside each week directory

[roster_columns]
name = "姓名"
id = "學號"

[late]
cap = 70                         # highest score for a late submission; omit to disable the warning
marks = ["補交", "遲交"]          # path words that mark a file as a late submission
```
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_NAME = "nbgrader.toml"


@dataclass(frozen=True)
class Settings:
    roster: Path = Path("roster.csv")
    name_column: str = "姓名"
    id_column: str = "學號"
    reference_suffix: str = "_title.ipynb"
    late_cap: float | None = None
    late_marks: tuple[str, ...] = field(default=("補交", "遲交"))


def load_settings(root: Path) -> Settings:
    path = root / CONFIG_NAME
    if not path.is_file():
        return Settings()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{CONFIG_NAME} 格式錯誤：{error}") from error
    columns = data.get("roster_columns", {})
    late = data.get("late", {})
    defaults = Settings()
    cap = late.get("cap")
    if cap is not None and not isinstance(cap, (int, float)):
        raise ValueError(f"{CONFIG_NAME} 的 late.cap 必須是數字")
    marks = late.get("marks", list(defaults.late_marks))
    if not isinstance(marks, list) or not all(isinstance(mark, str) and mark for mark in marks):
        raise ValueError(f"{CONFIG_NAME} 的 late.marks 必須是非空字串陣列")
    return Settings(
        roster=Path(data.get("roster", str(defaults.roster))),
        name_column=columns.get("name", defaults.name_column),
        id_column=columns.get("id", defaults.id_column),
        reference_suffix=data.get("reference_suffix", defaults.reference_suffix),
        late_cap=float(cap) if cap is not None else None,
        late_marks=tuple(marks),
    )
