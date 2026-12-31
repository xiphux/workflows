import unittest

from release_due.main import read_config


class ReadConfigTest(unittest.TestCase):
    def test_defaults(self):
        config = read_config({"INPUT_KIND": "image", "GITHUB_REPOSITORY": "Owner/App"})
        self.assertEqual(config.image, "ghcr.io/owner/app")
        self.assertEqual(config.manifests, ["package.json"])
        self.assertEqual((config.branch_tag, config.max_age_days), ("main", 30))

    def test_splits_lists_on_whitespace(self):
        config = read_config({"INPUT_BUNDLED": "yaml\n@scope/name\n", "INPUT_PATHS": "a b"})
        self.assertEqual(config.bundled, ["yaml", "@scope/name"])
        self.assertEqual(config.paths, ["a", "b"])
