"""Reports an earlier pass, on which a project skips its checks.

Anything unexpected is a warning and no pass, not a failed step: the checks
then run, which is always safe, and an outage at GitHub does not stop a deploy.
"""

import os
from collections.abc import Mapping

from shared.annotations import annotate
from shared.github import github_api

from .evidence import Verdict, find_pass

TITLE = "Earlier pass"


def _find(env: Mapping[str, str]) -> Verdict:
    api = github_api(env["GITHUB_API_URL"], env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"])
    jobs = [line.strip() for line in env["INPUT_JOBS"].splitlines() if line.strip()]
    return find_pass(api, env, env["INPUT_WORKFLOWS"].split(), jobs)


def _report(verdict: Verdict, output: str) -> None:
    if not verdict.passed:
        print(f"The checks run: {verdict.reason}.")
        return
    lines = ["passed=true"]
    if verdict.jobs_passed:
        lines.append("jobs-passed=true")
    with open(output, "a") as file:
        file.write("\n".join(lines) + "\n")
    annotate("notice", TITLE, f"The checks are skipped: {verdict.reason}.")


def main() -> None:
    try:
        _report(_find(os.environ), os.environ["GITHUB_OUTPUT"])
    except Exception as error:
        notes = "\n".join(getattr(error, "__notes__", []))
        text = f"The checks run, since looking for one failed: {error!r}\n{notes}"
        annotate("warning", TITLE, text.strip())
