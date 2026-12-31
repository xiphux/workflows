import re
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from earlier_pass.evidence import find_pass

# BASE is the default branch before MERGE merges HEAD into it.
BASE, HEAD, MERGE = "base", "head", "merge"


class FakeApi:
    """One repository. `runs` are (workflow, commit, event, conclusion, jobs).

    They started in this order, and their ids go the other way, as if each were
    a re-run of one before the last.
    """

    filters = True

    def __init__(self, runs, trees, parents, behind):
        self.runs, self.trees, self.parents, self.behind = runs, trees, parents, behind

    def __call__(self, method, path):
        url = urlsplit(path)
        if match := re.fullmatch(r"/git/commits/(\w+)", url.path):
            commit = match[1]
            parents = [{"sha": each} for each in self.parents.get(commit, [])]
            return {"tree": {"sha": self.trees[commit]}, "parents": parents}
        if url.path == f"/compare/{BASE}...{HEAD}":
            return {"behind_by": self.behind}
        if match := re.fullmatch(r"/actions/runs/(\d+)/jobs", url.path):
            jobs = self.runs[-int(match[1])][4]
            return {"jobs": [{"name": name, "conclusion": end} for name, end in jobs.items()]}
        workflow = re.fullmatch(r"/actions/workflows/([^/]+)/runs", url.path)[1]
        query = parse_qs(url.query)
        found = [
            {
                "id": len(self.runs) - place,
                "event": event,
                "head_sha": commit,
                "conclusion": conclusion,
                "run_started_at": f"2026-01-{place + 1:02}",
                "html_url": f"https://x/{place}",
            }
            for place, (name, commit, event, conclusion, _) in enumerate(self.runs)
            if name == workflow
            and (not self.filters or [commit, event] == query["head_sha"] + query["event"])
        ]
        return {"workflow_runs": found}


def run(commit=HEAD, event="pull_request", conclusion="success", workflow="ci.yml", **jobs):
    return (workflow, commit, event, conclusion, jobs)


