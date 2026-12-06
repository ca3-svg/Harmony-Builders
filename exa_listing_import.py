"""Extract structured facts and image links from a user-provided listing page via Exa."""
from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlsplit

EXA_CONTENTS_URL = "https://api.exa.ai/contents"
MAX_RESPONSE_BYTES = 2_000_000
MAX_IMAGES = 12

SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Residential listing details",
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "address_line": {"type": ["string", "null"], "description": "Street address, only if shown on the listing page"},
        "unit": {"type": ["string", "null"]},
        "city": {"type": ["string", "null"]},
        "region": {"type": ["string", "null"], "description": "Province or state"},
        "postal_code": {"type": ["string", "null"]},
        "country": {"type": ["string", "null"]},
        "parcel_identifier": {"type": ["string", "null"], "description": "Legal land description or parcel identifier if stated"},
        "mls_system": {"type": ["string", "null"]},
        "mls_number": {"type": ["string", "null"]},
        "asking_price": {"type": ["number", "null"], "description": "Current asking price in the currency shown"},
        "currency": {"type": ["string", "null"], "description": "ISO 4217 currency code"},
        "market_status": {"type": ["string", "null"], "description": "Current source-reported status: listed, pending, sold, withdrawn, or expired"},
        "property_type": {"type": ["string", "null"]},
        "bedrooms": {"type": ["number", "null"]},
        "bathrooms": {"type": ["number", "null"]},
        "floor_area_sqft": {"type": ["number", "null"]},
        "lot_area_sqft": {"type": ["number", "null"]},
        "stories": {"type": ["number", "null"]},
        "garage_spaces": {"type": ["number", "null"]},
        "garage_type": {"type": ["string", "null"]},
        "year_built": {"type": ["integer", "null"]},
        "property_tax_annual": {"type": ["number", "null"]},
        "condo_fee_monthly": {"type": ["number", "null"]},
        "listing_date": {"type": ["string", "null"], "description": "ISO date if explicitly stated"},
        "description": {"type": ["string", "null"], "description": "Concise factual summary of the listing, up to 1200 characters"},
        "features": {"type": "array", "items": {"type": "string"}, "maxItems": 30},
    },
}

# Keep each structured summary compact. Exa's structured-output path has narrower
# schema constraints than ordinary JSON Schema; request groups independently and
# combine them before the candidate can be approved.
SCHEMA_GROUPS = (
    ("address_line", "unit", "city", "region", "postal_code", "country", "parcel_identifier", "mls_system", "mls_number", "currency"),
    ("asking_price", "market_status", "property_type", "bedrooms", "bathrooms", "floor_area_sqft", "lot_area_sqft", "stories", "garage_spaces", "garage_type"),
    ("year_built", "property_tax_annual", "condo_fee_monthly", "listing_date", "description", "features"),
)


class ExaImportError(RuntimeError):
    """Safe-to-display Exa import error."""


def validate_page_url(value: str) -> str:
    """Accept any public HTTPS listing host, without a domain allowlist."""
    if not isinstance(value, str) or len(value) > 2048:
        raise ExaImportError("The listing page URL is invalid")
    try:
        parsed = urlsplit(value.strip())
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme.lower() != "https" or not host or parsed.username or parsed.password:
            raise ExaImportError("Use a public HTTPS listing page")
        if host in {"localhost", "localhost.localdomain"} or host.endswith((".local", ".internal")):
            raise ExaImportError("Use a public HTTPS listing page")
        try:
            import ipaddress
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip is not None and not ip.is_global:
            raise ExaImportError("Use a public HTTPS listing page")
        return value.strip()
    except ValueError:
        raise ExaImportError("The listing page URL is invalid") from None


def _clean_text(value, limit):
    if not isinstance(value, str):
        return None
    value = re.sub(r"\s+", " ", value).strip()
    return value[:limit] or None


def _clean_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < 0 or value > 100_000_000:
        return None
    return value


