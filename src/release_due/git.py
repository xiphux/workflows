"""Reads a repository at a given commit, without touching its working tree."""

import posixpath
import subprocess
from collections.abc import Container
from datetime import datetime
from pathlib import Path


class Repo:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _run(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.root), *args],
            check=True,
            stdout=subprocess.PIPE,
            encoding="utf-8",
        ).stdout

    def is_shallow(self) -> bool:
        return self._run("rev-parse", "--is-shallow-repository").strip() == "true"

    def last_release(self, published: Container[str] | None = None) -> str | None:
        """The nearest version tag reachable from HEAD, with or without a "v".

        Given the published ones, any other tag is passed over.
        """
        tags = self._run("tag", "--merged", "HEAD", "--list", "v[0-9]*.*.*", "[0-9]*.*.*").split()
        matches = [f"--match={tag}" for tag in tags if published is None or tag in published]
        if not matches:
            return None
        return self._run("describe", "--tags", "--abbrev=0", *matches, "HEAD").strip()

    def is_head(self, ref: str) -> bool:
        head, commit = self._run("rev-parse", "HEAD", f"{ref}^{{commit}}").split()
        return head == commit

    def commit_date(self, ref: str) -> str:
        return self._run("log", "-1", "--format=%cs", ref).strip()

    def commit_before(self, moment: datetime, since: str) -> str | None:
        """What the branch held at `moment`, or None if `since` is newer than that."""
        commit = self._run(
            "rev-list", "-1", "--first-parent", f"--before={moment.isoformat()}", "HEAD"
        ).strip()
        if not commit:
            return None
        base = self._run("merge-base", since, commit).strip()
        released = self._run("rev-parse", f"{since}^{{commit}}").strip()
        return commit if base == released else None

    def read(self, ref: str, path: str) -> str | None:
        """A file's text at `ref`, or None if it is not there."""
        if not self._run("ls-tree", ref, "--", path).strip():
            return None
        return self._run("show", f"{ref}:{path}")

    def object_id(self, ref: str, path: str) -> str | None:
        """The hash of a file or directory at `ref`: equal hashes, equal content."""
        path = posixpath.normpath(path)
        if path == ".":
            return self._run("rev-parse", f"{ref}^{{tree}}").strip()
        entry = self._run("ls-tree", ref, "--", path)
        return entry.split()[2] if entry.strip() else None
