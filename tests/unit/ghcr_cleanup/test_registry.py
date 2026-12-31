import unittest
import urllib.error
from unittest.mock import patch

from ghcr_cleanup import registry as subject


class RegistryTest(unittest.TestCase):
    def registry(self, answers):
        """One whose requests get these answers in turn, after its token."""
        sent = patch.object(subject, "request", side_effect=[{"token": "t"}, *answers])
        self.request = sent.start()
        self.addCleanup(sent.stop)
        return subject.Registry("https://r", "owner/app", "user", "secret")

    def test_reads_every_page_of_tags(self):
        first = [f"sha-{number}" for number in range(subject.PAGE)]
        registry = self.registry([{"tags": first}, {"tags": ["z"]}])
        self.assertEqual(registry.tags(), [*first, "z"])
        self.assertTrue(self.request.call_args.args[0].endswith(f"&last={first[-1]}"))

    def test_an_image_without_tags_has_none(self):
        self.assertEqual(self.registry([{"tags": None}]).tags(), [])

    def test_only_a_missing_manifest_counts_as_missing(self):
        errors = [urllib.error.HTTPError("https://r", code, "", {}, None) for code in (404, 403)]
        registry = self.registry(errors)
        self.assertIsNone(registry.manifest("a"))
        with self.assertRaises(urllib.error.HTTPError):
            registry.manifest("b")
