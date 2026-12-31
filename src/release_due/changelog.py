"""Reads the entries waiting for a release in CHANGELOG.md."""

import re


def unreleased(changelog: str) -> str:
    """The text under "## Unreleased", or "" if it holds no entry."""
    section = re.search(r"^## Unreleased[^\n]*\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not section:
        return ""
    text = section[1].strip()
    has_entry = any(line.strip() and not line.startswith("#") for line in text.splitlines())
    return text if has_entry else ""
