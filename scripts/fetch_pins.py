#!/usr/bin/env python3
"""Write data/pinned.json from the repos pinned on the GitHub profile.

Runs in the deploy workflow before the Zola build. Needs GITHUB_TOKEN.
If GitHub cannot be reached after a few tries it exits non-zero, so the
deploy stops and the live site stays as it was.
"""
import json
import os
import pathlib
import re
import sys
import time
import urllib.request

LOGIN = "benpaternostro"
KEEP = 3
OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "pinned.json"
QUERY = (
    'query { user(login: "%s") { pinnedItems(first: 6, types: REPOSITORY) '
    "{ nodes { ... on Repository { name url description isPrivate } } } } }" % LOGIN
)


def short(description: str) -> str:
    """Keep a short description whole, and only the first clause of a long one."""
    description = description.strip()
    if len(description) <= 45:
        return description
    first = re.split(r" - |\. |, |: |; ", description.strip(), maxsplit=1)[0]
    return first.rstrip(".").strip()


def pick(payload: dict) -> list[dict]:
    nodes = payload["data"]["user"]["pinnedItems"]["nodes"]
    repos = [
        {
            "name": n["name"],
            "url": n["url"],
            "note": short(n.get("description") or ""),
        }
        for n in nodes
        if n and not n.get("isPrivate")
    ]
    return repos[:KEEP]


def fetch(token: str) -> dict:
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "site-build",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = json.load(response)
    if payload.get("errors") or not (payload.get("data") or {}).get("user"):
        raise RuntimeError(f"GitHub answered without pins: {payload.get('errors')}")
    return payload


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("GITHUB_TOKEN is not set", file=sys.stderr)
        return 1
    error: Exception | None = None
    for attempt in range(4):
        try:
            repos = pick(fetch(token))
            OUT.write_text(json.dumps(repos, indent=2) + "\n", encoding="utf-8")
            print(f"Wrote {len(repos)} pinned repos: {', '.join(r['name'] for r in repos)}")
            return 0
        except Exception as exc:  # noqa: BLE001 - any failure gets a retry
            error = exc
            time.sleep(5 * (attempt + 1))
    print(f"Could not read pinned repos: {error}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