def _structured_summary(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _parse_result(result, requested_url):
    fields = _structured_summary(result.get("summary")) or {}
    bounded = {}
    text_limits = {
        "address_line": 300, "unit": 80, "city": 120, "region": 80,
        "postal_code": 24, "country": 80, "parcel_identifier": 120,
        "mls_system": 100, "mls_number": 80, "currency": 3,
        "property_type": 120, "garage_type": 120, "listing_date": 40,
        "description": 1200,
    }
    for key, limit in text_limits.items():
        value = _clean_text(fields.get(key), limit)
        if value is not None:
            bounded[key] = value
    for key in ("asking_price", "bedrooms", "bathrooms", "floor_area_sqft", "lot_area_sqft", "stories", "garage_spaces", "year_built", "property_tax_annual", "condo_fee_monthly"):
        value = _clean_number(fields.get(key))
        if value is not None:
            bounded[key] = int(value) if key == "year_built" else value
    status = fields.get("market_status")
    if status in {"listed", "pending", "sold", "withdrawn", "expired"}:
        bounded["market_status"] = status
    features = fields.get("features")
    if isinstance(features, list):
        bounded["features"] = list(dict.fromkeys(text for item in features if (text := _clean_text(item, 160))))[:30]

    photos = []
    extras = result.get("extras") if isinstance(result.get("extras"), dict) else {}
    for image in extras.get("richImageLinks", []) or []:
        if not isinstance(image, dict):
            continue
        url = image.get("url")
        try:
            url = validate_page_url(url)
        except ExaImportError:
            continue
        photos.append({"url": url, "alt": _clean_text(image.get("alt"), 240) or "Listing photo"})
    if not photos:
        for url in extras.get("imageLinks", []) or []:
            try:
                photos.append({"url": validate_page_url(url), "alt": "Listing photo"})
            except ExaImportError:
                continue
    deduped = []
    seen = set()
    for photo in photos:
        if photo["url"] not in seen:
            seen.add(photo["url"])
            deduped.append(photo)
        if len(deduped) >= MAX_IMAGES:
            break

    title = _clean_text(result.get("title"), 240)
    has_details = bool(bounded or deduped)
    if not has_details:
        raise ExaImportError("Exa reached the page but could not extract listing details")
    return {
        "source": "Exa Contents",
        "source_url": requested_url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "title": title,
        "fields": bounded,
        "photos": deduped,
    }


def fetch_listing(api_key: str, url: str, *, opener=None) -> dict:
    """Use Exa's Contents API to extract structured property fields and page images."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise ExaImportError("Exa is not configured on the app server")
    url = validate_page_url(url)
    request = urllib.request.Request(
        EXA_CONTENTS_URL,
        headers={"x-api-key": api_key.strip(), "Content-Type": "application/json"},
        method="POST",
    )
    open_url = opener or urllib.request.urlopen
    combined_fields = {}
    merged_result = {"url": url, "extras": {}}
    for index, fields in enumerate(SCHEMA_GROUPS):
        schema = {**SCHEMA, "properties": {key: SCHEMA["properties"][key] for key in fields}}
        query_fields = ", ".join(fields)
        payload = {
            "urls": [url],
            "summary": {
                "query": (
                    "Extract only the following property/listing fields directly stated on this page: "
                    f"{query_fields}. Do not infer missing values or use other pages. Return null for fields "
                    "not stated. Map current Active or For Sale to listed, conditional/under contract to pending, "
                    "and preserve explicit sold, withdrawn, or expired status."
                ),
                "schema": schema,
            },
            "maxAgeHours": 0,
            "livecrawlTimeout": 30000,
        }
        if index == 0:
            payload["extras"] = {"richImageLinks": MAX_IMAGES, "imageLinks": MAX_IMAGES}
        request.data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            with open_url(request, timeout=40) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            detail = ""
            if exc.code in (400, 422):
                try:
                    error_body = json.loads(exc.read(8192).decode("utf-8"))
                    if isinstance(error_body, dict):
                        error = _clean_text(error_body.get("error"), 240)
                        tag = _clean_text(error_body.get("tag"), 80)
                        request_id = _clean_text(error_body.get("requestId"), 80)
                        detail = ": " + " · ".join(x for x in (tag, error, f"request {request_id}" if request_id else None) if x)
                except (UnicodeError, json.JSONDecodeError):
                    pass
            if exc.code in (401, 403):
                raise ExaImportError(f"Exa could not authorize the request or access this page (HTTP {exc.code})") from None
            if exc.code == 429:
                raise ExaImportError("Exa is rate-limited; retry in a little while") from None
            if exc.code in (400, 422):
                raise ExaImportError(f"Exa rejected the page extraction request (HTTP {exc.code}{detail})") from None
            if exc.code == 404:
                raise ExaImportError("Exa could not find the listing page (HTTP 404)") from None
            if exc.code >= 500:
                raise ExaImportError(f"Exa had a temporary service error (HTTP {exc.code}); retry in a little while") from None
            raise ExaImportError("Exa could not retrieve the listing page") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise ExaImportError("Exa is temporarily unavailable") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ExaImportError("Exa returned an oversized listing response")
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            raise ExaImportError("Exa returned an invalid listing response") from None
        if not isinstance(body, dict):
            raise ExaImportError("Exa returned an invalid listing response")
        statuses = body.get("statuses") or []
        if statuses and not any(item.get("status") == "success" for item in statuses if isinstance(item, dict)):
            raise ExaImportError("Exa could not access this listing page")
        results = body.get("results") or []
        if not results or not isinstance(results[0], dict):
            raise ExaImportError("Exa did not return listing page content")
        result = results[0]
        if index == 0:
            merged_result["title"] = result.get("title")
            merged_result["extras"] = result.get("extras") or {}
        extracted = _structured_summary(result.get("summary")) or {}
        combined_fields.update({key: extracted[key] for key in fields if key in extracted})
    merged_result["summary"] = combined_fields
    return _parse_result(merged_result, url)
