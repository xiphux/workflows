"""Splits a CHANGELOG.md into its sections, as GitHub would show them."""

import re
from dataclasses import dataclass, field

# At any indentation or right after a list marker, since a list entry can hold a
# fence. What follows backticks cannot hold another, or the line is text with
# code in it.
FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)*(?:(`{3,})[^`]*|(~{3,}).*)")
LIST_ITEM = re.compile(r"\s*([-*+]|\d+[.)])\s")
HEADING = re.compile(r" {0,3}##\s+(\S.*?)\s*")
SUBHEADING = re.compile(r" {0,3}#{3,6}(\s.*)?")


@dataclass(frozen=True)
class Line:
    number: int  # from 1
    text: str
    code: bool  # in a code fence, or one of its two markers


@dataclass(frozen=True)
class Section:
    heading: str
    line: int
    body: list[Line] = field(default_factory=list)

    @property
    def has_entries(self) -> bool:
        return any(
            line.code or (line.text.strip() and not SUBHEADING.fullmatch(line.text))
            for line in self.body
        )


def _width(text: str) -> int:
    return len(text.expandtabs(4))


def read_lines(text: str) -> tuple[list[Line], int | None]:
    """The lines, and the number of the first that opens a fence never closed.

    A list entry ends at a line indented less than it, and so does its fence.
    """
    lines = []
    fence, column, opened, unclosed = "", 0, 0, None
    in_list = False
    for number, line in enumerate(re.split(r"\r?\n", text), start=1):
        if fence and line.strip() and _width(line[: -len(line.lstrip())]) < column:
            fence, unclosed = "", unclosed or opened
        if fence:
            lines.append(Line(number, line, code=True))
            marker = line.strip()
            if marker.startswith(fence) and not marker.strip(fence[0]):
                fence = ""
        else:
            if LIST_ITEM.match(line):
                in_list = True
            elif re.match(r"\S", line):
                in_list = False
            found = FENCE.fullmatch(line)
            lines.append(Line(number, line, code=bool(found)))
            if found:
                fence, opened = found[1] or found[2], number
                column = _width(line[: line.index(fence)]) if in_list else 0
    return lines, unclosed or (opened if fence else None)


def read_sections(lines: list[Line]) -> list[Section]:
    """The "## " sections, in the file's order."""
    sections: list[Section] = []
    for line in lines:
        heading = None if line.code else HEADING.fullmatch(line.text)
        if heading:
            sections.append(Section(heading[1], line.number))
        elif sections:
            sections[-1].body.append(line)
    return sections
