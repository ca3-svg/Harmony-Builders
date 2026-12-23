#!/usr/bin/env python3
"""Automated desktop/mobile UAT for the map-first Properties workspace.

The run uses an isolated Flask DATA_DIR, deterministic LotWorks GeoJSON
features, and intercepted property API fixtures. Remote basemap tile failures
are injected intentionally so the test can verify the list remains available.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from common import PLAN_PATH, ROOT, current_commit, load_json, plan_fingerprint, source_fingerprint

OUT = ROOT / ".harness" / "property-map" / "uat"
REPORT = ROOT / ".harness" / "property-map" / "uat-report.json"


def make_fixtures() -> list[dict]:
    geo = load_json(ROOT / "static" / "harmony-lots.geojson")
    selected = []
    seen_addresses = set()
    for feature in geo.get("features", []):
        props = feature.get("properties") or {}
        address = str(props.get("address") or props.get("lotaddress") or "").strip()
        if not address or address.casefold() in seen_addresses or not feature.get("id"):
            continue
        if not feature.get("geometry"):
            continue
        seen_addresses.add(address.casefold())
        selected.append(feature)
        if len(selected) == 4:
            break
    if len(selected) != 4:
        raise RuntimeError("Need four unique addressed lot features for deterministic map UAT")

    statuses = ["listed", "pending", "sold", "withdrawn"]
    fixtures = []
    for index, (feature, market_status) in enumerate(zip(selected, statuses), 1):
        address = str(feature["properties"].get("address") or feature["properties"].get("lotaddress"))
        campaign = {
            "id": f"map-campaign-{index}-latest",
            "mls_number": f"UT-MAP-{index:02d}",
            "listing_url": f"https://source.example/fixture/{index}",
            "market_status": market_status,
            "asking_price_cents": 65000000 + index * 1000000 if market_status in ("listed", "pending") else None,
            "display_fields": {"floor_area_sqft": 2200 + index * 100, "bedrooms": index + 2, "bathrooms": index + 1, "stories": 2, "sold_price_cents": 71000000 if market_status == "sold" else None},
        }
        if index == 1:
            # A relisting/history campaign for the same property must not create
            # another map marker. It is older and follows the latest campaign.
            campaign["observations"] = [{"market_status": "listed", "price_cents": 66000000}]
        photo_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180">'
            '<rect width="320" height="180" fill="#e3ead8"/><path d="M40 100 160 30l120 70v65H40Z" fill="#315448"/>'
            '<rect x="75" y="102" width="170" height="63" fill="#fffdf7"/></svg>'
        )
        photo = "data:image/svg+xml;base64," + base64.b64encode(photo_svg.encode()).decode()
        fixtures.append({
            "id": f"map-property-{index}",
            "address_line": address,
            "city": "Rural Rocky View County",
            "region": "AB",
            "postal_code": "T3Z 0C1",
            "is_favorite": False,
            "stage": ["inbox", "viewing", "due_diligence", "offer"][index - 1],
            "review_stage": ["inbox", "viewing", "due_diligence", "offer"][index - 1],
            "market_status": market_status,
            "location_state": "located",
            "map_location": {
                "state": "located",
                "method": "lot_feature_id",
                "lot_feature_id": str(feature["id"]),
                "precision": "parcel",
                "confidence": "high",
                "source": "Harmony LotWorks UAT fixture",
            },
            "lot_feature_id": str(feature["id"]),
            "photo_url": photo if index != 4 else None,
            "photo_alt": "Front exterior" if index != 4 else None,
            "property_type": "Detached single-family",
            "price_per_sqft_cad": 300.0 if market_status in ("listed", "pending") else None,
            "listings": [campaign] + ([{
                "id": f"map-campaign-{index}-older",
                "mls_number": f"UT-MAP-{index:02d}-OLD",
                "listing_url": f"https://source.example/fixture/{index}/old",
                "market_status": "withdrawn",
                "asking_price_cents": 64000000,
                "display_fields": {"floor_area_sqft": 2300},
                "observations": [],
            }] if index == 1 else []),
        })

    # County GIS fallback fixture: an exact parcel location outside the loaded
    # LotWorks address inventory must still produce a property marker.
    fixtures.append({
        "id":"map-property-county-parcel","address_line":"225 Alpine Rush View","city":"Rural Rocky View County","region":"AB",
        "is_favorite":False,"stage":"inbox","review_stage":"inbox","market_status":"listed","location_state":"located",
        "map_location":{"state":"located","method":"county_parcel_address","county_parcel_id":"17256","parcel_description":"Lot:UNIT 15 Plan:2011220","precision":"parcel","confidence":"high","source":"Rocky View County Parcel GIS","latitude":51.11464050256873,"longitude":-114.39903584964783},
        "property_type":"Detached single-family","listings":[{"id":"map-campaign-county-parcel","mls_number":"UT-MAP-COUNTY","listing_url":"https://source.example/fixture/county-parcel","market_status":"listed","asking_price_cents":71000000,"display_fields":{"floor_area_sqft":2100,"bedrooms":3,"bathrooms":3},"observations":[]}],
        "photo_url":None,"photo_alt":None,"price_per_sqft_cad":338.1
    })

    # Two independently saved records on the same parcel exercise dense
    # marker handling without inventing a building coordinate.
    secondary = copy.deepcopy(fixtures[0])
    secondary["id"] = "map-property-same-parcel"
    secondary["address_line"] = f'{secondary["address_line"]} · Suite B'
    secondary["property_type"] = "Duplex"
    secondary["stage"] = secondary["review_stage"] = "researching"
    secondary["listings"][0]["id"] = "map-campaign-same-parcel"
    secondary["listings"][0]["market_status"] = "pending"
    secondary["listings"][0]["display_fields"]["property_type"] = "Duplex"
    fixtures.append(secondary)

    # Stress a dense record group beyond the previous 12-marker threshold.
    # All records share one true parcel point; spiderfy must make every one
    # independently selectable while its tether still identifies that lot.
    for record_number in range(3, 14):
        dense = copy.deepcopy(fixtures[0])
        dense["id"] = f"map-property-same-parcel-{record_number:02d}"
        dense["address_line"] = f'{dense["address_line"]} · Record {record_number}'
        dense["listings"][0]["id"] = f"map-campaign-same-parcel-{record_number:02d}"
        dense["listings"][0]["mls_number"] = f"UT-MAP-DENSE-{record_number:02d}"
        fixtures.append(dense)

    fixtures.append({
        "id": "map-property-unlocated",
        "address_line": "Unmatched UAT Crescent",
        "city": "Rural Rocky View County",
        "region": "AB",
        "is_favorite": False,
        "stage": "inbox",
        "review_stage": "inbox",
        "market_status": "unknown",
        "location_state": "unresolved",
        "map_location": {"state": "unresolved", "method": "none", "precision": "unknown", "confidence": "none"},
        "listings": [{
            "id": "map-campaign-unlocated",
            "mls_number": "UT-MAP-UNLOCATED",
            "listing_url": "https://source.example/fixture/unlocated",
            "market_status": "unknown",
            "asking_price_cents": None,
            "display_fields": {},
            "observations": [],
        }],
        "photo_url": None,
        "photo_alt": None,
        "price_per_sqft_cad": None,
    })
    return fixtures


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    source_hash = source_fingerprint()
    fixtures = make_fixtures()
    errors: list[str] = []
    console_errors: list[str] = []
    failed_requests: list[str] = []
    basemap_tile_requests: list[str] = []
    cases: list[dict] = []
    metrics = {"saved_properties": len(fixtures), "located_markers": 0, "unlocated_rows": 0, "duplicate_markers": 0}

    with tempfile.TemporaryDirectory(prefix="harmony-property-map-uat-") as data_dir:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env.update({"HARMONY_TEST": "1", "DATA_DIR": data_dir, "APP_PASSWORD": "uat-long-password",
                    "SECRET_KEY": "uat-property-map-test-secret", "SESSION_SECURE": "0"})
        # The existing catalogue initializer is not concurrency-safe on its
        # first request: two simultaneous catalogue reads can insert the same
        # schema version. Serialize that unrelated initializer so this UAT
        # measures the saved-property workflow rather than a parallel-bootstrap
        # race. The property API itself remains separately fixture-intercepted.
        server_code = f"""
import app, threading
application = app.create_app({{'APP_PASSWORD':'uat-long-password','SECRET_KEY':'uat-property-map-test-secret','SESSION_COOKIE_SECURE':False}})
original_catalogue = application.view_functions['get_catalogue']
catalogue_lock = threading.Lock()
def serialized_catalogue():
    with catalogue_lock:
        return original_catalogue()
