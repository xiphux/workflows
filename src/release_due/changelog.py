"""Reads the entries waiting for a release in CHANGELOG.md."""

import re


def unreleased(changelog: str, release: str) -> str:
    """The text from "## Unreleased" down to `release`, or "" if it holds no entry.

    That includes the section of a later version that was never published. If
    `release` has no section, only the text under "## Unreleased" counts.
    """
    section = re.search(r"^## Unreleased[^\n]*\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not section:
        return ""
    version = re.escape(release.removeprefix("v"))
    released = re.compile(rf"^## v?{version}(?![\w.+-])", re.M).search(changelog, section.start(1))
    text = (changelog[section.start(1) : released.start()] if released else section[1]).strip()
    has_entry = any(line.strip() and not line.startswith("#") for line in text.splitlines())
    return text if has_entry else ""
