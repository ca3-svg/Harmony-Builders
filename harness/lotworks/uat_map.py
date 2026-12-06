"""Probe the real local app and retain evidence for each required map journey."""
import hashlib
import argparse
import json
import os
import shutil
import struct
from pathlib import Path
import tempfile
from threading import Thread
import zlib

from playwright.sync_api import sync_playwright, Error as BrowserError
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[2]


def exercise(page, base, out, width, features, stub_tiles=True):
    # Select a fixture with values for every filter so the journey exercises
    # real options rather than null/blank LotWorks fields.
    sample = next(f for f in features if all(f["properties"].get(k) not in (None, "")
                                              for k in ("status", "phase", "lottype")))
    address, lot_id = sample["properties"]["address"], str(sample["id"])
    checks = {}
    errors = []
    tile_requests = []
    tile_urls = []
    tile_responses = []
    def is_map_tile(url):
        return (url.startswith("https://tile.openstreetmap.org/")
                or url.startswith("https://bptilescdn.global.ssl.fastly.net/phasemaps/qualicocgy_cgy/"))
    if stub_tiles:
        def tile_fixture(route):
            tile_requests.append(route.request.headers)
            tile_urls.append(route.request.url)
            def chunk(kind, content):
                return struct.pack(">I",len(content))+kind+content+struct.pack(">I",zlib.crc32(kind+content)&0xffffffff)
            png=(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))
                 +chunk(b"IDAT",zlib.compress(b"\x00\xe8\xef\xe8"))+chunk(b"IEND",b""))
            route.fulfill(status=200,content_type="image/png",body=png)
        page.route("https://tile.openstreetmap.org/**",tile_fixture)
        page.route("https://bptilescdn.global.ssl.fastly.net/phasemaps/qualicocgy_cgy/**",tile_fixture)
    else:
        page.on("request",lambda request: tile_requests.append(request.headers)
                if is_map_tile(request.url) else None)
        page.on("request",lambda request: tile_urls.append(request.url)
                if is_map_tile(request.url) else None)
    page.on("response",lambda response: tile_responses.append(response.status)
            if is_map_tile(response.url) else None)
    page.on("response", lambda r: errors.append(f"HTTP {r.status} {r.url}") if r.url.startswith(base) and r.status >= 400 else None)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base + "/login")
    page.locator("#display_name").select_option("Shaun")
    page.locator("#password").fill("local-map-uat")
    page.locator("button[type=submit]").click()
    page.wait_for_url(base + "/")
    page.goto(base + "/lots")
    page.locator("#lot-content a").first.wait_for()
    component = page.locator("[data-lot-map]:visible")
    checks["in_app_map_visible"] = component.count() == 1
    page.wait_for_selector("[data-lot-map][data-map-loaded='true']")
    image = out / f"lots-{width}.png"
    page.screenshot(path=str(image))
    def center_delta(target_id):
        return page.evaluate("""id => {
            const map=[...document.querySelectorAll('[data-map-viewport]')].find(e=>e.getClientRects().length),lot=map.querySelector(`[data-lot-id="${CSS.escape(id)}"]`);
            const a=map.getBoundingClientRect(),b=lot.getBoundingClientRect();
            return {x:(b.left+b.width/2)-(a.left+a.width/2),y:(b.top+b.height/2)-(a.top+a.height/2)};
        }""",target_id)
    property_id = page.evaluate("""async address => {
        const existing = await fetch('/api/home-properties');
        const found = (await existing.json()).properties || [];
        const match = found.find(p => p.address_line === address);
        if (match) return match.id;
        const r = await fetch('/api/home-properties', {method:'POST',
          headers:{'Content-Type':'application/json','X-CSRF-Token':document.querySelector('meta[name=csrf]').content},
          body:JSON.stringify({address_line:address,city:'Harmony',region:'AB'})});
        if (!r.ok) throw Error('Fixture creation failed: '+r.status);
        return (await r.json()).property.id;
    }""", address)
    # The property fixture is created after the map first loads. Refresh the
    # in-page property cache to model the app's normal newly-saved state.
    page.evaluate("""async () => {
        const r = await fetch('/api/home-properties');
        window.__munzilProperties = r.ok ? (await r.json()).properties || [] : [];
    }""")
    if checks["in_app_map_visible"]:
        viewport = component.locator("[data-map-viewport]")
        def position():
            return viewport.get_attribute("data-view")
        original = position()
        component.get_by_role("button", name="Rotate clockwise", exact=True).click()
        checks["rotate_clockwise"] = position().endswith(":15")
        checks["orientation_status"] = "15° clockwise" in component.locator("[data-map-orientation]").inner_text()
        component.get_by_role("button", name="Rotate counter-clockwise", exact=True).click()
        checks["rotate_counter_clockwise"] = position().endswith(":0")
        component.get_by_role("button", name="Zoom in", exact=True).click()
        checks["zoom_in"] = bool(original and position() != original)
        zoomed = position()
        viewport.focus()
        page.keyboard.press("ArrowRight")
        checks["keyboard_pan"] = position() != zoomed
        viewport.focus()
        page.keyboard.press("]")
        checks["keyboard_rotate"] = position().endswith(":15")
        page.keyboard.press("[")
        component.get_by_role("button", name="Reset map", exact=True).click()
        checks["reset"] = position() == original
        search = component.get_by_role("searchbox")
        search.fill(address)
        search.press("Enter")
        page.wait_for_timeout(360)  # allow the map transform transition to settle
        checks["address_selects_expected_lot"] = component.get_attribute("data-selected-lot") == lot_id
        selected_path = component.locator(f'[data-lot-id="{lot_id}"]')
        checks["selected_lot_drawn_above_neighbors"] = selected_path.evaluate("path=>path.parentElement===path.ownerSVGElement.lastElementChild")
        checks["selected_lot_uses_visible_highlight"] = selected_path.evaluate("path=>getComputedStyle(path).stroke==='rgb(189, 138, 23)' && getComputedStyle(path).strokeWidth==='3.5px'")
        checks["selection_centers_and_zooms"] = float(viewport.get_attribute("data-view").split(":")[0]) >= 3
        checks["selection_center_delta"] = center_delta(lot_id)
        checks["selection_is_centered"] = (abs(checks["selection_center_delta"]["x"])<45
                                             and abs(checks["selection_center_delta"]["y"])<45)
        paths = component.locator("[data-lot-id]")
        checks["community_roster"] = set(paths.evaluate_all("els=>els.map(e=>e.dataset.lotId)")) == {str(f["id"]) for f in features}
        detail = component.locator("[data-lot-details]")
        checks["selected_detail"] = address in detail.inner_text()
        selected_zoom = float(viewport.get_attribute("data-view").split(":")[0])
        component.get_by_role("button", name="Rotate clockwise", exact=True).click()
        page.wait_for_timeout(360)
        checks["rotation_preserves_zoom"] = float(viewport.get_attribute("data-view").split(":")[0]) == selected_zoom
        rotated_delta = center_delta(lot_id)
        checks["rotation_keeps_selected_lot_centered"] = abs(rotated_delta["x"]) < 45 and abs(rotated_delta["y"]) < 45
        component.get_by_role("button", name="Rotate counter-clockwise", exact=True).click()
        page.wait_for_timeout(360)
        alternate = next(f for f in features if str(f["id"]) != lot_id and f["properties"].get("address"))
        search.fill(str(alternate["id"]))
        search.press("Enter")
        page.wait_for_timeout(360)
        checks["changing_lot_preserves_zoom"] = (component.get_attribute("data-selected-lot") == str(alternate["id"])
                                                   and float(viewport.get_attribute("data-view").split(":")[0]) == selected_zoom)
        checks["new_selection_drawn_above_neighbors"] = component.locator(f'[data-lot-id="{alternate["id"]}"]').evaluate("path=>path.parentElement===path.ownerSVGElement.lastElementChild")
        alternate_delta = center_delta(str(alternate["id"]))
        checks["changed_lot_recenters_smoothly"] = abs(alternate_delta["x"]) < 45 and abs(alternate_delta["y"]) < 45
        search.fill(address)
        search.press("Enter")
        page.wait_for_timeout(360)
        path = component.locator(f'[data-lot-id="{lot_id}"]')
        search.fill("")
        path.click(force=True)
        page.wait_for_timeout(360)
        viewport.scroll_into_view_if_needed()
        page.screenshot(path=str(out/f"lots-{width}-selected.png"))
        search.fill(lot_id)
        search.press("Enter")
        checks["click_and_keyboard_selection"] = component.get_attribute("data-selected-lot") == lot_id
        component.get_by_role("button", name="Zoom out", exact=True).click()
        position_before_drag = position()
        point = page.evaluate("""() => {
            const map=document.querySelector('[data-map-viewport]'),r=map.getBoundingClientRect();
            for(let y=r.top+12;y<r.bottom-12;y+=24)for(let x=r.left+12;x<r.right-12;x+=24){
              const e=document.elementFromPoint(x,y);if(e&&e.closest('[data-map-viewport]')&&!e.closest('path,a,button'))return{x,y};
            }
            return null;
        }""")
        box = viewport.bounding_box()
        x, y = (point["x"],point["y"]) if point else (box["x"]+12,box["y"]+12)
        page.mouse.move(x,y)
        page.mouse.down()
        page.mouse.move(x+35,y+20,steps=4)
        page.mouse.up()
        checks["drag_pan"] = position() != position_before_drag
        search.fill("")
        for label, field in (("Status","status"), ("Phase","phase"), ("Lot type","lottype")):
            control = component.get_by_label(label, exact=True)
            value = str(sample["properties"][field])
            control.select_option(label=value)
            count = sum(str(f["properties"].get(field)) == value for f in features)
            checks["filter_"+field] = int(component.locator("[data-result-count]").get_attribute("data-result-count")) == count
            control.select_option(index=0)
        checks["legend"] = all(status in component.locator("[data-map-legend]").inner_text()
                               for status in {f["properties"]["status"] for f in features})
        viewport.scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        checks["basemap_attribution"] = ("OpenStreetMap contributors" in component.locator(".lot-map-attribution").inner_text()
                                         and "LotWorks / Qualico" in component.locator(".lot-map-attribution").inner_text())
        checks["basemap_loaded"] = component.get_attribute("data-basemap-status") == "loaded"
        checks["basemap_requests"] = len(tile_requests) > 0
        checks["phase_plan_tiles_requested"] = any("/phasemaps/qualicocgy_cgy/15/" in url for url in tile_urls)
        checks["expanded_plan_tile_coverage"] = component.locator("[data-plan-tile]").count() == 28
        checks["tile_requests_send_referer"] = bool(tile_requests) and all("referer" in headers for headers in tile_requests)
        checks["tile_responses_ok"] = bool(tile_responses) and all(status in (200, 302) for status in tile_responses)
        page.wait_for_selector("[data-lot-map][data-basemap-status='loaded']",timeout=12000)
        page.wait_for_selector("[data-lot-map][data-detail-tile-zoom='16']",timeout=12000)
        checks["zoom_loads_native_16_tiles"] = (component.get_attribute("data-detail-tile-zoom") == "16"
                                                  and any("/16/" in url for url in tile_urls))
        checks["high_resolution_plan_tiles_present"] = component.locator('[data-detail-tile-layer][data-tile-zoom="16"] [data-detail-layer-tile="planTile"]').count() > 0
        page.screenshot(path=str(out/f"lots-{width}-basemap.png"))
        for _ in range(3):
            component.get_by_role("button", name="Zoom in", exact=True).click()
        page.wait_for_selector("[data-lot-map][data-detail-tile-zoom='17']",timeout=12000)
        checks["deeper_zoom_loads_native_17_tiles"] = (component.get_attribute("data-detail-tile-zoom") == "17"
                                                        and any("/17/" in url for url in tile_urls))
        checks["detail_tile_responses_ok"] = bool(tile_responses) and all(status in (200, 302) for status in tile_responses)
        checks["detail_tile_requests_send_referer"] = bool(tile_requests) and all("referer" in headers for headers in tile_requests)
        viewport.scroll_into_view_if_needed()
        page.screenshot(path=str(out/f"lots-{width}-zoom17.png"))
        for _ in range(3):
            component.get_by_role("button", name="Zoom out", exact=True).click()
        search.fill(address)
        search.press("Enter")
        prop_link = detail.locator(f'a[href="/homes/{property_id}"]')
        checks["lot_to_property"] = prop_link.count() == 1 and prop_link.is_visible()
        page.set_viewport_size({"width": max(320, width // 2), "height": 844})
        checks["zoom_layout"] = page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width": width, "height": 844})
        search.fill("UNMATCHED MAP UAT ADDRESS")
        search.press("Enter")
        checks["unmatched_clears_selection"] = not component.get_attribute("data-selected-lot")
    page.goto(base + "/homes/" + property_id)
    context_map = page.locator("[data-lot-map]:visible")
    try:
        context_map.wait_for(timeout=2500)
        page.wait_for_selector("[data-lot-map][data-map-loaded='true']", timeout=8000)
        checks["property_address_selected"] = context_map.get_attribute("data-selected-lot") == lot_id
        checks["property_map_match_state"] = context_map.get_attribute("data-match-state")
        checks["property_map_selected_id"] = context_map.get_attribute("data-selected-lot")
        checks["property_map_detail"] = context_map.locator("[data-lot-details]").inner_text()
        checks["property_initial_zoom_is_stable"] = float(context_map.locator("[data-map-viewport]").get_attribute("data-view").split(":")[0]) >= 3
        checks["property_initial_view_has_no_camera_animation"] = context_map.locator("[data-map-viewport] svg").evaluate("svg=>svg.getAnimations().length===0")
        initial_delta=center_delta(lot_id)
        checks["property_initial_view_is_centered"] = abs(initial_delta["x"])<45 and abs(initial_delta["y"])<45
    except BrowserError as error:
        checks["property_address_selected"] = False
        errors.append(f"Property map UAT: {error}")
    if checks["in_app_map_visible"]:
        # Inject an ambiguous address only in this disposable browser context.
        duplicate = dict(sample, id="ambiguous-fixture", properties=dict(sample["properties"], lot_key="ambiguous-fixture"))
        page.route("**/static/harmony-lots.geojson", lambda route: route.fulfill(json={
            "type": "FeatureCollection", "features": [sample, duplicate]}))
        page.reload()
        context_map.wait_for()
        page.wait_for_selector("[data-lot-map][data-map-loaded='true']", timeout=8000)
        checks["ambiguous_address"] = (context_map.get_attribute("data-match-state") == "ambiguous"
                                       and not context_map.get_attribute("data-selected-lot"))
    checks["layout_fits"] = page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return {"width": width, "checks": checks, "errors": errors,
            "screenshot": str(image), "sha256": hashlib.sha256(image.read_bytes()).hexdigest()}


def review(chromium, snapshot, stub_tiles=True):
    import sys
    sys.path.insert(0, str(ROOT))
    out = ROOT / ".harness/lotworks/map-uat"
    out.mkdir(parents=True, exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        # app.py creates a default app at import time. Isolate that instance too.
        from unittest.mock import patch
        with patch.dict(os.environ, {"DATA_DIR": tmp, "HARMONY_TEST": "1"}):
            from app import create_app
            app = create_app({"DATA_DIR": tmp, "APP_PASSWORD": "local-map-uat",
                              "SECRET_KEY": "local-uat-only", "SESSION_COOKIE_SECURE": False})
        server = make_server("127.0.0.1", 0, app, threaded=False)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            features = json.loads(snapshot.read_text())["features"]
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=chromium)
                for width in (1280, 390):
                    page = browser.new_page(viewport={"width": width, "height": 844})
                    page.set_default_timeout(8000)
                    try:
                        results.append(exercise(page, f"http://127.0.0.1:{server.server_port}", out,
                                                width, features, stub_tiles=stub_tiles))
                    except BrowserError as exc:
                        results.append({"width": width, "error": str(exc)})
                    finally:
                        page.close()
                browser.close()
        finally:
            server.shutdown()
            thread.join()
            server.server_close()
    passed = len(results) == 2 and all(
        row.get("checks", {}).get("ambiguous_address") and all(row["checks"].values())
        and not row.get("errors") and not row.get("error") for row in results)
    return {"state": "accepted" if passed else "blocked", "tile_mode":"fixture" if stub_tiles else "live road and Harmony plan tiles", "observations": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run desktop and mobile lot-map browser acceptance.")
    parser.add_argument("--chromium", default=shutil.which("chromium") or "/usr/bin/chromium")
    parser.add_argument("--snapshot", type=Path, default=ROOT/"static/harmony-lots.geojson")
    parser.add_argument("--live-tiles", action="store_true", help="Use live OpenStreetMap and Harmony plan tiles instead of deterministic image fixtures.")
    args = parser.parse_args()
    report = review(args.chromium, args.snapshot, stub_tiles=not args.live_tiles)
    out = ROOT/".harness/lotworks/map-uat"
    out.mkdir(parents=True, exist_ok=True)
    report_path = out/("live-report.json" if args.live_tiles else "fixture-report.json")
    report_path.write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps({"state":report["state"],"tile_mode":report["tile_mode"],"report":str(report_path),
                      "viewports":[{ "width":x.get("width"),"failed":[k for k,v in x.get("checks",{}).items() if not v],"error":x.get("error")}
                                    for x in report["observations"]]},indent=2))
    raise SystemExit(0 if report["state"]=="accepted" else 2)
