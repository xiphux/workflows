"""Fails on the serious advisories a change adds, not on every one there is.

An advisory published against a package that is already locked would otherwise
fail every pull request, whatever it changes, and two that each fix one could
never merge, since each still has the other's.
"""

import os
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path

from shared.annotations import annotate, escape
from shared.github import github_api

from .baseline import find_in_actions, find_locally
from .git import git
from .packages import LOCKFILES, Advisories, Advisory, audit, find_tool


def _baseline(env: Mapping[str, str], root: Path) -> str | None:
    if env.get("GITHUB_ACTIONS") != "true":
        return find_locally(root)
    url = env.get("GITHUB_API_URL", "https://api.github.com")
    api = github_api(url, env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"])
    return find_in_actions(api, root, env, env["INPUT_WORKFLOWS"].split(), env["INPUT_JOB"])


def _describe(advisory: Advisory) -> str:
    first, *rest = advisory.paths
    via = f"{first} and {len(rest)} more" if rest else first
    return f"{advisory.id} ({advisory.severity}) {advisory.package}: {advisory.title}. Via {via}"


def compare(head: Advisories, base: Advisories) -> tuple[list[str], list[str]]:
    """What the change adds and what was there before, described.

    Another copy of an advisory's package adds nothing, or any update that
    moves one would fail. Reaching it from production dependencies does, if
    only development dependencies did before.
    """
    added, existing = [], []
    for id, advisory in head.items():
        text = _describe(advisory)
        if id not in base:
            added.append(text)
        elif advisory.shipped and not base[id].shipped:
            added.append(f"{text}. It was only in development dependencies before")
        else:
            existing.append(text)
    return added, existing


def _audit_commit(root: Path, commit: str, directory: str, tool: str, production_only: bool):
    """The commit's advisories, none if it does not have the project yet."""
    with tempfile.TemporaryDirectory() as temporary:
        tree = Path(temporary).resolve() / "tree"
        git(root, "worktree", "add", "--detach", "--quiet", str(tree), commit)
        try:
            project = tree / directory
            if not (project / LOCKFILES[tool]).exists():
                return {}
            return audit(project, tree, tool, production_only=production_only)
        finally:
            git(root, "worktree", "remove", "--force", str(tree))


def audit_dependencies(env: Mapping[str, str]) -> bool:
    """Whether the change adds no serious advisory."""
    root = Path(git(Path(env.get("GITHUB_WORKSPACE") or "."), "rev-parse", "--show-toplevel"))
    directory = env.get("INPUT_DIRECTORY") or "."
    production_only = env.get("INPUT_PRODUCTION_ONLY") == "true"
    project = (root / directory).resolve()
    tool = find_tool(project)
    commit = _baseline(env, root)
    head = audit(project, root, tool, production_only=production_only)
    base = _audit_commit(root, commit, directory, tool, production_only) if commit else {}
    added, existing = compare(head, base)
    for text in existing:
        annotate("warning", "Existing advisory", f"{text}. The baseline has it too")
    for text in added:
        annotate("error", "New advisory", text)
    # An annotation shows only the first path.
    for advisory in head.values():
        for path in advisory.paths:
            scope = "" if path in advisory.shipped else " (development)"
            print(escape(f"  {advisory.id} {path}{scope}"))
    print(f"{len(added)} new and {len(existing)} existing high or critical advisories.")
    return not added


def _run(title: str, check: Callable[[], bool]) -> None:
    """Exit with an error unless the check passes, and show why if it could not run."""
    try:
        passed = check()
    except Exception as error:
        text = "\n".join([str(error) or repr(error), *getattr(error, "__notes__", [])])
        annotate("error", title, text)
        raise
    sys.exit(0 if passed else 1)


def dependencies() -> None:
    """The audit-dependencies action."""
    _run("Audit failed", lambda: audit_dependencies(os.environ))


def baseline() -> None:
    """The audit-baseline action."""

    def write() -> bool:
        commit = _baseline(os.environ, Path(os.environ.get("GITHUB_WORKSPACE") or "."))
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            output.write(f"sha={commit or ''}\n")
        return True

    _run("Audit baseline", write)
