"""Reads the entries waiting for a release in CHANGELOG.md."""

import re

from shared.changelog import read_lines, read_sections


def unreleased(changelog: str, release: str) -> str:
    """The text from "## Unreleased" down to `release`, or "" if it holds no entry.

    That includes the section of a later version that was never published. If
    `release` has no section, only the text under "## Unreleased" counts.
    """
    lines, _ = read_lines(changelog)
    sections = read_sections(lines)
    start = next((i for i, s in enumerate(sections) if s.heading.startswith("Unreleased")), None)
    if start is None:
        return ""
    version = re.compile(rf"v?{re.escape(release.removeprefix('v'))}(?![\w.+-])")
    end = next(
        (i for i, s in enumerate(sections[start:], start) if version.match(s.heading)), start + 1
    )
    waiting = sections[start:end]
    if not any(section.has_entries for section in waiting):
        return ""
    last = waiting[-1].body[-1].number if waiting[-1].body else waiting[-1].line
    return "\n".join(line.text for line in lines[waiting[0].line : last]).strip()
