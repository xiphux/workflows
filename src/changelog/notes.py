"""Writes a GitHub release's notes from its section of CHANGELOG.md."""

import re

from shared.changelog import Line, Section

from .versions import VERSION

LIST_ITEM = re.compile(r"\s*([-*+]|\d+[.)])\s")
# Headings, quotes, tables, link definitions, rules and blank lines.
OWN_LINE = re.compile(r"\s*(#{1,6}\s|[|>]|\[[^\]]+\]:|([-*_]\s*){3,}$|$)")


def _indented_code(body: list[Line]) -> set[int]:
    """The numbers of the lines that are code because of their indentation.

    Such a line is at least four columns right of the text of the list entry it
    is in, and does not follow a line of text, which it would continue.
    """
    code = set()
    content = 0  # the column where the current list entry's text starts
    after_text = False
    for line in body:
        text = line.text.expandtabs(4)
        if line.code or not text.strip():
            after_text = False
            continue
        indent = len(text) - len(text.lstrip())
        if not after_text and indent >= content + 4:
            code.add(line.number)
            continue
        item = LIST_ITEM.match(text)
        if item:
            content = item.end()
        elif not after_text:
            content = min(content, indent)
        after_text = not OWN_LINE.match(text)
    return code


def _unwrap(body: list[Line]) -> str:
    """The body with each wrapped paragraph or list entry on one line.

    GitHub shows a line break in a release's notes, unlike one in a file.
    """
    indented_code = _indented_code(body)
    lines: list[str] = []
    joinable = False
    for line in body:
        is_code = line.code or line.number in indented_code
        is_text = not is_code and not OWN_LINE.match(line.text)
        if joinable and is_text and not LIST_ITEM.match(line.text):
            lines[-1] += f" {line.text.lstrip()}"
        else:
            lines.append(line.text)
        # Two spaces or a backslash at the end break the line on purpose.
        joinable = is_text and not line.text.endswith(("  ", "\\"))
    return "\n".join(lines).strip("\n").rstrip()


def release_notes(sections: list[Section], tag: str, repository_url: str, image: str) -> str:
    """The notes for a tag: its section, and its commits since the version below."""
    releases = [section for section in sections if VERSION.fullmatch(section.heading)]
    index = next((i for i, section in enumerate(releases) if section.heading == tag), None)
    if index is None:
        raise ValueError(
            f'CHANGELOG.md has no "## {tag}" section. Add one below "## Unreleased", '
            "with the entries that are under it, before tagging"
        )
    parts = [_unwrap(releases[index].body)]
    if image:
        pull = f"docker pull {image}:{tag.removeprefix('v')}"
        parts = ["## Container image", f"```\n{pull}\n```", "## What's changed", *parts]
    if index + 1 < len(releases):
        commits = f"compare/{releases[index + 1].heading}...{tag}"
    else:
        commits = f"commits/{tag}"
    return "\n\n".join([*parts, f"**Commits**: {repository_url}/{commits}\n"])
