import unittest

from changelog.check import check, check_versions
from shared.changelog import read_lines, read_sections


def problems(*sections):
    return [tuple(p) for p in check("\n".join(["# Changelog", "", *sections]))]


class CheckTest(unittest.TestCase):
    def test_accepts_a_well_formed_file(self):
        for v in ("", "v"):
            text = (
                f"# Changelog\n\nIntro.\n\n## Unreleased\n\n## {v}1.0.0\n\n### Breaking\n\n- d\n\n"
                f"### Fixed\n\n- c\n\n## {v}1.0.0-rc.1\n\n- b\n\n## {v}0.9.0\n\n- a\n"
            )
            for newline in ("\n", "\r\n"):
                with self.subTest(v=v, newline=newline):
                    self.assertEqual(check(text.replace("\n", newline)), [])

    def test_a_project_need_not_have_released(self):
        self.assertEqual(problems("## Unreleased", "- a"), [])

    def test_wants_the_title_and_unreleased_first(self):
        self.assertEqual(
            [tuple(p) for p in check("Changes\n## v1.0.0\n- a\n## Unreleased")],
            [
                (1, 'the first line must be "# Changelog"'),
                (2, 'the first section must be "## Unreleased"'),
                (4, '"## Unreleased" must be the first section, and the only one'),
            ],
        )
        self.assertEqual(len(check("")), 2)

    def test_wants_versions_newest_first(self):
        for newer, older in (("v1.0.0", "v1.0.0"), ("v1.0.0", "v1.0.1"), ("v1.0.0-rc.1", "v1.0.0")):
            with self.subTest(older=older):
                self.assertEqual(
                    problems("## Unreleased", f"## {newer}", "- a", f"## {older}", "- b"),
                    [(6, f'"## {older}" must be older than {newer}, above it')],
                )

    def test_refuses_a_heading_that_is_not_a_version(self):
        for heading in ("1.0", "v1.0.0 (2026-01-01)", "[1.0.0]", "unreleased"):
            with self.subTest(heading=heading):
                [(line, text)] = problems("## Unreleased", f"## {heading}", "- a")
                self.assertEqual(line, 4)
                self.assertIn("is not a version", text)

    def test_wants_every_version_written_alike(self):
        self.assertEqual(
            problems("## Unreleased", "## v1.1.0", "- a", "## 1.0.0", "- b"),
            [(6, '"## 1.0.0" and "## v1.1.0" must both have a v, or neither')],
        )

    def test_refuses_a_release_without_entries(self):
        self.assertEqual(
            problems("## Unreleased", "## v1.0.0", "### Fixed"),
            [(4, '"## v1.0.0" has no entries')],
        )

    def test_refuses_an_unknown_subsection_and_breaking_out_of_place(self):
        self.assertEqual(
            problems("## Unreleased", "### Fixed", "- a", "### Breaking", "- b", "### Removed"),
            [
                (6, '"### Breaking" must come first'),
                (8, '"### Removed" is not one of Breaking, Added, Changed, Fixed, Security'),
            ],
        )

    def test_finds_a_heading_that_would_not_be_read(self):
        for heading in ("##v1.0.0", "  ###Fixed"):
            with self.subTest(heading=heading):
                self.assertEqual(
                    problems("## Unreleased", heading),
                    [(4, f'"{heading.strip()}" needs a space after the # to be a heading')],
                )

    def test_refuses_what_github_would_show_differently(self):
        for lines, text in (
            (("# v1.0.0",), "needs a second #"),
            (("v1.0.0", "------"), "can make a heading"),
            (("v1.0.0", "==="), "can make a heading"),
            (("<!-- x", "v1.0.0", "-->"), "comments are not supported"),
            (("a | b", ":-- | ---", "c | d"), "must start with |"),
        ):
            with self.subTest(lines=lines):
                [(_, problem)] = problems("## Unreleased", *lines)
                self.assertIn(text, problem)

    def test_accepts_a_table(self):
        self.assertEqual(problems("## Unreleased", "", "| a | b |", "| - | - |", "| c | d |"), [])

    def test_accepts_a_rule_and_a_comment_in_code(self):
        self.assertEqual(problems("## Unreleased", "", "---", "", "- `<!--` works"), [])

    def test_finds_a_fence_left_open(self):
        self.assertEqual(
            problems("## Unreleased", "```", "## v1.0.0"),
            [(4, "this code fence is never closed, or holds a line indented less than it")],
        )

    def test_code_is_not_structure(self):
        self.assertEqual(problems("## Unreleased", "```", "##x", "## y", "### z", "```"), [])


class CheckVersionsTest(unittest.TestCase):
    def check(self, headings, versions, tag=""):
        text = "\n".join(f"## {heading}\n- a" for heading in headings)
        return check_versions(read_sections(read_lines(text)[0]), versions, tag)

    def test_wants_a_section_for_the_version(self):
        for v in ("", "v"):
            with self.subTest(v=v):
                headings = ["Unreleased", f"{v}1.1.0", f"{v}1.0.0"]
                self.assertEqual(self.check(headings, {"package.json": "1.1.0"}), [])
                self.assertEqual(
                    self.check(headings, {"package.json": "1.2.0"}),
                    ["package.json is at 1.2.0, which has no section"],
                )

    def test_wants_no_section_before_the_first_release(self):
        self.assertEqual(self.check(["Unreleased"], {"package.json": "0.1.0"}), [])

    def test_wants_every_manifest_at_the_tag(self):
        versions = {"a/package.json": "1.1.0", "b/package.json": "1.0.0"}
        for tag in ("1.1.0", "v1.1.0"):
            with self.subTest(tag=tag):
                self.assertEqual(
                    self.check([tag, "1.0.0"], versions, tag),
                    [f"b/package.json is at 1.0.0, but the tag is {tag}"],
                )
