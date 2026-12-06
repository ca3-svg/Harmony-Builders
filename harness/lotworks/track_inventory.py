#!/usr/bin/env python3
"""Observe Harmony's public map in Chromium and compare private inventory snapshots."""

import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from urllib.parse import urlsplit

from lotworks_harness import geometry_valid, now_iso

MAP = "https://qcmaps.lotworks.ca/maps/harmony/"
CDN = "bpmaps-aff73fde.global.ssl.fastly.net"
API = "/user/blueprintcorp/api/"
GRID = re.compile(API + r"v1/map/([^/]+)/0/15/(\d+)/(\d+)\.grid\.json")
EXPECTED_TILES = {f"{x}/{y}" for x in range(5969, 5974) for y in range(10951, 10955)}
DETAIL_FIELDS = (
    "lotaddress", "lotnumber", "block", "builder", "phase", "producttype",
    "lottype", "frontage", "buildpocket", "lotstatus",
)
PUBLIC_ASSET_FIELDS = ("logosrc", "featuresrc")
KNOWN = {"available", "on hold", "sold", "coming soon", "unavailable", "showhome", "model home"}


def parse_price(value):
    if value is None or isinstance(value, bool):
        return None
    value = str(value).strip().removeprefix("$").replace(",", "")
    try:
        amount = Decimal(value)
        if amount.is_finite() and 0 < amount < 1_000_000_000 and amount == amount.quantize(Decimal(".01")):
            return format(amount, ".2f")
    except InvalidOperation:
        pass
    return None


def same_origin_asset(value):
    if not isinstance(value, str) or not value.startswith("/uploads/"):
        return None
    parts = urlsplit(value)
    return MAP.split("/maps/", 1)[0] + parts.path


def observe(chromium, detail_points, prices):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chromium)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        responses = []
        page.on("response", lambda response: responses.append(response))
        page.goto(MAP, wait_until="domcontentloaded", timeout=25000)
        page.get_by_text("Coming Soon", exact=True).first.wait_for(timeout=25000)
        page.wait_for_timeout(2000)
        for y in (55, 245, 430, 615, 805, 880):
            for x in (270, 410, 540, 670, 800, 930, 1060, 1190, 1265):
                page.mouse.move(x, y)
                page.wait_for_timeout(100)
        page.wait_for_timeout(3500)
        visible_details = []
        for x, y in detail_points:
            page.mouse.click(x, y)
            page.wait_for_timeout(2000)
            visible_details.append(" ".join(page.locator("body").inner_text(timeout=5000).split()).casefold())

        settings, grids, details = None, {}, {}
        for response in responses:
            url = urlsplit(response.url)
            if not response.ok:
                continue
            if url.hostname == "qcmaps.lotworks.ca" and url.path == "/api/Lot/gmap_settings":
                settings = response.json()
            if url.hostname != CDN:
                continue
            match = GRID.fullmatch(url.path)
            if match:
                version, x, y = match.groups()
                grids.setdefault(version, {})[f"{x}/{y}"] = response.json()["data"]
            elif url.path == API + "v2/sql":
                rows = response.json().get("rows", [])
                if len(rows) == 1 and "lotaddress" in rows[0] and rows[0].get("unitid") is not None:
                    row = rows[0]
                    detail = {field: row.get(field) for field in DETAIL_FIELDS}
                    address = detail["lotaddress"]
                    detail["address_visible_in_panel"] = bool(address) and any(
                        " ".join(address.split()).casefold() in text for text in visible_details
                    )
                    try:
                        assets = json.loads(row.get("data_custompublic") or "{}")
                    except (TypeError, ValueError):
                        assets = {}
                    detail["image_refs"] = [
                        asset for field in PUBLIC_ASSET_FIELDS
                        if isinstance(assets, dict) and (asset := same_origin_asset(assets.get(field)))
                    ]
                    details[str(row["unitid"])] = detail
        browser.close()
    if settings is None or len(grids) != 1:
        raise ValueError("Expected public map settings and one consistent inventory tile version")
    version, tiles = next(iter(grids.items()))
    missing = EXPECTED_TILES - tiles.keys()
    if missing:
        raise ValueError(f"Missing baseline viewport tiles: {', '.join(sorted(missing))}")
    labels = settings["lookups"]["lkp_lotstatus"]["labels"]
    lots = {}
    for tile, rows in sorted(tiles.items()):
        if tile not in EXPECTED_TILES:
            continue
        for row in rows.values():
            if str(row.get("lkp_community")) != "34" or row.get("unitid") is None:
                raise ValueError("Unexpected community or missing stable lot ID")
            key = str(row["unitid"])
            geometry = json.loads(row["jsongeom"])
            if geometry.get("type") not in {"Polygon", "MultiPolygon"} or not geometry_valid(geometry):
                raise ValueError(f"Invalid polygon for lot {key}")
            raw = str(row["lkp_lotstatus"])
            lot = {
                "type": "Feature", "id": key, "geometry": geometry,
                "properties": {
                    "lot_key": key, "status_raw": raw, "status": labels.get(raw, "Unknown"),
                    "source_properties": {k: v for k, v in row.items() if k != "jsongeom"},
                    "details": details.get(key),
                    "price_cad": prices.get(key),
                    "price_source": "supplied_authorized_export" if key in prices else None,
                },
            }
            if key in lots and lots[key] != lot:
                raise ValueError(f"Conflicting tile observations for lot {key}")
            lots[key] = lot
    if not lots:
        raise ValueError("Empty public inventory")
    return {
        "type": "FeatureCollection", "features": list(lots.values()),
        "metadata": {
            "source_url": MAP, "observed_at": now_iso(), "tile_version": version,
            "tiles": sorted(EXPECTED_TILES), "coverage": "observed_default_zoom_15_viewport",
            "legend": labels, "legend_colors": settings["legends"]["lkp_lotstatus"]["colors"],
        },
    }


