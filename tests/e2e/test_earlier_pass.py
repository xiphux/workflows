"""Runs the earlier-pass action's entry point against a stand-in for GitHub."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = {
    "id": 1,
    "event": "pull_request",
    "head_sha": "head",
    "conclusion": "success",
    "run_started_at": "2026-01-01",
    "html_url": "https://x/1",
}


class Server(BaseHTTPRequestHandler):
    ANSWERS = {  # noqa: RUF012
        "/git/commits/merge": {"tree": {"sha": "t"}, "parents": [{"sha": "base"}, {"sha": "head"}]},
        "/git/commits/head": {"tree": {"sha": "t"}, "parents": []},
        "/compare/base...head?per_page=1": {"behind_by": 0},
        "/actions/workflows/ci.yml/runs?head_sha=merge&event=push&per_page=100": {
            "workflow_runs": []
        },
        "/actions/workflows/ci.yml/runs?head_sha=head&event=pull_request&per_page=100": {
            "workflow_runs": [RUN]
        },
        "/actions/runs/1/jobs?per_page=100": {
            "jobs": [{"name": "test (24)", "conclusion": "success"}]
        },
    }

    def do_GET(self):
        answer = self.ANSWERS.get(self.path.removeprefix("/repos/someone/app"))
        data = json.dumps(answer or {"message": "Not Found"}).encode()
        self.send_response(200 if answer else 404)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class EarlierPassTest(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def run_action(self, **variables):
        with tempfile.NamedTemporaryFile("r") as output:
            env = {
                **os.environ,
                "GITHUB_API_URL": self.url,
                "GITHUB_REPOSITORY": "someone/app",
                "GITHUB_TOKEN": "token",
                "GITHUB_OUTPUT": output.name,
                "GITHUB_RUN_ATTEMPT": "1",
                "GITHUB_RUN_ID": "99",
                "GITHUB_EVENT_NAME": "push",
                "GITHUB_REF_TYPE": "branch",
                "GITHUB_REF_NAME": "main",
                "GITHUB_SHA": "merge",
                "DEFAULT_BRANCH": "main",
                "INPUT_WORKFLOWS": "ci.yml",
                "INPUT_JOBS": "",
                **variables,
            }
            command = [sys.executable, "-I", ROOT / "earlier-pass" / "run.py"]
            result = subprocess.run(command, env=env, capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            return result.stdout, output.read()

    def test_reports_a_pass(self):
        log, output = self.run_action(INPUT_JOBS="\n  test (24)\n")
        self.assertIn("::notice title=Earlier pass::The checks are skipped", log)
        self.assertEqual(output, "passed=true\njobs-passed=true\n")

    def test_reports_a_pass_without_the_jobs(self):
        _, output = self.run_action(INPUT_JOBS="test (22)\ntest (24)")
        self.assertEqual(output, "passed=true\n")

    def test_reports_nothing_without_a_pass(self):
        log, output = self.run_action(GITHUB_RUN_ATTEMPT="2")
        self.assertIn("The checks run: a re-run", log)
        self.assertEqual(output, "")

    def test_warns_and_reports_nothing_when_it_cannot_tell(self):
        for variables in (
            {"INPUT_WORKFLOWS": "missing.yml"},
            {"INPUT_WORKFLOWS": ""},
            {"GITHUB_SHA": "unknown"},
            {"GITHUB_API_URL": "nowhere"},
            {"GITHUB_OUTPUT": "/missing/output"},
        ):
            log, output = self.run_action(**variables)
            self.assertIn("::warning title=Earlier pass::The checks run", log)
            self.assertEqual(len(log.splitlines()), 1)
            self.assertEqual(output, "")
