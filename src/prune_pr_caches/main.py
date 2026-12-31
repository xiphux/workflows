"""Deletes the Actions caches of closed pull requests.

Only the pull request that saved a cache can restore it, so nothing reads it
once that is closed. It still counts towards the repository's limit, at which
GitHub evicts the least recently used caches, the default branch's included.
"""

import os
import re
import urllib.error
from collections.abc import Iterator

from shared.github import Api, github_api

PAGE = 100


def _pages(api: Api, path: str, key: str | None = None) -> Iterator[dict]:
    """Every item of a listing, which is under `key` if the answer is an object."""
    page = 1
    while True:
        answer = api("GET", f"{path}&per_page={PAGE}&page={page}")
        items = answer[key] if key else answer
        yield from items
        if len(items) < PAGE:
            return
        page += 1


def _pull_request(cache: dict) -> int | None:
    match = re.match(r"refs/pull/(\d+)/", cache["ref"])
    return int(match[1]) if match else None


def _delete(api: Api, cache: dict) -> None:
    try:
        api("DELETE", f"/actions/caches/{cache['id']}")
    except urllib.error.HTTPError as error:
        # GitHub evicted it first.
        if error.code != 404:
            raise


def prune(api: Api) -> str:
    """Delete them, and say how many."""
    # Sorted by what does not change while the pages are read. The caches come
    # first, so that a pull request opened in between counts as open.
    listing = "/actions/caches?sort=created_at&direction=asc"
    caches = [
        cache
        for cache in _pages(api, listing, "actions_caches")
        if _pull_request(cache) is not None
    ]
    still_open = {pull["number"] for pull in _pages(api, "/pulls?state=open&sort=created")}
    dead = [cache for cache in caches if _pull_request(cache) not in still_open]
    for cache in dead:
        _delete(api, cache)
    megabytes = sum(cache["size_in_bytes"] for cache in dead) // 1_000_000
    return (
        f"Deleted {len(dead)} caches of closed pull requests, {megabytes} MB. "
        f"Kept {len(caches) - len(dead)} of open ones."
    )


def main() -> None:
    env = os.environ
    url = env.get("GITHUB_API_URL", "https://api.github.com")
    print(prune(github_api(url, env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"])))