def compare(previous, current):
    old = {f["id"]: f["properties"] for f in previous["features"]}
    new = {f["id"]: f["properties"] for f in current["features"]}
    events = []
    for key, lot in new.items():
        before = old.get(key)
        status = lot["status"].casefold()
        if before is None:
            events.append({"lot": key, "type": "first_seen_available" if status == "available" else "first_seen",
                           "after": lot["status"]})
            continue
        prior = before["status"].casefold()
        if prior != status and {prior, status} <= KNOWN:
            event = {
                "available": "released" if prior == "coming soon" else "available_again",
                "on hold": "hold",
                "sold": "sold",
            }.get(status, "status_changed")
            events.append({"lot": key, "type": event, "before": before["status"], "after": lot["status"]})
        a, b = before["price_cad"], lot["price_cad"]
        if a is not None and b is not None and a != b:
            events.append({"lot": key, "type": "price_changed", "before": a, "after": b, "currency": "CAD"})
    for key in sorted(old.keys() - new.keys()):
        events.append({"lot": key, "type": "missing_from_capture"})
    return events


def save(database, current):
    database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with sqlite3.connect(database) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY, observed_at TEXT NOT NULL,
            inventory TEXT NOT NULL, events TEXT NOT NULL)""")
        conn.execute("BEGIN IMMEDIATE")
        prior = conn.execute("SELECT observed_at, inventory FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
        captured = current["metadata"]["observed_at"]
        if prior and captured <= prior[0]:
            raise ValueError("Capture is older than or equal to the latest stored observation")
        if prior:
            old = json.loads(prior[1])
            if old["metadata"]["tiles"] != current["metadata"]["tiles"]:
                raise ValueError("Viewport coverage changed, so the captures cannot be compared")
            if len(current["features"]) < len(old["features"]) * 0.9:
                raise ValueError("Inventory dropped by more than 10%; investigate coverage before accepting")
            events = compare(old, current)
        else:
            events = []
        conn.execute("INSERT INTO snapshots (observed_at, inventory, events) VALUES (?, ?, ?)",
                     (captured, json.dumps(current), json.dumps(events)))
    return events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path(".harness/lotworks/inventory.sqlite"))
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("capture", help="Open the public map and record its browser responses")
    capture.add_argument("--chromium", default="/usr/bin/chromium")
    capture.add_argument("--detail-point", nargs=2, type=int, action="append", default=[], metavar=("X", "Y"))
    capture.add_argument("--prices", type=Path, help="Authorized JSON export mapping stable lot IDs to CAD prices")
    commands.add_parser("latest", help="Write the latest GeoJSON snapshot to standard output")
    commands.add_parser("history", help="Show observation timestamps and recorded changes")
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == "capture":
        from playwright.sync_api import Error as BrowserError
        prices = {}
        if args.prices:
            supplied = json.loads(args.prices.read_text(encoding="utf-8"))
            if not isinstance(supplied, dict):
                raise ValueError("Prices must be a JSON object keyed by stable lot ID")
            for key, value in supplied.items():
                if not key.isdecimal() or (value is not None and parse_price(value) is None):
                    raise ValueError(f"Invalid lot ID or CAD price in export: {key}")
                if value is not None:
                    prices[key] = parse_price(value)
        try:
            current = observe(args.chromium, args.detail_point, prices)
        except BrowserError as exc:
            raise ValueError(f"Public map browser capture failed: {exc}") from exc
        events = save(args.database, current)
        props = [f["properties"] for f in current["features"]]
        result = {
            "observed_at": current["metadata"]["observed_at"], "lots": len(props),
            "statuses": dict(Counter(p["status"] for p in props)),
            "details": sum(p["details"] is not None for p in props),
            "prices": sum(p["price_cad"] is not None for p in props), "events": events,
        }
    else:
        with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as conn:
            if args.command == "latest":
                row = conn.execute("SELECT inventory FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
                result = json.loads(row[0]) if row else None
            else:
                result = [{"observed_at": observed, "events": json.loads(events)} for observed, events in
                          conn.execute("SELECT observed_at, events FROM snapshots ORDER BY id")]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, sqlite3.Error, ImportError) as exc:
        sys.exit(f"LotWorks tracker: {exc}")
