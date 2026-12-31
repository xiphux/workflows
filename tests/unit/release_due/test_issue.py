import unittest

from release_due.advisories import Advisory
from release_due.issue import MARKER, render, sync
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


class RenderTest(unittest.TestCase):
    def test_a_huge_report_fits_in_an_issue_and_records_every_advisory(self):
        ids = [f"CVE-2026-{number}" for number in range(100000, 101500)]
        urgent = [Advisory(id, f"lib{n % 300}", "1.0.0", "HIGH") for n, id in enumerate(ids)]
        changes = [f"`package-{number}` 1.0.0 → 1.0.1" for number in range(2000)]
        body = render(Report("v1.0.0", "2026-01-01", 30, urgent=urgent, changes=changes))
        self.assertLess(len(body), 65_536)
        self.assertEqual(MARKER.search(body)[1].split(), ids)
        self.assertRegex(body, r"- and \d+ more")

    def test_caps_the_links_of_one_package(self):
        body = render(report(*(f"CVE-{number}" for number in range(12))))
        self.assertIn("and 2 more", body)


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

    def test_does_not_announce_an_advisory_again_under_another_id(self):
        before = report("RUSTSEC")
        api = FakeApi(issue(render(before)))
        after = report()
        after.urgent = [Advisory("GHSA", "lib", "1.0.0", "HIGH", {"GHSA", "RUSTSEC"})]
        sync(after, api)
        self.assertEqual([write[0] for write in api.writes], ["PATCH"])

    def test_closes_the_issue_after_a_release(self):
        api = FakeApi(issue(render(report("A"))))
        sync(report(), api)
        self.assertEqual(api.writes[-1][2]["state"], "closed")

    def test_leaves_other_issues_alone(self):
        body = render(report("A"))
        api = FakeApi(issue(body, login="someone"), issue("Unrelated"), issue(None))
        sync(report(), api)
        self.assertEqual(api.writes, [])
