import contextlib
import io
import re

from audit.baseline import find_in_actions, find_locally
from tests.repository import RepositoryTest


class FakeApi:
    """Runs are (branch, workflow, commit, event, conclusion of the audit), oldest first."""

    def __init__(self, runs, job="Checks"):
        self.runs, self.job = runs, job

    def __call__(self, method, path):
        if match := re.match(r"/actions/runs/(\w+)/jobs", path):
            conclusion = None if match[1] == "current" else self.runs[int(match[1])][4]
            return {"jobs": [{"name": f"ci / {self.job}", "conclusion": conclusion}]}
        workflow, branch = re.match(r"/actions/workflows/(.+)/runs\?branch=(\w+)&", path).groups()
        return {
            "workflow_runs": [
                {
                    "id": id,
                    "event": event,
                    "head_sha": commit,
                    "created_at": f"2026-01-{id + 1:02}",
                    "html_url": "https://x",
                }
                for id, (on, name, commit, event, _) in enumerate(self.runs)
                if (on, name) == (branch, workflow)
            ]
        }


class BaselineTest(RepositoryTest):
    def setUp(self):
        super().setUp()
        self.commits = [self.add(f"file{n}") for n in range(4)]

    def add(self, name):
        self.commit({name: "1"}, 0)
        return self.git("rev-parse", "HEAD").strip()

    def find(self, *runs, workflows=("ci.yml",), job="checks", **env):
        runs = [(*run, *("main", "ci.yml", "", "push", "success")[len(run) :]) for run in runs]
        env = {
            "GITHUB_RUN_ID": "current",
            "GITHUB_WORKFLOW_REF": "owner/app/.github/workflows/ci.yml@refs/heads/main",
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REF_NAME": "main",
            "DEFAULT_BRANCH": "main",
            **env,
        }
        with contextlib.redirect_stdout(io.StringIO()):
            return find_in_actions(FakeApi(runs), self.root, env, list(workflows), job)

    def test_takes_the_newest_run_before_head(self):
        first, second, _, head = self.commits
        runs = [("main", "ci.yml", commit) for commit in (first, second, head)]
        self.assertEqual(self.find(*runs), second)

    def test_passes_over_a_run_that_vouches_for_nothing(self):
        good, bad = self.commits[:2]
        for reason, run in {
            "its audit was skipped": (bad, "push", "skipped"),
            "of a pull request": (bad, "pull_request"),
            "dispatched": (bad, "workflow_dispatch"),
            "no longer in the history": ("0" * 40,),
        }.items():
            with self.subTest(reason):
                self.assertEqual(
                    self.find(("main", "ci.yml", good), ("main", "ci.yml", *run)), good
                )

    def test_takes_the_newest_across_workflows(self):
        runs = [("main", "ci.yml", self.commits[0]), ("main", "docker.yml", self.commits[1])]
        self.assertEqual(self.find(*runs, workflows=("docker.yml", "ci.yml")), self.commits[1])

    def test_a_pull_request_compares_with_what_it_merges_into(self):
        self.git("checkout", "-q", "-b", "topic", self.commits[1])
        topic = self.add("topic")
        self.git("checkout", "-q", "--detach", self.commits[3])
        self.git("merge", "-q", "--no-ff", "-m", "merge", "topic")
        runs = [("main", "ci.yml", commit) for commit in (self.commits[3], topic)]
        env = {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_BASE_REF": "main"}
        self.assertEqual(self.find(*runs, **env), self.commits[3])

    def test_a_new_branch_or_a_tag_falls_back_to_the_default_branch(self):
        run = ("main", "ci.yml", self.commits[1])
        self.assertEqual(self.find(run, GITHUB_REF_NAME="topic"), self.commits[1])
        self.assertEqual(
            self.find(run, GITHUB_REF_NAME="v1", GITHUB_REF_TYPE="tag"), self.commits[1]
        )

    def test_there_may_be_none(self):
        self.assertIsNone(self.find(("main", "ci.yml", self.commits[3])))

    def test_refuses_a_job_that_this_run_does_not_have(self):
        with self.assertRaisesRegex(ValueError, "no job named 'audit'"):
            self.find(job="audit")

    def test_another_workflow_may_lack_the_job(self):
        run = ("main", "ci.yml", self.commits[1])
        current = {"GITHUB_WORKFLOW_REF": "owner/app/.github/workflows/release.yml@refs/tags/v1"}
        self.assertEqual(self.find(run, **current), self.commits[1])
        self.assertIsNone(self.find(run, job="audit", **current))

    def test_refuses_an_empty_list_of_workflows(self):
        with self.assertRaises(ValueError):
            self.find(workflows=())

    def test_locally_it_is_the_parent(self):
        self.assertEqual(find_locally(self.root), self.commits[2])
        self.git("checkout", "-q", "--orphan", "root")
        self.add("root")
        self.assertIsNone(find_locally(self.root))
