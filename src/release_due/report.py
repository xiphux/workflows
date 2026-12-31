"""Decides whether a release is due, and says why."""

from collections.abc import Container
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from . import advisories, image
from .advisories import Advisory
from .changelog import unreleased
from .git import Repo
from .lockfiles import LOCKFILES, Package
from .manifests import published

KINDS = ("image", "binary", "library")


@dataclass
class Config:
    # What a release publishes: one of KINDS
    kind: str
    # Development dependencies compiled into what ships
    bundled: list[str] = field(default_factory=list)
    # Files or directories that ship as they are; any change counts
    paths: list[str] = field(default_factory=list)
    # A library's published manifests
    manifests: list[str] = field(default_factory=lambda: ["package.json"])
    # The container image, without a tag
    image: str = ""
    # The tag the default branch publishes
    branch_tag: str = "main"
    max_age_days: int = 30


@dataclass
class Report:
    release: str
    released_on: str
    max_age_days: int
    # Fixed on the branch and serious enough not to wait
    urgent: list[Advisory] = field(default_factory=list)
    # Fixed on the branch; counted, but not a reason by themselves
    minor: list[Advisory] = field(default_factory=list)
    # What ships differently now, if the oldest of it is over the age limit
    changes: list[str] = field(default_factory=list)
    changelog_waiting: bool = False

    @property
    def due(self) -> bool:
        return bool(self.urgent or self.changes or self.changelog_waiting)


def _shipped_packages(repo: Repo, ref: str, config: Config) -> dict[str, set[Package]]:
    """The packages that ship at `ref`, by OSV ecosystem."""
    found = {}
    for lockfile in LOCKFILES:
        lock = repo.read(ref, lockfile.path)
        if lock is not None:
            manifest = repo.read(ref, lockfile.manifest) or ""
            found[lockfile.ecosystem] = lockfile.shipped(lock, manifest, config.bundled)
    return found


def _shipped_state(repo: Repo, ref: str, config: Config) -> dict[str, str]:
    """Everything a release at `ref` would ship, as comparable name -> value."""
    state: dict[str, str] = {}
    if config.kind == "library":
        for path in config.manifests:
            text = repo.read(ref, path)
            prefix = "" if len(config.manifests) == 1 else f"{path}: "
            if text is not None:
                state |= {prefix + name: value for name, value in published(text).items()}
    else:
        for packages in _shipped_packages(repo, ref, config).values():
            versions: dict[str, list[str]] = {}
            for name, version in sorted(packages):
                versions.setdefault(name, []).append(version)
            state |= {name: ", ".join(held) for name, held in versions.items()}
    if config.kind == "image":
        dockerfile = repo.read(ref, "Dockerfile")
        if dockerfile is None:
            raise ValueError(f"no Dockerfile at {ref}")
        state["base image"] = ", ".join(image.base_images(dockerfile))
    for path in config.paths:
        state[path] = repo.object_id(ref, path) or ""
    return state


def _check_settings(repo: Repo, release: str, config: Config) -> None:
    """Refuse a setting that matches nothing, which would read as "no change".

    Being in only one of the release and HEAD is an addition or a removal.
    """
    refs = (release, "HEAD")
    named = config.paths + (config.manifests if config.kind == "library" else [])
    for path in named:
        if not any(repo.object_id(ref, path) for ref in refs):
            raise ValueError(f"{path} is in neither {release} nor HEAD")
    if config.kind == "library":
        return
    locks = [
        (lockfile, lock, repo.read(ref, lockfile.manifest) or "")
        for lockfile in LOCKFILES
        for ref in refs
        if (lock := repo.read(ref, lockfile.path)) is not None
    ]
    if config.kind == "binary" and not locks:
        raise ValueError("no Cargo.lock, uv.lock or pnpm-lock.yaml at the repository's root")
    declared = {name for lockfile, *texts in locks for name in lockfile.declared(*texts)}
    unknown = [name for name in config.bundled if name not in declared]
    if unknown:
        raise ValueError(f"bundled packages the project does not depend on: {', '.join(unknown)}")


def _differing(before: dict[str, str], after: dict[str, str]) -> set[str]:
    return {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}


def _describe(before: dict[str, str], after: dict[str, str], paths: list[str]) -> list[str]:
    lines = []
    for name in sorted(_differing(before, after)):
        old, new = before.get(name), after.get(name)
        if name in paths:
            lines.append(f"`{name}` changed")
        elif old is None:
            lines.append(f"`{name}` `{new}` added")
        elif new is None:
            lines.append(f"`{name}` `{old}` removed")
        elif max(len(old), len(new)) > 200:
            lines.append(f"`{name}` changed")
        else:
            lines.append(f"`{name}` `{old}` → `{new}`")
    return lines


def _waiting(repo: Repo, ref: str, release: str) -> str:
    return unreleased(repo.read(ref, "CHANGELOG.md") or "", release)


def build(
    repo: Repo, config: Config, now: datetime, published: Container[str] | None = None
) -> Report | None:
    """The state of the last release, or None if there has not been one.

    Every version tag is a release, unless given the published ones.
    """
    if config.kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}, not {config.kind!r}")
    if repo.is_shallow():
        raise ValueError("the checkout is shallow: fetch the full history (fetch-depth: 0)")
    release = repo.last_release(published)
    if release is None:
        return None

    report = Report(release, repo.commit_date(release), config.max_age_days)
    # On a tag push the image may not be published yet, so don't look for it.
    if repo.is_head(release):
        return report
    released, current = (_shipped_state(repo, ref, config) for ref in (release, "HEAD"))
    _check_settings(repo, release, config)

    fixed: list[Advisory] = []
    if config.kind != "library":
        packages = _shipped_packages(repo, "HEAD", config)
        for ecosystem, before in _shipped_packages(repo, release, config).items():
            fixed += advisories.fixed_since_release(
                before, packages.get(ecosystem, set()), ecosystem
            )
    if config.kind == "image":
        tag = release.removeprefix("v")
        scanned = image.fixed_since_release(config.image, tag, config.branch_tag, Path(repo.root))
        # The scan also sees the locked packages that are installed unbundled.
        known = {(advisory.package, name) for advisory in fixed for name in advisory.aliases}
        fixed += [found for found in scanned if (found.package, found.id) not in known]
    report.urgent = [advisory for advisory in fixed if advisory.urgent]
    report.minor = [advisory for advisory in fixed if not advisory.urgent]

    cutoff = repo.commit_before(now - timedelta(days=config.max_age_days), release)
    if cutoff:
        # Something has waited too long if it already differed from the release
        # then, and still does.
        then = _shipped_state(repo, cutoff, config)
        if _differing(released, then) & _differing(released, current):
            report.changes = _describe(released, current, config.paths)
        report.changelog_waiting = all(_waiting(repo, ref, release) for ref in (cutoff, "HEAD"))
    return report
