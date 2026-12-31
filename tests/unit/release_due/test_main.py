import unittest

from release_due.main import read_config


class ReadConfigTest(unittest.TestCase):
    def test_defaults(self):
        config = read_config({"INPUT_KIND": "image", "GITHUB_REPOSITORY": "Owner/App"})
        self.assertEqual(config.image, "ghcr.io/owner/app")
        self.assertEqual(config.manifests, ["package.json"])
        self.assertEqual((config.branch_tag, config.max_age_days), ("main", 30))

    def test_splits_lists_on_whitespace(self):
        config = read_config(
            {"INPUT_KIND": "binary", "INPUT_BUNDLED": "yaml\n@scope/name\n", "INPUT_PATHS": "a b"}
        )
        self.assertEqual(config.bundled, ["yaml", "@scope/name"])
        self.assertEqual(config.paths, ["a", "b"])

    def test_refuses_an_input_the_kind_does_not_use(self):
        for kind, name in (
            ("library", "INPUT_BUNDLED"),
            ("binary", "INPUT_MANIFESTS"),
            ("library", "INPUT_IMAGE"),
            ("binary", "INPUT_BRANCH_TAG"),
        ):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "is for kind"):
                read_config({"INPUT_KIND": kind, name: "x"})
