#!/usr/bin/env python3
"""One real Exa Contents check; requires a public listing URL and app-side API key."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exa_listing_import


def main() -> int:
    api_key = os.environ.get("EXA_API_KEY", "").strip()
    listing_url = os.environ.get("EXA_SMOKE_LISTING_URL", "").strip()
    if not api_key or not listing_url:
        print("Set EXA_API_KEY and EXA_SMOKE_LISTING_URL to run the live provider smoke check.", file=sys.stderr)
        return 2
    try:
        result = exa_listing_import.fetch_listing(api_key, listing_url)
    except exa_listing_import.ExaImportError as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, indent=2))
        return 1
    print(json.dumps({
        "status": "pass",
        "host": urlsplit(result["source_url"]).hostname,
        "field_count": len(result["fields"]),
        "fields": sorted(result["fields"]),
        "photo_count": len(result["photos"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
