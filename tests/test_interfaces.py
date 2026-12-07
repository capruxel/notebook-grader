import contextlib
import io
import json
import threading
import unittest
import urllib.error
import urllib.request

from helpers import CourseCase

from notebook_grader import review
from notebook_grader.cli import main
from notebook_grader.course import Course
from notebook_grader.server import GraderServer


class CliTest(CourseCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["--course-root", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def test_grading_round_trip(self):
        late = self.notebook("w2", "D1234567_第一週.ipynb", "print('late')")
        code, out, _ = self.run_cli("weeks")
        self.assertEqual((code, json.loads(out)), (0, ["w3", "w2", "w1"]))
        code, out, _ = self.run_cli("assign", "w1", "D1234567", late)
        self.assertEqual(json.loads(out)["late_reason"], "later_week")
        code, out, err = self.run_cli("grade", "w1", "D1234567", "88", "--note", "補交")
        self.assertEqual(json.loads(out)["score"], "88")
        self.assertIn("最高 70 分", err)
        code, out, _ = self.run_cli("grade", "w1", "D1234567", "60")
        self.assertEqual(json.loads(out)["note"], "補交")  # note kept when --note omitted
        code, out, _ = self.run_cli("week", "w1", "--student", "D1234567")
        self.assertEqual(json.loads(out)["students"][0]["score"], "60")
        code, out, _ = self.run_cli("show", late)
        self.assertIn("print('late')", out)
        code, out, _ = self.run_cli("summary", "--csv")
        self.assertIn("甲同學,D1234567,60*,,", out)
        code, out, _ = self.run_cli("unassign", "w1", "D1234567")
        self.assertIsNone(json.loads(out)["selection"])

    def test_options_after_subcommand_and_errors(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["weeks", "--course-root", str(self.root)])
        self.assertEqual(code, 0)
        code, _, err = self.run_cli("grade", "w1", "D1234567", "120")
        self.assertEqual(code, 1)
        self.assertIn("error", json.loads(err))


class ServerTest(CourseCase):
    def setUp(self):
        super().setUp()
        self.notebook("w1", "D1234567.ipynb")
        self.server = GraderServer(Course.open(self.root), port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as response:
            return response.status, response.read().decode()

    def test_static_and_api(self):
        status, page = self.get("/")
        self.assertIn('/static/app.js', page)
        self.assertEqual(self.get("/static/app.js")[0], 200)
        self.assertEqual(json.loads(self.get("/api/weeks")[1]), ["w3", "w2", "w1"])
        self.assertEqual(json.loads(self.get("/api/inbox")[1]), [])
        request = urllib.request.Request(
            self.base + "/api/score", method="POST",
            data=json.dumps({"week": "w1", "student_id": "D1234567", "score": "90"}).encode(),
        )
        with urllib.request.urlopen(request) as response:
            self.assertEqual(json.loads(response.read())["score"], "90")
        review.grade(Course.open(self.root), "w1", "D1234567", "90", "保留")
        with urllib.request.urlopen(request) as response:  # same payload, no "note" key
            self.assertEqual(json.loads(response.read())["note"], "保留")

    def test_refuses_paths_outside_homework_and_static(self):
        for path in ("/static/../cli.py", "/static/%2e%2e/cli.py", "/api/notebook?path=docs/roster.csv", "/api/notebook?path=../x"):
            with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError):
                self.get(path)


if __name__ == "__main__":
    unittest.main()
