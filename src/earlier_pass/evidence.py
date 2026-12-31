"""Decides whether a run's files already passed the project's checks.

Two things prove it. The commit's own run on a push passed, as when a release
tags a commit of the default branch. Or the commit merges a pull request that
passed, and changed nothing in it: then the two have the same files, and the
pull request's run tested them, since it had all of the default branch already.
That holds for a pull request that was always for the default branch, which a
run does not record: the workflows have to run for no others.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import quote, urlencode

from shared.github import Api


@dataclass(frozen=True)
class Verdict:
    passed: bool
    reason: str
    # Whether that includes the jobs a pull request's run may leave out
    jobs_passed: bool = False


def _no(reason: str) -> Verdict:
    return Verdict(False, reason)


def _latest_runs(api: Api, workflows: list[str], sha: str, event: str, own_id: str) -> list[dict]:
    """The latest run of each workflow that has one, other than this run."""
    latest = []
    query = urlencode({"head_sha": sha, "event": event, "per_page": 100})
    for workflow in workflows:
        answer = api("GET", f"/actions/workflows/{quote(workflow, safe='')}/runs?{query}")
        runs = [
            each
            for each in answer["workflow_runs"]
            if each["head_sha"] == sha and each["event"] == event and str(each["id"]) != own_id
        ]
        if runs:
            latest.append(max(runs, key=lambda each: each["run_started_at"]))
    return latest


def _failure(runs: list[dict]) -> str | None:
    """The run that did not pass, described, or None if they all did."""
    for each in runs:
        if each["conclusion"] != "success":
            return f"{each['html_url']} ended as {each['conclusion'] or 'nothing yet'}"
    return None


def _missing_job(api: Api, runs: list[dict], jobs: list[str]) -> str | None:
    """The first of `jobs` that did not run and pass in `runs`."""
    ran = [
        each
        for run in runs
        for each in api("GET", f"/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
    ]
    for job in jobs:
        # A job in a called workflow is named "caller / job".
        found = [each for each in ran if each["name"].split(" / ")[-1] == job]
        if not found or any(each["conclusion"] != "success" for each in found):
            return job
    return None


def _merged_pass(api: Api, commit: str, workflows: list[str], jobs: list[str], own_id: str):
    """What the pull request that `commit` merges proves about it."""
    merge = api("GET", f"/git/commits/{commit}")
    parents = [each["sha"] for each in merge["parents"]]
    if len(parents) != 2:
        return _no(f"{commit} has no earlier run, and merges no pull request")
    base, head = parents
    if api("GET", f"/git/commits/{head}")["tree"]["sha"] != merge["tree"]["sha"]:
        return _no(f"the merge changed the files of {head}, so nothing tested the result")
    # Equal files are not enough. The default branch may have undone, before
    # the merge, a change that the pull request was tested with.
    if api("GET", f"/compare/{base}...{head}?per_page=1")["behind_by"] != 0:
        return _no(f"{head} was behind the default branch when it was merged")
    runs = _latest_runs(api, workflows, head, "pull_request", own_id)
    if not runs:
        return _no(f"{head} has no run on a pull request")
    if failure := _failure(runs):
        return _no(failure)
    reason = f"the files are those of {head}, which passed: {runs[0]['html_url']}"
    missing = _missing_job(api, runs, jobs)
    if missing:
        return Verdict(True, f"{reason}. It did not run {missing!r}, so `jobs` have to run")
    return Verdict(True, reason, jobs_passed=True)


def find_pass(api: Api, env: Mapping[str, str], workflows: list[str], jobs: list[str]) -> Verdict:
    """Whether what this run would check has passed already."""
    if not workflows:
        raise ValueError("`workflows` names no workflow")
    if env["GITHUB_RUN_ATTEMPT"] != "1":
        return _no("a re-run is a request to check again")
    # A scheduled run may build something else from the same files, such as a
    # page that is due by now, and one started by hand is a request to check.
    if env["GITHUB_EVENT_NAME"] != "push":
        return _no("only a push uses an earlier pass")
    commit, own_id = env["GITHUB_SHA"], env["GITHUB_RUN_ID"]
    is_tag = env["GITHUB_REF_TYPE"] == "tag"
    is_default = (env["GITHUB_REF_TYPE"], env["GITHUB_REF_NAME"]) == (
        "branch",
        env["DEFAULT_BRANCH"],
    )
    if not (is_tag or is_default):
        return _no("only the default branch and tags use an earlier pass")

    runs = _latest_runs(api, workflows, commit, "push", own_id)
    if failure := _failure(runs):
        return _no(failure)
    if runs:
        # That run either ran `jobs` or found that they had passed.
        return Verdict(True, f"{commit} passed: {runs[0]['html_url']}", jobs_passed=True)
    if is_tag:
        return _no(f"{commit} has no earlier run, and a tag uses no pull request's")
    return _merged_pass(api, commit, workflows, jobs, own_id)
