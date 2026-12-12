"""Developer-only recorder for sanitized provider response fixtures.

Example:
  TMDB_READ_ACCESS_TOKEN=... python tools/record_fixtures.py \
    --provider tmdb --name signal-search \
    --url https://api.themoviedb.org/3/search/tv \
    --param query=Signal --param first_air_date_year=2016
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

from renamerr.http import HttpClient, default_rate_limiter

FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "tmdb"


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _sanitize(item)
            for key, item in value.items()
            if key.casefold() not in {"access_token", "api_key", "token"}
        }
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    return value


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Record a sanitized TMDb JSON fixture.")
    parser.add_argument("--provider", choices=["tmdb"], required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--param", action="append", default=[], metavar="KEY=VALUE")
    return parser.parse_args()


def main() -> int:
    args = _arguments()
    token = os.environ.get("TMDB_READ_ACCESS_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set TMDB_READ_ACCESS_TOKEN in the environment first.")
    if not args.url.startswith("https://api.themoviedb.org/3/"):
        raise SystemExit("Only TMDb v3 API URLs are permitted.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", args.name):
        raise SystemExit("Fixture name may contain only letters, numbers, '_' and '-'.")
    params: dict[str, str] = {"language": "en-US"}
    for item in args.param:
        if "=" not in item:
            raise SystemExit(f"Invalid --param {item!r}; expected KEY=VALUE.")
        key, value = item.split("=", 1)
        if key.casefold() in {"api_key", "access_token", "token"}:
            raise SystemExit("Credentials must never be included in fixture parameters.")
        params[key] = value

    transport = HttpClient(
        "TMDb",
        contact_email=os.environ.get("RENAMERR_CONTACT_EMAIL"),
        rate_limiter=default_rate_limiter("TMDb"),
    )
    try:
        payload = transport.get_json(
            args.url,
            params=params,
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        transport.close()

    FIXTURE_ROOT.mkdir(parents=True, exist_ok=True)
    destination = FIXTURE_ROOT / f"{args.name}.json"
    destination.write_text(
        json.dumps(_sanitize(payload), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Saved sanitized fixture: {destination.relative_to(FIXTURE_ROOT.parent.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
