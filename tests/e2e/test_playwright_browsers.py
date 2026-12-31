"""Runs the playwright-browsers action's script with stand-ins for the commands."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Each appends its call to $CALLS. No apt-get is left for pkill to find, and the
# first dpkg fails. With $STUCK, every dpkg runs into its time limit.
STUBS = {
    "sudo": """echo "sudo $*" >> "$CALLS"
case "$1" in
  tee) cat > "$CALLS.apt" ;;
  pkill) exit 1 ;;
  dpkg) [ "$(grep -c '^sudo dpkg' "$CALLS")" -gt 1 ] ;;
esac""",
    "timeout": """options=
if [ "$1" = -k ]; then options="$1 $2 "; shift 2; fi
echo "timeout $options$1" >> "$CALLS"
if [ "$1" = 60 ] && [ -n "$STUCK" ]; then exit 124; fi
shift
exec "$@\"""",
    "sleep": "",
}
PLAYWRIGHT = """if [ "$1" = --version ]; then echo "Version 1.66.1"; exit; fi
echo "playwright $*" >> "$CALLS"
[ "$(grep -c ^playwright "$CALLS")" -gt "$FAILURES" ]"""

APT_SETTINGS = """Acquire::Retries "3";
Acquire::http::Timeout "30";
DPkg::Lock::Timeout "120";
"""
SETTINGS = "sudo tee /etc/apt/apt.conf.d/90playwright-browsers"
ATTEMPT = ["timeout -k 15 180", "playwright install --with-deps chromium"]
STOP = ["sudo pkill -KILL -x apt-get", "timeout 60"]
REPAIR = "sudo dpkg --configure -a"


class PlaywrightBrowsersTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.calls = self.root / "calls"
        for name, body in STUBS.items():
            self.write(self.root / "bin" / name, body)
        self.write(self.root / "node_modules/.bin/playwright", PLAYWRIGHT)

    def write(self, path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/usr/bin/env bash\n{body}\n")
        path.chmod(0o755)

    def run_script(self, name, **variables):
        env = {
            **os.environ,
            "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}",
            "CALLS": str(self.calls),
            **variables,
        }
        return subprocess.run(
            ["bash", ROOT / "playwright-browsers" / name],
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        )

    def install(self, browsers, failures, stuck=""):
        result = self.run_script(
            "install.sh", BROWSERS=browsers, FAILURES=str(failures), STUCK=stuck
        )
        return result, self.calls.read_text().splitlines()

    def key(self, browsers):
        output = self.root / "output"
        output.touch()
        result = self.run_script(
            "key.sh", BROWSERS=browsers, ImageOS="ubuntu26", GITHUB_OUTPUT=str(output)
        )
        return result, output.read_text()

    def test_installs_every_browser_once(self):
        result, calls = self.install("chromium\nwebkit\n", failures=0)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        install = "playwright install --with-deps chromium webkit"
        self.assertEqual(calls, [SETTINGS, "timeout -k 15 180", install])

    def test_has_apt_retry_a_stalled_download(self):
        self.install("chromium", failures=0)
        self.assertEqual(Path(f"{self.calls}.apt").read_text(), APT_SETTINGS)

    def test_frees_the_lock_and_tries_again(self):
        result, calls = self.install("chromium", failures=2)
        self.assertEqual(result.returncode, 0)
        first = [*ATTEMPT, *STOP, REPAIR, REPAIR]
        second = [*ATTEMPT, *STOP, REPAIR]
        self.assertEqual(calls, [SETTINGS, *first, *second, *ATTEMPT])

    def test_tries_again_when_the_repair_does_not_finish(self):
        result, calls = self.install("chromium", failures=1, stuck="yes")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(calls, [SETTINGS, *ATTEMPT, *STOP, *ATTEMPT])

    def test_fails_after_three_attempts(self):
        result, calls = self.install("chromium", failures=9)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(sum(call.startswith("playwright") for call in calls), 3)
        self.assertIn("attempt 3 of 3", result.stdout)

    def test_key_has_the_image_the_version_and_every_browser(self):
        result, output = self.key("chromium\n  webkit\n")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(output, "key=playwright-ubuntu26-1.66.1-chromium-webkit\n")

    def test_key_needs_a_browser(self):
        result, output = self.key(" \n")
        self.assertEqual((result.returncode, output), (1, ""))
        self.assertIn("Name at least one browser", result.stdout)
