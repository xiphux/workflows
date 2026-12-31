"""Runs the audit's entry points against stand-ins for GitHub and pnpm."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tests.repository import RepositoryTest

ROOT = Path(__file__).resolve().parents[2]
# Reports one advisory for each line of the lockfile.
PNPM = f"""#!{sys.executable}
import json
print(json.dumps({{"advisories": {{
    id: {{"id": id, "github_advisory_id": id, "severity": "high", "module_name": "lib",
         "title": "Bad", "findings": [{{"dev": False, "paths": ["lib"]}}]}}
    for id in open("pnpm-lock.yaml").read().split()
}}}}))
"""


class Server(BaseHTTPRequestHandler):
    passed: str

    def do_GET(self):
        if "/jobs?" in self.path:
            answer = {"jobs": [{"name": "Checks", "conclusion": "success"}]}
        else:
            run = {"id": 1, "event": "push", "head_sha": self.passed}
            answer = {"workflow_runs": [{**run, "created_at": "2026", "html_url": "https://x"}]}
        data = json.dumps(answer).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class AuditTest(RepositoryTest):
    def setUp(self):
        super().setUp()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        tools = self.root / ".git" / "tools"
        tools.mkdir()
        (tools / "pnpm").write_text(PNPM)
        (tools / "pnpm").chmod(0o755)
        self.path = f"{tools}{os.pathsep}{os.environ['PATH']}"

    def run_action(self, name):
        self.output = self.root / ".git" / "output"
        env = {
            **os.environ,
            "PATH": self.path,
            "DEFAULT_BRANCH": "main",
            "GITHUB_ACTIONS": "true",
            "GITHUB_API_URL": self.url,
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_OUTPUT": str(self.output),
            "GITHUB_REF_NAME": "main",
            "GITHUB_REF_TYPE": "branch",
            "GITHUB_REPOSITORY": "owner/app",
            "GITHUB_RUN_ID": "2",
            "GITHUB_TOKEN": "test",
            "GITHUB_WORKFLOW_REF": "owner/app/.github/workflows/ci.yml@refs/heads/main",
            "GITHUB_WORKSPACE": str(self.root),
            "INPUT_WORKFLOWS": "ci.yml",
            "INPUT_JOB": "checks",
        }
        command = [sys.executable, "-I", ROOT / name / "run.py"]
        return subprocess.run(command, env=env, capture_output=True, text=True)

    def test_fails_only_on_what_was_added_since_the_last_pass(self):
        self.commit({"pnpm-lock.yaml": "GHSA-old"}, 3)
        Server.passed = self.git("rev-parse", "HEAD").strip()
        self.commit({"other": "1"}, 2)
        result = self.run_action("audit-dependencies")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("::warning title=Existing advisory::GHSA-old", result.stdout)

        # The commit that added it is HEAD's parent, but nothing passed on it.
        self.commit({"pnpm-lock.yaml": "GHSA-old GHSA-new"}, 1)
        self.commit({"other": "2"}, 0)
        result = self.run_action("audit-dependencies")
        self.assertEqual(result.returncode, 1)
        self.assertIn("::error title=New advisory::GHSA-new", result.stdout)
        self.assertIn("1 new and 1 existing", result.stdout)
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)

        self.assertEqual(self.run_action("audit-baseline").returncode, 0)
        self.assertEqual(self.output.read_text(), f"sha={Server.passed}\n")

    def test_shows_why_it_could_not_audit(self):
        self.commit({"readme": "1"}, 0)
        result = self.run_action("audit-dependencies")
        self.assertEqual(result.returncode, 1)
        self.assertIn("::error title=Audit failed::", result.stdout)
