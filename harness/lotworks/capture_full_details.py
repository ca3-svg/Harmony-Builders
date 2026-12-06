#!/usr/bin/env python3
"""Capture all public Harmony map lot detail records through the map's browser session."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote

from playwright.sync_api import Error as BrowserError, sync_playwright

from lotworks_harness import geometry_valid

MAP_URL = "https://qcmaps.lotworks.ca/maps/harmony/"
SQL_ENDPOINT = "https://bpmaps-aff73fde.global.ssl.fastly.net/user/blueprintcorp/api/v2/sql"
TABLE = "blueprintcorp.qllot01mvpszvjjr8alilq9l208btibkqqnci3w"
COMMUNITY_ID = 34
COLUMNS = (
    "unitid", "lotnumber", "lotaddress", "block", "builder", "phase", "producttype",
    "style", "zoning", "lottype", "frontage", "buildpocket", "areaacres", "minwidth",
    "minlength", "maxlength", "lotprice", "lotstatus", "publicstatus", "paymentstatus",
    "constructionstatus", "homestatus", "plan", "searchdesc", "data_custompublic",
    "snp_custompublicleft", "snp_custompublicrows", "snp_homecolors", "lkp_lotstatus",
    "lkp_publicstatus", "lkp_builder", "lkp_phase", "lkp_producttype", "lkp_lottype",
    "lkp_community", "lkp_recordtype",
)


def normalize_image(value):
    if not isinstance(value, str) or not value.startswith("/uploads/"):
        return None
    if ".." in value or "?" in value or "#" in value:
        return None
    return "https://qcmaps.lotworks.ca" + value


def capture(chromium):
    sql = (
        "SELECT ST_AsGeoJSON(the_geom) AS jsongeom, "
        "ST_AsGeoJSON(ST_Centroid(the_geom)) AS jsonpoint, "
        + ", ".join(COLUMNS)
        + f" FROM {TABLE} WHERE lkp_community = {COMMUNITY_ID}"
    )
    url = SQL_ENDPOINT + "?q=" + quote(sql, safe="")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
        page = browser.new_page()
        try:
            page.goto(MAP_URL, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(5000)
            result = page.evaluate(
                """async url => {
                    const response = await fetch(url);
                    return {status: response.status, body: await response.text()};
                }""",
                url,
            )
        finally:
            browser.close()
    if result["status"] != 200:
        raise ValueError(f"Public map inventory request returned HTTP {result['status']}")
    payload = json.loads(result["body"])
    rows = payload.get("rows", [])
    if payload.get("total_rows") != len(rows) or not rows:
        raise ValueError("Inventory response is incomplete or empty")
    lots, errors, seen_addresses = [], [], {}
    for row in rows:
        key = row.get("unitid")
        address = row.get("lotaddress")
        if key is None or not address:
            errors.append({"unitid": key, "issue": "missing_stable_id_or_address"})
            continue
        key = str(key)
        if any(lot["id"] == key for lot in lots):
            errors.append({"unitid": key, "issue": "duplicate_stable_id"})
        folded_address = re.sub(r"\s+", " ", address).strip().casefold()
        if folded_address in seen_addresses and seen_addresses[folded_address] != key:
            errors.append({"unitid": key, "issue": "duplicate_address", "other_unitid": seen_addresses[folded_address]})
        seen_addresses[folded_address] = key
        try:
            geometry = json.loads(row["jsongeom"])
        except (TypeError, ValueError, KeyError):
            geometry = None
        if not geometry or not geometry_valid(geometry):
            errors.append({"unitid": key, "issue": "missing_or_invalid_polygon"})
        try:
            custom = json.loads(row.get("data_custompublic") or "{}")
        except (TypeError, ValueError):
            custom = {}
        props = {field: row.get(field) for field in COLUMNS if field in row}
        props.update({
            "lot_key": key,
            "address": address,
            "status": row.get("lotstatus") or "Unknown",
            "map_point": json.loads(row["jsonpoint"]) if row.get("jsonpoint") else None,
            "image_refs": [
                image for image in (
                    normalize_image(custom.get("logosrc")),
                    normalize_image(custom.get("featuresrc")),
                ) if image
            ],
        })
        lots.append({"type": "Feature", "id": key, "geometry": geometry, "properties": props})
    snapshot = {
        "type": "FeatureCollection",
        "metadata": {
            "source_url": MAP_URL,
            "observed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "source_format": "public map JSON query with GeoJSON polygons",
            "community_id": COMMUNITY_ID,
            "coverage": "all records returned for the public Harmony community layer",
            "response_total_rows": payload["total_rows"],
            "returned_features": len(lots),
            "field_names": list(payload.get("fields", {})),
            "detail_query_errors": errors,
        },
        "features": lots,
    }
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", default="/usr/bin/chromium")
    parser.add_argument("--output", type=Path, default=Path(".harness/lotworks/harmony-all-lots.geojson"))
    parser.add_argument("--raw-output", type=Path, default=Path(".harness/lotworks/harmony-lot-details.json"))
    args = parser.parse_args()
    os.umask(0o077)
    snapshot = capture(args.chromium)
    args.output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    args.output.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report = {
        "count": len(snapshot["features"]),
        "addresses": sum(bool(f["properties"]["address"]) for f in snapshot["features"]),
        "builders": sum(bool(f["properties"].get("builder")) for f in snapshot["features"]),
        "phases": len({str(f["properties"].get("phase")) for f in snapshot["features"]}),
        "status_counts": dict(Counter(f["properties"]["status"] for f in snapshot["features"])),
        "errors": snapshot["metadata"]["detail_query_errors"],
        "output": str(args.output),
    }
    print(json.dumps(report, indent=2))
    if report["errors"]:
        raise ValueError("Full detail capture contains unresolved data quality errors")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError, BrowserError) as exc:
        sys.exit(f"LotWorks full detail capture: {exc}")
