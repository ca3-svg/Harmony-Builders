"""Conservative identity helpers for manually captured real-estate listings."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit


def normalize_system(value: str | None) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value or "").strip()).upper()


def normalize_mls(value: str | None) -> str:
    """Comparison form; preserves leading zeroes and original form is stored separately."""
    return "".join(ch for ch in unicodedata.normalize("NFKC", value or "").upper() if ch.isalnum())


def normalize_address(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", value or "").casefold()
    text = re.sub(r"[^\w\s]", " ", text)
    tokens = re.sub(r"\s+", " ", text).strip().split()
    suffixes = {"drive": "dr", "avenue": "ave", "street": "st", "road": "rd", "boulevard": "blvd", "court": "ct", "crescent": "cres", "close": "cl", "place": "pl", "terrace": "ter", "trail": "trl", "way": "way"}
    regions = {"alberta": "ab", "british columbia": "bc"}
    normalized = [suffixes.get(token, token) for token in tokens]
    result = " ".join(normalized)
    for full, short in regions.items():
        result = re.sub(rf"\b{re.escape(full)}\b", short, result)
    return result


def normalize_lot_address(value: str | None) -> str:
    """Normalize common Harmony map abbreviations for conservative parcel matching.

    Kept separate from listing identity normalization so a map-specific spelling
    alias can never merge two property/listing identities elsewhere in the app.
    """
    tokens = normalize_address(value).split()
    aliases = {"ri": "rise", "vw": "view", "ld": "landing", "tc": "ter", "pass": "passage"}
    tokens = [aliases.get(token, token) for token in tokens]
    text = " ".join(tokens)
    # The public lot map writes this street as two words; some MLS records do not.
    text = re.sub(r"\barrowleaf\b", "arrow leaf", text)
    return text


def address_from_housesigma_url(value: str | None) -> str:
    """Read the address slug from a canonical HouseSigma /.../<address>/home/... URL."""
    try:
        parts = urlsplit((value or "").strip())
        if (parts.hostname or "").lower().removeprefix("www.") != "housesigma.com":
            return ""
        segments = [segment for segment in parts.path.split("/") if segment]
        home_index = next((i for i, segment in enumerate(segments) if segment.casefold() == "home"), -1)
        if home_index < 1:
            return ""
        slug = segments[home_index - 1]
        if not re.fullmatch(r"[\w-]+", slug, flags=re.UNICODE) or not re.search(r"\d", slug):
            return ""
        return re.sub(r"-+", " ", slug).strip()
    except (TypeError, ValueError):
        return ""


def normalize_url(value: str | None) -> str:
    try:
        parts = urlsplit((value or "").strip())
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
            return ""
        host = parts.hostname.lower()
        port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
        return urlunsplit((parts.scheme.lower(), host + port, parts.path.rstrip("/"), parts.query, ""))
    except ValueError:
        return ""


def classify_campaign_match(left: dict, right: dict) -> str:
    ls, rs = normalize_system(left.get("system")), normalize_system(right.get("system"))
    lm, rm = normalize_mls(left.get("mls")), normalize_mls(right.get("mls"))
    if ls and rs and lm and rm and ls == rs and lm == rm:
        return "same_campaign"
    lu, ru = normalize_url(left.get("url")), normalize_url(right.get("url"))
    if lu and ru and lu == ru:
        return "same_source_copy"
    la, ra = normalize_address(left.get("address")), normalize_address(right.get("address"))
    if la and ra and la == ra:
        return "possible_relisting_review" if lm and rm and lm != rm else "possible_same_property_review"
    if ls and rs and lm and rm:
        return "different_campaigns"
    return "different_or_ambiguous"
