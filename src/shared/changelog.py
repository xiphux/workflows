"""Splits a CHANGELOG.md into its sections, as GitHub would show them."""

import re
from dataclasses import dataclass, field

# At any indentation or right after a list marker, since a list entry can hold a
# fence. What follows backticks cannot hold another, or the line is text with
# code in it.
FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)*(?:(`{3,})[^`]*|(~{3,}).*)")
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


def read_lines(text: str) -> tuple[list[Line], int | None]:
    """The lines, and the number of the one that opens a fence never closed."""
    lines = []
    fence, opened = "", None
    for number, line in enumerate(re.split(r"\r?\n", text), start=1):
        if fence:
            lines.append(Line(number, line, code=True))
            marker = line.strip()
            if marker.startswith(fence) and not marker.strip(fence[0]):
                fence, opened = "", None
        else:
            found = FENCE.fullmatch(line)
            lines.append(Line(number, line, code=bool(found)))
            if found:
                fence, opened = found[1] or found[2], number
    return lines, opened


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
