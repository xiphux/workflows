"""Runs the cleanups' entry points against a stand-in for GitHub."""

import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Server(BaseHTTPRequestHandler):
    answers: dict[str, object]
    deleted: list[str]

    def do_GET(self):
        answer = self.answers.get(self.path.split("?")[0])
        data = json.dumps(answer).encode()
        self.send_response(404 if answer is None else 200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_DELETE(self):
        self.deleted.append(self.path)
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


class CleanupsTest(unittest.TestCase):
    def setUp(self):
        Server.answers, Server.deleted = {}, []
        server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def run_action(self, name):
        env = {
            **os.environ,
            "GITHUB_ACTOR": "someone",
            "GITHUB_API_URL": self.url,
            "GITHUB_REPOSITORY": "Owner/app",
            "GITHUB_REPOSITORY_OWNER": "Owner",
            "GITHUB_TOKEN": "test",
            "INPUT_PACKAGE": "app",
            "REGISTRY_URL": self.url,
        }
        command = [sys.executable, "-I", ROOT / name / "run.py"]
        return subprocess.run(command, env=env, capture_output=True, text=True)

    def test_prunes_the_caches_of_closed_pull_requests(self):
        caches = [
            {"id": number, "ref": f"refs/pull/{number}/merge", "size_in_bytes": 1}
            for number in (1, 2)
        ]
        Server.answers = {
            "/repos/Owner/app/actions/caches": {"actions_caches": caches},
            "/repos/Owner/app/pulls": [{"number": 2}],
        }
        result = self.run_action("prune-pr-caches")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Server.deleted, ["/repos/Owner/app/actions/caches/1"])

    def test_fails_until_every_tagged_image_is_whole(self):
        Server.answers = {
            "/token": {"token": "t"},
            "/v2/owner/app/tags/list": {"tags": ["main"]},
            "/v2/owner/app/manifests/main": {"manifests": [{"digest": "sha256:a"}]},
        }
        result = self.run_action("ghcr-cleanup")
        self.assertEqual(result.returncode, 1)
        self.assertIn("::error::owner/app:main is broken", result.stdout)

        Server.answers["/v2/owner/app/manifests/sha256:a"] = {"layers": []}
        result = self.run_action("ghcr-cleanup")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
