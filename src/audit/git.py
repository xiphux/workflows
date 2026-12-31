"""Runs git in the caller's checkout."""

import os
import subprocess
from pathlib import Path


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    # Checkouts drop their credentials, so downloading LFS files would fail,
    # and nothing here reads one.
    env = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}
    return subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True)


def git(root: Path, *args: str) -> str:
    result = run(root, *args)
    if result.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.strip()


def is_shallow(root: Path) -> bool:
    return git(root, "rev-parse", "--is-shallow-repository") == "true"
