import unittest

from ghcr_cleanup.main import broken_tags


class FakeRegistry:
    def __init__(self, tags, manifests):
        self._tags, self._manifests = tags, manifests

    def tags(self):
        return self._tags

    def manifest(self, reference):
        return self._manifests.get(reference)


def index(*digests):
    return {"manifests": [{"digest": digest} for digest in digests]}


class BrokenTagsTest(unittest.TestCase):
    def test_names_the_manifests_an_image_lacks(self):
        manifests = {"1.0": index("amd", "arm"), "main": index("amd"), "amd": {"layers": []}}
        self.assertEqual(
            broken_tags(FakeRegistry(["1.0", "main"], manifests)), (2, {"1.0": ["arm"]})
        )

    def test_accepts_an_image_for_one_platform(self):
        self.assertEqual(broken_tags(FakeRegistry(["main"], {"main": {"layers": []}})), (1, {}))

    def test_ignores_a_tag_deleted_after_it_was_listed(self):
        self.assertEqual(broken_tags(FakeRegistry(["old"], {})), (0, {}))
