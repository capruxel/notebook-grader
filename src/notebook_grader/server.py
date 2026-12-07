"""Local HTTP server for the review UI. JSON API mirrors the CLI subcommands."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import review
from .course import Course
from .notebooks import notebook_diff, read_notebook, reference_notebook

STATIC = Path(__file__).resolve().parent / "static"
CONTENT_TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}


def diff(course: Course, week: str, relative_path: str) -> dict[str, object]:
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
    path = course.homework_file(relative_path)
    if path.suffix.lower() != ".ipynb":
        return {"path": course.relative(path), "cells": [], "attachment": True}
    return read_notebook(course, path)


class Handler(BaseHTTPRequestHandler):
    server: GraderServer

    def send_body(self, body: bytes, content_type: str, status: int = HTTPStatus.OK) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, value: object, status: int = HTTPStatus.OK) -> None:
        self.send_body(json.dumps(value, ensure_ascii=False).encode(), "application/json", status)

    def do_GET(self) -> None:
        course = self.server.course
        parsed = urlparse(self.path)
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        try:
            if parsed.path == "/" or parsed.path.startswith("/static/"):
                name = "index.html" if parsed.path == "/" else parsed.path.removeprefix("/static/")
                file = (STATIC / name).resolve()
                if not file.is_relative_to(STATIC) or not file.is_file():
                    self.send_json({"error": "找不到路徑"}, HTTPStatus.NOT_FOUND)
                    return
                self.send_body(file.read_bytes(), CONTENT_TYPES.get(file.suffix, "application/octet-stream"))
            elif parsed.path == "/api/weeks":
                self.send_json(course.weeks())
            elif parsed.path == "/api/week":
                self.send_json(review.week_data(course, query["week"]))
            elif parsed.path == "/api/notebook":
                self.send_json(notebook(course, query["path"]))
            elif parsed.path == "/api/diff":
                self.send_json(diff(course, query["week"], query["path"]))
            elif parsed.path == "/api/inbox":
                self.send_json(review.inbox(course))
            elif parsed.path == "/api/summary":
                self.send_json(review.summary(course))
            else:
                self.send_json({"error": "找不到路徑"}, HTTPStatus.NOT_FOUND)
        except KeyError as error:
            self.send_json({"error": f"缺少參數 {error}"}, HTTPStatus.BAD_REQUEST)
        except ValueError as error:
            self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    def do_POST(self) -> None:
        course = self.server.course
        try:
            length = int(self.headers.get("Content-Length", "0"))
            request = json.loads(self.rfile.read(length))
            if self.path == "/api/selection":
                review.assign(course, request["week"], request["student_id"], request["path"])
                self.send_json(review.week_data(course, request["week"]))
            elif self.path == "/api/score":
                self.send_json(review.grade(course, request["week"], request["student_id"], request["score"], request.get("note", "")))
            else:
                self.send_json({"error": "找不到路徑"}, HTTPStatus.NOT_FOUND)
        except KeyError as error:
            self.send_json({"error": f"缺少參數 {error}"}, HTTPStatus.BAD_REQUEST)
        except (ValueError, json.JSONDecodeError) as error:
            self.send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)

    def log_message(self, format: str, *args: object) -> None:
        pass


class GraderServer(ThreadingHTTPServer):
    def __init__(self, course: Course, host: str = "127.0.0.1", port: int = 8000):
        self.course = course
        super().__init__((host, port), Handler)
