"""Bounded Exa URL discovery for approved Harmony listing sources.

This module intentionally keeps only source URLs and hostnames. It does not
fetch pages, request page contents, or extract listing facts or images.
"""
from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


EXA_SEARCH_URL = "https://api.exa.ai/search"
HARMONY_QUERY = (
    "Homes currently offered for sale in the Harmony community in Springbank, "
    "Alberta, Canada; prefer current individual property listing pages from "
    "approved local real estate brokerages. Return candidate page links only."
)
MAX_RESULTS = 10
MAX_RESPONSE_BYTES = 1_000_000
BLOCKED_DOMAINS = ("realtor.ca",)
TRACKING_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


class DiscoveryError(RuntimeError):
    """Safe-to-display listing discovery failure."""


def _is_blocked(host: str) -> bool:
    host = (host or "").lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in BLOCKED_DOMAINS)


def normalize_domains(raw: str | None) -> list[str]:
    """Parse an explicit operator allowlist; invalid tokens fail closed."""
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
        if _is_blocked(token):
            raise DiscoveryError("REALTOR.ca cannot be enabled for automated discovery")
        if token not in values:
            values.append(token)
    return sorted(values)


def enabled(api_key: str | None, allowed_domains: list[str], authorization_ref: str | None) -> bool:
    """Require credentials, an explicit allowed domain set, and a policy record."""
    return bool((api_key or "").strip() and allowed_domains and (authorization_ref or "").strip())


def safe_candidate_url(value: str, allowed_domains: list[str]) -> tuple[str, str] | None:
    """Validate and normalize a public HTTPS URL, returning URL + hostname."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value.strip())
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme.lower() != "https" or not host or parsed.username or parsed.password:
            return None
        host = host.encode("idna").decode("ascii")
        if _is_blocked(host):
            return None
        try:
            ip = __import__("ipaddress").ip_address(host)
            if not ip.is_global:
                return None
        except ValueError:
            pass
        if not any(host == domain or host.endswith("." + domain) for domain in allowed_domains):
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
    """Run one low-volume Exa Search request and return permitted URL candidates.

    The API response is treated as untrusted. We request no text, highlights,
    summaries, or image fields and discard all fields except validated URLs.
    """
    if not api_key or not allowed_domains:
        raise DiscoveryError("Automated discovery is not configured")
    payload = json.dumps({
        "query": HARMONY_QUERY,
        "type": "auto",
        "numResults": MAX_RESULTS,
        "includeDomains": allowed_domains,
        "excludeDomains": ["realtor.ca"],
    }).encode("utf-8")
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
    """Read secrets and source permissions without ever returning raw key data."""
    try:
        domains = normalize_domains(config.get("LISTING_DISCOVERY_ALLOWED_DOMAINS", ""))
    except DiscoveryError:
        domains = []
    key = str(config.get("EXA_API_KEY", "") or "").strip()
    auth_ref = str(config.get("LISTING_DISCOVERY_AUTHORIZATION_REF", "") or "").strip()
    return key, domains, auth_ref
