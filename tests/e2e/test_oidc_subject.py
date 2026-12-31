"""Runs the oidc-subject action's entry point against a stand-in for GitHub."""

import base64
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUBJECT = "repo:someone/app:ref:refs/heads/main"
CLAIMS = {
    "sub": SUBJECT,
    "aud": "https://cloud.example/a&b",
    "ref": "refs/heads/main",
    "environment": "staging",
    "event_name": "workflow_dispatch",
    "job_workflow_ref": "someone/app/.github/workflows/oidc.yml@refs/heads/main",
    "repository": "someone/app",
    "repository_id": "1",
    "repository_owner_id": "2",
}
SETTINGS = {"use_default": True}
PAYLOAD = base64.urlsafe_b64encode(json.dumps({**CLAIMS, "jti": "secret"}).encode()).decode()
TOKEN = f"header.{PAYLOAD.rstrip('=')}.signature"


class Server(BaseHTTPRequestHandler):
    ANSWERS = {  # noqa: RUF012
        ("/token?v=1&audience=https%3A%2F%2Fcloud.example%2Fa%26b", "Bearer request"): {
            "value": TOKEN
        },
        ("/repos/someone/app/actions/oidc/customization/sub", "Bearer github"): SETTINGS,
    }

    def do_GET(self):
        answer = self.ANSWERS.get((self.path, self.headers["Authorization"]))
        data = json.dumps(answer).encode()
        self.send_response(200 if answer else 404)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class OidcSubjectTest(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def run_action(self, **variables):
        env = {
            **os.environ,
            "GITHUB_API_URL": self.url,
            "GITHUB_REPOSITORY": "someone/app",
            "GITHUB_TOKEN": "github",
            "INPUT_AUDIENCE": CLAIMS["aud"],
            **variables,
        }
        command = [sys.executable, "-I", ROOT / "oidc-subject" / "run.py"]
        return subprocess.run(command, env=env, capture_output=True, text=True)

    def test_prints_the_claims_and_masks_the_token(self):
        result = self.run_action(
            ACTIONS_ID_TOKEN_REQUEST_URL=f"{self.url}/token?v=1",
            ACTIONS_ID_TOKEN_REQUEST_TOKEN="request",
        )
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        expected = [
            f"::add-mask::{TOKEN}",
            "The token's claims:",
            json.dumps(CLAIMS, indent=2),
            "The repository's settings for the subject:",
            json.dumps(SETTINGS, indent=2),
        ]
        self.assertEqual(result.stdout, "\n".join(expected) + "\n")

    def test_says_which_permission_is_missing(self):
        result = self.run_action(ACTIONS_ID_TOKEN_REQUEST_URL="")
        self.assertEqual(result.returncode, 1)
        self.assertIn("id-token: write", result.stdout)
