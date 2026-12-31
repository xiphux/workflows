"""Reads the action's inputs from the environment and runs the check."""

import os
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from shared.github import github_api

from .git import Repo
from .issue import published_releases, render, sync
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
    config = read_config(env)
    # A tag's run sees only the tagged commit. If the default branch has more,
    # that may still be waiting for a release.
    if env.get("GITHUB_REF_TYPE") == "tag" and not repo.is_head(f"origin/{env['DEFAULT_BRANCH']}"):
        print("The default branch is not at this tag: leaving the issue to the next check.")
        return
    token = env.get("GITHUB_TOKEN")
    api = None
    published = None
    if token:
        url = env.get("GITHUB_API_URL", "https://api.github.com")
        api = github_api(url, env["GITHUB_REPOSITORY"], token)
        # A project without GitHub releases goes by its tags alone.
        published = published_releases(api) or None
    if (
        env.get("GITHUB_REF_TYPE") == "tag"
        and published
        and env["GITHUB_REF_NAME"] not in published
    ):
        print("This tag has no GitHub release yet: leaving the issue to the next check.")
        return
    report = build(repo, config, datetime.now(UTC), published)
    if report is None:
        print("There is no release yet, so none can be due.")
    elif api:
        print(sync(report, api))
    else:
        print(render(report) if report.due else "No release is due.")
