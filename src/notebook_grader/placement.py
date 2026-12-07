"""Decide which grading week a notebook belongs to (自動判定) when its upload week is not enough.

Used for notebooks whose path names exactly one roster student. A decision is made only when the evidence
points to one week; anything contradictory or too close is left for a person (待分派).

Signals, from strongest to weakest:
  - a date mark in the file name (`1103`) equal to a week's date (`26-11-03_…`) decides, unless the code
    clearly matches another week's reference better;
  - code similarity to reference notebooks can only choose between weeks that have a reference: a week
    without one stays possible unless a chapter or date mark rules it out. Ruling weeks out can keep a file
    in its upload week, but moving it to another week needs positive evidence;
  - chapter marks (`CH2`) narrow the possible weeks to those whose name has that chapter;
  - ordinal marks (`第三週`, `W4`) narrow to that week, but students count weeks inconsistently, so the
    week still needs a matching date mark or strong similarity to its reference.
Late work is always for an earlier week, so weeks after the upload week are never chosen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

STRONG = 0.75  # similarity that counts as "this is that week's homework"
MARGIN = 0.15  # lead over the next measurable week
UNLIKE = 0.5  # below this a week with a reference is ruled out

WEEK_DATE = re.compile(r"(?<!\d)\d{2,4}-(\d{1,2})-(\d{1,2})(?!\d)")
CHAPTER = re.compile(r"ch[_ ]?0*(\d+)", re.IGNORECASE)
DATE_MARK = re.compile(r"\d{4}")
ORDINAL = re.compile(r"第\s*([0-9一二三四五六七八九十]+)\s*[週周]|(?:W|Week|wk)\s*(\d{1,2})", re.IGNORECASE)
CHINESE_DIGITS = {c: i for i, c in enumerate("零一二三四五六七八九", start=0)}


@dataclass(frozen=True)
class Placement:
    week: str
    evidence: tuple[str, ...]


def short(week: str) -> str:
    return week.split("_", 1)[0]


def week_date(week: str) -> str | None:
    """`26-11-03_ch3` → `1103`."""
    match = WEEK_DATE.search(week)
    return f"{int(match[1]):02d}{int(match[2]):02d}" if match else None


def chapters(text: str) -> set[int]:
    return {int(number) for number in CHAPTER.findall(text)}


def ordinal(mark: str) -> int | None:
    match = ORDINAL.fullmatch(mark.strip())
    if not match:
        return None
    if match[2]:
        return int(match[2])
    value = match[1]
    if value.isdigit():
        return int(value)
    if "十" in value:  # 十, 十二, 二十, 二十三
        tens, _, ones = value.partition("十")
        return (CHINESE_DIGITS.get(tens, 1) if tens else 1) * 10 + (CHINESE_DIGITS.get(ones, 0) if ones else 0)
    return CHINESE_DIGITS.get(value)


def place(
    weeks: list[str],
    source_week: str,
    marks: list[str],
    scores: dict[str, float] | None,
) -> Placement | None:
    """Pick the grading week for one notebook, or None when a person should decide.

    weeks: every grading week, oldest first. marks: filename week marks (see `Matcher.week_marks`).
    scores: similarity to each week that has a reference notebook, or None when the notebook is unreadable.
    """
    possible = weeks[: weeks.index(source_week) + 1]
    evidence: list[str] = []

    wanted = {number for mark in marks if CHAPTER.fullmatch(mark) for number in chapters(mark)}
    if wanted and any(chapters(week) for week in weeks):
        possible = [week for week in possible if chapters(week) & wanted]
        evidence += [mark for mark in marks if CHAPTER.fullmatch(mark)]

    expected = None
    numbers = {number for mark in marks if (number := ordinal(mark)) is not None}
    if numbers:
        if len(numbers) > 1 or not 1 <= min(numbers) <= len(weeks):
            return None
        expected = weeks[min(numbers) - 1]

    dated = {mark for mark in marks if DATE_MARK.fullmatch(mark)}
    matched = [week for week in weeks if week_date(week) in dated]
    if matched:
        if len(matched) > 1 or matched[0] not in possible or expected not in (None, matched[0]):
            return None
        if scores and matched[0] in scores:
            best = max(scores.values())
            if best >= STRONG and best - scores[matched[0]] >= MARGIN:
                return None  # the code clearly belongs to another week; some students name files by other dates
        decided: str | None = matched[0]
        evidence.append(f"檔名 {week_date(matched[0])}")
    elif expected is not None:
        if expected not in possible or scores is None or scores.get(expected, 0.0) < STRONG:
            return None
        decided = expected
        evidence += [mark for mark in marks if ordinal(mark) is not None]
        evidence.append(f"像 {short(expected)} {round(scores[expected] * 100)}%")
    else:
        decided = by_similarity(possible, source_week, scores, evidence)
    return Placement(decided, tuple(evidence)) if decided else None


def by_similarity(possible: list[str], source_week: str, scores: dict[str, float] | None, evidence: list[str]) -> str | None:
    if not possible or scores is None:
        return None
    viable = [week for week in possible if week not in scores or scores[week] >= UNLIKE]
    measured = sorted(((scores[week], week) for week in viable if week in scores), reverse=True)
    if len(viable) == 1:
        week = viable[0]
        if week in scores:
            if scores[week] < STRONG:
                return None
            evidence.append(f"像 {short(week)} {round(scores[week] * 100)}%")
        elif week == source_week:
            evidence.append("其他可能週次都不像")
        else:
            return None  # nothing points at that week; it is only what is left
        return week
    if not viable or len(measured) < len(viable):
        return None  # a week without a reference is still possible
    (top, week), runner_up = measured[0], measured[1][0] if len(measured) > 1 else 0.0
    if top < STRONG or top - runner_up < MARGIN:
        return None
    evidence.append(f"像 {short(week)} {round(top * 100)}%")
    return week
