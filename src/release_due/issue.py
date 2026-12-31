"""Keeps one GitHub issue in step with whether a release is due."""

import re
from collections.abc import Callable
from typing import Any

from .advisories import Advisory
from .http import request
from .report import Report

TITLE = "Release due"
AUTHOR = "github-actions[bot]"
# Finds the issue again, and records the advisories it has already announced,
# by every id they have: which one is shown can change as databases link them.
MARKER = re.compile(r"<!-- release-due:([^>]*)-->")

# GitHub refuses a body over 65,536 characters. These leave the rest of it to
# the marker, which has to list every advisory.
MAX_LINKS_PER_PACKAGE = 10
MAX_ADVISORY_CHARACTERS = 20_000
MAX_CHANGE_CHARACTERS = 10_000

Api = Callable[..., Any]


def _fit(lines: list[str], limit: int) -> str:
    """The lines that fit within `limit` characters, and how many did not."""
    size = 0
    for index, line in enumerate(lines):
        size += len(line) + 1
        if size > limit:
            return "\n".join([*lines[:index], f"- and {len(lines) - index} more"])
    return "\n".join(lines)


def _by_package(found: list[Advisory]) -> str:
    groups: dict[tuple[str, str], list[str]] = {}
    for advisory in found:
        rating = f" ({advisory.severity.lower()})" if advisory.severity else ""
        link = f"[{advisory.id}](https://osv.dev/vulnerability/{advisory.id}){rating}"
        groups.setdefault((advisory.package, advisory.version), []).append(link)
    lines = []
    for (package, version), links in sorted(groups.items()):
        extra = len(links) - MAX_LINKS_PER_PACKAGE
        shown = links[:MAX_LINKS_PER_PACKAGE] + ([f"and {extra} more"] if extra > 0 else [])
        lines.append(f"- `{package}` {version}: {', '.join(shown)}")
    return _fit(lines, MAX_ADVISORY_CHARACTERS)


def render(report: Report) -> str:
    since = f"`{report.release}` ({report.released_on})"
    ids = " ".join(sorted({name for advisory in report.urgent for name in advisory.names}))
    parts = [f"<!-- release-due:{ids} -->", f"The last release is {since}."]
    if report.urgent:
        parts += [
            "## Vulnerabilities the release has and the default branch has fixed",
            _by_package(report.urgent),
            "These match versions against advisories. "
            "They don't show that the project can be attacked through them.",
        ]
    if report.minor:
        parts.append(f"Less severe advisories also fixed: {len(report.minor)}.")
    if report.changelog_waiting:
        parts += [
            "## Changelog",
            f"Entries have been under `## Unreleased` for over {report.max_age_days} days.",
        ]
    if report.changes:
        changes = _fit([f"- {line}" for line in report.changes], MAX_CHANGE_CHARACTERS)
        parts += [
            "## What ships has changed",
            f"The oldest change has waited over {report.max_age_days} days.",
            f"<details><summary>{len(report.changes)} changes</summary>\n\n{changes}\n\n</details>",
        ]
    parts.append(
        "This issue closes itself after a release. "
        "Closing it by hand hides it until the next scheduled check."
    )
    return "\n\n".join(parts) + "\n"


def github_api(url: str, repository: str, token: str) -> Api:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    def call(method: str, path: str, body: Any = None) -> Any:
        return request(f"{url}/repos/{repository}{path}", body, method=method, headers=headers)

    return call


def published_releases(api: Api) -> set[str]:
    """The tags that have a GitHub release, up to the newest 100."""
    releases = api("GET", "/releases?per_page=100")
    return {release["tag_name"] for release in releases if not release["draft"]}


def _find(api: Api) -> dict | None:
    issues = api("GET", "/issues?state=open&creator=github-actions%5Bbot%5D&per_page=100")
    return next(
        (
            issue
            for issue in issues
            if issue["user"]["login"] == AUTHOR
            and "pull_request" not in issue
            and MARKER.search(issue["body"] or "")
        ),
        None,
    )


def sync(report: Report, api: Api) -> str:
    """Open, update or close the issue, and say which."""
    issue = _find(api)
    if not report.due:
        if not issue:
            return "No release is due."
        path = f"/issues/{issue['number']}"
        message = f"Nothing is waiting for a release since `{report.release}`."
        api("POST", f"{path}/comments", {"body": message})
        api("PATCH", path, {"state": "closed", "state_reason": "completed"})
        return f"Closed #{issue['number']}."

    body = render(report)
    if not issue:
        created = api("POST", "/issues", {"title": TITLE, "body": body})
        return f"Opened #{created['number']}."

    path = f"/issues/{issue['number']}"
    marker = MARKER.search(issue["body"])
    announced = set(marker[1].split()) if marker else set()
    fresh = [advisory for advisory in report.urgent if not advisory.names & announced]
    # An edit notifies nobody, and a new vulnerability should. This goes before
    # the edit, which records it as announced: failing in between repeats the
    # comment rather than losing it.
    if fresh:
        text = "More vulnerabilities are fixed but not released:\n\n"
        api("POST", f"{path}/comments", {"body": text + _by_package(fresh)})
    if issue["body"].replace("\r\n", "\n").strip() != body.strip():
        api("PATCH", path, {"body": body})
    return f"#{issue['number']} is up to date."
