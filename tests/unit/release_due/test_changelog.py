import unittest

from release_due.changelog import unreleased


class UnreleasedTest(unittest.TestCase):
    def test_returns_only_the_unreleased_entries(self):
        text = "# Changelog\n\n## Unreleased\n\n### Fixed\n\n- One\n\n## v1.0.0\n\n- Two\n"
        self.assertEqual(unreleased(text, "v1.0.0"), "### Fixed\n\n- One")

    def test_a_section_without_an_entry_is_empty(self):
        for body in ("", "\n### Fixed\n"):
            with self.subTest(body=body):
                text = f"## Unreleased\n{body}\n## v1.0.0\n\n- Two\n"
                self.assertEqual(unreleased(text, "v1.0.0"), "")

    def test_no_section_is_empty(self):
        self.assertEqual(unreleased("# Changelog\n\n## v1.0.0\n\n- One\n", "v1.0.0"), "")

    def test_includes_a_later_version_that_was_not_published(self):
        for v in ("v", ""):
            with self.subTest(v=v):
                text = f"## Unreleased\n\n## {v}1.0.0\n\n- Two\n\n## {v}1.0.0-alpha.1\n\n- One\n"
                self.assertEqual(unreleased(text, f"{v}1.0.0-alpha.1"), f"## {v}1.0.0\n\n- Two")
                self.assertEqual(unreleased(text, f"{v}1.0.0"), "")

    def test_a_heading_in_a_code_fence_ends_nothing(self):
        text = "## Unreleased\n\n```\n## v1.0.0\n```\n\n- Two\n\n## v1.0.0\n\n- One\n"
        self.assertEqual(unreleased(text, "v1.0.0"), "```\n## v1.0.0\n```\n\n- Two")

    def test_a_release_without_a_section_leaves_only_the_unreleased_entries(self):
        text = "## Unreleased\n\n- Two\n\n## v1.0.0\n\n- One\n"
        self.assertEqual(unreleased(text, "v1.0.1"), "- Two")