application.view_functions['get_catalogue'] = serialized_catalogue
application.run(host='127.0.0.1', port={port}, debug=False)
"""
        server_log_path = Path(data_dir) / "server.log"
        server_log = server_log_path.open("w", encoding="utf-8")
        server = subprocess.Popen([sys.executable, "-c", server_code], cwd=ROOT, env=env,
                                  stdout=server_log, stderr=subprocess.STDOUT)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(120):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=.2):
                        break
                except OSError:
                    if server.poll() is not None:
                        raise RuntimeError("Isolated app stopped before readiness")
                    time.sleep(.1)
            else:
                raise RuntimeError("Isolated app did not become ready")

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, executable_path="/usr/bin/chromium")
                page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
                page.on("pageerror", lambda exc: console_errors.append(str(exc)))
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" and "status of 503 (Service Unavailable)" not in msg.text else None)
                page.on("requestfailed", lambda request: failed_requests.append(request.url) if "tile.openstreetmap.org" not in request.url and "bptilescdn" not in request.url else None)

                async_fixture = {item["id"]: item for item in fixtures}
                seeded_context={}
                outdoor_cases=[
                    ("permanent_greenspace","adjacent","Adopted plan greenway adjacent to this parcel."),
                    ("development_edge","current_field_edge","Field visible beyond the current approved boundary."),
                    ("west_mountain_view","candidate","Potential west outlook; verify on site."),
                    ("lake_view","candidate","Lake view candidate from the loft scenario.")
                ]
                for index,(key,value,note) in enumerate(outdoor_cases):
                    feature_id=fixtures[index]["lot_feature_id"]
                    assessment={"permanent_greenspace":{"status":"unknown","note":"","source_url":""},"development_edge":{"status":"unknown","note":"","source_url":""},"west_mountain_view":{"status":"unknown","note":"","source_url":"","scenario":""},"lake_view":{"status":"unknown","note":"","source_url":"","scenario":""},"surrounding_homes":{"status":"unknown","note":"","source_url":""},"west_facing":{"status":"unknown","note":"","source_url":""},"family_rating":None,"family_note":""}
                    assessment[key].update({"status":value,"note":note})
                    if key in ("west_mountain_view","lake_view"):assessment[key]["scenario"]="loft"
                    seeded_context[feature_id]={"assessments":assessment,"updated_by_name":"UAT","updated_at":"2026-12-12T00:00:00+00:00"}
                for fixture in fixtures:
                    feature_id=fixture.get("lot_feature_id")
                    if feature_id in seeded_context:fixture["lot_context"]={"lot_feature_id":feature_id,**seeded_context[feature_id]}
                def property_api(route):
                    url = urlparse(route.request.url)
                    path = url.path.rstrip("/")
                    if path.endswith("/map-location") and route.request.method=="PUT":
                        property_id=path.split("/")[-2];value=async_fixture.get(property_id)
                        if value:
                            requested=json.loads(route.request.post_data or "{}")
                            value["map_location"]={"state":"confirmed","method":"family_confirmed","lot_feature_id":str(requested.get("lot_feature_id")),"precision":"parcel","source":"Manually selected on Munzil map","confidence":"family_confirmed","confirmed_by":"Shaun"}
                            value["location_state"]="confirmed"
                        route.fulfill(status=200 if value else 404,content_type="application/json",body=json.dumps({"property":value} if value else {"error":"Not found"}))
                        return
                    if path.startswith("/api/home-properties/"):
                        property_id = path.rsplit("/", 1)[-1]
                        value = async_fixture.get(property_id)
                        route.fulfill(status=200 if value else 404, content_type="application/json",
                                      body=json.dumps({"property": value} if value else {"error": "Not found"}))
                        return
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"properties": fixtures, "source_mode": "uat_fixture", "count": len(fixtures)}))

                page.route("**/api/home-properties**", property_api)
                def property_detail_page_route(route):
                    response=route.fetch(url=base+"/homes-for-sale")
                    html=response.text()
                    html=re.sub(r'data-initial-view="[^"]+"','data-initial-view="home-property-detail"',html,count=1)
                    html=re.sub(r'data-entity-id="[^"]*"',f'data-entity-id="{fixtures[0]["id"]}"',html,count=1)
                    route.fulfill(response=response,body=html)
                page.route("**/homes/map-property-1",property_detail_page_route)
                def lot_context_api(route):
                    path=urlparse(route.request.url).path
                    if path=="/api/lot-context":
                        route.fulfill(status=200,content_type="application/json",body=json.dumps({"context":seeded_context}));return
                    lot_id=path.split("/")[-2]
                    payload=json.loads(route.request.post_data or "{}")
                    incoming={key:value for key,value in payload.items() if key!="expected_updated_at"}
                    previous=seeded_context.get(lot_id,{}).get("assessments",{})
                    saved={"lot_feature_id":lot_id,"assessments":{**previous,**incoming},"updated_by_name":"Shaun","updated_at":"2026-12-12T12:00:00+00:00"}
                    seeded_context[lot_id]=saved
                    route.fulfill(status=200,content_type="application/json",body=json.dumps({"context":saved}))
                page.route("**/api/lot-context",lot_context_api)
                page.route("**/api/lots/*/context",lot_context_api)
                page.route("**/api/comments**",lambda route:route.fulfill(status=200,content_type="application/json",body=json.dumps({"comments":[],"current_user":"Shaun"})))
                # Injected basemap failures must leave property data usable.
                page.route("https://tile.openstreetmap.org/**", lambda route: (basemap_tile_requests.append(route.request.url), route.fulfill(status=503, body="tile fixture unavailable"))[1])
                page.route("https://bptilescdn.global.ssl.fastly.net/**", lambda route: (basemap_tile_requests.append(route.request.url), route.fulfill(status=503, body="plan tile fixture unavailable"))[1])

                page.goto(base + "/login", wait_until="domcontentloaded")
                page.locator("#display_name").select_option("Shaun")
                page.locator("#password").fill("uat-long-password")
                page.locator("button[type=submit]").click()
                page.wait_for_url(base + "/")

                def record(name: str, passed: bool, detail: str = ""):
                    cases.append({"id": name, "passed": bool(passed), "detail": str(detail)[:1500]})

                def visible(selector: str) -> bool:
                    return page.locator(selector).count() > 0 and page.locator(selector).first.is_visible()

                page.goto(base + "/homes-for-sale", wait_until="domcontentloaded")
                root = page.locator("#properties-map-workspace")
                root.wait_for(timeout=15000)
                default_cards=(page.locator("#properties-cards-view").get_attribute("aria-pressed")=="true"
                               and page.locator("#property-list-mode-panel").is_visible())
                card_grid=page.locator("#home-property-list")
                card_grid.locator(".property-card").first.wait_for(timeout=15000)
                card_columns=page.evaluate("getComputedStyle(document.querySelector('#home-property-list')).gridTemplateColumns.split(' ').length")
                record("properties_cards_default",default_cards,"Card browsing is the initial Properties view; Map and Table remain one tap away.")
                compact_button=page.locator('[data-property-card-size="compact"]');comfortable_button=page.locator('[data-property-card-size="comfortable"]')
                compact_fact_names=card_grid.locator(".property-card").first.locator(".property-card-fact").evaluate_all("els=>els.map(e=>e.getAttribute('aria-label'))")
                compact_has_facts=all(any(name and name.startswith(prefix) for name in compact_fact_names) for prefix in ["stories:","bedrooms:","bathrooms:","sq ft:"])
                record("compact_card_density_and_key_facts",card_columns==8 and compact_button.get_attribute("aria-pressed")=="true" and compact_has_facts,json.dumps({"columns":card_columns,"facts":compact_fact_names,"compact_selected":compact_button.get_attribute("aria-pressed")}))
                comfortable_button.click()
                comfortable_columns=page.evaluate("getComputedStyle(document.querySelector('#home-property-list')).gridTemplateColumns.split(' ').length")
                comfortable_ok=comfortable_columns==4 and comfortable_button.get_attribute("aria-pressed")=="true" and compact_button.get_attribute("aria-pressed")=="false"
                record("comfortable_card_density_four_columns",comfortable_ok,json.dumps({"columns":comfortable_columns,"comfortable_selected":comfortable_button.get_attribute("aria-pressed")}))
                page.evaluate("window.scrollTo(0,0)");page.screenshot(path=str(OUT / "properties-cards-comfortable-desktop.png"),full_page=False)
                page.reload(wait_until="domcontentloaded");card_grid.locator(".property-card").first.wait_for(timeout=15000)
                persisted=page.locator('[data-property-card-size="comfortable"]').get_attribute("aria-pressed")=="true" and page.evaluate("getComputedStyle(document.querySelector('#home-property-list')).gridTemplateColumns.split(' ').length")==4
                record("card_density_preference_persists",persisted,"Card size preference remains selected after reloading the page.")
                compact_button=page.locator('[data-property-card-size="compact"]');compact_button.click()
                card_columns=page.evaluate("getComputedStyle(document.querySelector('#home-property-list')).gridTemplateColumns.split(' ').length")
                record("property_cards_grid_layout",card_columns==8 and card_grid.locator(".property-card").count()==len(fixtures),f"Compact desktop columns={card_columns}; cards={card_grid.locator('.property-card').count()}")
                page.evaluate("window.scrollTo(0,0)");page.screenshot(path=str(OUT / "properties-cards-desktop.png"),full_page=False)
                first_card=card_grid.locator(".property-card-open").first
                expected_modal_id=first_card.evaluate("e=>e.closest('.property-card')?.dataset.propertyId")
                expected_modal_title=async_fixture[expected_modal_id]["address_line"]
                first_card.focus();first_card.click()
                modal=page.locator("#home-property-modal")
                modal.wait_for(state="visible",timeout=10000)
                modal_heading=page.locator("#home-property-modal-content .property-detail-heading h1")
                modal_heading.wait_for(state="visible",timeout=15000)
                modal_box=modal.bounding_box()
                modal_layout=bool(modal_box and modal_box["width"]>=page.viewport_size["width"]-2 and modal_box["height"]>=page.viewport_size["height"]-2)
                record("card_opens_fullscreen_modal",modal_layout and modal_heading.inner_text()==expected_modal_title,json.dumps({"box":modal_box,"viewport":page.viewport_size,"title":modal_heading.inner_text(),"expected":expected_modal_title}))
                outdoor_summary=page.locator("#home-property-modal-content .property-outdoor-summary")
                outdoor_collapsed=outdoor_summary.count()==1 and not outdoor_summary.evaluate("e=>e.open")
                record("property_outdoor_setting_collapsed_by_default",outdoor_collapsed,"Outdoor setting stays in a single collapsed summary until opened.")
                if outdoor_summary.count():outdoor_summary.locator(":scope > summary").click()
                outdoor_detail=outdoor_summary.inner_text() if outdoor_summary.count() else "Outdoor context summary missing"
                record("linked_property_surfaces_its_lot_context",outdoor_summary.count()==1 and "Outdoor setting" in outdoor_detail and "Family rating" in outdoor_detail and "updated by UAT" in outdoor_detail,outdoor_detail)
                property_context_editor=page.locator("#home-property-modal-content .property-lot-context-editor")
                property_context_editor.locator("summary").click()
                property_context_form=property_context_editor.locator(".lot-context-form")
                west_field=property_context_form.locator('select[name="west_facing"]')
                west_field.select_option("yes");west_field.locator("xpath=..//input").fill("Rear orientation confirmed from the plan.")
                homes_field=property_context_form.locator('select[name="surrounding_homes"]')
                homes_field.select_option("open");homes_field.locator("xpath=..//input").fill("Open to the west; neighboring homes are not yet built.")
                property_context_form.get_by_role("button",name="Save lot setting").click()
                page.get_by_role("status").filter(has_text="Saved · Shaun").wait_for(timeout=10000)
                property_context_text=outdoor_summary.inner_text()
                property_lot_id=async_fixture[expected_modal_id]["map_location"]["lot_feature_id"]
                saved_from_property=seeded_context[property_lot_id]["assessments"]
                record("property_lot_context_is_editable_and_shared",saved_from_property.get("west_facing",{}).get("status")=="yes" and saved_from_property.get("surrounding_homes",{}).get("status")=="open" and "Yes · west-facing observed" in property_context_text and "Open surroundings observed" in property_context_text,property_context_text)
                page.screenshot(path=str(OUT / "properties-modal-desktop.png"),full_page=False)
                opener=first_card
                page.locator("#home-property-modal-close").click()
                page.wait_for_function("!new URLSearchParams(location.search).has('property')",timeout=3000)
                opener_restored=not modal.evaluate("e=>e.open") and opener.evaluate("e=>document.activeElement===e")
                record("modal_close_restores_focus",opener_restored,"Closing the property dialog returns focus to the card that opened it.")
                url_before_modal=page.url
                page.locator(".property-card-open").first.click()
                page.locator("#home-property-modal").wait_for(state="visible",timeout=10000)
                page.go_back(wait_until="domcontentloaded",timeout=10000)
                browser_back_closed=not page.locator("#home-property-modal").evaluate("e=>e.open") and page.url.split("?",1)[0]==url_before_modal.split("?",1)[0]
                record("browser_back_closes_property_modal",browser_back_closed,json.dumps({"url":page.url,"expected_path":url_before_modal.split("?",1)[0],"dialog_open":page.locator("#home-property-modal").evaluate("e=>e.open")}))
                page.locator("#properties-table-view").click()
                table=page.locator("#property-table-mode-panel")
                table_visible=table.is_visible() and page.locator("#home-property-table-body tr").count()==len(fixtures)
                initial_order=page.locator("#home-property-table-body tr").evaluate_all("els=>els.map(e=>e.dataset.propertyId)")
                page.locator('[data-property-sort="price"]').click()
                sorted_order=page.locator("#home-property-table-body tr").evaluate_all("els=>els.map(e=>e.dataset.propertyId)")
                sort_state=page.locator('[data-property-sort="price"]').evaluate("e=>e.closest('th').getAttribute('aria-sort')")
                record("property_table_view_sorting",table_visible and initial_order!=sorted_order and sort_state=="ascending",json.dumps({"rows":len(sorted_order),"initial":initial_order,"sorted":sorted_order,"aria_sort":sort_state}))
                page.screenshot(path=str(OUT / "properties-table-desktop.png"),full_page=False)
                page.locator("#properties-cards-view").click()
                page.locator("#properties-map-view").click()
                page.locator("#property-map [data-property-cluster]:visible,#property-map [data-property-marker]:visible").first.wait_for(timeout=20000)
                page.wait_for_timeout(500)
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=str(OUT / "properties-map-desktop.png"), full_page=False)
                page.locator("#property-map .lot-map-viewport").screenshot(path=str(OUT / "properties-map-canvas-desktop.png"))
                toolbar_box = page.locator(".properties-toolbar").bounding_box()
                map_box = page.locator("#property-map .lot-map-layout").bounding_box()
                map_view_box = page.locator("#property-map .lot-map-viewport").bounding_box()
                map_detail_box = page.locator("#property-map .lot-map-detail").bounding_box()
                layout_ok = bool(toolbar_box and map_box and map_view_box and map_detail_box
                                 and not page.locator(".property-map-records").evaluate("e => e.open")
                                 and map_view_box["width"] > map_box["width"] * 0.58
                                 and map_detail_box["width"] < map_box["width"] * 0.4)
                record("map_first_mockup_layout", layout_ok, json.dumps({"toolbar": toolbar_box, "map": map_box,
                       "map_canvas": map_view_box, "inspector": map_detail_box,
                       "property_browse_collapsed": not page.locator(".property-map-records").evaluate("e => e.open")}))
                map_markers = page.locator("#property-map [data-property-marker]")
                metrics["located_markers"] = page.locator('#property-map [data-property-marker][data-property-id]').count()
                metrics["unlocated_rows"] = page.locator("#unlocated-properties [data-property-id]").count()
                marker_ids = page.locator("#property-map [data-property-marker][data-property-id]").evaluate_all("els => els.map(e => e.dataset.propertyId)")
                metrics["duplicate_markers"] = len(marker_ids) - len(set(marker_ids))
                expected_located = sum(1 for item in fixtures if item.get("location_state") == "located")
                record("workspace_initial_state", visible("#property-map") and visible("#property-map-result-count") and visible(".property-map-status-legend"), "Properties map workspace and status legend rendered")
                def generated_tag_journey(viewport):
                    canvas = page.locator("#property-map-canvas")
                    search = canvas.get_by_role("searchbox")
                    for key, value, count in [
                        ("permanent_greenspace", "reported", 8),
                        ("development_edge", "reported", 3),
                        ("lake_view", "reported", 0),
                        ("mapped_water", "near_water", 97),
                        ("mapped_water", "farther", 1475),
                        ("west_mountain_view", "reported", 6),
                    ]:
                        control = canvas.locator(f'[data-context-filter="{key}"]')
                        control.select_option(value)
                        assert canvas.locator("path.context-highlight").count() == count, key
                        control.select_option("")
                    control.select_option("reported")
                    search.fill("142 Brome Bend")
                    assert canvas.locator("path.context-highlight").count() == 1
                    search.press("Enter")
                    evidence = canvas.locator("[data-generated-evidence]")
                    assert evidence.is_visible() and "LOFT" in evidence.inner_text().upper()
                    assert evidence.get_by_role("link", name="Listing evidence").get_attribute("href").startswith("https://housesigma.com/")
                    county_link = evidence.get_by_role("link", name="County water layer")
                    assert "/MapServer/15" in county_link.get_attribute("href") and county_link.get_attribute("target") == "_blank"
                    if viewport == "mobile":
                        canvas.locator(".property-map-sheet-toggle").click()
                    search.fill("10 Harbour Way")
                    assert canvas.locator("path.context-highlight").count() == 0
                    search.fill("")
                    canvas.get_by_role("button", name="Clear outdoor setting filters").click()
                    assert canvas.locator("[data-result-count]").get_attribute("data-result-count") == "1572"
                    record("generated_evidence_" + viewport, True, "Outdoor-setting and water-distance filters, exact parcel evidence, negative control and reset passed.")
                outdoor_filters=page.locator("#property-map-canvas .lot-context-filters");outdoor_filters.locator("summary").click()
                desktop_context_geometry=outdoor_filters.evaluate("e=>{const r=e.getBoundingClientRect(),labels=[...e.querySelectorAll('.lot-context-filter-grid label')].map(x=>{const b=x.getBoundingClientRect();return {left:b.left,right:b.right,top:b.top,bottom:b.bottom,width:b.width}}),controls=[...e.querySelectorAll('[data-context-filter]')].map(x=>x.getAttribute('aria-label'));return {left:r.left,right:r.right,width:r.width,labels,controls,columns:getComputedStyle(e.querySelector('.lot-context-filter-grid')).gridTemplateColumns}}")
                desktop_labels=desktop_context_geometry["labels"]
                desktop_context_ok=len(desktop_labels)==5 and len(set(round(item["left"]) for item in desktop_labels[:4]))==4 and desktop_context_geometry["right"]<=1280 and all(item["left"]>=0 and item["right"]<=1280 and item["width"]>=120 for item in desktop_labels) and len(desktop_context_geometry["controls"])==5
                record("desktop_outdoor_context_controls_have_readable_width",desktop_context_ok,json.dumps(desktop_context_geometry))
                page.screenshot(path=str(OUT / "properties-map-outdoor-filter-desktop.png"),full_page=True)
                generated_tag_journey("desktop")
                outdoor_filter_results={}
                outdoor_marker_glyph=True
                for key,_,_ in outdoor_cases:
                    control=outdoor_filters.locator(f'[data-context-filter="{key}"]')
                    value="adjacent" if key=="permanent_greenspace" else "current_field_edge" if key=="development_edge" else "candidate"
                    control.select_option(value)
                    shown=int(page.locator("#property-map-canvas [data-result-count]").get_attribute("data-result-count") or "0")
                    highlight_count=page.locator(f'#property-map-canvas path.context-highlight[data-context-highlight="{key}"]').count()
                    outdoor_filter_results[key]={"shown":shown,"highlighted":highlight_count}
                    if key=="west_mountain_view":
                        matching_lot=fixtures[2]["lot_feature_id"]
                        glyph=page.locator(f'#property-map [data-property-marker][data-lot-id="{matching_lot}"] [data-type-glyph]')
                        outdoor_marker_glyph=glyph.count()==1 and glyph.evaluate("e=>getComputedStyle(e).display!=='none'")
                    control.select_option("")
                filters_useful=all(item["shown"]==1 and item["highlighted"]==1 for item in outdoor_filter_results.values()) and outdoor_marker_glyph
                record("outdoor_context_filters_highlight_only_matching_lots",filters_useful,json.dumps({"filters":outdoor_filter_results,"property_glyph_remains_visible":outdoor_marker_glyph}))
                first_context_id=fixtures[0]["lot_feature_id"]
                page.locator(f'#property-map-canvas path[data-lot-id="{first_context_id}"]').dispatch_event("click")
                context_panel=page.locator(f'#property-map-canvas [data-lot-context="{first_context_id}"]')
                context_panel.locator("details > summary").click()
                context_form=context_panel.locator(".lot-context-form")
                context_form.locator('select[name="family_rating"]').select_option("5")
                context_form.locator('textarea[name="family_note"]').fill("Open, quiet setting for family visits.")
                context_form.get_by_role("button",name="Save setting").click()
                page.get_by_role("status").filter(has_text="Saved · Shaun").wait_for(timeout=10000)
                persisted_context=seeded_context[first_context_id]["assessments"].get("family_rating")==5 and seeded_context[first_context_id]["assessments"].get("family_note")=="Open, quiet setting for family visits."
                record("outdoor_context_rating_and_evidence_save",persisted_context,"Household rating and note save through the shared context API.")
                represented=page.locator('#property-map-canvas').get_attribute('data-property-marker-count')
                coverage_ok = int(represented or -1) == expected_located and metrics["unlocated_rows"] == 1
                record("located_and_unlocated_coverage", coverage_ok, json.dumps(metrics))
                clusters=page.locator('#property-map-canvas').get_attribute('data-property-cluster-count')
                record("one_marker_per_property_identity", metrics["duplicate_markers"] == 0 and int(represented or -1) == expected_located,
                       f"located properties={expected_located}; represented properties={represented}; visible symbols={page.locator('#property-map-canvas').get_attribute('data-visible-property-symbols')}; clusters={clusters}; duplicate IDs={metrics['duplicate_markers']}")

                anchor_check=page.evaluate("""async () => {const marker=document.querySelector('#property-map [data-property-marker][data-property-id=\"map-property-1\"]');const data=await fetch('/static/harmony-lots.geojson').then(r=>r.json());const feature=data.features.find(f=>String(f.id)===marker?.dataset.lotId);const point=feature?.properties?.map_point?.coordinates;return {source:marker?.dataset.anchorSource,lon:Number(marker?.dataset.anchorLon),lat:Number(marker?.dataset.anchorLat),expectedLon:point?.[0],expectedLat:point?.[1],lotNumber:feature?.properties?.lotnumber}}""")
                anchor_ok=anchor_check["source"]=="official_lot_map_point" and anchor_check["lon"]==anchor_check["expectedLon"] and anchor_check["lat"]==anchor_check["expectedLat"]
                record("property_marker_uses_official_point_inside_numbered_lot",anchor_ok,json.dumps(anchor_check))

                cluster=page.locator('#property-map [data-property-cluster]').first
                cluster_ids=(cluster.get_attribute("data-property-ids") or "") if cluster.count() else ""
                cluster_exists="map-property-1" in cluster_ids and "map-property-same-parcel" in cluster_ids
                record("dense_properties_cluster_without_overlap",cluster_exists,"Two saved property identities on one parcel are represented by a count cluster.")
                primary_marker=page.locator('#property-map [data-property-marker][data-property-id="map-property-1"]')
                secondary_marker=page.locator('#property-map [data-property-marker][data-property-id="map-property-same-parcel"]')
                lot_path=page.locator(f'#property-map path[data-lot-id="{primary_marker.get_attribute("data-lot-id")}"]')
                lot_fill=lot_path.get_attribute("fill")
                market_fill=primary_marker.locator("[data-pin-shape]").get_attribute("fill")
                primary_glyph=primary_marker.locator("[data-type-glyph]").get_attribute("d");secondary_glyph=secondary_marker.locator("[data-type-glyph]").get_attribute("d")
                marker_semantics=(primary_marker.get_attribute("data-property-type")!=secondary_marker.get_attribute("data-property-type") and primary_glyph!=secondary_glyph and primary_marker.get_attribute("data-market-status")!=secondary_marker.get_attribute("data-market-status") and lot_fill!=market_fill and "Lot color: availability" in page.locator(".property-map-status-legend").inner_text())
                record("lot_property_type_and_market_status_have_separate_encodings",marker_semantics,json.dumps({"lot_fill":lot_fill,"property_listing_fill":market_fill,"primary_type":primary_marker.get_attribute("data-property-type"),"secondary_type":secondary_marker.get_attribute("data-property-type"),"different_type_glyphs":primary_glyph!=secondary_glyph}))
                outline_style=lot_path.evaluate("e=>({width:getComputedStyle(e).strokeWidth,opacity:getComputedStyle(e).strokeOpacity,baseWidth:e.getAttribute('stroke-width'),baseOpacity:e.getAttribute('stroke-opacity')})")
                primary_marker.dispatch_event("click")
                selected_pin=primary_marker.locator("[data-pin-shape]")
                beacon_state=primary_marker.evaluate("e=>{const beacon=e.querySelector('[data-selection-beacon]'),pulse=e.querySelector('[data-selection-pulse]'),pin=e.querySelector('[data-pin-shape]');return {active:e.getAttribute('aria-pressed')==='true'&&getComputedStyle(beacon).display!=='none',pulseCount:beacon?.querySelectorAll('[data-selection-pulse]').length||0,dotCount:e.querySelectorAll('[data-selection-beacon-dot]').length,animation:pulse?getComputedStyle(pulse).animationName:'none',beaconTransform:beacon?.getAttribute('transform'),selectedPinFill:pin?.getAttribute('fill')}}")
                selected_transform=primary_marker.locator("[data-marker-symbol]").get_attribute("transform") or ""
                selected_scale=float(re.search(r"scale\(([^)]+)\)",selected_transform).group(1))
                selected_state=primary_marker.get_attribute("aria-pressed")=="true" and primary_marker.get_attribute("data-selected")=="true"
                unselected_marker=secondary_marker
                unselected_transform=unselected_marker.locator("[data-marker-symbol]").get_attribute("transform") or ""
                unselected_scale=float(re.search(r"scale\(([^)]+)\)",unselected_transform).group(1))
                pin_shape_ok=selected_pin.get_attribute("d",).startswith("M0 0C") and selected_pin.get_attribute("fill")=="#d92d20" and selected_state and selected_scale/unselected_scale>=1.48
                beacon_ok=beacon_state["active"] and beacon_state["pulseCount"]==1 and beacon_state["dotCount"]==0 and beacon_state["beaconTransform"]=="translate(0 -21)" and beacon_state["animation"]=="munzil-property-beacon"
                outline_ok=outline_style["baseWidth"]==".45" and outline_style["baseOpacity"]==".5" and float(outline_style["width"].replace("px",""))<=1.5 and float(outline_style["opacity"])<=.8
                record("google_style_pin_status_color_and_selected_scale",pin_shape_ok,json.dumps({"teardrop_pin":selected_pin.get_attribute("d",).startswith("M0 0C"),"listed_status_color":selected_pin.get_attribute("fill"),"selected":selected_state,"selected_to_unselected_scale_ratio":selected_scale/unselected_scale,"expected_ratio":1.5}))
                record("selected_property_has_visible_red_radiating_beacon",beacon_ok,json.dumps(beacon_state))
                selected_on_top=primary_marker.evaluate("e=>e===e.ownerSVGElement.lastElementChild")
                record("selected_property_pin_renders_above_all_map_symbols",selected_on_top,"The selected marker is promoted above all other map symbols and removed from its former cluster.")
                record("lot_outlines_are_thin_translucent_and_readable",outline_ok,json.dumps(outline_style))

                initial_visible=page.locator('#property-map [data-property-marker]').evaluate_all("els=>els.filter(e=>getComputedStyle(e).display!=='none').map(e=>e.dataset.propertyId)")
                size_id=initial_visible[0] if initial_visible else None
                def map_symbol_scale(property_id):
                    marker=page.locator(f'#property-map [data-property-marker][data-property-id="{property_id}"]')
                    transform=marker.locator('[data-marker-symbol]').get_attribute("transform") or ""
                    scale=float(re.search(r"scale\(([^)]+)\)",transform).group(1))
                    width,height,view=marker.evaluate("e=>[e.ownerSVGElement.clientWidth,e.ownerSVGElement.clientHeight,e.ownerSVGElement.parentElement.dataset.view]")
                    unit=min(width/1000,height/700);z=float(view.split(":")[0]);return scale*unit*z
                baseline_scale=map_symbol_scale("map-property-2")
                symbol_diameter=20*baseline_scale
                zoom_button=page.locator('#property-map-canvas').get_by_role("button",name="Zoom in",exact=True)
                beacon_group=primary_marker.locator("[data-selection-beacon]")
                beacon_width_before=beacon_group.evaluate("e=>e.getScreenCTM().a")
                for _ in range(4):zoom_button.click()
                page.wait_for_timeout(250)  # Let the map's documented smooth zoom transition settle.
                beacon_width_after=beacon_group.evaluate("e=>e.getScreenCTM().a")
                beacon_zoom_stable=abs(beacon_width_before-beacon_width_after)<=.25
                record("selected_beacon_keeps_screen_size_across_zoom",beacon_zoom_stable,json.dumps({"before_px":beacon_width_before,"after_px":beacon_width_after,"tolerance_px":.25}))
                for _ in range(7):zoom_button.click()
                zoomed_scale=map_symbol_scale("map-property-2")
                spiderfy_count=page.locator('#property-map-canvas').get_attribute('data-spiderfied-property-count')
                dense_ids=[item["id"] for item in fixtures if item.get("map_location",{}).get("lot_feature_id")==fixtures[0]["map_location"]["lot_feature_id"]]
                spiderfy_visible=all(page.locator(f'#property-map [data-property-marker][data-property-id="{pid}"]').evaluate("e=>getComputedStyle(e).display!=='none' && (e.dataset.spiderfied==='true' || e.dataset.selected==='true')") for pid in dense_ids)
                spiderfy_connectors=page.locator('#property-map [data-property-connector]').count()
                dense_clusters=page.locator('#property-map [data-property-cluster]').evaluate_all("els=>els.map(e=>(e.dataset.propertyIds||'').split(','))")
                no_dense_cluster=not any(set(group).intersection(dense_ids) for group in dense_clusters)
                record("zoomed_dense_same_lot_records_all_individually_selectable",spiderfy_visible and no_dense_cluster and int(spiderfy_count or 0)+sum(page.locator(f'#property-map [data-property-marker][data-property-id="{pid}"]').get_attribute("data-selected")=="true" for pid in dense_ids)>=len(dense_ids) and spiderfy_connectors>=max(0,len(dense_ids)-sum(page.locator(f'#property-map [data-property-marker][data-property-id="{pid}"]').get_attribute("data-selected")=="true" for pid in dense_ids)),
                       json.dumps({"expected_dense_records":len(dense_ids),"spiderfied_count":spiderfy_count,"connector_count":spiderfy_connectors,"all_individually_visible":spiderfy_visible,"none_remain_clustered":no_dense_cluster}))
                county_anchor=page.locator('#property-map [data-property-marker][data-property-id="map-property-county-parcel"]')
                county_anchor_ok=county_anchor.count()==1 and county_anchor.get_attribute("data-anchor-source")=="rocky_view_county_parcel_point" and county_anchor.get_attribute("data-lot-id")=="county-parcel-17256" and abs(float(county_anchor.get_attribute("data-anchor-lat"))-51.11464050256873)<1e-9 and abs(float(county_anchor.get_attribute("data-anchor-lon") or 0)-(-114.39903584964783))<1e-9
                county_anchor.click();county_detail=page.locator("#property-map-inspector").inner_text()
                county_opened=county_anchor_ok and "225 Alpine Rush View" in county_detail and "Rocky View County parcel 17256" in county_detail and "Lot:UNIT 15 Plan:2011220" in county_detail
                record("county_gis_exact_parcel_marker_opens_property",county_opened,json.dumps({"anchor_verified":county_anchor_ok,"property_detail_opened":"225 Alpine Rush View" in county_detail,"county_source_shown":"Rocky View County parcel 17256" in county_detail,"legal_lot_reference_shown":"Lot:UNIT 15 Plan:2011220" in county_detail}))

                page.set_viewport_size({"width":768,"height":1024})
                page.wait_for_timeout(120)
                tablet_gesture=page.evaluate("""() => {
                  const viewport=document.querySelector('#property-map .lot-map-viewport'),root=document.querySelector('#property-map-canvas');
                  const before=viewport.dataset.view.split(':').map(Number),selectedBefore=root.dataset.selectedLot,r=viewport.getBoundingClientRect(),cx=r.left+r.width/2,cy=r.top+r.height/2;
                  const send=(type,id,x,y)=>viewport.dispatchEvent(new PointerEvent(type,{pointerId:id,pointerType:'touch',isPrimary:id===81,bubbles:true,cancelable:true,clientX:x,clientY:y,button:0}));
                  send('pointerdown',81,cx-32,cy);send('pointerdown',82,cx+32,cy);
                  send('pointermove',81,cx-54,cy-36);send('pointermove',82,cx+54,cy+36);
                  send('pointerup',81,cx-54,cy-36);send('pointerup',82,cx+54,cy+36);
                  const during=viewport.dataset.view.split(':').map(Number),marker=document.querySelector('#property-map [data-property-marker][data-property-id="map-property-1"]');
                  marker?.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
                  return {before,after:during,selectedBefore,selectedAfter:root.dataset.selectedLot,gestureClass:viewport.classList.contains('is-touch-gesturing'),zoomChanged:during[0]>before[0]+.25,rotationChanged:Math.abs(during[3]-before[3])>8};
                }""")
                tablet_gesture_ok=tablet_gesture["zoomChanged"] and tablet_gesture["rotationChanged"] and tablet_gesture["selectedAfter"]==tablet_gesture["selectedBefore"] and not tablet_gesture["gestureClass"]
                record("tablet_two_finger_pinch_rotate_preserves_selection",tablet_gesture_ok,json.dumps(tablet_gesture))
                page.locator('#property-map-canvas').get_by_role("button",name="Reset map",exact=True).click()
                page.set_viewport_size({"width":1280,"height":800})
                page.wait_for_timeout(120)

                for _ in range(24):zoom_button.click()
                max_zoom=float(page.locator('#property-map .lot-map-viewport').get_attribute("data-view").split(":")[0])
                zoom_button.click()
                stable_at_max=float(page.locator('#property-map .lot-map-viewport').get_attribute("data-view").split(":")[0])
                page.wait_for_timeout(500)
                zoom_19_urls=[url for url in basemap_tile_requests if re.search(r"/19/\d+/\d+\.png(?:$|[?#])",url)]
                detail_tile_count=int(page.locator('#property-map-canvas').get_attribute('data-detail-tile-count') or "0")
                detail_19=bool(zoom_19_urls) and any("tile.openstreetmap.org" in url for url in zoom_19_urls) and any("bptilescdn.global.ssl.fastly.net" in url for url in zoom_19_urls) and 0<detail_tile_count<=96
                record("deep_zoom_reaches_stable_maximum",abs(max_zoom-12)<.02 and abs(stable_at_max-12)<.02,json.dumps({"max_zoom":max_zoom,"after_extra_zoom":stable_at_max,"tile_detail_cap":19}))
                record("max_detail_tile_zoom_19_requested",detail_19,json.dumps({"zoom_19_requests":len(zoom_19_urls),"detail_tile_count":detail_tile_count,"max_allowed_tiles_per_source":96,"map_tiles_requested":any("tile.openstreetmap.org" in url for url in zoom_19_urls),"harmony_tiles_requested":any("bptilescdn.global.ssl.fastly.net" in url for url in zoom_19_urls),"detail_status":page.locator('#property-map-canvas').get_attribute('data-detail-tile-status')}))
                page.locator('#property-map-canvas').get_by_role("button",name="Reset map",exact=True).click()
                page.locator('#property-map-canvas').get_by_role("button",name="Rotate clockwise",exact=True).click()
                rotated_scale=map_symbol_scale("map-property-1")
                rotated_boxes=page.locator('#property-map-canvas [data-property-marker],#property-map-canvas [data-property-cluster]').evaluate_all("els=>els.filter(e=>getComputedStyle(e).display!=='none').map(e=>{const b=e.getBoundingClientRect();return {left:b.left,right:b.right,top:b.top,bottom:b.bottom}})")
                rotated_collisions=[1 for i,a in enumerate(rotated_boxes) for b in rotated_boxes[i+1:] if a['left']<b['right'] and a['right']>b['left'] and a['top']<b['bottom'] and a['bottom']>b['top']]
                page.locator('#property-map-canvas').get_by_role("button",name="Reset map",exact=True).click()
                size_ok=16<=symbol_diameter<=24 and abs(baseline_scale-1)<.02 and abs(zoomed_scale-1)<.02 and abs(rotated_scale-1)<.02 and not rotated_collisions
                record("map_symbols_have_readable_bounded_size",size_ok,json.dumps({"screen_space_diameter_px":symbol_diameter,"baseline_css_scale":baseline_scale,"zoomed_css_scale":zoomed_scale,"rotated_css_scale":rotated_scale,"rotated_symbol_collisions":len(rotated_collisions)}))

                def activate_map_property(property_id):
                    for _ in range(8):
                        marker=page.locator(f'#property-map [data-property-marker][data-property-id="{property_id}"]')
                        if marker.count() and marker.evaluate("e=>getComputedStyle(e).display!=='none'"):
                            marker.click();return "marker"
                        groups=page.locator('#property-map [data-property-cluster]');matching=None
                        for index in range(groups.count()):
                            candidate=groups.nth(index)
                            if property_id in (candidate.get_attribute("data-property-ids") or "").split(","):
                                matching=candidate;break
                        if matching is None:break
                        matching.scroll_into_view_if_needed()
                        hit_test = page.evaluate("""cluster => {const r=cluster.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
                          return {inside:hit===cluster||cluster.contains(hit),cluster:{left:r.left,top:r.top,right:r.right,bottom:r.bottom},
                            inspector:(()=>{const b=document.querySelector('#property-map-inspector').getBoundingClientRect();return {left:b.left,top:b.top,right:b.right,bottom:b.bottom}})(),
                            hit:hit?.id||hit?.getAttribute('data-property-cluster')||hit?.tagName};}""", matching.element_handle())
                        record("cluster_marker_hit_test", bool(hit_test.get("inside")),
                               json.dumps(hit_test))
                        page.screenshot(path=str(OUT / "properties-map-cluster-hit-test.png"), full_page=False)
                        matching.click()
                        chooser=page.locator('#property-map-inspector [data-cluster-members]')
                        if chooser.count():
                            chooser.locator(f'[data-property-id="{property_id}"]').click();return "cluster-chooser"
                    return "unavailable"

                visible_boxes=page.locator('#property-map-canvas [data-property-marker],#property-map-canvas [data-property-cluster]').evaluate_all("els=>els.filter(e=>getComputedStyle(e).display!=='none').map(e=>{const b=e.getBoundingClientRect();return {left:b.left,right:b.right,top:b.top,bottom:b.bottom}})")
                collisions=[1 for i,a in enumerate(visible_boxes) for b in visible_boxes[i+1:] if a['left']<b['right'] and a['right']>b['left'] and a['top']<b['bottom'] and a['bottom']>b['top']]
                record("visible_property_symbols_do_not_overlap",not collisions,f"Visible symbols={len(visible_boxes)}; bounding-box collisions={len(collisions)}")

                first = fixtures[0]
                first_marker = page.locator(f'#property-map [data-property-marker][data-property-id="{first["id"]}"]')
                if first_marker.evaluate("e=>getComputedStyle(e).display==='none'"):
                    activate_map_property(first["id"])
                else:first_marker.click()
                inspector = page.locator("#property-map #property-map-inspector")
                inspector.wait_for()
                detail_text = inspector.inner_text()
                marker_detail_ok = first["address_line"] in detail_text and "listed" in detail_text.lower() and "inbox" in detail_text.lower()
                record("marker_selection_and_detail_panel", marker_detail_ok, detail_text)
                detail_link=inspector.get_by_role("link", name="Open property")
                route_ok=detail_link.count()==1 and detail_link.get_attribute("href")==f'/homes/{first["id"]}'
                record("existing_property_detail_route_remains_openable",route_ok,"Selected property links to its existing full detail route")
                if route_ok:
                    detail_context=browser.new_context(viewport={"width":1280,"height":800},device_scale_factor=1)
                    detail_page=detail_context.new_page()
                    detail_page.route("**/api/home-properties**",property_api)
                    detail_page.route("**/homes/map-property-1",property_detail_page_route)
                    detail_page.goto(base+"/login",wait_until="domcontentloaded")
                    detail_page.locator("#display_name").select_option("Shaun")
                    detail_page.locator("#password").fill("uat-long-password")
                    detail_page.locator("button[type=submit]").click()
                    detail_page.goto(base+detail_link.get_attribute("href"),wait_until="domcontentloaded")
                    detail_map=detail_page.locator("#property-location-section .property-detail-map")
                    detail_map.wait_for(state="attached")
                    detail_page.get_by_role("button",name="Collapse map",exact=True).wait_for(state="visible")
                    detail_marker=detail_map.locator(f'[data-property-marker][data-property-id="{first["id"]}"]')
                    detail_marker.wait_for(state="attached")
                    detail_beacon=detail_marker.evaluate("e=>({pressed:e.getAttribute('aria-pressed'),active:getComputedStyle(e.querySelector('[data-selection-beacon]')).display!=='none',pulse:e.querySelector('[data-selection-pulse]')?getComputedStyle(e.querySelector('[data-selection-pulse]')).animationName:'none',dotCount:e.querySelectorAll('[data-selection-beacon-dot]').length,selectedPinFill:e.querySelector('[data-pin-shape]')?.getAttribute('fill')})")
                    detail_beacon_ok=detail_beacon["pressed"]=="true" and detail_beacon["active"] and detail_beacon["pulse"]=="munzil-property-beacon" and detail_beacon["dotCount"]==0 and detail_beacon["selectedPinFill"]=="#d92d20"
                    detail_controls=detail_page.locator(".property-detail-map-tools")
                    detail_controls_count=detail_controls.count()
                    detail_photo_count=detail_map.locator(".property-map-inspector-photo").count()
                    detail_scroll=detail_map.locator(".lot-map-detail").evaluate("e=>({scroll:e.scrollHeight,client:e.clientHeight,overflow:getComputedStyle(e).overflowY})")
                    compact_detail_ok=detail_controls_count==1 and detail_controls.locator(".property-detail-map-filters").count()==1 and detail_controls.locator(".property-detail-map-navigation button").count()==5 and detail_photo_count==0 and detail_scroll["overflow"]!="auto" and detail_scroll["overflow"]!="scroll"
                    detail_map.scroll_into_view_if_needed()
                    detail_page.wait_for_timeout(250)
                    detail_page.screenshot(path=str(OUT/"property-detail-map-selected-beacon.png"),full_page=False)
                    detail_page.set_viewport_size({"width":390,"height":844})
                    detail_page.wait_for_timeout(200)
                    mobile_detail_width=detail_page.evaluate("({viewport:innerWidth,page:document.documentElement.scrollWidth,root:document.querySelector('.property-detail-map').scrollWidth,controls:document.querySelector('.property-detail-map-tools').scrollWidth})")
                    mobile_detail_ok=mobile_detail_width["page"]<=390 and mobile_detail_width["root"]<=390 and mobile_detail_width["controls"]<=390
                    detail_map.scroll_into_view_if_needed()
                    detail_page.screenshot(path=str(OUT/"property-detail-map-mobile-390.png"),full_page=False)
                    detail_context.close()
                else:
                    detail_beacon={"route":"not openable"};detail_beacon_ok=False;compact_detail_ok=False;mobile_detail_ok=False;mobile_detail_width={"route":"not openable"};detail_controls_count=0;detail_photo_count=None;detail_scroll=None
                record("property_detail_map_shows_selected_property_beacon",detail_beacon_ok,json.dumps(detail_beacon))
                record("property_detail_map_is_compact_without_repeated_photo_or_nested_scroll",compact_detail_ok,json.dumps({"controls":detail_controls_count,"photo_count":detail_photo_count,"detail_panel":detail_scroll}))
                record("property_detail_map_mobile_layout_fits_390px",mobile_detail_ok,json.dumps(mobile_detail_width))
                page.goto(base+"/homes-for-sale",wait_until="domcontentloaded")

                second = fixtures[1]
                page.locator("#properties-cards-view").click()
                page.locator(".property-map-records").evaluate("e => e.open = true")
                list_rows = page.locator("[data-property-list-item]")
                row_ids = page.locator("#property-map-selection-list [data-property-list-item]").evaluate_all("els => els.map(e => e.dataset.propertyId)")
                unlocated_ids=page.locator("#unlocated-properties [data-property-id]").evaluate_all("els => els.map(e => e.dataset.propertyId)")
                all_map_ids=row_ids+unlocated_ids
                list_all_ok = len(all_map_ids) == len(fixtures) and len(set(all_map_ids))==len(fixtures)
                record("list_view_preserves_all_properties", list_all_ok, f"Represented {len(all_map_ids)} unique located and unlocated properties for {len(fixtures)} records")
                page.locator("#properties-map-view").click()
                page.locator(f'#property-map-selection-list [data-property-list-item][data-property-id="{second["id"]}"]').click()
                synced_marker = page.locator(f'#property-map [data-property-marker][data-property-id="{second["id"]}"]')
                list_sync_ok = synced_marker.get_attribute("aria-pressed") == "true" or synced_marker.get_attribute("data-selected") == "true"
                record("list_selection_and_marker_sync", list_sync_ok, "List selection highlights the corresponding map marker")

                status_filter = page.locator("#property-market-status-filter")
                stage_filter = page.locator("#property-review-stage-filter")
                status_filter.select_option("sold")
                stage_filter.select_option("due_diligence")
                filtered_ids = page.locator("#property-map-selection-list [data-property-list-item]:not([hidden])").evaluate_all("els => els.map(e => e.dataset.propertyId)")
                filters_ok = filtered_ids == ["map-property-3"]
                record("market_status_and_review_stage_filters", filters_ok, f"Expected only sold property 3, got {filtered_ids}")
                page.locator("#properties-cards-view").click()
                page.locator("#property-card-result-count").filter(has_text="1 of").wait_for(timeout=10000)
                filtered_list_ids=page.locator("#home-property-list [data-property-list-item]:not([hidden])").evaluate_all("els => els.map(e => e.dataset.propertyId)")
                record("filters_follow_cards_map_switch",filtered_list_ids==["map-property-3"],f"Same active filters show {filtered_list_ids} in Cards mode")
                page.locator("#properties-map-view").click()
                status_filter.select_option("")
                stage_filter.select_option("")
                page.locator("#properties-map-view").click()
                page.locator("#property-map").scroll_into_view_if_needed()
                map_box=page.locator("#property-map").bounding_box()
                map_visible_area=bool(map_box and map_box["width"]>500 and map_box["height"]>400)
                record("map_canvas_visible_at_desktop",map_visible_area,json.dumps(map_box))
                unlocated=page.locator('#unlocated-properties [data-property-id="map-property-unlocated"]')
                unlocated.click()
                page.locator("#property-map-inspector").get_by_role("button",name="Locate this property on the Harmony map").click()
                page.locator("#property-map [data-lot-id]").last.dispatch_event("click")
                confirm_button=page.locator("#property-map-inspector").get_by_role("button",name="Use this parcel")
                confirm_button.click()
                confirmed_marker=page.locator('#property-map [data-property-marker][data-property-id="map-property-unlocated"]')
                confirmed_marker.wait_for(state="attached",timeout=5000)
                confirmed=async_fixture["map-property-unlocated"]["map_location"]
                record("manual_parcel_confirmation_persists",confirmed.get("state")=="confirmed" and confirmed.get("precision")=="parcel" and confirmed.get("lot_feature_id") is not None and page.locator("#unlocated-properties [data-property-id]").count()==0,"Household-confirmed parcel is saved as parcel precision and moves from unlocated queue onto the map")

                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(base + "/homes-for-sale", wait_until="domcontentloaded")
                page.locator("#properties-map-workspace").wait_for()
                mobile_cards=page.locator("#properties-cards-view").get_attribute("aria-pressed")=="true" and page.locator("#home-property-list .property-card").count()==len(fixtures)
                mobile_columns=page.evaluate("getComputedStyle(document.querySelector('#home-property-list')).gridTemplateColumns.split(' ').length")
                mobile_compact_photo=page.locator("#home-property-list .property-card").first.locator(".property-card-photo").bounding_box()
                mobile_compact_body=page.locator("#home-property-list .property-card").first.locator(".property-card-body").bounding_box()
                mobile_row=bool(mobile_compact_photo and mobile_compact_body and mobile_compact_body["x"]>=mobile_compact_photo["x"]+mobile_compact_photo["width"]-1)
                record("mobile_compact_card_row_layout",mobile_row,json.dumps({"photo":mobile_compact_photo,"details":mobile_compact_body}))
                record("mobile_cards_grid_and_modal",mobile_cards and mobile_columns==1 and mobile_row,json.dumps({"cards":page.locator('#home-property-list .property-card').count(),"grid_columns":mobile_columns,"photo":mobile_compact_photo,"body":mobile_compact_body}))
                page.evaluate("window.scrollTo(0,0)");page.screenshot(path=str(OUT / "properties-cards-mobile-390.png"),full_page=False)
                page.locator('[data-property-card-size="comfortable"]').click()
                comfortable_photo=page.locator("#home-property-list .property-card").first.locator(".property-card-photo").bounding_box()
                comfortable_body=page.locator("#home-property-list .property-card").first.locator(".property-card-body").bounding_box()
                comfortable_mobile=bool(comfortable_photo and comfortable_body and comfortable_body["y"]>=comfortable_photo["y"]+comfortable_photo["height"]-1 and page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
                record("mobile_comfortable_cards_stack_photo_and_details",comfortable_mobile,json.dumps({"photo":comfortable_photo,"details":comfortable_body}))
                page.screenshot(path=str(OUT / "properties-cards-comfortable-mobile-390.png"),full_page=False)
                page.locator('[data-property-card-size="compact"]').click()
                mobile_opener=page.locator("#home-property-list .property-card-open").first
                mobile_opener.click();mobile_modal=page.locator("#home-property-modal");mobile_modal.wait_for(state="visible",timeout=10000)
                mobile_dialog_box=mobile_modal.bounding_box()
                mobile_modal_full=bool(mobile_dialog_box and mobile_dialog_box["width"]>=390-2 and mobile_dialog_box["height"]>=844-2)
                page.locator("#home-property-modal-content .property-detail-heading h1").wait_for(state="visible",timeout=15000)
                mobile_photo=page.locator("#home-property-modal-content .property-photo-column").bounding_box()
                mobile_summary=page.locator("#home-property-modal-content .property-value-card").bounding_box()
                mobile_detail_scroll=page.locator("#home-property-modal-content").evaluate("e=>({scroll:e.scrollWidth,client:e.clientWidth})")
                mobile_modal_layout=bool(mobile_photo and mobile_summary and mobile_summary["y"]>=mobile_photo["y"]+mobile_photo["height"]-1 and mobile_detail_scroll["scroll"]<=mobile_detail_scroll["client"]+1)
                record("mobile_modal_stacks_property_media_and_summary",mobile_modal_layout,json.dumps({"photo":mobile_photo,"summary":mobile_summary,"scroll":mobile_detail_scroll}))
                page.screenshot(path=str(OUT / "properties-modal-mobile-390.png"),full_page=False)
                page.keyboard.press("Escape")
                page.locator("#home-property-modal").wait_for(state="hidden",timeout=5000)
                mobile_focus_restored=mobile_opener.evaluate("e=>document.activeElement===e")
                record("mobile_modal_escape_and_focus",mobile_modal_full and mobile_focus_restored,json.dumps({"box":mobile_dialog_box,"focus_restored":mobile_focus_restored}))
                page.locator("#properties-map-view").click()
                page.locator("#property-map [data-property-cluster]:visible,#property-map [data-property-marker]:visible").first.wait_for(timeout=20000)
                default_sheet_collapsed=not page.locator("#property-map-inspector").evaluate("e=>e.classList.contains('is-expanded')")
                record("mobile_default_inspector_collapsed",default_sheet_collapsed,"Selected property is available but the initial map sheet does not cover markers.")
                page.locator("#property-map").scroll_into_view_if_needed()
                # Keep the sticky List/Map switch above the map toolbar in
                # the captured mobile viewport instead of scrolling controls
                # beneath it.
                page.evaluate("window.scrollBy(0,-80)")
                switch_box=page.locator("#properties-map-workspace").bounding_box();tools_box=page.locator("#property-map-canvas .lot-map-tools").bounding_box()
                switch_tools_clear=bool(switch_box and tools_box and tools_box["y"]>=switch_box["y"]+switch_box["height"]-1)
                record("mobile_view_switch_does_not_cover_map_controls",switch_tools_clear,json.dumps({"switch":switch_box,"map_tools":tools_box}))
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(150)
                page.screenshot(path=str(OUT / "properties-map-mobile-390.png"), full_page=False)
                page.locator("#property-map .lot-map-viewport").screenshot(path=str(OUT / "properties-map-canvas-mobile-390.png"))
                mobile_symbol_scale=map_symbol_scale("map-property-1")
                mobile_selected=page.locator('#property-map [data-property-marker][data-property-id="map-property-1"]').get_attribute("aria-pressed")=="true"
                expected_mobile_scale=1.5 if mobile_selected else 1.0
                record("map_symbols_remain_readable_after_mobile_resize",abs(mobile_symbol_scale-expected_mobile_scale)<.02,f"390px screen-space symbol scale={mobile_symbol_scale:.3f}; expected {expected_mobile_scale:.2f} including the 50% selected state")

                mobile_lot_touch=page.evaluate("""lotId => {
                  const root=document.querySelector('#property-map-canvas'),viewport=document.querySelector('#property-map .lot-map-viewport'),lot=document.querySelector(`#property-map path[data-lot-id="${CSS.escape(lotId)}"]`),r=lot.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,previous=root.dataset.selectedLot;
                  const send=(target,type,id,px,py)=>target.dispatchEvent(new PointerEvent(type,{pointerId:id,pointerType:'touch',isPrimary:true,bubbles:true,cancelable:true,clientX:px,clientY:py,button:0}));
                  send(lot,'pointerdown',91,x,y);send(lot,'pointerup',91,x,y);lot.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
                  const selected=root.dataset.selectedLot,detail=document.querySelector('#property-map-inspector').innerText;
                  return {selected,lotId,selectedLot:selected===String(lotId),detailContainsLot:detail.includes(lot.getAttribute('data-lot-id')),previous};
                }""",fixtures[0]["lot_feature_id"])
                record("mobile_touch_tap_selects_lot",mobile_lot_touch["selectedLot"],json.dumps(mobile_lot_touch))

                touch_drag=page.evaluate("""lotId => {
                  const root=document.querySelector('#property-map-canvas'),viewport=document.querySelector('#property-map .lot-map-viewport'),lot=document.querySelector(`#property-map path[data-lot-id="${CSS.escape(lotId)}"]`),r=lot.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,selectedBefore=root.dataset.selectedLot,viewBefore=viewport.dataset.view;
                  const send=(type,id,px,py)=>lot.dispatchEvent(new PointerEvent(type,{pointerId:id,pointerType:'touch',isPrimary:true,bubbles:true,cancelable:true,clientX:px,clientY:py,button:0}));
                  send('pointerdown',92,x,y);send('pointermove',92,x+22,y+15);send('pointerup',92,x+22,y+15);lot.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
                  return {selectedBefore,selectedAfter:root.dataset.selectedLot,viewBefore,viewAfter:viewport.dataset.view,dragged:viewport.dataset.view!==viewBefore};
                }""",fixtures[1]["lot_feature_id"])
                record("mobile_touch_drag_does_not_select_lot",touch_drag["dragged"] and touch_drag["selectedBefore"]==touch_drag["selectedAfter"],json.dumps(touch_drag))

                page.evaluate("""() => {const marker=document.querySelector('#property-map [data-property-marker][data-property-id="map-property-county-parcel"]');if(marker)marker.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}))}""")
                mobile_property_touch=page.evaluate("""() => {
                  const root=document.querySelector('#property-map-canvas'),marker=document.querySelector('#property-map [data-property-marker][data-property-id="map-property-county-parcel"]'),r=marker.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
                  const send=(type,id)=>marker.dispatchEvent(new PointerEvent(type,{pointerId:id,pointerType:'touch',isPrimary:true,bubbles:true,cancelable:true,clientX:x,clientY:y,button:0}));send('pointerdown',93);send('pointerup',93);marker.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
                  return {propertyPressed:marker.getAttribute('aria-pressed')==='true',selectedLot:root.dataset.selectedLot,detail:document.querySelector('#property-map-inspector').innerText.slice(0,180)};
                }""")
                record("mobile_touch_tap_selects_property",mobile_property_touch["propertyPressed"] and "225 Alpine Rush View" in mobile_property_touch["detail"],json.dumps(mobile_property_touch))

                hit_target_sizes=page.locator('#property-map [data-property-marker][data-property-id]:visible [data-marker-hit-target]').evaluate_all("els=>els.map(e=>{const r=e.getBoundingClientRect();return {width:r.width,height:r.height}})")
                hit_targets_ok=bool(hit_target_sizes) and all(abs(size["width"]-44)<1.5 and abs(size["height"]-44)<1.5 for size in hit_target_sizes)
                record("map_property_touch_targets_at_least_44px",hit_targets_ok,json.dumps({"count":len(hit_target_sizes),"sizes":hit_target_sizes[:5],"minimum":44}))

                mobile_context=page.locator("#property-map-canvas .lot-context-filters");mobile_context.locator("summary").evaluate("e=>e.parentElement.open=true");mobile_context.scroll_into_view_if_needed()
                context_geometry=mobile_context.evaluate("e=>{const r=e.getBoundingClientRect(),labels=[...e.querySelectorAll('.lot-context-filter-grid label')].map(x=>{const b=x.getBoundingClientRect();return {left:b.left,right:b.right,top:b.top,bottom:b.bottom,width:b.width}}),controls=[...e.querySelectorAll('[data-context-filter]')].map(x=>x.getAttribute('aria-label'));return {left:r.left,right:r.right,width:r.width,labels,controls,columns:getComputedStyle(e.querySelector('.lot-context-filter-grid')).gridTemplateColumns}}")
                page.screenshot(path=str(OUT / "properties-map-outdoor-filter-mobile-390.png"),full_page=False)
                mobile_labels=context_geometry["labels"]
                label_rows=1+sum(1 for previous,current in zip(sorted(item["top"] for item in mobile_labels),sorted(item["top"] for item in mobile_labels)[1:]) if current-previous>30)
                mobile_context_ok=len(mobile_labels)==5 and len(set(round(item["left"]) for item in mobile_labels))==2 and label_rows==3 and context_geometry["right"]<=390 and all(item["left"]>=0 and item["right"]<=390 and item["width"]>=100 for item in mobile_labels) and len(context_geometry["controls"])==5
                record("mobile_outdoor_context_controls_fit_and_are_keyboard_accessible",mobile_context_ok,json.dumps(context_geometry))
                generated_tag_journey("mobile")
                activate_map_property(first["id"])
                mobile_sheet = page.locator("#property-map #property-map-mobile-sheet")
                sheet_ok = mobile_sheet.is_visible() and page.locator("#properties-cards-view").is_visible()
                record("mobile_bottom_sheet_and_list_return", sheet_ok, json.dumps({
                    "sheet_visible": mobile_sheet.is_visible(),
                    "cards_switch_visible": page.locator("#properties-cards-view").is_visible(),
                    "sheet_class": mobile_sheet.get_attribute("class") if mobile_sheet.count() else None,
                }))
                dimensions = page.evaluate("({viewport:innerWidth, page:document.documentElement.scrollWidth, body:document.body.scrollWidth})")
                no_overflow = dimensions["page"] <= dimensions["viewport"] and dimensions["body"] <= dimensions["viewport"]
                record("mobile_layout_has_no_horizontal_overflow", no_overflow, json.dumps(dimensions))
                page.set_viewport_size({"width":195,"height":422})
                zoom_dimensions=page.evaluate("""() => ({viewport:innerWidth,page:document.documentElement.scrollWidth,body:document.body.scrollWidth,
                  offenders:[...document.querySelectorAll('body *')].filter(e=>{const r=e.getBoundingClientRect();return r.width>0&&(r.right>innerWidth+1||r.left < -1)})
                    .slice(0,12).map(e=>{const r=e.getBoundingClientRect();return {node:e.tagName,id:e.id,classes:String(e.className?.baseVal||e.className||'').slice(0,80),left:r.left,right:r.right,width:r.width}})})""")
                zoom_ok=zoom_dimensions["page"]<=zoom_dimensions["viewport"] and zoom_dimensions["body"]<=zoom_dimensions["viewport"]
                record("200_percent_zoom_no_horizontal_overflow",zoom_ok,json.dumps(zoom_dimensions))
                page.set_viewport_size({"width":390,"height":844})

                page.emulate_media(reduced_motion="reduce")
                marker=page.locator(f'#property-map [data-property-marker][data-property-id="{second["id"]}"]')
                if marker.count() and marker.evaluate("e=>getComputedStyle(e).display!=='none'"):
                    marker.focus();focus_visible=page.evaluate("el=>parseFloat(el.querySelector('[data-pin-shape]').getAttribute('stroke-width'))>=2.8",marker.element_handle());page.keyboard.press("Enter")
                else:
                    focus_visible=False
                    for _ in range(7):
                        clusters=page.locator('#property-map [data-property-cluster]');target=None
                        for index in range(clusters.count()):
                            candidate=clusters.nth(index)
                            if second["id"] in (candidate.get_attribute("data-property-ids") or "").split(","):
                                target=candidate;break
                        if target is None:break
                        target.focus();focus_visible=page.evaluate("el=>parseFloat(el.querySelector('circle:not([data-cluster-hit-target])').getAttribute('stroke-width'))>=4",target.element_handle())
                        page.keyboard.press("Enter")
                        member=page.locator(f'#property-map-inspector [data-cluster-members] [data-property-id="{second["id"]}"]')
                        if member.count():member.focus();page.keyboard.press("Enter");break
                keyboard_detail=page.locator("#property-map #property-map-inspector").inner_text()
                keyboard_ok = focus_visible and second["address_line"] in keyboard_detail
                record("keyboard_selection_and_visible_focus", keyboard_ok, f"focus visible={focus_visible}; target={second['id']}; inspector={keyboard_detail[:500]}")
                reduced_motion = page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
                reduced_beacon=page.locator(f'#property-map [data-property-marker][data-property-id="{second["id"]}"]')
                reduced_motion_beacon_ok=(reduced_motion and reduced_beacon.count()==1 and
                    reduced_beacon.evaluate("e=>{const pulse=e.querySelector('[data-selection-pulse]');return e.getAttribute('aria-pressed')==='true'&&e.querySelector('[data-pin-shape]').getAttribute('fill')==='#d92d20'&&e.querySelectorAll('[data-selection-pulse]').length===1&&getComputedStyle(pulse).animationName==='none'&&Number(getComputedStyle(pulse).opacity)>=.4&&e.querySelectorAll('[data-selection-beacon-dot]').length===0}"))
                record("reduced_motion_keeps_static_selected_beacon",reduced_motion_beacon_ok,
                       f"Reduced motion active={reduced_motion}; the selected red pin remains visible without a center dot and pulses are disabled.")
                page.locator("#properties-cards-view").click()
                list_after_tiles = (page.locator("#property-map-selection-list [data-property-list-item]").count()
                                    + page.locator("#unlocated-properties [data-property-id]").count()) == len(fixtures)
                base_unavailable=page.locator("#property-map-canvas").get_attribute("data-basemap-status")=="unavailable"
                record("reduced_motion_and_failed_tiles_recover", reduced_motion and list_after_tiles and base_unavailable,
                       f"Reduced-motion preference active={reduced_motion}; list coverage complete={list_after_tiles}; basemap unavailable state={base_unavailable}")
                browser.close()
        except Exception as exc:
            errors.append(f"UAT execution error: {type(exc).__name__}: {exc}")
            try:
                debug = page.evaluate("""() => {
                  const rect = selector => { const e=document.querySelector(selector); if(!e)return null;
                    const r=e.getBoundingClientRect();return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height}; };
                  const cluster=document.querySelector('#property-map [data-property-cluster]');
                  const r=cluster?.getBoundingClientRect();
                  return {viewport:{width:innerWidth,height:innerHeight,scrollY},map:rect('#property-map .lot-map-layout'),
                    canvas:rect('#property-map .lot-map-viewport'),inspector:rect('#property-map-inspector'),
                    cluster:r&&{left:r.left,top:r.top,right:r.right,bottom:r.bottom},
                    elementAtCluster:r&&document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.outerHTML?.slice(0,250)};
                }""")
                errors.append("Failure layout evidence: " + json.dumps(debug, ensure_ascii=False))
                page.screenshot(path=str(OUT / "properties-map-failure.png"), full_page=False)
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
            server_log.close()
            try:
                log_text = server_log_path.read_text(encoding="utf-8", errors="replace")
                if log_text and errors:
                    errors.append("Local server log tail: " + log_text[-3000:])
            except OSError:
                pass

    passed = {item["id"] for item in cases if item["passed"]}
    required = {
        "generated_evidence_desktop", "generated_evidence_mobile",
        "workspace_initial_state", "map_canvas_visible_at_desktop", "located_and_unlocated_coverage", "one_marker_per_property_identity", "property_marker_uses_official_point_inside_numbered_lot", "county_gis_exact_parcel_marker_opens_property", "dense_properties_cluster_without_overlap", "zoomed_dense_same_lot_records_all_individually_selectable", "lot_property_type_and_market_status_have_separate_encodings", "google_style_pin_status_color_and_selected_scale", "selected_property_has_visible_red_radiating_beacon", "selected_beacon_keeps_screen_size_across_zoom", "reduced_motion_keeps_static_selected_beacon", "property_detail_map_shows_selected_property_beacon", "property_detail_map_is_compact_without_repeated_photo_or_nested_scroll", "property_detail_map_mobile_layout_fits_390px", "selected_property_pin_renders_above_all_map_symbols", "lot_outlines_are_thin_translucent_and_readable", "deep_zoom_reaches_stable_maximum", "max_detail_tile_zoom_19_requested", "map_symbols_have_readable_bounded_size", "map_symbols_remain_readable_after_mobile_resize", "mobile_view_switch_does_not_cover_map_controls", "visible_property_symbols_do_not_overlap", "manual_parcel_confirmation_persists",
        "properties_cards_default", "property_cards_grid_layout", "compact_card_density_and_key_facts", "comfortable_card_density_four_columns", "card_density_preference_persists", "mobile_compact_card_row_layout", "mobile_comfortable_cards_stack_photo_and_details", "card_opens_fullscreen_modal", "property_outdoor_setting_collapsed_by_default", "modal_close_restores_focus", "property_table_view_sorting", "mobile_cards_grid_and_modal", "mobile_modal_escape_and_focus",
        "linked_property_surfaces_its_lot_context",
        "marker_selection_and_detail_panel", "list_selection_and_marker_sync", "market_status_and_review_stage_filters", "filters_follow_cards_map_switch",
        "list_view_preserves_all_properties", "mobile_bottom_sheet_and_list_return", "mobile_layout_has_no_horizontal_overflow", "200_percent_zoom_no_horizontal_overflow",
        "tablet_two_finger_pinch_rotate_preserves_selection", "mobile_touch_tap_selects_lot", "mobile_touch_drag_does_not_select_lot", "mobile_touch_tap_selects_property", "map_property_touch_targets_at_least_44px",
        "mobile_outdoor_context_controls_fit_and_are_keyboard_accessible", "desktop_outdoor_context_controls_have_readable_width",
        "keyboard_selection_and_visible_focus", "reduced_motion_and_failed_tiles_recover", "existing_property_detail_route_remains_openable",
    }
    screenshot_paths = {
        "desktop_cards": OUT / "properties-cards-desktop.png",
        "desktop_cards_comfortable": OUT / "properties-cards-comfortable-desktop.png",
        "desktop_table": OUT / "properties-table-desktop.png",
        "desktop_modal": OUT / "properties-modal-desktop.png",
        "desktop_map": OUT / "properties-map-desktop.png",
        "desktop_map_outdoor_filter": OUT / "properties-map-outdoor-filter-desktop.png",
        "mobile_cards": OUT / "properties-cards-mobile-390.png",
        "mobile_cards_comfortable": OUT / "properties-cards-comfortable-mobile-390.png",
        "mobile_modal": OUT / "properties-modal-mobile-390.png",
        "mobile_map": OUT / "properties-map-mobile-390.png",
        "mobile_map_outdoor_filter": OUT / "properties-map-outdoor-filter-mobile-390.png",
        "property_detail_map_desktop": OUT / "property-detail-map-selected-beacon.png",
        "property_detail_map_mobile": OUT / "property-detail-map-mobile-390.png",
    }
    screenshots = {}
    for key, path in screenshot_paths.items():
        if path.is_file():
            content = path.read_bytes()
            screenshots[key] = {"path": path.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(content).hexdigest()}
    report = {
        "plan_id": load_json(PLAN_PATH)["plan_id"],
        "plan_sha256": plan_fingerprint(),
        "source_fingerprint": source_hash,
        "reviewed_commit": current_commit(),
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "viewports": [{"width": 1280, "height": 800}, {"width": 390, "height": 844}],
        "passed": all(case["passed"] for case in cases) and not errors and not console_errors and not failed_requests and required.issubset(passed),
        "passed_scenarios": sorted(passed),
        "missing_scenarios": sorted(required - passed),
        "scenarios": cases,
        "coverage": metrics,
        "screenshots": screenshots,
        "console_errors": console_errors,
        "failed_requests": failed_requests,
        "errors": errors,
        "note": "This is scripted browser UAT against deterministic local fixtures; it is not represented as human sign-off or live-source validation.",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "report": str(REPORT.relative_to(ROOT)),
                      "passed_scenarios": report["passed_scenarios"], "missing_scenarios": report["missing_scenarios"],
                      "coverage": metrics, "errors": errors, "console_errors": console_errors,
                      "failed_requests": failed_requests}, indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
