"""Finds the commit that an audit compares HEAD against.

That is the last commit of the target branch whose audit passed: the head of
the newest successful run whose audit job succeeded. The target is the branch
pushed to, the one a pull request merges into, or for a tag the default branch.

Neither of the obvious alternatives will do. On a push, HEAD's parent may be
part of the same push, whose earlier commits were never audited. On a pull
request, the target's tip may be a push whose audit failed, and comparing
against it would let the same advisory through.
"""

import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from shared.annotations import annotate
from shared.github import Api

from .git import git, is_shallow, run

# A dispatched run may have checked out another commit than the one it is
# recorded against, as a rollback does.
IGNORED_EVENTS = {"pull_request", "workflow_dispatch"}


@dataclass
class Target:
    branch: str
    # The newest commit that can be the baseline
    tip: str
    # HEAD where it is on the target branch, so that running a passed commit
    # again does not compare it with itself
    excluded: str | None


def _target(env: Mapping[str, str], root: Path) -> Target:
    if env["GITHUB_EVENT_NAME"] == "pull_request":
        # HEAD merges the pull request into its first parent.
        return Target(env["GITHUB_BASE_REF"], git(root, "rev-parse", "--verify", "HEAD^1"), None)
    head = git(root, "rev-parse", "--verify", "HEAD")
    is_tag = env.get("GITHUB_REF_TYPE") == "tag"
    return Target(env["DEFAULT_BRANCH"] if is_tag else env["GITHUB_REF_NAME"], head, head)


def _has_job(api: Api, run_id: object, job: str, conclusion: str | None = None) -> bool:
    """Whether the run has the job, itself or in a workflow it calls."""
    jobs = api("GET", f"/actions/runs/{run_id}/jobs?per_page=100")["jobs"]
    return any(
        each["name"].lower().split(" / ")[-1] == job.lower()
        and conclusion in (None, each["conclusion"])
        for each in jobs
    )


def _is_ancestor(root: Path, commit: str, tip: str) -> bool:
    if run(root, "cat-file", "-e", f"{commit}^{{commit}}").returncode:
        # A force-push removed it.
        return False
    result = run(root, "merge-base", "--is-ancestor", commit, tip)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"git merge-base failed for {commit}: {result.stderr.strip()}")
    return result.returncode == 0


def _last_audited(
    api: Api, root: Path, target: Target, branch: str, workflows: list[str], job: str
) -> dict | None:
    """The newest run on `branch` whose audit passed on a commit before the tip."""
    runs: list[dict] = []
    query = urllib.parse.urlencode({"branch": branch, "status": "success", "per_page": 100})
    for workflow in workflows:
        runs += api("GET", f"/actions/workflows/{workflow}/runs?{query}")["workflow_runs"]
    for candidate in sorted(runs, key=lambda each: each["created_at"], reverse=True):
        commit = candidate["head_sha"]
        if (
            candidate["event"] not in IGNORED_EVENTS
            and commit != target.excluded
            and _is_ancestor(root, commit, target.tip)
            # A run can succeed having skipped the job.
            and _has_job(api, candidate["id"], job, "success")
        ):
            return candidate
    return None


def find_in_actions(
    api: Api, root: Path, env: Mapping[str, str], workflows: list[str], job: str
) -> str | None:
    """The baseline, or None if no run can vouch for one."""
    if is_shallow(root):
        raise RuntimeError("this clone is shallow: check out with `fetch-depth: 0`")
    if not workflows:
        raise ValueError("`workflows` names no workflow")
    # A misspelled job would find no baseline. This run can only tell if it is
    # of one of the workflows.
    current = env["GITHUB_WORKFLOW_REF"].partition("@")[0].rpartition("/")[2]
    if current in workflows and not _has_job(api, env["GITHUB_RUN_ID"], job):
        raise ValueError(f"this run has no job named {job!r}: set `job` to the one that audits")
    target = _target(env, root)
    # A new branch has no runs yet, but the default branch it left has.
    for branch in dict.fromkeys([target.branch, env["DEFAULT_BRANCH"]]):
        found = _last_audited(api, root, target, branch, workflows, job)
        if found:
            text = f"comparing against the last run on {branch} that passed: {found['html_url']}"
            annotate("notice", "Audit baseline", f"{text} ({found['head_sha']})")
            return found["head_sha"]
    text = "no run whose audit passed is behind this commit, so every finding counts as new"
    annotate("warning", "Audit baseline", text)
    return None


def find_locally(root: Path) -> str | None:
    """HEAD's first parent, or None for a root commit."""
    parent = run(root, "rev-parse", "--verify", "--quiet", "HEAD^1^{commit}")
    if parent.returncode == 0:
        return parent.stdout.strip()
    if is_shallow(root):
        raise RuntimeError("HEAD's parent is not in this shallow clone")
    return None
