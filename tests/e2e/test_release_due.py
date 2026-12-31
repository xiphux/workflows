"""Runs the action's entry point against stand-ins for GitHub and OSV."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tests.unit.release_due.repository import RepositoryTest

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = '[package]\nname = "app"\n[dependencies]\nlib = "1"\n'
LOCK = """
[[package]]
name = "app"
version = "0.1.0"
dependencies = ["lib"]
[[package]]
name = "lib"
version = "{}"
"""


class Server(BaseHTTPRequestHandler):
    issues: list[dict]
    releases: list[dict]
    patches: list[dict]

    def _reply(self, value):
        data = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def do_GET(self):
        if self.path.startswith("/v1/vulns/"):
            self._reply({"id": "VULN-1"})
        else:
            self._reply(self.releases if "/releases?" in self.path else self.issues)

    def do_POST(self):
        body = self._body()
        if self.path == "/v1/querybatch":
            self._reply(
                {
                    "results": [
                        {"vulns": [{"id": "VULN-1"}]} if query["version"] == "1.0.0" else {}
                        for query in body["queries"]
                    ]
                }
            )
        else:
            if self.path.endswith("/issues"):
                self.issues.append({**body, "number": 1, "user": {"login": "github-actions[bot]"}})
            self._reply({"number": 1})

    def do_PATCH(self):
        self.patches.append(self._body())
        self._reply({})

    def log_message(self, *args):
        pass


class ReleaseDueTest(RepositoryTest):
    def setUp(self):
        super().setUp()
        Server.issues, Server.patches, Server.releases = [], [], []
        server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def run_action(self, **variables):
        env = {
            **os.environ,
            "GITHUB_WORKSPACE": str(self.root),
            "GITHUB_REPOSITORY": "owner/app",
            "GITHUB_TOKEN": "test",
            "GITHUB_API_URL": self.url,
            "OSV_API_URL": self.url,
            "INPUT_KIND": "binary",
            "GITHUB_REF_TYPE": "branch",
            **variables,
        }
        entry = ROOT / "release-due" / "run.py"
        return subprocess.run(
            [sys.executable, "-I", entry], env=env, check=True, capture_output=True, text=True
        ).stdout

    def test_opens_an_issue_and_closes_it_after_the_release(self):
        self.commit({"Cargo.toml": MANIFEST, "Cargo.lock": LOCK.format("1.0.0")}, 5, tag="v1.0.0")
        self.commit({"Cargo.lock": LOCK.format("1.0.1")}, 1)
        self.assertIn("Opened #1", self.run_action())
        self.assertIn("VULN-1", Server.issues[0]["body"])

        self.git("tag", "v1.0.1")
        self.assertIn("Closed #1", self.run_action())
        self.assertEqual(Server.patches[-1]["state"], "closed")

    def test_a_tag_closes_the_issue_only_at_the_tip_of_the_default_branch(self):
        self.commit({"Cargo.toml": MANIFEST, "Cargo.lock": LOCK.format("1.0.0")}, 5, tag="v1.0.0")
        self.commit({"Cargo.lock": LOCK.format("1.0.1")}, 1)
        self.run_action()
        on_tag = {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.1.0", "DEFAULT_BRANCH": "main"}
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

        self.git("checkout", "-q", "-b", "hotfix", "v1.0.0")
        self.commit({"fix": "1"}, 0, tag="v1.0.1")
        self.assertIn("leaving the issue", self.run_action(**on_tag))
        self.assertEqual(Server.patches, [])

        self.git("checkout", "-q", "main")
        self.git("tag", "v1.1.0")
        self.assertIn("Closed #1", self.run_action(**on_tag))

    def test_a_tag_whose_release_failed_leaves_the_issue_open(self):
        self.commit({"Cargo.toml": MANIFEST, "Cargo.lock": LOCK.format("1.0.0")}, 5, tag="v1.0.0")
        Server.releases = [{"tag_name": "v1.0.0", "draft": False}]
        self.commit({"Cargo.lock": LOCK.format("1.0.1")}, 1)
        self.assertIn("Opened #1", self.run_action())

        self.git("tag", "v1.0.1")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        Server.releases.append({"tag_name": "v1.0.1", "draft": True})
        self.assertIn("up to date", self.run_action())
        on_tag = {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.0.1", "DEFAULT_BRANCH": "main"}
        self.assertIn("no GitHub release yet", self.run_action(**on_tag))
        self.assertEqual(Server.patches, [])

        Server.releases[-1]["draft"] = False
        self.assertIn("Closed #1", self.run_action())

    def test_a_failed_release_leaves_its_changelog_entries_waiting(self):
        released = "## v1.0.0\n\n- One\n"
        files = {"Cargo.toml": MANIFEST, "Cargo.lock": LOCK.format("1.0.1")}
        self.commit({**files, "CHANGELOG.md": f"## Unreleased\n\n{released}"}, 50, tag="v1.0.0")
        Server.releases = [{"tag_name": "v1.0.0", "draft": False}]
        self.commit({"CHANGELOG.md": f"## Unreleased\n\n- Two\n\n{released}"}, 40)
        self.assertIn("Opened #1", self.run_action())

        versioned = f"## Unreleased\n\n## v1.1.0\n\n- Two\n\n{released}"
        self.commit({"CHANGELOG.md": versioned}, 0, tag="v1.1.0")
        self.assertIn("up to date", self.run_action())
        self.assertEqual(Server.patches, [])

        Server.releases.append({"tag_name": "v1.1.0", "draft": False})
        self.assertIn("Closed #1", self.run_action())
