import unittest

from release_due.changelog import unreleased


class UnreleasedTest(unittest.TestCase):
    def test_returns_only_the_unreleased_entries(self):
        text = "# Changelog\n\n## Unreleased\n\n### Fixed\n\n- One\n\n## v1.0.0\n\n- Two\n"
        self.assertEqual(unreleased(text), "### Fixed\n\n- One")

    def test_a_section_without_an_entry_is_empty(self):
        for body in ("", "\n### Fixed\n"):
            with self.subTest(body=body):
                self.assertEqual(unreleased(f"## Unreleased\n{body}\n## v1.0.0\n\n- Two\n"), "")

    def test_no_section_is_empty(self):
        self.assertEqual(unreleased("# Changelog\n\n## v1.0.0\n\n- One\n"), "")
