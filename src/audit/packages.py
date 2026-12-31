"""Reads the serious advisories in an npm or pnpm project's lockfile.

Configuration can narrow an audit, or send it to a server whose empty answer
reads as clean, without saying so. What matters is therefore set on the command
line, dropped from the environment, or refused.
"""

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SEVERE = {"high", "critical"}
LOCKFILES = {"pnpm": "pnpm-lock.yaml", "npm": "package-lock.json"}
REGISTRY = "--registry=https://registry.npmjs.org/"
# npm reads NODE_ENV=production as leaving out development dependencies. The
# tools need none of the job's credentials.
DROPPED_VARIABLES = re.compile(
    r"(npm_config_|pnpm_config_|actions_|input_).*|.*_token"
    r"|node_env|node_extra_ca_certs|(https?|all|no)_proxy",
    re.I,
)
# Settings that can stand a server in for the registry, and that no option
# reliably overrides. In YAML they are at the top level: anything indented is
# in a list or a catalog.
_SETTING = r"""["']?(https?[-_]?proxy|proxy|no[-_]?proxy|strict[-_]?ssl|cafile|ca)["']?"""
ROUTING = {
    ".npmrc": re.compile(rf"^\s*{_SETTING}(?:\[\])?\s*=", re.I | re.M),
    "pnpm-workspace.yaml": re.compile(rf"^{_SETTING}\s*:", re.I | re.M),
}


@dataclass
class Advisory:
    id: str
    severity: str
    package: str
    title: str
    # What leads to the package, from production dependencies and from others
    shipped: set[str] = field(default_factory=set)
    development: set[str] = field(default_factory=set)

    @property
    def paths(self) -> list[str]:
        """Every path, those that ship first."""
        return [*sorted(self.shipped), *sorted(self.development - self.shipped)]


Advisories = dict[str, Advisory]


def _record(found: Advisories, advisory: Advisory, paths: list[str] | None, *, ships: bool) -> None:
    entry = found.setdefault(advisory.id, advisory)
    (entry.shipped if ships else entry.development).update(paths or ["(no path reported)"])


def read_pnpm(report: Any) -> Advisories:
    found: Advisories = {}
    for each in report["advisories"].values():
        if each["severity"].lower() not in SEVERE:
            continue
        id = each.get("github_advisory_id") or f"npm-{each['id']}"
        for finding in each["findings"]:
            advisory = Advisory(id, each["severity"], each["module_name"], each["title"])
            _record(found, advisory, finding.get("paths"), ships=finding.get("dev") is not True)
    return found


def read_npm(report: Any) -> Advisories:
    """Counts everything as shipped, since npm does not say what is not."""
    found: Advisories = {}
    for package in report["vulnerabilities"].values():
        for via in package["via"]:
            # A string names another package in the report, listed there itself.
            if isinstance(via, str) or via["severity"].lower() not in SEVERE:
                continue
            ghsa = re.search(r"GHSA-[\w-]+", via.get("url") or "")
            id = ghsa[0] if ghsa else f"npm-{via['source']}"
            advisory = Advisory(id, via["severity"], via["name"], via["title"])
            _record(found, advisory, package.get("nodes"), ships=True)
    return found


def find_tool(project: Path) -> str:
    found = [tool for tool, lockfile in LOCKFILES.items() if (project / lockfile).exists()]
    if len(found) != 1:
        raise ValueError(f"{project} needs one of {' and '.join(LOCKFILES.values())}")
    return found[0]


def _refuse_routing(project: Path, root: Path) -> None:
    for directory in [project, *project.parents]:
        for name, pattern in ROUTING.items():
            file = directory / name
            setting = pattern.search(file.read_text()) if file.exists() else None
            if setting:
                raise RuntimeError(
                    f"{file.relative_to(root)} sets {setting[1]}, which can route the audit "
                    "through something other than the registry"
                )
        if directory == root:
            return


def _command(tool: str, production_only: bool) -> list[str]:
    if tool == "pnpm":
        options = ["--audit-level=low", "--optional", REGISTRY, "--ignore-pnpmfile"]
        return ["pnpm", "audit", "--json", *options, *(["--prod"] if production_only else [])]
    options = ["--include=optional", "--include=peer", REGISTRY]
    options += ["--offline=false", "--legacy-peer-deps=false"]
    # npm's --include wins over its --omit, so only one of them can be given.
    options.append("--omit=dev" if production_only else "--include=dev")
    return ["npm", "audit", "--json", *options]


def audit(project: Path, root: Path, tool: str, *, production_only: bool) -> Advisories:
    """The high and critical advisories in the project, by id."""
    _refuse_routing(project, root)
    env = {
        name: value for name, value in os.environ.items() if not DROPPED_VARIABLES.fullmatch(name)
    }
    result = subprocess.run(
        _command(tool, production_only), cwd=project, env=env, capture_output=True, text=True
    )
    # Both exit with an error whenever they find something, so only a report
    # that cannot be read tells a failure. pnpm prints warnings ahead of it.
    try:
        start = re.search(r"^\{", result.stdout, re.M)
        report = json.loads(result.stdout[start.start() :] if start else "")
        return (read_pnpm if tool == "pnpm" else read_npm)(report)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        output = f"{result.stderr}{result.stdout}".strip()
        raise RuntimeError(f"{tool} audit gave no report that can be read: {output}") from error
