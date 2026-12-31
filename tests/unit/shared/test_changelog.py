import unittest

from shared.changelog import read_lines, read_sections


def sections(*lines, newline="\n"):
    return read_sections(read_lines(newline.join(lines))[0])


def headings(*lines, newline="\n"):
    return [section.heading for section in sections(*lines, newline=newline)]


class ReadSectionsTest(unittest.TestCase):
    def test_splits_on_second_level_headings_only(self):
        found = sections("# Changelog", "intro", "## B", "### Added", "- x", "## A")
        self.assertEqual([(s.heading, s.line) for s in found], [("B", 3), ("A", 6)])
        self.assertEqual([line.text for line in found[0].body], ["### Added", "- x"])

    def test_reads_a_heading_as_github_does(self):
        self.assertEqual(headings("   ## A  ", "    ## code", "##\u00a0B", "##C", "##"), ["A", "B"])

    def test_reads_no_heading_in_a_fence(self):
        for opening, closing in (("```md", "```"), ("~~~", "~~~~ "), ("  ```", "  ```")):
            for newline in ("\n", "\r\n"):
                with self.subTest(opening=opening, newline=newline):
                    found = headings("## A", opening, "## x", closing, "## B", newline=newline)
                    self.assertEqual(found, ["A", "B"])

    def test_a_fence_can_start_on_the_line_of_a_list_entry(self):
        for marker in ("-", "1.", "- *"):
            with self.subTest(marker=marker):
                indent = " " * len(f"{marker} ")
                body = (f"{indent}{line}" for line in ("## x", "- ```", "```"))
                entry = (f"{marker} ```sh", *body)
                self.assertEqual(headings("## A", *entry, "## B", *entry), ["A", "B"])

    def test_only_a_bare_marker_as_long_as_the_first_closes_a_fence(self):
        for inner in ("```", "~~~~", "````md"):
            with self.subTest(inner=inner):
                self.assertEqual(headings("````", inner, "## x", "````", "## A"), ["A"])

    def test_backticks_with_code_after_them_open_no_fence(self):
        self.assertEqual(headings("``` is `code`", "## A"), ["A"])


class ReadLinesTest(unittest.TestCase):
    def test_finds_the_fence_left_open(self):
        self.assertEqual(read_lines("a\n```\nb\n```\n```\nc")[1], 5)
        self.assertIsNone(read_lines("a\n```\nb\n```")[1])

    def test_a_fence_ends_with_its_list_entry(self):
        for opening in ("- a\n\n  ```sh", "- a\n- ```sh", "- a\n\n\t```sh"):
            for after in ("- b", "```"):
                with self.subTest(opening=opening, after=after):
                    text = f"## A\n{opening}\n    b\n\n{after}\n\n## B\n\n  ```sh\n  ```"
                    lines, unclosed = read_lines(text)
                    self.assertEqual(unclosed, 2 + opening.count("\n"))
                    if after != "```":
                        self.assertEqual([s.heading for s in read_sections(lines)], ["A", "B"])

    def test_a_blank_line_ends_no_fence(self):
        self.assertIsNone(read_lines("- a\n\n  ```\n  b\n\n  c\n  ```")[1])


class HasEntriesTest(unittest.TestCase):
    def test_a_subheading_is_no_entry(self):
        for body in ([], ["", "### Added", ""], ["###"]):
            with self.subTest(body=body):
                self.assertFalse(sections("## A", *body)[0].has_entries)

    def test_text_and_code_are_entries(self):
        for body in (["- x"], ["#5 is fixed"], ["```", "### x", "```"]):
            with self.subTest(body=body):
                self.assertTrue(sections("## A", *body)[0].has_entries)
