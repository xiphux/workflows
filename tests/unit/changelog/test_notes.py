import unittest

from changelog.notes import release_notes
from shared.changelog import read_lines, read_sections

URL = "https://github.com/someone/app"


def notes(text, tag="v1.1.0", image=""):
    return release_notes(read_sections(read_lines(text)[0]), tag, URL, image)


def unwrapped(*lines):
    return notes("\n".join(["## v1.1.0", *lines])).split("\n\n**Commits**")[0].split("\n")


class ReleaseNotesTest(unittest.TestCase):
    TEXT = "## Unreleased\n\n- c\n\n## v1.1.0\n\n### Added\n\n- b\n\n## v1.0.0\n\n- a\n"

    def test_is_the_section_and_its_commits(self):
        self.assertEqual(
            notes(self.TEXT), f"### Added\n\n- b\n\n**Commits**: {URL}/compare/v1.0.0...v1.1.0\n"
        )

    def test_the_first_release_has_nothing_to_compare_with(self):
        self.assertEqual(notes(self.TEXT, "v1.0.0"), f"- a\n\n**Commits**: {URL}/commits/v1.0.0\n")

    def test_says_how_to_pull_an_image(self):
        self.assertTrue(
            notes(self.TEXT, image="ghcr.io/someone/app").startswith(
                "## Container image\n\n```\ndocker pull ghcr.io/someone/app:1.1.0\n```\n\n"
                "## What's changed\n\n### Added\n\n- b\n"
            )
        )

    def test_a_tag_needs_its_own_section(self):
        for tag in ("v1.2.0", "1.1.0", "v1.1", "Unreleased", "main"):
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, f'no "## {tag}"'):
                notes(self.TEXT, tag)

    def test_puts_a_wrapped_entry_on_one_line(self):
        self.assertEqual(
            unwrapped("One", "two.", "", "- a", "  b", "  - c", "    d", "1. e", "   f"),
            ["One two.", "", "- a b", "  - c d", "1. e f"],
        )

    def test_a_paragraph_in_a_list_entry_is_not_code(self):
        self.assertEqual(
            unwrapped("- a", "  - b", "", "    c", "    d", "", "1. e", "", "   f", "   g"),
            ["- a", "  - b", "", "    c d", "", "1. e", "", "   f g"],
        )

    def test_keeps_lines_that_mean_something(self):
        for lines in (
            ("- a", "  ```", "  b", "  c", "  ```"),
            ("| a |", "| - |", "| b |"),
            ("> a", "> b"),
            ("### Added", "a"),
            ("a", "### Added"),
            ("a  ", "b"),
            ("---", "a"),
            ("  - a", "  - b"),
            ("- ```sh", "  a", "  b", "  ```"),
            ("a", "", "    b", "    c", "", "    d", "    e"),
            ("### Added", "    a", "    b"),
            ("- a", "", "      b", "      c"),
            ("- a", "### Fixed", "    b", "    c"),
            ("- a", "  - b", "", "  c", "", "      d", "      e"),
            ("1. a", "", "\tb", "", "       c", "       d"),
            ("a\\", "b"),
            ("[a]: https://example.com", "[b]: https://example.com"),
        ):
            with self.subTest(lines=lines):
                self.assertEqual(unwrapped(*lines), list(lines))
