import unittest

from release_due.advisories import Advisory
from release_due.issue import render, sync
from release_due.report import Report


def report(*ids, **kwargs):
    urgent = [Advisory(id, "lib", "1.0.0", "HIGH") for id in ids]
    return Report("v1.0.0", "2026-01-01", 30, urgent=urgent, **kwargs)


class FakeApi:
    def __init__(self, *issues):
        self.issues = issues
        self.writes = []

    def __call__(self, method, path, body=None):
        if method == "GET":
            return list(self.issues)
        self.writes.append((method, path, body))
        return {"number": 9}


def issue(body, login="github-actions[bot]"):
    return {"number": 7, "body": body, "user": {"login": login}}


class SyncTest(unittest.TestCase):
    def test_opens_an_issue_when_due(self):
        api = FakeApi()
        sync(report("A"), api)
        self.assertEqual([write[:2] for write in api.writes], [("POST", "/issues")])

    def test_does_nothing_when_not_due_and_none_is_open(self):
        api = FakeApi()
        sync(report(), api)
        self.assertEqual(api.writes, [])

    def test_writes_nothing_when_unchanged(self):
        api = FakeApi(issue(render(report("A")).replace("\n", "\r\n")))
        sync(report("A"), api)
        self.assertEqual(api.writes, [])

    def test_comments_on_a_new_vulnerability_only(self):
        api = FakeApi(issue(render(report("A"))))
        sync(report("A", "B"), api)
        self.assertEqual(
            [write[:2] for write in api.writes],
            [("POST", "/issues/7/comments"), ("PATCH", "/issues/7")],
        )
        self.assertIn("[B]", api.writes[0][2]["body"])
        self.assertNotIn("[A]", api.writes[0][2]["body"])

    def test_closes_the_issue_after_a_release(self):
        api = FakeApi(issue(render(report("A"))))
        sync(report(), api)
        self.assertEqual(api.writes[-1][2]["state"], "closed")

    def test_leaves_other_issues_alone(self):
        body = render(report("A"))
        api = FakeApi(issue(body, login="someone"), issue("Unrelated"), issue(None))
        sync(report(), api)
        self.assertEqual(api.writes, [])
