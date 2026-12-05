"""One-shot Railway cron trigger for the app-owned listing discovery job.

This process has no database access and does not need the Exa key. Configure it
as a separate Railway cron service only after source authorization is recorded.
"""
from __future__ import annotations

import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    base = (os.environ.get("LISTING_DISCOVERY_APP_URL") or "").strip().rstrip("/")
    token = (os.environ.get("LISTING_DISCOVERY_JOB_TOKEN") or "").strip()
    if not base.startswith("https://") or not token:
        print("Listing discovery cron is not configured (HTTPS app URL and job token required).", file=sys.stderr)
        return 2
    request = urllib.request.Request(
        base + "/internal/listing-discovery/run",
        data=b"{}",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            if response.status < 200 or response.status >= 300:
                print(f"Listing discovery trigger returned HTTP {response.status}.", file=sys.stderr)
                return 1
            print("Listing discovery trigger completed.")
            return 0
    except urllib.error.HTTPError as exc:
        # Never echo response bodies; they may contain provider or deployment details.
        print(f"Listing discovery trigger returned HTTP {exc.code}.", file=sys.stderr)
    except (urllib.error.URLError, TimeoutError, OSError):
        print("Listing discovery trigger could not reach the app.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
