"""Conservative reconciliation of captured listing header facts.

HouseSigma pages contain comparables and historical transactions below the
primary listing header. Only the bounded primary header is eligible to update
the current campaign. Original values are retained in the source snapshot.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone

from listing_identity import normalize_address, normalize_mls


def _cents(value: str | None) -> int | None:
    if not value:
        return None
    digits = re.sub(r"[^0-9.]", "", value)
    try:
        return int(round(float(digits) * 100)) if digits else None
    except ValueError:
        return None


def _date_for_current_event(events: list, mls: str, status: str) -> str | None:
    for event in events or []:
        if not isinstance(event, dict):
            continue
        event_mls = normalize_mls(str(event.get("mls_number") or ""))
        if not mls or event_mls != mls:
            continue
        raw = str(event.get("raw_event") or "").strip().casefold()
        match = (status == "sold" and raw == "sold") or (status == "expired" and raw == "expired") or (status == "withdrawn" and raw in {"terminated", "withdrawn", "suspended", "inactive", "delisted"})
        value = event.get("end_date") or event.get("start_date")
        if match and isinstance(value, str) and re.fullmatch(r"20\d\d-\d\d-\d\d", value):
            return value
    return None


def primary_listing_details(text: str, address: str, campaign_mls: str = "", source_mls: str = "", events: list | None = None) -> dict | None:
    """Extract only independently matchable details from a page's main header."""
    if not isinstance(text, str) or "View Listing In Full Map" not in text:
        return None
    header = text.split("View Listing In Full Map", 1)[1].split("Buy/sell history for ", 1)[0]
    lines = [line.strip().replace("\u00a0", " ") for line in header.splitlines() if line.strip()]
    status_values = {"for sale": "listed", "active": "listed", "sold": "sold", "pending": "pending", "conditional": "pending", "terminated": "withdrawn", "expired": "expired", "suspended": "withdrawn", "withdrawn": "withdrawn", "inactive": "withdrawn", "delisted": "withdrawn"}
    raw_status = next((line for line in lines if line.casefold() in status_values), None)
    if not raw_status or not any(normalize_address(line) == normalize_address(address) for line in lines):
        return None
    status = status_values[raw_status.casefold()]
    campaign_key = normalize_mls(campaign_mls)
    source_key = normalize_mls(source_mls)
    if campaign_key and (not source_key or campaign_key != source_key):
        return None
    prices = {}
    for label, amount in re.findall(r"(?im)^\s*(Sold|Listed)(?:\s+for)?\s*:\s*\$?\s*([\d,]+(?:\.\d{1,2})?)", header):
        prices[label.casefold()] = _cents(amount)
    sold_price = prices.get("sold") if status == "sold" else None
    ask_price = prices.get("listed")
    if status == "sold" and sold_price is None:
        return None
    if status in {"listed", "pending"} and ask_price is None:
        return None
    return {
        "status": status,
        "raw_status": raw_status,
        "asking_price_cents": ask_price,
        "sold_price_cents": sold_price,
        "effective_date": _date_for_current_event(events or [], source_key or campaign_key, status),
        "source_mls": source_mls or None,
    }


