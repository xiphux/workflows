"""Finds the advisories a release carries and the branch no longer does."""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from shared.http import request

from .lockfiles import Package

# OSV accepts up to 1000 queries in a batch.
BATCH = 500
MINOR = {"LOW", "MODERATE", "MEDIUM", "INFORMATIONAL"}


@dataclass
class Advisory:
    id: str
    package: str
    version: str
    # None where the database does not rate it
    severity: str | None
    aliases: set[str] = field(default_factory=set)

    @property
    def names(self) -> set[str]:
        return {self.id, *self.aliases}

    @property
    def urgent(self) -> bool:
        """Unrated counts as urgent: silence is not a low rating."""
        return self.severity not in MINOR


def _api() -> str:
    return os.environ.get("OSV_API_URL", "https://api.osv.dev")


def _find(packages: set[Package], ecosystem: str) -> dict[str, set[Package]]:
    """The packages each advisory id affects."""
    ordered = sorted(packages)
    found: dict[str, set[Package]] = {}
    for start in range(0, len(ordered), BATCH):
        batch = ordered[start : start + BATCH]
        queries = [
            {"package": {"name": name, "ecosystem": ecosystem}, "version": version}
            for name, version in batch
        ]
        pending = list(zip(batch, queries, strict=True))
        while pending:
            body = {"queries": [query for _, query in pending]}
            results = request(f"{_api()}/v1/querybatch", body)["results"]
            unfinished = []
            for (package, query), result in zip(pending, results, strict=True):
                for advisory in result.get("vulns", []):
                    found.setdefault(advisory["id"], set()).add(package)
                if token := result.get("next_page_token"):
                    unfinished.append((package, {**query, "page_token": token}))
            pending = unfinished
    return found


def _severity(detail: dict) -> str | None:
    if any(
        (affected.get("database_specific") or {}).get("informational")
        for affected in detail.get("affected", [])
    ):
        return "INFORMATIONAL"
    rating = (detail.get("database_specific") or {}).get("severity")
    return rating.upper() if isinstance(rating, str) else None


def fixed_since_release(
    released: set[Package], current: set[Package], ecosystem: str
) -> list[Advisory]:
    before = _find(released, ecosystem)
    after = _find(current, ecosystem)
    gone = sorted(set(before) - set(after))
    with ThreadPoolExecutor(8) as pool:
        details = list(pool.map(lambda id: request(f"{_api()}/v1/vulns/{id}"), gone))

    merged: list[Advisory] = []
    for detail in details:
        names = {detail["id"], *detail.get("aliases", [])}
        # The branch may still have it under another database's id.
        if detail.get("withdrawn") or names & set(after):
            continue
        for package, version in sorted(before[detail["id"]]):
            severity = _severity(detail)
            same = next((a for a in merged if a.package == package and a.aliases & names), None)
            if same:
                same.aliases |= names
                same.severity = same.severity or severity
            else:
                merged.append(Advisory(detail["id"], package, version, severity, names))
    return merged
