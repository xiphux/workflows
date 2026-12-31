import unittest
from unittest.mock import patch

from release_due import advisories

OLD, NEW = {("lib", "1.0.0")}, {("lib", "1.0.1")}


def osv(vulnerable, details):
    """A stand-in for OSV: ids by version, and the detail of each id."""

    def request(url, body=None):
        if body is None:
            id = url.rsplit("/", 1)[1]
            return {"id": id, **details.get(id, {})}
        results = []
        for query in body["queries"]:
            pages = vulnerable.get(query["version"], [[]])
            page = int(query.get("page_token", 0))
            result = {"vulns": [{"id": id} for id in pages[page]]}
            if page + 1 < len(pages):
                result["next_page_token"] = str(page + 1)
            results.append(result)
        return {"results": results}

    return patch.object(advisories, "request", request)


class FixedSinceReleaseTest(unittest.TestCase):
    def find(self, vulnerable, details=None):
        with osv(vulnerable, details or {}):
            return advisories.fixed_since_release(OLD, NEW, "npm")

    def test_leaves_out_what_the_branch_still_has(self):
        found = self.find({"1.0.0": [["A", "B"]], "1.0.1": [["B"]]})
        self.assertEqual([advisory.id for advisory in found], ["A"])

    def test_leaves_out_what_the_branch_has_under_another_id(self):
        found = self.find({"1.0.0": [["A"]], "1.0.1": [["B"]]}, {"A": {"aliases": ["B"]}})
        self.assertEqual(found, [])

    def test_merges_aliases_and_keeps_the_known_rating(self):
        details = {
            "A": {"aliases": ["CVE"]},
            "B": {"aliases": ["CVE"], "database_specific": {"severity": "MODERATE"}},
        }
        found = self.find({"1.0.0": [["A", "B"]]}, details)
        self.assertEqual([(a.id, a.urgent) for a in found], [("A", False)])

    def test_unrated_is_urgent_and_informational_is_not(self):
        details = {"B": {"affected": [{"database_specific": {"informational": "unsound"}}]}}
        found = self.find({"1.0.0": [["A", "B"]]}, details)
        self.assertEqual({a.id: a.urgent for a in found}, {"A": True, "B": False})

    def test_drops_withdrawn(self):
        self.assertEqual(self.find({"1.0.0": [["A"]]}, {"A": {"withdrawn": "2026-01-01"}}), [])

    def test_reads_every_page(self):
        found = self.find({"1.0.0": [["A"], ["B"]]})
        self.assertEqual([advisory.id for advisory in found], ["A", "B"])
