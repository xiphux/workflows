"""Versions, as headings, tags and manifests write them."""

import json
import re
import tomllib
from pathlib import Path

VERSION = re.compile(
    r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
)


def precedence(version: str) -> tuple:
    """A key that sorts versions as semver does.

    A prerelease comes before its release. Its parts compare as numbers if they
    are, a number comes before a word, and of two that start alike the longer
    comes last.
    """
    match = VERSION.fullmatch(version)
    if not match:
        raise ValueError(f"{version} is not a version")
    *numbers, prerelease = match.groups()
    parts = [
        (0, int(part), "") if re.fullmatch("[0-9]+", part) else (1, 0, part)
        for part in (prerelease or "").split(".")
    ]
    return (*map(int, numbers), prerelease is None, parts)


def is_prerelease(version: str) -> bool:
    match = VERSION.fullmatch(version)
    return bool(match and match[4])


def manifest_version(path: Path) -> str:
    """The version in a package.json, pyproject.toml or Cargo.toml."""
    text = path.read_text(encoding="utf-8")
    if path.name == "package.json":
        version = json.loads(text).get("version")
    elif path.name == "pyproject.toml":
        version = tomllib.loads(text).get("project", {}).get("version")
    elif path.name == "Cargo.toml":
        manifest = tomllib.loads(text)
        package = manifest.get("package") or manifest.get("workspace", {}).get("package", {})
        version = package.get("version")
    else:
        raise ValueError(f"{path.name} is not a package.json, pyproject.toml or Cargo.toml")
    if not isinstance(version, str):
        raise ValueError(f"{path} holds no version")
    return version