def reconcile_campaigns(conn, *, now=None, force_campaign_ids=None, campaign_ids=None) -> dict:
    """One-time, transactional correction; caller owns transaction/marker."""
    stamp = now or datetime.now(timezone.utc).isoformat(timespec="seconds")
    forced_campaign_ids = {str(value) for value in (force_campaign_ids or set())}
    selected_campaign_ids = {str(value) for value in (campaign_ids or set())}
    summary = {"scanned": 0, "updated": 0, "unchanged": 0, "skipped_unmatched": 0, "skipped_manual": 0, "skipped_uncertain": 0}
    rows = conn.execute("SELECT lc.*,hp.address_line FROM listing_campaigns lc JOIN home_properties hp ON hp.id=lc.property_id WHERE lc.source_kind='authorized_feed'").fetchall()
    for row in rows:
        if selected_campaign_ids and row["id"] not in selected_campaign_ids:
            continue
        summary["scanned"] += 1
        try:
            snapshot = json.loads(row["source_snapshot_json"] or "{}")
        except (TypeError, ValueError):
            summary["skipped_uncertain"] += 1
            continue
        archive = snapshot.get("housesigma_archive") if isinstance(snapshot, dict) else None
        capture = (archive or {}).get("capture") or {}
        raw = capture.get("raw_source") or {}
        text = raw.get("visiblePageText") if isinstance(raw, dict) else None
        fields = ((snapshot.get("exa_import") or {}).get("fields") or {}) if isinstance(snapshot, dict) else {}
        source_facts = fields.get("source_facts") or {}
        source_mls = str(source_facts.get("Listing #") or "")
        source_url = ((archive or {}).get("provenance") or {}).get("source_url") or row["listing_url"]
        details = primary_listing_details(text, row["address_line"], row["mls_number"], source_mls, capture.get("events") or fields.get("listing_history") or [])
        if not details:
            summary["skipped_unmatched"] += 1
            continue
        manual_update = snapshot.get("last_manual_update")
        manual_observation = conn.execute("SELECT 1 FROM listing_observations WHERE campaign_id=? AND event_kind='manual_update' LIMIT 1", (row["id"],)).fetchone()
        if (manual_update or manual_observation) and row["id"] not in forced_campaign_ids:
            summary["skipped_manual"] += 1
            continue
        next_status = details["status"]
        next_ask = details["asking_price_cents"] if details["asking_price_cents"] is not None else row["asking_price_cents"]
        current_sold = (snapshot.get("manual_overrides") or {}).get("sold_price_cents", fields.get("sold_price_cents"))
        if (row["market_status"] == next_status and row["asking_price_cents"] == next_ask and current_sold == details["sold_price_cents"]):
            summary["unchanged"] += 1
            continue
        old_values = {"market_status": row["market_status"], "asking_price_cents": row["asking_price_cents"], "sold_price_cents": current_sold}
        overrides = snapshot.get("manual_overrides") if isinstance(snapshot.get("manual_overrides"), dict) else {}
        # Null intentionally overrides stale imported sold prices for nonsold campaigns.
        overrides["sold_price_cents"] = details["sold_price_cents"]
        snapshot["manual_overrides"] = overrides
        reconciliation = {"source": "HouseSigma captured primary listing header", "source_url": source_url, "captured_at": ((archive or {}).get("provenance") or {}).get("captured_at"), "effective_date": details["effective_date"], "previous": old_values, "corrected": {"market_status": next_status, "asking_price_cents": next_ask, "sold_price_cents": details["sold_price_cents"]}}
        snapshot.setdefault("reconciliation_history", []).append({"reconciled_at": stamp, **reconciliation})
        digest = hashlib.sha256(json.dumps({"campaign_id": row["id"], **reconciliation}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        payload = {"source": reconciliation["source"], "previous_status": old_values["market_status"], "previous_price_cents": old_values["sold_price_cents"] if old_values["market_status"] == "sold" else old_values["asking_price_cents"], "market_status": next_status, "asking_price_cents": next_ask, "sold_price_cents": details["sold_price_cents"], "price_cents": details["sold_price_cents"] if next_status == "sold" else next_ask, "effective_date": details["effective_date"], "source_url": source_url, "note": "Corrected from the matching listing's captured primary header; previous values remain in the reconciliation record."}
        observation_id = "source-reconcile-" + digest[:24]
        conn.execute("UPDATE listing_campaigns SET market_status=?,asking_price_cents=?,source_snapshot_json=?,updated_by_name='Source reconciliation',updated_at=? WHERE id=?", (next_status, next_ask, json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")), stamp, row["id"]))
        conn.execute("INSERT OR IGNORE INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash,event_kind) VALUES(?,?,?,?,?,?,?,?,?)", (observation_id, row["id"], stamp, source_url or "", next_status, payload["price_cents"], json.dumps(payload, ensure_ascii=False, separators=(",", ":")), digest, "source_reconciliation"))
        event_key = "source-reconcile:" + row["id"] + ":" + digest
        conn.execute("INSERT OR IGNORE INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at,payload_json) VALUES(?,?,?,?,?,?)", (observation_id, row["id"], event_key, "listing_reconciled", details["effective_date"] or stamp, json.dumps(payload, ensure_ascii=False, separators=(",", ":"))))
        summary["updated"] += 1
    return summary


def audit_campaigns(conn) -> dict:
    """Read-only audit of current campaign status/prices against exact source headers."""
    report = {"scanned": 0, "source_matched": 0, "source_unmatched": 0, "manual_protected": 0, "newer_manual_decisions": [], "mismatches": []}
    rows = conn.execute("SELECT lc.*,hp.address_line FROM listing_campaigns lc JOIN home_properties hp ON hp.id=lc.property_id WHERE lc.source_kind='authorized_feed'").fetchall()
    for row in rows:
        report["scanned"] += 1
        try:
            snapshot = json.loads(row["source_snapshot_json"] or "{}")
        except (TypeError, ValueError):
            report["source_unmatched"] += 1
            continue
        archive = snapshot.get("housesigma_archive") if isinstance(snapshot, dict) else None
        capture = (archive or {}).get("capture") or {}
        raw = capture.get("raw_source") or {}
        text = raw.get("visiblePageText") if isinstance(raw, dict) else None
        fields = ((snapshot.get("exa_import") or {}).get("fields") or {}) if isinstance(snapshot, dict) else {}
        source_facts = fields.get("source_facts") or {}
        source_mls = str(source_facts.get("Listing #") or "")
        details = primary_listing_details(text, row["address_line"], row["mls_number"], source_mls, capture.get("events") or fields.get("listing_history") or [])
        if not details:
            report["source_unmatched"] += 1
            continue
        report["source_matched"] += 1
        overrides = snapshot.get("manual_overrides") if isinstance(snapshot.get("manual_overrides"), dict) else {}
        current_sold = overrides.get("sold_price_cents", fields.get("sold_price_cents"))
        current_display = current_sold if row["market_status"] == "sold" and type(current_sold) is int and current_sold >= 0 else row["asking_price_cents"]
        expected_display = details["sold_price_cents"] if details["status"] == "sold" else details["asking_price_cents"]
        mismatch = row["market_status"] != details["status"] or (expected_display is not None and current_display != expected_display)
        manual_observation = conn.execute("SELECT observed_at,source_url,payload_json FROM listing_observations WHERE campaign_id=? AND event_kind='manual_update' ORDER BY observed_at DESC LIMIT 1", (row["id"],)).fetchone()
        manually_protected = bool(snapshot.get("last_manual_update") or manual_observation)
        if manually_protected:
            report["manual_protected"] += 1
        if mismatch:
            try:manual_payload=json.loads(manual_observation["payload_json"] or "{}") if manual_observation else None
            except (TypeError,ValueError):manual_payload=None
            source_captured_at=((archive or {}).get("provenance") or {}).get("captured_at")
            manual_update=snapshot.get("last_manual_update") if isinstance(snapshot.get("last_manual_update"),dict) else {}
            manual_updated_at=manual_update.get("updated_at") or (manual_observation["observed_at"] if manual_observation else None)
            try:
                source_time=datetime.fromisoformat(str(source_captured_at).replace("Z","+00:00"))
                manual_time=datetime.fromisoformat(str(manual_updated_at).replace("Z","+00:00"))
                manual_newer=manual_time>source_time
            except (TypeError,ValueError):
                manual_newer=False
            record={"campaign_id": row["id"], "address": row["address_line"], "mls": row["mls_number"], "listing_url": row["listing_url"], "current_status": row["market_status"], "source_status": details["status"], "current_display_price_cents": current_display, "source_display_price_cents": expected_display, "source_captured_at": source_captured_at, "last_manual_update": manual_update or None, "latest_manual_observation": ({"observed_at": manual_observation["observed_at"], "source_url": manual_observation["source_url"], "payload": manual_payload} if manual_observation else None), "manual_protected": manually_protected, "manual_newer_than_source_capture": manual_newer}
            report["newer_manual_decisions" if manually_protected and manual_newer else "mismatches"].append(record)
    return report
