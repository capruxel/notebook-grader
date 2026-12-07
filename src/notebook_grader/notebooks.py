"""Read stored notebook contents and compare code. Notebooks are never executed."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import cast

from .course import Course


def text(value: object) -> str:
    return "".join(map(str, value)) if isinstance(value, list) else str(value or "")


def raw_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8-sig", errors="replace")


def normalize_output(output: dict[str, object]) -> dict[str, object]:
    kind = output.get("output_type")
    if kind == "stream":
        return {"kind": "stream", "name": output.get("name", "stdout"), "text": text(output.get("text"))}
    if kind == "error":
        return {"kind": "error", "text": text(output.get("traceback")) or f"{output.get('ename', '')}: {output.get('evalue', '')}"}
    raw_data = output.get("data")
    if not isinstance(raw_data, dict):
        return {"kind": "result", "plain": ""}
    data = cast(dict[str, object], raw_data)
    rendered: dict[str, object] = {"kind": "result", "plain": text(data.get("text/plain"))}
    for mime in ("image/png", "image/jpeg", "text/html"):
        if mime in data:
            rendered[mime] = text(data[mime])
    return rendered


def read_notebook(course: Course, path: Path) -> dict[str, object]:
    """Cells with normalized saved outputs, or `{"error": ...}` when the file is not a notebook."""
    try:
        notebook = json.loads(path.read_text(encoding="utf-8"))
        cells = notebook.get("cells", [])
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError) as error:
        return {"path": course.relative(path), "error": f"無法解析 notebook：{error}"}
    return {
        "path": course.relative(path),
        "cells": [
            {
                "type": cell.get("cell_type", "unknown"),
                "source": text(cell.get("source")),
                "outputs": [normalize_output(output) for output in cell.get("outputs", [])],
            }
            for cell in cells
        ],
    }


@dataclass(frozen=True)
class Summary:
    """What matching needs from a notebook, without embedded images."""

    valid: bool
    searchable: str  # cell sources, text outputs and metadata; empty when invalid
    code: tuple[str, ...]


_cache: dict[tuple[str, int, int], Summary] = {}
_lock = threading.Lock()


def summarize(path: Path) -> Summary:
    """Parse a notebook once per (path, mtime, size); the server reuses results across requests."""
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    with _lock:
        if key in _cache:
            return _cache[key]
    try:
        notebook = json.loads(path.read_text(encoding="utf-8"))
        cells = notebook.get("cells", [])
        parts = [json.dumps(notebook.get("metadata", {}), ensure_ascii=False)]
        code: list[str] = []
        for cell in cells:
            source = text(cell.get("source"))
            parts.append(source)
            if cell.get("cell_type") == "code":
                code.extend(source.splitlines())
            for output in cell.get("outputs", []):
                data = output.get("data") if isinstance(output.get("data"), dict) else {}
                parts.append(text(output.get("text")) + text(data.get("text/plain")) + text(output.get("evalue")))
        summary = Summary(True, "\n".join(parts), tuple(code))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError, TypeError):
        summary = Summary(False, "", ())
    with _lock:
        _cache[key] = summary
    return summary


def is_valid(course: Course, path: Path) -> bool:
    return summarize(path).valid


def code_lines(path: Path) -> list[str]:
    summary = summarize(path)
    if not summary.valid:
        raise ValueError(f"無法解析 notebook：{path.name}")
    return list(summary.code)


def reference_notebook(course: Course, week: str) -> Path | None:
    """The single top-level `*_title.ipynb` of a week, or None when absent or ambiguous."""
    notebooks = sorted((course.homework / week).glob("*" + course.settings.reference_suffix))
    return notebooks[0] if len(notebooks) == 1 else None


def similarity(expected: list[str], actual: list[str]) -> float:
    """Share of code lines in common, 0..1; used only as a hint for which week a file belongs to."""
    expected_set = [line.strip() for line in expected if line.strip()]
    actual_set = [line.strip() for line in actual if line.strip()]
    if not expected_set or not actual_set:
        return 0.0
    return SequenceMatcher(None, expected_set, actual_set, autojunk=False).ratio()


_scores: dict[tuple[tuple[str, int, int], tuple[str, int, int]], float] = {}


def _stat_key(path: Path) -> tuple[str, int, int]:
    stat = path.stat()
    return str(path), stat.st_mtime_ns, stat.st_size


def cached_similarity(reference: Path, notebook: Path) -> float | None:
    """`similarity` of two notebook files, cached by (path, mtime, size); None if either is unreadable."""
    key = (_stat_key(reference), _stat_key(notebook))
    with _lock:
        if key in _scores:
            return _scores[key]
    expected, actual = summarize(reference), summarize(notebook)
    if not (expected.valid and actual.valid):
        return None
    score = round(similarity(list(expected.code), list(actual.code)), 2)
    with _lock:
        _scores[key] = score
    return score


def notebook_diff(course: Course, reference: Path, submission: Path) -> dict[str, object]:
    expected, actual = code_lines(reference), code_lines(submission)
    rows: list[dict[str, object]] = []
    changes = 0
    for group_index, group in enumerate(SequenceMatcher(None, expected, actual, autojunk=False).get_grouped_opcodes(2)):
        if group_index:
            rows.append({"gap": True})
        for tag, start_expected, end_expected, start_actual, end_actual in group:
            for offset in range(max(end_expected - start_expected, end_actual - start_actual)):
                expected_index, actual_index = start_expected + offset, start_actual + offset
                expected_present, actual_present = expected_index < end_expected, actual_index < end_actual
                rows.append({
                    "reference": {"number": expected_index + 1 if expected_present else None, "text": expected[expected_index] if expected_present else "", "kind": "removed" if tag in ("delete", "replace") else "same"},
                    "student": {"number": actual_index + 1 if actual_present else None, "text": actual[actual_index] if actual_present else "", "kind": "added" if tag in ("insert", "replace") else "same"},
                })
                changes += tag != "equal"
    return {"reference_path": course.relative(reference), "rows": rows, "changes": changes}


def notebook_text(notebook: dict[str, object], max_output: int = 4000) -> str:
    """Plain-text rendering for terminals and agents; images are summarized, not embedded."""
    if "error" in notebook:
        return str(notebook["error"])
    parts: list[str] = []
    for index, cell in enumerate(cast(list[dict[str, object]], notebook["cells"]), 1):
        parts.append(f"### cell {index} [{cell['type']}]\n{cell['source']}")
        for output in cast(list[dict[str, object]], cell["outputs"]):
            body = str(output.get("text") or output.get("plain") or "")
            if len(body) > max_output:
                body = body[:max_output] + f"\n…（截斷，共 {len(body)} 字元）"
            images = [mime for mime in ("image/png", "image/jpeg") if mime in output]
            label = "error" if output["kind"] == "error" else "output"
            parts.append(f"--- {label}{' + ' + ', '.join(images) if images else ''}\n{body}".rstrip())
    return "\n\n".join(parts)
