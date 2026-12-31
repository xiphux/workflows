"""Checks CHANGELOG.md, and writes a release's notes from it.

GitHub can write notes itself, but it lists pull requests, and cannot tell a
change worth knowing about from one that is not.
"""

import os
import sys
from collections.abc import Mapping
from pathlib import Path

from shared.annotations import annotate
from shared.changelog import read_lines, read_sections

from .check import check, check_versions
from .notes import release_notes
from .versions import is_prerelease, manifest_version

TITLE = "Changelog"
FILE = "CHANGELOG.md"


def run(env: Mapping[str, str]) -> bool:
    """Whether nothing is wrong. Writes the notes if so, given a tag."""
    root = Path(env.get("GITHUB_WORKSPACE") or ".")
    text = (root / FILE).read_text(encoding="utf-8")
    tag = env.get("INPUT_TAG", "")
    manifests = env.get("INPUT_MANIFESTS", "package.json").split()
    versions = {path: manifest_version(root / path) for path in manifests}
    sections = read_sections(read_lines(text)[0])

    problems = check(text)
    for problem in problems:
        annotate("error", TITLE, f"{FILE}:{problem.line}: {problem.text}", FILE, problem.line)
    mismatches = check_versions(sections, versions, tag)
    for mismatch in mismatches:
        annotate("error", TITLE, mismatch)
    if problems or mismatches:
        return False

    if tag:
        server = env.get("GITHUB_SERVER_URL", "https://github.com")
        url = f"{server}/{env['GITHUB_REPOSITORY']}"
        _write(release_notes(sections, tag, url, env.get("INPUT_IMAGE", "")), tag, env)
    else:
        print(f"{FILE} is well formed.")
    return True


def _write(notes: str, tag: str, env: Mapping[str, str]) -> None:
    """Leave the notes for the steps that follow, or print them outside Actions."""
    if "GITHUB_OUTPUT" not in env:
        print(notes, end="")
        return
    path = Path(env["RUNNER_TEMP"]) / "release-notes.md"
    path.write_text(notes, encoding="utf-8")
    with open(env["GITHUB_OUTPUT"], "a") as output:
        output.write(f"notes={path}\n")
        output.write(f"prerelease={'true' if is_prerelease(tag) else 'false'}\n")


def main() -> None:
    try:
        passed = run(os.environ)
    except (OSError, ValueError) as error:
        annotate("error", TITLE, error)
        passed = False
    sys.exit(0 if passed else 1)
