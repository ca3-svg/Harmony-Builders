"""Bounded Exa web search for Harmony listings; page extraction is in exa_listing_import."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


EXA_SEARCH_URL = "https://api.exa.ai/search"
HARMONY_QUERY = (
    "Find current homes for sale in the Harmony community in Springbank, Alberta, Canada. "
    "Return individual public property listing pages from REALTOR.ca, local brokerages, "
    "real estate portals, and other relevant property sites. Do not restrict results to a "
    "preconfigured domain list. Return candidate page links only."
)
MAX_RESULTS = 10
MAX_RESPONSE_BYTES = 1_000_000
TRACKING_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


class DiscoveryError(RuntimeError):
    """Safe-to-display listing discovery failure."""


def normalize_domains(raw: str | None) -> list[str]:
    """Parse optional domain narrowing. An empty list means unrestricted Exa web search."""
    values = []
    for token in (raw or "").split(","):
        token = token.strip().lower().rstrip(".")
        if not token:
            continue
        if "://" in token or "/" in token or "@" in token or "*" in token:
            raise DiscoveryError("Allowed source entries must be bare domain names")
        try:
            token = token.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise DiscoveryError("An allowed source domain is invalid") from exc
        if len(token) > 253 or not re.fullmatch(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", token):
            raise DiscoveryError("An allowed source domain is invalid")
        if token not in values:
            values.append(token)
    return sorted(values)


def enabled(api_key: str | None, allowed_domains: list[str], authorization_ref: str | None) -> bool:
    """An Exa key is sufficient; domains can narrow search but are not a prerequisite."""
    return bool((api_key or "").strip())


def safe_candidate_url(value: str, allowed_domains: list[str] | None = None) -> tuple[str, str] | None:
    """Validate a public HTTPS URL; apply optional operator domain narrowing when present."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value.strip())
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme.lower() != "https" or not host or parsed.username or parsed.password:
            return None
        host = host.encode("idna").decode("ascii")
        try:
            ip = __import__("ipaddress").ip_address(host)
            if not ip.is_global:
                return None
        except ValueError:
            pass
        if allowed_domains and not any(host == domain or host.endswith("." + domain) for domain in allowed_domains):
            return None
        query_pairs = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                       if not k.lower().startswith("utm_") and k.lower() not in TRACKING_KEYS]
        normalized = urlunsplit(("https", host, parsed.path or "/", urlencode(sorted(query_pairs)), ""))
        return normalized, host
    except (ValueError, UnicodeError):
        return None


def url_key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def search(api_key: str, allowed_domains: list[str], *, opener=None) -> list[dict[str, str]]:
    """Run one low-volume Exa Search request and return public URL candidates.

    The API response is treated as untrusted. We request no text, highlights,
    summaries, or image fields and discard all fields except validated URLs.
    """
    if not api_key:
        raise DiscoveryError("Automated discovery is not configured")
    payload_data = {
        "query": HARMONY_QUERY,
        "type": "auto",
        "numResults": MAX_RESULTS,
    }
    if allowed_domains:
        payload_data["includeDomains"] = allowed_domains
    payload = json.dumps(payload_data).encode("utf-8")
    request = urllib.request.Request(
        EXA_SEARCH_URL,
        data=payload,
        headers={"x-api-key": api_key, "Content-Type": "application/json"},
        method="POST",
    )
    open_url = opener or urllib.request.urlopen
    try:
        with open_url(request, timeout=20) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise DiscoveryError("Exa authorization failed; check the app's API key") from None
        if exc.code == 429:
            raise DiscoveryError("Exa rate limit reached; retry later") from None
        raise DiscoveryError("Exa search request failed") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise DiscoveryError("Exa search is temporarily unavailable") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise DiscoveryError("Exa returned an oversized search response")
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise DiscoveryError("Exa returned an invalid search response") from None
    rows = body.get("results") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        raise DiscoveryError("Exa returned an invalid search response")
    found, seen = [], set()
    for row in rows[:MAX_RESULTS]:
        if not isinstance(row, dict):
            continue
        accepted = safe_candidate_url(row.get("url"), allowed_domains)
        if not accepted:
            continue
        url, host = accepted
        key = url_key(url)
        if key in seen:
            continue
        seen.add(key)
        found.append({"url": url, "domain": host, "url_hash": key})
    return found


def config_from_env(config) -> tuple[str, list[str], str]:
    """Read the server-side Exa key. Search and page import are not domain-gated."""
    key = str(config.get("EXA_API_KEY", "") or "").strip()
    return key, [], ""
