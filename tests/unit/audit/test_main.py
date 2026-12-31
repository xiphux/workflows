import unittest

from audit.main import compare
from audit.packages import Advisory


def advisory(id, shipped=(), development=()):
    return {id: Advisory(id, "high", "lib", "Bad", set(shipped), set(development))}


class CompareTest(unittest.TestCase):
    def test_only_an_advisory_the_baseline_lacks_is_new(self):
        head = advisory("A", ["x>lib", "y>lib"]) | advisory("B", ["lib"])
        added, existing = compare(head, advisory("A", ["x>lib"]))
        self.assertEqual([text[:1] for text in added], ["B"])
        self.assertEqual([text[:1] for text in existing], ["A"])

    def test_reaching_production_makes_it_new(self):
        before, after = advisory("A", development=["lib"]), advisory("A", shipped=["lib"])
        added, _ = compare(after, before)
        self.assertIn("only in development dependencies before", added[0])
        self.assertEqual(compare(before, after)[0], [])
