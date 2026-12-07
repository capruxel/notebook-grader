"""`nbgrader` command line. Without a subcommand it serves the review UI.

Data subcommands print JSON on stdout (errors: JSON on stderr, exit 1) so scripts and agents can
review and grade without the browser. Run `nbgrader <command> -h` for arguments.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import webbrowser
from pathlib import Path

from . import review
from .course import Course
from .notebooks import notebook_text
from .server import GraderServer, diff, notebook


def emit(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--course-root", type=Path, default=argparse.SUPPRESS, help="課程根目錄（預設：目前目錄）")
    common.add_argument("--roster", type=Path, default=argparse.SUPPRESS, help="名冊 CSV（相對課程根目錄；覆蓋 nbgrader.toml）")
    parser = argparse.ArgumentParser(prog="nbgrader", parents=[common], description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", metavar="<command>")

    def command(name: str, help: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, parents=[common], help=help, description=help)

    serve = command("serve", "啟動批改介面（預設指令）")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--no-browser", action="store_true")
    command("weeks", "列出作業週次（新到舊）")
    week = command("week", "某週每位學生的辨識狀態、檔案與成績")
    week.add_argument("week")
    week.add_argument("--student", help="只輸出此學號")
    week.add_argument("--files", action="store_true", help="一併輸出所有檔案的辨識證據")
    show = command("show", "以純文字顯示 notebook 的程式與已儲存輸出（不執行）")
    show.add_argument("path", help="相對課程根目錄的檔案路徑")
    show.add_argument("--json", action="store_true", help="輸出結構化 cells")
    compare = command("diff", "比對 notebook 與該週作業說明的程式差異")
    compare.add_argument("week")
    compare.add_argument("path")
    grade = command("grade", "寫入一位學生的成績與備註（補交超過上限只警告）")
    grade.add_argument("week")
    grade.add_argument("student_id")
    grade.add_argument("score", help="0–100；空字串清除")
    grade.add_argument("--note", default=None, help="備註；省略則保留原備註")
    assign = command("assign", "人工指定某檔案（可來自其他週）為學生該週作業")
    assign.add_argument("week")
    assign.add_argument("student_id")
    assign.add_argument("path")
    unassign = command("unassign", "取消人工指定（保留已存成績）")
    unassign.add_argument("week")
    unassign.add_argument("student_id")
    command("inbox", "尚未被任何週使用的 notebook（找補交），附建議週次")
    summary = command("summary", "學生 × 週次成績總覽，含補交標記")
    summary.add_argument("--csv", action="store_true", help="輸出 CSV（補交成績加註 *）")
    return parser


def open_course(args: argparse.Namespace) -> Course:
    return Course.open(getattr(args, "course_root", Path.cwd()), getattr(args, "roster", None))


def run(args: argparse.Namespace) -> int:
    course = open_course(args)
    command = args.command or "serve"
    if command == "serve":
        port = getattr(args, "port", 8000)
        server = GraderServer(course, port=port)
        url = f"http://127.0.0.1:{server.server_address[1]}"
        print(f"Notebook Grader: {url}  （課程：{course.root}）", flush=True)
        if not getattr(args, "no_browser", False):
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if command == "weeks":
        emit(course.weeks())
    elif command == "week":
        data = review.week_data(course, args.week)
        students = [s for s in data["students"] if not args.student or s["student_id"] == args.student]
        if args.student and not students:
            raise ValueError(f"學號不在名冊中：{args.student}")
        result: dict[str, object] = {"week": data["week"], "late_cap": data["late_cap"], "students": students}
        if args.files:
            result["files"] = [f for f in data["files"] if f["source_week"] == args.week or f["assigned_id"] in {s["student_id"] for s in students}]
        emit(result)
    elif command == "show":
        content = notebook(course, args.path)
        if args.json:
            emit(content)
        elif content.get("attachment"):
            print(f"{args.path}: 非 notebook 附件，不預覽")
        else:
            print(notebook_text(content))
    elif command == "diff":
        emit(diff(course, args.week, args.path))
    elif command == "grade":
        note = args.note
        if note is None:
            from .records import load_grades
            note = load_grades(course, args.week).get(args.student_id, {}).get("note", "")
        result = review.grade(course, args.week, args.student_id, args.score, note)
        emit(result)
        for warning in result["warnings"]:
            print(f"警告：{warning}", file=sys.stderr)
    elif command == "assign":
        review.assign(course, args.week, args.student_id, args.path)
        emit(next(s for s in review.week_data(course, args.week)["students"] if s["student_id"] == args.student_id))
    elif command == "unassign":
        review.assign(course, args.week, args.student_id, "")
        emit(next(s for s in review.week_data(course, args.week)["students"] if s["student_id"] == args.student_id))
    elif command == "inbox":
        emit(review.inbox(course))
    elif command == "summary":
        data = review.summary(course)
        if args.csv:
            writer = csv.writer(sys.stdout)
            writer.writerow(["姓名", "學號", *data["weeks"]])
            for row in data["students"]:
                writer.writerow([row["name"], row["student_id"], *(
                    cell["score"] + ("*" if cell["late"] else "") for cell in row["weeks"].values()
                )])
        else:
            emit(data)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


def entry() -> None:
    sys.exit(main())
