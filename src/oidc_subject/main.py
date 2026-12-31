"""Prints the claims that a cloud role's trust policy can match.

A policy that does not match fails without saying what it was given, so this
shows it: the subject's form depends on the repository's settings, and on the
job's branch and environment.
"""

import base64
import json
import os
import sys
from urllib.parse import quote

from shared.github import github_api
from shared.http import request

CLAIMS = (
    "sub",
    "aud",
    "ref",
    "environment",
    "event_name",
    "job_workflow_ref",
    "repository",
    "repository_id",
    "repository_owner_id",
)


def claims(token: str) -> dict:
    """The claims of a JWT, without checking its signature."""
    payload = token.split(".")[1]
    padding = "=" * (-len(payload) % 4)
    return json.loads(base64.urlsafe_b64decode(payload + padding))


def main() -> None:
    env = os.environ
    url = env.get("ACTIONS_ID_TOKEN_REQUEST_URL")
    if not url:
        print("::error title=OIDC subject::This job needs the permission id-token: write.")
        sys.exit(1)
    headers = {"Authorization": f"Bearer {env['ACTIONS_ID_TOKEN_REQUEST_TOKEN']}"}
    answer = request(f"{url}&audience={quote(env['INPUT_AUDIENCE'], safe='')}", headers=headers)
    token = answer["value"]
    # First, so that nothing after it can show the token in the log.
    print(f"::add-mask::{token}", flush=True)
    found = claims(token)
    print("The token's claims:")
    print(json.dumps({name: found.get(name) for name in CLAIMS}, indent=2))

    api = github_api(env["GITHUB_API_URL"], env["GITHUB_REPOSITORY"], env["GITHUB_TOKEN"])
    print("The repository's settings for the subject:")
    print(json.dumps(api("GET", "/actions/oidc/customization/sub"), indent=2))
