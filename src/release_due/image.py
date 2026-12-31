"""Compares the vulnerabilities in the released image with the branch's."""

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .advisories import Advisory

# Renovate updates this through the custom manager in .github/renovate.json5.
GRYPE = "ghcr.io/anchore/grype:v0.118.0@sha256:8a93fc48da96bd6ec5981279d099b69de11541dc68fdf222fb9161f8ff284af7"
# A Docker volume, so that the scans share one download of the database.
DATABASE = "release-due-grype-db"
URGENT = {"High", "Critical"}


def base_images(dockerfile: str) -> list[str]:
    """The external images a Dockerfile builds from."""
    stages: set[str] = set()
    images: list[str] = []
    for match in re.finditer(
        r"^FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", dockerfile, re.M | re.I
    ):
        source, stage = match.groups()
        if source not in stages and source != "scratch" and source not in images:
            images.append(source)
        if stage:
            stages.add(stage)
    return images


def _grype(*args: str, options: tuple[str, ...] = ()) -> str:
    command = ["docker", "run", "--rm", "-v", f"{DATABASE}:/db", "-e", "GRYPE_DB_CACHE_DIR=/db"]
    return subprocess.run(
        [*command, *options, GRYPE, *args],
        check=True,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ).stdout


def _scan(image: str, config: Path, *, only_fixed: bool) -> list[dict]:
    options = ["-e", "GRYPE_DB_AUTO_UPDATE=false"]
    args = [image, "--platform", "linux/amd64", "-o", "json", "-q"]
    if only_fixed:
        args.append("--only-fixed")
    if config.exists():
        options += ["-v", f"{config}:/grype.yaml:ro"]
        args += ["-c", "/grype.yaml"]
    return json.loads(_grype(*args, options=tuple(options)))["matches"]


def fixed_since_release(image: str, released: str, current: str, root: Path) -> list[Advisory]:
    """High and critical findings in the released tag that the current one lacks."""
    config = (root / ".grype.yaml").resolve()
    _grype("db", "update", "-q")
    with ThreadPoolExecutor(2) as pool:
        # The branch may have a vulnerability that its own packages have no fix
        # for yet. That is not one it has fixed.
        scans = [
            pool.submit(_scan, f"{image}:{released}", config, only_fixed=True),
            pool.submit(_scan, f"{image}:{current}", config, only_fixed=False),
        ]
        before, after = (scan.result() for scan in scans)
    remaining = {(m["vulnerability"]["id"], m["artifact"]["name"]) for m in after}
    fixed: dict[tuple[str, str], Advisory] = {}
    for match in before:
        finding, artifact = match["vulnerability"], match["artifact"]
        key = (finding["id"], artifact["name"])
        if finding["severity"] in URGENT and key not in remaining:
            fixed[key] = Advisory(
                finding["id"], artifact["name"], artifact["version"], finding["severity"].upper()
            )
    return list(fixed.values())
