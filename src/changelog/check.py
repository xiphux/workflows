"""Finds what is wrong with a CHANGELOG.md.

The file is "# Changelog", an introduction, "## Unreleased", then a section for
each release, newest first, whose heading is written like its tag.
"""

import re
from collections.abc import Iterator, Mapping
from typing import NamedTuple

from shared.changelog import Line, Section, read_lines, read_sections

from .versions import VERSION, precedence

UNRELEASED = "Unreleased"
SUBSECTIONS = ("Breaking", "Added", "Changed", "Fixed", "Security")


class Problem(NamedTuple):
    line: int
    text: str


def _misread_lines(lines: list[Line], open_fence: int | None) -> Iterator[Problem]:
    """What GitHub would show differently from how this action reads it."""
    above = ""
    for line in lines:
        text = "" if line.code else line.text
        if re.match(r" {0,3}#{2,6}[^\s#]", text):
            problem = f'"{text.strip()}" needs a space after the # to be a heading'
            yield Problem(line.number, problem)
        elif line.number > 1 and re.match(r" {0,3}#\s", text):
            yield Problem(line.number, f'"{text.strip()}" needs a second # to be a section')
        elif above.strip() and re.fullmatch(r" {0,3}(=+|-{2,})\s*", text):
            problem = "this line can make a heading of the one above: use # or add a blank line"
            yield Problem(line.number, problem)
        elif re.fullmatch(r"\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*", text):
            yield Problem(line.number, "every row of a table must start with |")
        elif re.match(r"\s*<!--", text):
            yield Problem(line.number, "HTML comments are not supported")
        above = text
    if open_fence:
        text = "this code fence is never closed, or holds a line indented less than it"
        yield Problem(open_fence, text)


def _subsections(section: Section) -> Iterator[Problem]:
    names = []
    for line in section.body:
        heading = None if line.code else re.fullmatch(r" {0,3}###\s+(\S.*?)\s*", line.text)
        if not heading:
            continue
        name = heading[1]
        if name not in SUBSECTIONS:
            yield Problem(line.number, f'"### {name}" is not one of {", ".join(SUBSECTIONS)}')
        if name == "Breaking" and names:
            yield Problem(line.number, '"### Breaking" must come first')
        names.append(name)


def _releases(sections: list[Section]) -> Iterator[Problem]:
    newer = None
    for section in sections:
        name = f'"## {section.heading}"'
        if section.heading == UNRELEASED:
            if section is not sections[0]:
                yield Problem(section.line, f"{name} must be the first section, and the only one")
            continue
        if not VERSION.fullmatch(section.heading):
            yield Problem(section.line, f"{name} is not a version, such as v1.2.3 or v1.2.3-beta.1")
            continue
        if newer:
            if section.heading.startswith("v") != newer.startswith("v"):
                yield Problem(
                    section.line, f'{name} and "## {newer}" must both have a v, or neither'
                )
            if precedence(section.heading) >= precedence(newer):
                yield Problem(section.line, f"{name} must be older than {newer}, above it")
        if not section.has_entries:
            yield Problem(section.line, f"{name} has no entries")
        newer = section.heading


def check(text: str) -> list[Problem]:
    """What is wrong with the file itself."""
    lines, open_fence = read_lines(text)
    sections = read_sections(lines)
    problems = [*_misread_lines(lines, open_fence)]
    if lines[0].text.rstrip() != "# Changelog":
        problems.append(Problem(1, 'the first line must be "# Changelog"'))
    if not sections or sections[0].heading != UNRELEASED:
        line = sections[0].line if sections else 1
        problems.append(Problem(line, f'the first section must be "## {UNRELEASED}"'))
    problems += _releases(sections)
    for section in sections:
        problems += _subsections(section)
    return sorted(problems)


def check_versions(sections: list[Section], versions: Mapping[str, str], tag: str) -> list[str]:
    """What is wrong with the version in each manifest.

    It is the tag's, or without a tag it has a section, so that a commit that
    sets a version without its notes fails before it is tagged. Before the
    first release there is no section to have.
    """
    if tag:
        return [
            f"{path} is at {version}, but the tag is {tag}"
            for path, version in versions.items()
            if version != tag.removeprefix("v")
        ]
    released = {s.heading.removeprefix("v") for s in sections if VERSION.fullmatch(s.heading)}
    return [
        f"{path} is at {version}, which has no section"
        for path, version in versions.items()
        if released and version not in released
    ]
