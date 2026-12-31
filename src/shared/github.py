"""GitHub's REST API for one repository."""

from collections.abc import Callable
from typing import Any

from .http import request

Api = Callable[..., Any]


def github_api(url: str, repository: str, token: str) -> Api:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    def call(method: str, path: str, body: Any = None) -> Any:
        return request(f"{url}/repos/{repository}{path}", body, method=method, headers=headers)

    return call