class EvidenceTest(unittest.TestCase):
    def find(
        self, *runs, tree="same", parents=(BASE, HEAD), behind=0, workflows=None, jobs=(), **env
    ):
        api = FakeApi(runs, {MERGE: "same", HEAD: tree}, {MERGE: parents}, behind)
        env = {
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_RUN_ID": "99",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REF_TYPE": "branch",
            "GITHUB_REF_NAME": "main",
            "GITHUB_SHA": MERGE,
            "DEFAULT_BRANCH": "main",
            **env,
        }
        return find_pass(api, env, workflows or ["ci.yml"], list(jobs))

    def assert_passed(self, *runs, **options):
        verdict = self.find(*runs, **options)
        self.assertTrue(verdict.passed, verdict.reason)
        return verdict

    def assert_checks_run(self, *runs, because, **options):
        verdict = self.find(*runs, **options)
        self.assertFalse(verdict.passed or verdict.jobs_passed)
        self.assertIn(because, verdict.reason)

    def test_a_merge_uses_its_pull_requests_pass(self):
        self.assert_passed(run())

    def test_a_merge_that_changed_files_is_checked(self):
        self.assert_checks_run(run(), tree="other", because="changed the files")

    def test_a_branch_that_was_behind_is_checked(self):
        self.assert_checks_run(run(), behind=1, because="behind")

    def test_only_a_merge_of_two_commits_counts(self):
        for parents in ([], [BASE], [BASE, HEAD, "third"]):
            self.assert_checks_run(run(), parents=parents, because="merges no pull request")

    def test_the_pull_requests_latest_run_decides(self):
        failed = run(conclusion="failure")
        self.assert_checks_run(run(), failed, because="https://x/1 ended as failure")
        self.assert_passed(failed, run())

    def test_only_success_is_a_pass(self):
        for end in ("failure", "cancelled", "skipped", "neutral", "timed_out", None):
            self.assert_checks_run(run(conclusion=end), because="ended as")
            self.assert_checks_run(run(MERGE, "push", end), because="ended as")

    def test_a_pull_request_without_a_run_proves_nothing(self):
        self.assert_checks_run(because="no run on a pull request")
        self.assert_checks_run(run(event="push"), because="no run on a pull request")
        self.assert_checks_run(run(workflow="lint.yml"), because="no run on a pull request")

    def test_a_commit_uses_its_own_pass(self):
        pushed = run(MERGE, "push")
        tag = {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.0.0"}
        self.assertTrue(self.assert_passed(pushed, jobs=["e2e"], **tag).jobs_passed)
        self.assert_passed(pushed, parents=[BASE])

    def test_its_own_failure_overrules_the_pull_request(self):
        self.assert_checks_run(run(), run(MERGE, "push", "failure"), because="failure")
        self.assert_checks_run(run(), run(MERGE, "push", None), because="nothing yet")

    def test_a_tag_uses_only_its_commits_own_push(self):
        tag = {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "main"}
        self.assert_checks_run(run(), because="a tag", **tag)
        # A pull request's run tested a merge of this commit, not the commit.
        self.assert_checks_run(run(MERGE), because="a tag", **tag)
        self.assert_checks_run(run(MERGE, "workflow_dispatch"), because="a tag", **tag)

    def test_this_run_proves_nothing_about_itself(self):
        runs = [run(MERGE, "push")]
        self.assert_checks_run(*runs, because="no run on", GITHUB_RUN_ID="1")

    def test_a_rerun_checks_again(self):
        self.assert_checks_run(run(), because="re-run", GITHUB_RUN_ATTEMPT="2")

    def test_only_a_push_uses_an_earlier_pass(self):
        for event in (
            "schedule",
            "workflow_dispatch",
            "release",
            "pull_request",
            "pull_request_target",
            "workflow_run",
        ):
            runs = [run(), run(MERGE, "push")]
            self.assert_checks_run(*runs, because="only a push", GITHUB_EVENT_NAME=event)

    def test_other_branches_are_checked(self):
        everything = [run(), run(MERGE, "push")]
        for env in (
            {"GITHUB_REF_NAME": "production"},
            {"GITHUB_REF_TYPE": ""},
        ):
            self.assert_checks_run(*everything, because="only the default branch", **env)

    def test_every_workflow_that_ran_must_have_passed(self):
        both = ["ci.yml", "docker.yml"]
        docker = run(MERGE, "push", workflow="docker.yml")
        self.assert_passed(run(), workflows=both)
        self.assert_passed(docker, workflows=both)
        for names in (both, both[::-1]):
            failed = run(MERGE, "push", "failure")
            self.assert_checks_run(docker, failed, workflows=names, because="failure")
            docker_pr = run(workflow="docker.yml")
            failed_pr = run(conclusion="failure")
            self.assert_checks_run(docker_pr, failed_pr, workflows=names, because="failure")

    def test_finds_the_named_jobs_in_any_of_the_workflows(self):
        runs = [run(a="success"), run(workflow="docker.yml", b="success")]
        for names in (["ci.yml", "docker.yml"], ["docker.yml", "ci.yml"]):
            self.assertTrue(self.assert_passed(*runs, workflows=names, jobs=["a", "b"]).jobs_passed)

    def test_says_whether_the_named_jobs_ran(self):
        jobs = ["test (22)", "test (24)"]
        both = {"test (22)": "success", "test (24)": "success"}
        cases = [
            (both, True),
            ({f"ci / {name}": end for name, end in both.items()}, True),
            ({"test (24)": "success"}, False),
            ({**both, "test (22)": "skipped"}, False),
            ({**both, "again / test (22)": "failure"}, False),
            ({"my test (22)": "success", "test (24)": "success"}, False),
            ({}, False),
        ]
        for ran, expected in cases:
            verdict = self.assert_passed(run(**ran), jobs=jobs)
            self.assertEqual(verdict.jobs_passed, expected, ran)
        self.assertTrue(self.assert_passed(run()).jobs_passed)

    def test_does_not_rely_on_githubs_filters(self):
        with mock.patch.object(FakeApi, "filters", False):
            self.assert_checks_run(run("other", "push"), because="no run on")
            self.assert_checks_run(run("other"), because="no run on")
            self.assert_checks_run(run(MERGE, "schedule"), because="no run on")

    def test_needs_a_workflow(self):
        with self.assertRaisesRegex(ValueError, "names no workflow"):
            find_pass(None, {}, [], [])
