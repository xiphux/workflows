"""Checks that a cleanup left every tagged image whole.

A tag of a multi-platform image points at an index, which points at an untagged
manifest for each platform and attestation. Deleting one of those as if it were
a leftover breaks the image without a trace until somebody pulls it.
"""

import os
import sys
from concurrent.futures import ThreadPoolExecutor

from .registry import Registry

# Requests at once
CONCURRENCY = 8


def broken_tags(registry: Registry) -> tuple[int, dict[str, list[str]]]:
    """How many tags there are, and the digests missing from each broken one."""
    with ThreadPoolExecutor(CONCURRENCY) as pool:
        tags = registry.tags()
        children: dict[str, list[str]] = {}
        for tag, manifest in zip(tags, pool.map(registry.manifest, tags), strict=True):
            # Without a manifest, the tag was deleted after it was listed.
            if manifest is not None:
                children[tag] = [child["digest"] for child in manifest.get("manifests", [])]
        digests = list({digest for found in children.values() for digest in found})
        present = dict(zip(digests, pool.map(registry.manifest, digests), strict=True))
    missing = {
        tag: [digest for digest in found if present[digest] is None]
        for tag, found in children.items()
    }
    return len(children), {tag: digests for tag, digests in missing.items() if digests}


def main() -> None:
    env = os.environ
    owner = env["GITHUB_REPOSITORY_OWNER"].lower()
    image = f"{owner}/{env['INPUT_PACKAGE']}"
    url = env.get("REGISTRY_URL", "https://ghcr.io")
    registry = Registry(url, image, env["GITHUB_ACTOR"], env["GITHUB_TOKEN"])
    count, broken = broken_tags(registry)
    if not count:
        sys.exit(f"::error::{image} has no tagged image left.")
    for tag, digests in broken.items():
        print(f"::error::{image}:{tag} is broken: the registry lacks {', '.join(digests)}.")
    if broken:
        sys.exit(1)
    print(f"All {count} tagged images are whole.")
