"""Runs the changelog action's entry point as a step would."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHANGELOG = "# Changelog\n\n## Unreleased\n\n## v1.0.0\n\n- The first\n  release.\n"


class ChangelogTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.output = self.root / "output"
        self.write("CHANGELOG.md", CHANGELOG)
        self.write("package.json", '{"version": "1.0.0"}')

    def write(self, name, text):
        (self.root / name).write_text(text)

    def run_action(self, **inputs):
        env = {
            **os.environ,
            "GITHUB_OUTPUT": str(self.output),
            "GITHUB_REPOSITORY": "someone/app",
            "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_WORKSPACE": str(self.root),
            "RUNNER_TEMP": str(self.root),
            "INPUT_IMAGE": "",
            "INPUT_MANIFESTS": "package.json",
            "INPUT_TAG": "",
            **inputs,
        }
        command = [sys.executable, "-I", ROOT / "changelog" / "run.py"]
        return subprocess.run(command, env=env, capture_output=True, text=True)

    def test_checks_the_file(self):
        result = self.run_action()
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertFalse(self.output.exists())

    def test_writes_the_notes_of_a_tag(self):
        result = self.run_action(INPUT_TAG="v1.0.0")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        path = self.root / "release-notes.md"
        self.assertEqual(self.output.read_text(), f"notes={path}\nprerelease=false\n")
        self.assertTrue(path.read_text().startswith("- The first release.\n"))

    def test_a_problem_fails_and_writes_nothing(self):
        self.write("CHANGELOG.md", CHANGELOG + "\n##v0.9.0\n")
        result = self.run_action(INPUT_TAG="v1.0.0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("::error file=CHANGELOG.md,line=10,title=Changelog::", result.stdout)
        self.assertFalse(self.output.exists())

    def test_a_tag_that_is_not_the_version_fails(self):
        result = self.run_action(INPUT_TAG="v1.0.1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("package.json is at 1.0.0, but the tag is v1.0.1", result.stdout)

    def test_a_tag_without_a_section_fails_with_no_manifest(self):
        result = self.run_action(INPUT_TAG="v1.0.1", INPUT_MANIFESTS="")
        self.assertEqual(result.returncode, 1)
        self.assertIn('no "## v1.0.1" section', result.stdout)
        self.assertFalse(self.output.exists())

    def test_says_which_file_is_missing(self):
        for name in ("package.json", "CHANGELOG.md"):
            with self.subTest(name=name):
                (self.root / name).unlink()
                result = self.run_action()
                self.assertEqual(result.returncode, 1)
                self.assertIn("::error title=Changelog::", result.stdout)
                self.assertIn(name, result.stdout)
