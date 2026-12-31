"""A throwaway git repository whose commits have chosen dates."""

import os
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

NOW = datetime(2026, 6, 30, tzinfo=UTC)


class RepositoryTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.git("init", "-q", "-b", "main")

    def git(self, *args, days_ago=0):
        date = (NOW - timedelta(days=days_ago)).isoformat()
        identity = {
            f"GIT_{role}_{key}": value
            for role in ("AUTHOR", "COMMITTER")
            for key, value in {"NAME": "t", "EMAIL": "t@example.com", "DATE": date}.items()
        }
        env = {**os.environ, **identity, "GIT_CONFIG_GLOBAL": os.devnull}
        command = ["git", "-C", self.root, *args]
        return subprocess.run(
            command, check=True, env=env, stdout=subprocess.PIPE, text=True
        ).stdout

    def commit(self, files, days_ago, tag=None):
        for path, text in files.items():
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        self.git("add", ".")
        self.git("commit", "-q", "--allow-empty", "-m", "change", days_ago=days_ago)
        if tag:
            self.git("tag", tag)
