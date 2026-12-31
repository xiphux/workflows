"""JSON over HTTP, retrying what is worth retrying."""

import http.client
import json
import time
import urllib.error
import urllib.request
from typing import Any

ATTEMPTS = 3
TIMEOUT_SECONDS = 30
# How much of an error's body to show
ANSWER_BYTES = 1000


def request(
    url: str,
    body: Any = None,
    *,
    method: str | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    """The decoded answer, or None if it is empty, as a deletion's is."""
    data = None if body is None else json.dumps(body).encode()
    call = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    # A repeated POST could open a second issue, so only a read is retried.
    # OSV's queries are POSTs too, but a lost one just fails the weekly run.
    attempts = ATTEMPTS if call.get_method() == "GET" else 1
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(call, timeout=TIMEOUT_SECONDS) as response:
                answer = response.read()
                return json.loads(answer) if answer else None
        except urllib.error.HTTPError as error:
            if error.code < 500 or attempt == attempts:
                reason = error.read(ANSWER_BYTES).decode(errors="replace")
                error.add_note(f"{call.get_method()} {url} answered: {reason}")
                raise
        except (OSError, http.client.HTTPException):
            if attempt == attempts:
                raise
        time.sleep(attempt)
    raise AssertionError("unreachable")
