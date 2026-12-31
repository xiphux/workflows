"""Reads one image's tags and manifests from a container registry."""

import base64
import urllib.error
import urllib.parse
from typing import Any

from shared.http import request

PAGE = 1000
MANIFEST_TYPES = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ]
)


class Registry:
    def __init__(self, url: str, image: str, user: str, token: str) -> None:
        self._url = f"{url}/v2/{image}"
        login = base64.b64encode(f"{user}:{token}".encode()).decode()
        query = urllib.parse.urlencode({"scope": f"repository:{image}:pull"})
        answer = request(f"{url}/token?{query}", headers={"Authorization": f"Basic {login}"})
        self._headers = {
            "Authorization": f"Bearer {answer['token']}",
            "Accept": MANIFEST_TYPES,
        }

    def tags(self) -> list[str]:
        found: list[str] = []
        while True:
            query = {"n": PAGE, **({"last": found[-1]} if found else {})}
            url = f"{self._url}/tags/list?{urllib.parse.urlencode(query)}"
            page = request(url, headers=self._headers)["tags"] or []
            found += page
            if len(page) < PAGE:
                return found

    def manifest(self, reference: str) -> dict[str, Any] | None:
        """What a tag or digest points at, or None if the registry lacks it."""
        try:
            return request(f"{self._url}/manifests/{reference}", headers=self._headers)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise
