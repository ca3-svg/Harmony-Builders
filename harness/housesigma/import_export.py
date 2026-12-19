#!/usr/bin/env python3
"""Validate and import the family-provided HouseSigma ZIP export into local Munzil."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from listing_reconciliation import primary_listing_details

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def norm(s):
    import unicodedata
    text = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return re.sub(r"\b(street|avenue|drive|boulevard|crescent|road|circle)\b", lambda m: {
        "street": "st", "avenue": "ave", "drive": "dr", "boulevard": "blvd",
        "crescent": "cres", "road": "rd", "circle": "cir"}[m.group(0)], text)


def cents(value):
    if value is None:
        return None
    m = re.search(r"\$\s*([\d,]+(?:\.\d{1,2})?)", str(value))
    return int(round(float(m.group(1).replace(",", "")) * 100)) if m else None


def number(value):
    if value is None:
        return None
    m = re.search(r"([\d,]+(?:\.\d+)?)", str(value))
    return float(m.group(1).replace(",", "")) if m else None


def labeled(text, label):
    m = re.search(r"(?im)^\s*" + re.escape(label) + r"\s*:\s*\n?\s*([^\n]+)", text)
    if not m:
        return None
    value = m.group(1).strip()
    return None if value.lower() in ("-", "n/a", "na", "unknown", "$", "%") else value


def source_facts(text):
    start = re.search(r"(?im)^Key facts for .+$", text)
    if not start:
        return {}
    end_candidates = [p for p in (text.find("\nDescription:", start.end()), text.find("\nProperty\n", start.end())) if p >= 0]
    end = min(end_candidates) if end_candidates else min(len(text), start.end() + 5000)
    segment = text[start.end():end]
    facts = {}
    for match in re.finditer(r"(?m)^\s*([^\n:]{1,60}):\s*\n\s*([^\n]+)", segment):
        label, value = match.group(1).strip(), match.group(2).strip()
        if value not in ("$", "%", "-", "N/A", ""):
            facts[label] = value
    return facts


def clean_address(record):
    title = (record.get("source") or {}).get("pageTitle", "")
    title = re.sub(r"\s*\|\s*HouseSigma\s*$", "", title, flags=re.I)
    title = re.sub(r"\s+(?:For Sale|Sold History|Sold|History|Expired|Terminated|Pending)\s*$", "", title, flags=re.I)
    for marker in (", Rural Rocky View County", ", Harmony"):
        if marker.lower() in title.lower():
            title = title[:title.lower().index(marker.lower())]
    return title.strip(" ,")


def parse_history(text):
    events = []
    start = re.search(r"(?im)^Date Start\s+Date End\s+Price\s+Event\s+Listing ID\s*$", text)
    if not start:
        return events
    for line in text[start.end():].splitlines():
        if not line.strip():
            if events:
                break
            continue
        cols = re.split(r"\t+", line.strip())
        if len(cols) < 5:
            continue
        dstart, dend, price, event, mls = [x.strip() for x in cols[:5]]
        if not re.match(r"^(?:\d{4}-\d\d-\d\d|-)$", dstart):
            continue
        events.append({"start_date": dstart if dstart != "-" else None,
                       "end_date": dend if dend != "-" else None,
                       "price_cents": cents(price), "raw_event": event,
                       "mls_number": mls if mls != "Public Record" else None})
    return events


def parse_record(record):
    source = record.get("source") or {}
    raw = record.get("rawSource") or {}
    text = raw.get("visiblePageText") or ""
    address = clean_address(record)
    n = record.get("normalized") or {}
    events = parse_history(text)
    source_fact_map = source_facts(text)
    facts = {}
    # The HouseSigma rendered Key Facts panel is the authoritative captured field set.
    facts["property_type"] = labeled(text, "Property Type")
    facts["style"] = facts["property_type"].split(",", 1)[1].strip() if facts["property_type"] and "," in facts["property_type"] else None
    facts["year_built"] = number(labeled(text, "Year Built"))
    size_text = labeled(text, "Size")
    facts["floor_area_sqft"] = number(size_text)
    facts["area_basis"] = "HouseSigma Key Facts size; source unit rendered as feet²"
    lot_text = labeled(text, "Lot Size") or labeled(text, "Lot Area")
    facts["lot_size_text"] = lot_text
    lot_match = re.search(r"(?i)^\s*([\d,]+(?:\.\d+)?)\s*(sq\.?\s*ft|square feet|ft²|acres?)\b", lot_text or "")
    facts["lot_area_sqft"] = (float(lot_match.group(1).replace(",", "")) * (43560 if lot_match.group(2).lower().startswith("acre") else 1)) if lot_match else None
    facts["frontage"] = labeled(text, "Frontage")
    facts["bedrooms"] = n.get("beds") if str(n.get("beds") or "").strip().lower() not in ("", "-", "n/a", "unknown") else None
    facts["bathrooms"] = number(n.get("baths"))
    facts["garage_spaces"] = number(n.get("garageParking"))
    facts["garage_type"] = labeled(text, "Parking")
    total_parking = re.search(r"(?i)total\s+(\d+)\s+parking", facts["garage_type"] or "")
    facts["parking_spaces_total"] = int(total_parking.group(1)) if total_parking else None
    facts["property_tax_annual"] = number(labeled(text, "Tax"))
    tax = labeled(text, "Tax") or ""
    tax_year = re.search(r"\b(19|20)\d{2}\b", tax)
    facts["property_tax_year"] = int(tax_year.group(0)) if tax_year else None
    facts["basement"] = labeled(text, "Basement")
    facts["listing_brokerage"] = labeled(text, "Listing Brokerage")
    facts["data_source"] = labeled(text, "Data Source")
    facts["days_on_market"] = number(labeled(text, "Days on Market"))
    facts["property_days_on_market"] = number(labeled(text, "Property Days on Market"))
    facts["predicted_days_on_market"] = labeled(text, "Predicted Days on Market")
    facts["status_changed"] = labeled(text, "Status Change")
    facts["listing_date"] = labeled(text, "Listed on")
    facts["source_updated_at"] = labeled(text, "Updated on")
    facts["house_sigma_added_at"] = labeled(text, "Added to HouseSigma")
    facts["community"] = labeled(text, "Community") or "Harmony"
    facts["municipality"] = labeled(text, "Municipality") or "Rural Rocky View County"
    facts["market_demand"] = labeled(text, "Market Demand")
    facts["lot_irregularities"] = labeled(text, "Lot Irregularities")
    maintenance = labeled(text, "Maintenance")
    facts["condo_fee_monthly"] = number(maintenance)
    facts["source_facts"] = source_fact_map
    facts["stories"] = number(re.search(r"(?i)(\d+(?:\.\d+)?)\s*(?:storey|story|stories)\b", facts["property_type"] or "").group(1)) if re.search(r"(?i)(\d+(?:\.\d+)?)\s*(?:storey|story|stories)\b", facts["property_type"] or "") else None
    facts["description"] = None
    desc = re.search(r"(?is)\nDescription:\s*(?:Original\s*)?(?:Summary\s*)?(?:AI\s*)?\n+(.*?)(?=\n(?:Room details|Similar listings|Similar homes|Schools|Community|Data is supplied by|Schedule Viewing)\b)", text)
    if desc:
        facts["description"] = re.sub(r"\n{3,}", "\n\n", desc.group(1)).strip()
    facts["loft_mentioned"] = bool(re.search(r"\bloft\b", (facts["property_type"] or "") + " " + (facts["description"] or ""), re.I))

    # MLS in the normalized envelope may be stale. Prefer the exact Key Facts ID,
    # then the newest history row, then the normalized envelope as a last resort.
    mls = labeled(text, "Listing #")
    if not mls and events:
        mls = events[0].get("mls_number")
    # Many older public-record pages have no MLS identifier. Their normalized MLS
    # value was a repeated, stale card value; never promote it to a listing ID.
    status_line = (n.get("rawStatus") or "").strip()
    if status_line.lower() not in ("for sale", "active", "sold", "pending", "conditional", "terminated", "expired", "withdrawn", "suspended", "inactive", "delisted"):
        # Derive status from the visible page's first listing-state label.
        for candidate in re.findall(r"(?im)^\s*(For Sale|Sold|Pending|Terminated|Expired|Suspended|Withdrawn)\s*$", text):
            status_line = candidate
            break
        if not status_line:
            first_label = re.search(r"(?im)^\s*(Inactive)\s*$", text)
            if first_label:
                status_line = first_label.group(1)
    status = status_line.lower()
    if "sold" in status:
        market_status = "sold"
    elif "pending" in status or "conditional" in status:
        market_status = "pending"
    elif any(x in status for x in ("terminated", "expired", "withdrawn", "suspended", "delisted", "inactive")):
        market_status = "withdrawn"
    elif "sale" in status or "active" in status:
        market_status = "listed"
    else:
        market_status = "unknown"

    ask = None
    sold = None
    # Most recent listing's amount is on the first relevant history row.
    if events:
        latest = events[0]
        if "sold" in latest["raw_event"].lower():
            sold = latest["price_cents"]
        elif latest["price_cents"] is not None:
            ask = latest["price_cents"]
    if ask is None:
        match = re.search(r"(?i)Listed(?:\s+for)?\s*:\s*\$?\s*([\d,]+(?:\.\d{1,2})?)", text)
        if match:
            ask = cents("$" + match.group(1))
    if ask is None:
        ask = cents((n.get("cardPriceStrings") or [None])[0])
    if sold is None:
        m = re.search(r"(?i)\bSold\s*:\s*\$?\s*([\d,]+(?:\.\d{1,2})?)", text)
        if m:
            sold = cents("$" + m.group(1))
    if sold is None:
        sold = next((e["price_cents"] for e in events if "sold" in e["raw_event"].lower()), None)
    # A listing page can expose previous sales for the same home. Do not place
    # those historic transactions into this campaign's sold-price field.
    if market_status != "sold":
        sold = None

    # The page header describes this exact listing campaign. It takes priority
    # over broad page text, cards and older transaction history below it.
    primary = primary_listing_details(text, address, str(mls or ""), str(source_fact_map.get("Listing #") or ""), events)
    if primary:
        market_status = primary["status"]
        status_line = primary["raw_status"]
        if primary["asking_price_cents"] is not None:
            ask = primary["asking_price_cents"]
        sold = primary["sold_price_cents"]

    postal = re.search(r"\b[A-Z]\d[A-Z]\s?\d[A-Z]\d\b", (source.get("pageTitle") or ""), re.I)
    city = "Rural Rocky View County"
    area = facts["floor_area_sqft"]
    active_price = sold if market_status == "sold" else ask
    ppsf = round(active_price / 100 / area, 2) if active_price is not None and area else None
    original_ask = number(n.get("originalAskingPrice"))
    if original_ask is not None:
        original_ask = int(round(original_ask * 100))
    if original_ask is None:
        current_mls = re.sub(r"[^A-Z0-9]", "", str(mls or "").upper())
        same_campaign = [e for e in events if current_mls and e.get("mls_number") and re.sub(r"[^A-Z0-9]", "", e["mls_number"].upper()) == current_mls and "sold" not in e["raw_event"].lower()]
        if same_campaign:
            original_ask = same_campaign[-1]["price_cents"]
    facts["original_asking_price_cents"] = original_ask
    photos = []
    for image in record.get("orderedPhotoManifest") or []:
        filename = image.get("filename")
        sha = image.get("sha256")
        if not filename or not sha:
            continue
        photos.append({"order": image.get("order"), "archive_path": filename,
                       "sha256": sha, "source_url": image.get("sourceUrl"),
                       "alt": image.get("altText") or "", "width": image.get("naturalWidth"),
                       "height": image.get("naturalHeight"), "content_type": image.get("contentType") or "image/jpeg"})
    return {
        "source_id": source.get("sourceRecordId") or record.get("_key", "").removeprefix("id:"),
        "source_url": source.get("url", ""), "captured_at": record.get("capturedAt") or stamp(),
        "partition": record.get("statusDatePartition", "unknown"), "address": address,
        "unit": n.get("unit") or "", "city": city, "region": "Alberta",
        "postal_code": postal.group(0).upper() if postal else "", "mls": str(mls or "").strip(),
        "raw_status": status_line, "market_status": market_status, "asking_price_cents": ask, "original_asking_price_cents": original_ask,
        "sold_price_cents": sold, "price_per_sqft_cad": ppsf, "fields": facts,
        "events": events, "photos": photos, "raw_source": raw, "original_normalized": n,
        "partition_observations": record.get("partitionObservations") or [],
        "linkage": record.get("linkage") or [], "deduplication": record.get("deduplication") or {},
    }


def records_from_zip(path):
    z = zipfile.ZipFile(path)
    member = next((n for n in z.namelist() if n.endswith("listings.ndjson")), None)
    if not member:
        raise ValueError("No listings.ndjson found in the export ZIP")
    records = []
    with z.open(member) as src:
        for line_no, line in enumerate(src, 1):
            if not line.strip():
                continue
            try:
                records.append(parse_record(json.loads(line)))
            except Exception as e:
                raise ValueError(f"Could not parse NDJSON line {line_no}: {e}") from e
    return z, records


def assessment(records, z):
    addresses = Counter(norm(r["address"]) for r in records)
    mls = Counter(re.sub(r"[^A-Z0-9]", "", r["mls"].upper()) for r in records if r["mls"])
    mls_conflicts = {}
    for r in records:
        key = re.sub(r"[^A-Z0-9]", "", r["mls"].upper())
        if key:
            mls_conflicts.setdefault(key, set()).add(norm(r["address"]))
    unresolved = [r["source_id"] for r in records if not r["address"] or r["market_status"] == "unknown"]
    seen_hashes, missing, bad = set(), [], []
    photo_count = 0
    for r in records:
        for ph in r["photos"]:
            photo_count += 1
            h = ph["sha256"]
            if h in seen_hashes:
                continue
            seen_hashes.add(h)
            try:
                data = z.read(ph["archive_path"])
                if hashlib.sha256(data).hexdigest() != h:
                    bad.append(ph["archive_path"])
            except KeyError:
                missing.append(ph["archive_path"])
    coverage_fields = {
        "beds": sum(bool(r["fields"].get("bedrooms")) for r in records),
        "baths": sum(bool(r["fields"].get("bathrooms")) for r in records),
        "floor_area": sum(bool(r["fields"].get("floor_area_sqft")) for r in records),
        "lot_size_text": sum(bool(r["fields"].get("lot_size_text")) for r in records),
        "stories": sum(bool(r["fields"].get("stories")) for r in records),
        "year_built": sum(bool(r["fields"].get("year_built")) for r in records),
        "taxes": sum(bool(r["fields"].get("property_tax_annual")) for r in records),
        "brokerage": sum(bool(r["fields"].get("listing_brokerage")) for r in records),
        "description": sum(bool(r["fields"].get("description")) for r in records),
        "price_per_sqft": sum(bool(r["price_per_sqft_cad"]) for r in records),
        "listing_history": sum(bool(r["events"]) for r in records),
        "key_facts": sum(bool(r["fields"].get("source_facts")) for r in records),
        "photos": sum(bool(r["photos"]) for r in records),
    }
    return {"records": len(records), "unique_addresses": len(addresses), "field_coverage": coverage_fields, "repeated_address_groups": {k: v for k, v in addresses.items() if v > 1},
            "unique_mls": len(mls), "repeated_mls": {k: v for k, v in mls.items() if v > 1},
            "mls_cross_address_conflicts": {k: sorted(v) for k, v in mls_conflicts.items() if len(v) > 1},
            "statuses": dict(Counter(r["market_status"] for r in records)),
            "missing_address_or_unknown_status_source_ids": unresolved,
            "records_missing_floor_area": sum(r["fields"]["floor_area_sqft"] is None for r in records),
            "records_with_description": sum(bool(r["fields"]["description"]) for r in records),
            "photo_references": photo_count, "unique_photo_hashes": len(seen_hashes),
            "missing_photos": missing, "photo_hash_errors": bad}


def init_db(path):
    os.environ["HARMONY_TEST"] = "1"
    import app
    return app.create_app({"SECRET_KEY": "local-house-import-schema", "APP_PASSWORD": "local-house-import-schema", "DATA_DIR": str(path.parent)})


def import_records(dbpath, z, records, actor, coverage=None):
    init_db(dbpath)
    conn = sqlite3.connect(dbpath)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    created = stamp()
    counters = Counter()
    photos_linked = 0
    try:
        conn.execute("BEGIN IMMEDIATE")
        for r in records:
            if not r["address"] or r["market_status"] == "unknown":
                counters["needs_review"] += 1
                continue
            address_key = norm(r["address"])
            props = conn.execute("SELECT id,address_line,unit FROM home_properties WHERE city LIKE '%Rocky View%' OR city='Harmony' OR city=?", (r["city"],)).fetchall()
            matches = [p for p in props if norm(p["address_line"]) == address_key and norm(p["unit"]) == norm(r["unit"])]
            if len(matches) > 1:
                counters["needs_review"] += 1
                continue
            if matches:
                property_id = matches[0]["id"]
                counters["matched_properties"] += 1
            else:
                property_id = "hs-home-" + hashlib.sha256((address_key + "|" + r["city"]).encode()).hexdigest()[:18]
                if not conn.execute("SELECT 1 FROM home_properties WHERE id=?", (property_id,)).fetchone():
                    conn.execute("INSERT INTO home_properties(id,address_line,unit,city,region,postal_code,address_status,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,'reported',?,?,?,?)",
                                 (property_id, r["address"], r["unit"], r["city"], r["region"], r["postal_code"], actor, r["captured_at"], actor, r["captured_at"]))
                    conn.execute("INSERT OR IGNORE INTO property_reviews(id,property_id,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?)",
                                 ("hs-review-" + property_id, property_id, actor, r["captured_at"], actor, r["captured_at"]))
                    counters["new_properties"] += 1

            mls_norm = re.sub(r"[^A-Z0-9]", "", r["mls"].upper())
            conflict = conn.execute("SELECT lc.id,hp.address_line FROM listing_campaigns lc JOIN home_properties hp ON hp.id=lc.property_id WHERE lc.mls_number_normalized=? AND lc.mls_number_normalized<>''", (mls_norm,)).fetchone() if mls_norm else None
            if conflict and norm(conflict["address_line"]) != address_key:
                counters["needs_review_mls_conflict"] += 1
                continue
            campaign_key = mls_norm or r["source_id"]
            campaign_id = "hs-listing-" + hashlib.sha256(campaign_key.encode()).hexdigest()[:20]
            if conflict:
                campaign_id = conflict["id"]
            prior = conn.execute("SELECT id,property_id,source_snapshot_json FROM listing_campaigns WHERE id=?", (campaign_id,)).fetchone()
            if prior and prior["property_id"] != property_id:
                counters["needs_review_campaign_conflict"] += 1
                continue
            photo_metadata = []
            for ph in r["photos"]:
                data = z.read(ph["archive_path"])
                sha = hashlib.sha256(data).hexdigest()
                if sha != ph["sha256"]:
                    raise ValueError("Photo hash failed during import: " + ph["archive_path"])
                conn.execute("INSERT OR IGNORE INTO assets(sha,name,data) VALUES(?,?,?)", (sha, Path(ph["archive_path"]).name, data))
                photo_metadata.append({"url": "/purchase-media/" + sha, "source_url": ph["source_url"], "alt": ph["alt"], "ordinal": ph["order"], "asset_sha": sha, "width": ph["width"], "height": ph["height"], "content_type": ph["content_type"]})
                photos_linked += 1
            fields = dict(r["fields"])
            fields.update({"mls_number": r["mls"] or None, "market_status": r["market_status"], "raw_market_status": r["raw_status"],
                           "asking_price_cents": r["asking_price_cents"], "original_asking_price_cents": r["original_asking_price_cents"], "sold_price_cents": r["sold_price_cents"],
                           "price_per_sqft_cad": r["price_per_sqft_cad"], "address": r["address"], "unit": r["unit"], "city": r["city"],
                           "postal_code": r["postal_code"], "listing_history": r["events"], "partition": r["partition"]})
            ask = r["asking_price_cents"]
            area = fields.get("floor_area_sqft")
            capture = {k: r[k] for k in ("source_id", "partition", "raw_status", "events", "raw_source", "original_normalized", "partition_observations", "deduplication")}
            capture["calculations"] = {
                "asking_price_per_sqft_cad": round(ask / 100 / area, 2) if ask is not None and area else None,
                "sold_price_per_sqft_cad": round(r["sold_price_cents"] / 100 / area, 2) if r["sold_price_cents"] is not None and area else None,
                "area_sqft": area,
                "area_basis": fields.get("area_basis"),
            }
            normalized = {"source": "HouseSigma", "retrieved_at": r["captured_at"], "fields": fields, "photos": photo_metadata}
            snapshot = {"exa_import": normalized, "housesigma_archive": {"source_record_id": r["source_id"], "raw_status": r["raw_status"], "capture": capture,
                         "provenance": {"source_url": r["source_url"], "captured_at": r["captured_at"], "archive": "authorized family-provided Harmony export",
                                        "export_coverage_status": (coverage or {}).get("status", "unknown"),
                                        "export_as_of_date": (coverage or {}).get("asOfDate")}}}
            if prior:
                old = json.loads(prior["source_snapshot_json"] or "{}")
                old_photos = ((old.get("exa_import") or {}).get("photos") or [])
                by_sha = {x.get("asset_sha"): x for x in old_photos if x.get("asset_sha")}
                external_photos = [x for x in old_photos if not x.get("asset_sha")]
                by_sha.update({x["asset_sha"]: x for x in photo_metadata})
                snapshot["exa_import"]["photos"] = external_photos + sorted(by_sha.values(), key=lambda x: (x.get("ordinal") or 99999, x.get("asset_sha") or ""))
                if not snapshot["exa_import"]["fields"].get("description"):
                    snapshot["exa_import"]["fields"]["description"] = (old.get("exa_import", {}).get("fields") or {}).get("description")
                conn.execute("UPDATE listing_campaigns SET source_snapshot_json=?,last_seen_at=?,market_status=CASE WHEN market_status='unknown' THEN ? ELSE market_status END,asking_price_cents=COALESCE(asking_price_cents,?),updated_by_name=?,updated_at=? WHERE id=?",
                             (json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")), r["captured_at"], r["market_status"], ask, actor, created, campaign_id))
                counters["merged_campaigns"] += 1
            else:
                conn.execute("INSERT INTO listing_campaigns(id,property_id,mls_system,mls_number,mls_number_normalized,listing_url,market_status,asking_price_cents,currency,first_seen_at,last_seen_at,source_kind,source_snapshot_json,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (campaign_id, property_id, "HouseSigma/MLS" if r["mls"] else "HouseSigma", r["mls"], mls_norm, r["source_url"], r["market_status"], ask, "CAD", r["captured_at"], r["captured_at"], "authorized_feed", json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")), actor, created, actor, created))
                counters["new_campaigns"] += 1
            digest = hashlib.sha256((r["source_id"] + r["captured_at"] + r["source_url"]).encode()).hexdigest()
            conn.execute("INSERT OR IGNORE INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash,event_kind) VALUES(?,?,?,?,?,?,?,?,?)",
                         ("hs-obs-" + digest[:24], campaign_id, r["captured_at"], r["source_url"], r["market_status"], r["sold_price_cents"] if r["market_status"] == "sold" else ask,
                          json.dumps({"source": "HouseSigma", "source_record_id": r["source_id"], "partition": r["partition"], "raw_status": r["raw_status"]}, separators=(",", ":")), digest, "housesigma_archive"))
            for ev in r["events"]:
                if r["mls"] and ev.get("mls_number") and re.sub(r"[^A-Z0-9]", "", ev["mls_number"].upper()) != mls_norm:
                    continue
                key = hashlib.sha256(json.dumps(ev, sort_keys=True).encode()).hexdigest()
                event_status = ev["raw_event"].lower()
                kind = "sold" if "sold" in event_status else "listed" if "sale" in event_status else "delisted" if any(x in event_status for x in ("expired", "terminated", "withdrawn", "suspended")) else "listing_history"
                conn.execute("INSERT OR IGNORE INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at,payload_json) VALUES(?,?,?,?,?,?)",
                             ("hs-event-" + key[:24], campaign_id, "housesigma:" + r["source_id"] + ":" + key, kind, ev.get("end_date") or ev.get("start_date") or r["captured_at"], json.dumps(ev, separators=(",", ":"))))
        conn.commit()
        gallery_refs = 0
        for (raw,) in conn.execute("SELECT source_snapshot_json FROM listing_campaigns WHERE source_kind='authorized_feed'"):
            snapshot = json.loads(raw or "{}")
            gallery_refs += sum(bool(photo.get("asset_sha")) for photo in ((snapshot.get("exa_import") or {}).get("photos") or []))
        refs_seen = sum(len(r["photos"]) for r in records)
        grouped_photos = {}
        for r in records:
            campaign_key = re.sub(r"[^A-Z0-9]", "", r["mls"].upper()) or r["source_id"]
            grouped_photos.setdefault(campaign_key, set()).update(ph["sha256"] for ph in r["photos"])
        deduped_gallery_entries = sum(len(hashes) for hashes in grouped_photos.values())
        counts = {r[0]: r[1] for r in conn.execute("SELECT 'home_properties',count(*) FROM home_properties UNION ALL SELECT 'listing_campaigns',count(*) FROM listing_campaigns UNION ALL SELECT 'assets',count(*) FROM assets UNION ALL SELECT 'listing_observations',count(*) FROM listing_observations UNION ALL SELECT 'listing_events',count(*) FROM listing_events")}
        return {"results": dict(counters), "photo_references_seen": photos_linked,
                "source_photo_gallery_entries_after_dedupe": deduped_gallery_entries,
                "duplicate_photo_references_collapsed": max(0, refs_seen - deduped_gallery_entries),
                "stored_gallery_photo_refs": gallery_refs, "database_counts_after_import": counts}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", required=True)
    parser.add_argument("--database", default=str(ROOT / "data/harmony.sqlite"))
    parser.add_argument("--report", default=str(ROOT / "harness/housesigma/runtime/family-export-review.json"))
    parser.add_argument("--import", dest="do_import", action="store_true")
    parser.add_argument("--actor", default="HouseSigma archive import")
    parser.add_argument("--backup", action="store_true", help="Back up an existing target DB before import")
    args = parser.parse_args()
    z, records = records_from_zip(args.zip)
    review = assessment(records, z)
    coverage_name = next((n for n in z.namelist() if n.endswith("coverage.json")), None)
    coverage = json.loads(z.read(coverage_name)) if coverage_name else {}
    qc_name = next((n for n in z.namelist() if n.endswith("qc-report.json")), None)
    qc = json.loads(z.read(qc_name)) if qc_name else {}
    review["source_coverage"] = {"status": coverage.get("status"), "as_of_date": coverage.get("asOfDate"),
                                 "partitions": len(coverage.get("partitions", [])),
                                 "unavailable_source_totals": sum(p.get("sourceTotal") is None for p in coverage.get("partitions", [])),
                                 "qc_finding_count": qc.get("findingCount"),
                                 "qc_findings_by_code": dict(Counter(f.get("code", "unknown") for f in qc.get("findings", [])))}
    review["coverage_warning"] = "The source export is partial and must not be described as exhaustive."
    review["zip_file"] = str(Path(args.zip).resolve())
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    if args.do_import:
        dbpath = Path(args.database).resolve()
        if dbpath.exists() and args.backup:
            backup = dbpath.with_name(dbpath.stem + ".pre-housesigma-" + datetime.now().strftime("%Y%m%d-%H%M%S") + dbpath.suffix)
            shutil.copy2(dbpath, backup)
            review["backup"] = str(backup)
        elif dbpath.exists():
            raise SystemExit("Refusing to import into an existing DB without --backup")
        review["import"] = import_records(dbpath, z, records, args.actor, coverage)
    report.write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(review, ensure_ascii=False, indent=2))
    z.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
