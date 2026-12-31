"""Reads the action's inputs from the environment and runs the check."""

import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from .git import Repo
from .issue import github_api, render, sync
from .report import Config, build

# The kinds that an input means something for, where that is not all of them.
APPLIES_TO = {
    "bundled": ("binary", "image"),
    "manifests": ("library",),
    "image": ("image",),
    "branch-tag": ("image",),
}


def read_config(env: Mapping[str, str]) -> Config:
    kind = env.get("INPUT_KIND", "")
    for name, kinds in APPLIES_TO.items():
        variable = "INPUT_" + name.upper().replace("-", "_")
        if env.get(variable, "").strip() and kind not in kinds:
            raise ValueError(f"{name} is for kind {' or '.join(kinds)}, not {kind!r}")

    def lines(name: str) -> list[str]:
        return env.get(name, "").split()

    repository = env.get("GITHUB_REPOSITORY", "")
    return Config(
        kind=kind,
        bundled=lines("INPUT_BUNDLED"),
        paths=lines("INPUT_PATHS"),
        manifests=lines("INPUT_MANIFESTS") or ["package.json"],
        image=env.get("INPUT_IMAGE") or f"ghcr.io/{repository.lower()}",
        branch_tag=env.get("INPUT_BRANCH_TAG") or "main",
        max_age_days=int(env.get("INPUT_MAX_AGE_DAYS") or 30),
    )


def main() -> None:
    env = os.environ
    repo = Repo(Path(env.get("GITHUB_WORKSPACE") or "."))
    report = build(repo, read_config(env), datetime.now(UTC))
    if report is None:
        print("There is no release yet, so none can be due.")
        return
    token = env.get("GITHUB_TOKEN")
    if token:
        url = env.get("GITHUB_API_URL", "https://api.github.com")
        print(sync(report, github_api(url, env["GITHUB_REPOSITORY"], token)))
    else:
        print(render(report) if report.due else "No release is due.")
