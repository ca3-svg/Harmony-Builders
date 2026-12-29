#!/usr/bin/env python3
"""Repeatable local browser UAT for the initial build and resale journeys."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".harness" / "product-plan" / "uat"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    DESIGN_OUT = ROOT / ".harness" / "design-evidence"
    DESIGN_OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="harmony-product-uat-") as data_dir:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = os.environ.copy()
        env.update({"HARMONY_TEST": "1", "DATA_DIR": data_dir, "APP_PASSWORD": "uat-long-password", "SECRET_KEY": "uat-test-secret", "SESSION_SECURE": "0", "EXA_API_KEY": "uat-test-key"})
        code = '''
import app, listing_discovery, base64
def fake_listing_search(_key, _domains):
    urls = [
        "https://broker.example/harmony/candidate-fixture",
        "https://failed.example/harmony/unavailable-fixture",
    ]
    return [{"url": url, "domain": url.split("/")[2], "url_hash": listing_discovery.url_key(url)} for url in urls]
def fake_listing_fetch(_key, url):
    if "unavailable-fixture" in url:
        raise app.exa_listing_import.ExaImportError("Exa could not access this listing page (HTTP 403)")
    candidate = "candidate-fixture" in url
    fields = ({"address_line":"66 Candidate Way","city":"Calgary","region":"AB","postal_code":"T3Z 0C1","mls_system":"CREB","mls_number":"UT-66001","asking_price":675000,"currency":"CAD","market_status":"listed","property_type":"Detached","bedrooms":4,"bathrooms":3,"floor_area_sqft":2500,"stories":2,"garage_spaces":2,"description":"A four-bedroom home with an open kitchen and a south-facing yard. The main floor connects the kitchen, dining area and family room. Upstairs, a bonus room offers flexible space.\\n\\n• Loft: Optional third-storey retreat\\n• Walk-through pantry and mudroom","features":["Open kitchen","South-facing yard"]} if candidate else {"address_line":"55 Harness Avenue","city":"Calgary","region":"AB","postal_code":"T3Z 0A1","mls_system":"CREB","mls_number":"UT-55001","asking_price":625000,"currency":"CAD","market_status":"listed","property_type":"Detached","bedrooms":3,"bathrooms":2.5,"floor_area_sqft":2100,"stories":2,"garage_spaces":2,"description":"A three-bedroom home with flexible family living space. The main floor connects the kitchen and dining area. Upstairs, the primary bedroom includes a walk-in closet. The backyard offers space to relax.","features":["Open kitchen","Family room"]})
    photo_svg='<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="672" viewBox="0 0 1280 672"><rect width="1280" height="672" fill="#e7edf0"/><path d="M0 430 260 280l230 120 280-210 510 240v242H0Z" fill="#9aaf91"/><rect x="305" y="285" width="650" height="300" rx="8" fill="#f5f1e7"/><path d="m265 310 365-220 365 220v55H265Z" fill="#315448"/><rect x="390" y="375" width="150" height="210" fill="#283d35"/><rect x="615" y="365" width="120" height="95" fill="#9cc1cc"/><rect x="765" y="365" width="120" height="95" fill="#9cc1cc"/><path d="M0 590h1280v82H0Z" fill="#78896a"/></svg>'
    photos=[]
    for background,alt in [('#e7edf0','Front exterior'),('#dbe9eb','Side exterior view'),('#e4ecd9','Rear exterior view'),('#efe3d6','Exterior streetscape')]:
        svg=photo_svg.replace('#e7edf0',background)
        photos.append({"url":"data:image/svg+xml;base64,"+base64.b64encode(svg.encode()).decode(),"alt":alt})
    return {"source":"Exa Contents","source_url":url,"retrieved_at":"2026-12-06T12:00:00+00:00","title":"Harmony listing UAT fixture","fields":fields,"photos":photos}
app.listing_discovery.search = fake_listing_search
app.exa_listing_import.fetch_listing = fake_listing_fetch
app.create_app({'APP_PASSWORD':'uat-long-password','SECRET_KEY':'uat-test-secret','SESSION_COOKIE_SECURE':False}).run(host='127.0.0.1',port=''' + str(port) + ''',debug=False)
'''
        server = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        errors = []
        results = []
        try:
            base = f"http://127.0.0.1:{port}"
            for _ in range(100):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=.2):
                        break
                except OSError:
                    if server.poll() is not None:
                        raise RuntimeError("Isolated local web server stopped before readiness")
                    time.sleep(.1)
            else:
                raise RuntimeError("Isolated local web server did not become ready")
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, executable_path="/usr/bin/chromium")
                page = browser.new_page(viewport={"width": 1280, "height": 800})
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.goto(base + "/login", wait_until="networkidle")
                page.locator('[name="display_name"][value="Shaun"]').check()
                page.locator("#password").fill("uat-long-password")
                page.locator("button[type=submit]").click()
                page.wait_for_url(base + "/")
                page.wait_for_selector(".journey-cards a")
                assert page.locator(".journey-cards a").count() == 2
                font_check = page.evaluate("async () => { await document.fonts.ready; return {body: getComputedStyle(document.body).fontFamily, heading: getComputedStyle(document.querySelector('h1')).fontFamily, loaded: document.fonts.check('400 16px Manrope') && document.fonts.check('700 24px Manrope')}; }")
                assert font_check["body"].startswith('Manrope') and font_check["heading"].startswith('Manrope') and font_check["loaded"], font_check
                results.append("Manrope variable font loads locally and is applied to body and heading text")
                page.screenshot(path=str(OUT / "overview-desktop.png"), full_page=True)
                results.append("overview exposes exactly the two buying paths")
                page.locator(".workspace-brand").focus()
                focus_path=[]
                focus_visible=False
                for _ in range(18):
                    page.keyboard.press("Tab")
                    active=page.evaluate("() => ({text:(document.activeElement.innerText||document.activeElement.getAttribute('aria-label')||document.activeElement.getAttribute('placeholder')||'').trim(),outline:getComputedStyle(document.activeElement).outlineStyle,visible:!!(document.activeElement.offsetWidth||document.activeElement.offsetHeight)})")
                    focus_path.append(active["text"])
                    focus_visible=focus_visible or (active["visible"] and active["outline"]!="none")
                assert any("Build a new home" in value for value in focus_path),focus_path
                assert any("Review properties" in value for value in focus_path),focus_path
                assert focus_visible,focus_path
                more=page.locator(".workspace-more summary");more.focus();page.keyboard.press("Enter")
                assert page.locator(".workspace-more").evaluate("e=>e.open")
                more_builder=page.locator(".workspace-more-links").get_by_role("link",name="Builders",exact=True)
                more_builder.wait_for()
                assert more_builder.locator("svg.workspace-icon").count()==1
                more_models=page.locator(".workspace-more-links").get_by_role("link",name="Models",exact=True)
                more_models.click();page.wait_for_url("**/models")
                assert page.locator("body").get_attribute("data-initial-view")=="models"
                page.locator("#model-explorer").wait_for(state="visible")
                assert page.locator("#model-explorer").is_visible()
                model_filters=page.locator("#home-filters")
                model_filters.get_by_role("button",name="Under $800k").click()
                assert model_filters.get_by_role("button",name="Under $800k").get_attribute("aria-pressed")=="true"
                exact_price=model_filters.locator("fieldset[data-range='price'] details")
                exact_price.locator("summary").click()
                model_filters.locator("#home-price-min").fill("2000000")
                exact_slider_max=model_filters.locator("#home-price-min-slider").get_attribute("max")
                assert model_filters.locator("#home-price-min").input_value()=="2000000" and int(exact_slider_max)>2000000, (model_filters.locator("#home-price-min").input_value(),exact_slider_max)
                model_filters.locator("#home-reset").click()
                assert model_filters.locator("#home-price-min").input_value()=="" and model_filters.get_by_role("button",name="Under $800k").get_attribute("aria-pressed")=="false"
                results.append("model price presets apply in one tap; exact values expand the slider range and reset cleanly")
                favorite_link=page.locator(".workspace-favorites")
                assert favorite_link.locator("svg.workspace-icon").count()==1
                favorite_link.click();page.wait_for_url("**/favorites")
                assert page.locator("body").get_attribute("data-initial-view")=="favorites"
                page.locator("#homes-for-sale").wait_for(state="visible")
                assert page.locator("#homes-for-sale").is_visible()
                assert all(page.locator(selector).is_visible() for selector in ["#properties-map-view","#properties-cards-view","#properties-table-view"])
                results.append("desktop header heart opens property favorites with map, cards, and table modes")
                assert page.get_by_role("button",name="Search",exact=True).locator("svg.workspace-icon").count()==1
                results.append("keyboard reaches both journey cards and More; nav and search icons preserve accessible labels")
                page.set_viewport_size({"width":390,"height":844})
                page.goto(base+"/",wait_until="networkidle");page.wait_for_selector(".journey-cards a")
                mobile_overview=page.evaluate("({viewport:innerWidth,scroll:document.documentElement.scrollWidth})")
                assert mobile_overview["scroll"]<=mobile_overview["viewport"],mobile_overview
                page.locator(".workspace-more summary").click()
                mobile_menu=page.evaluate("()=>{const menu=document.querySelector('.workspace-more-links'),nav=document.querySelector('.workspace-nav'),r=menu.getBoundingClientRect(),n=nav.getBoundingClientRect(),links=[...menu.querySelectorAll('a')];return {menuBottom:r.bottom,navTop:n.top,menuWidth:r.width,viewport:innerWidth,links:links.length,iconless:links.filter(a=>!a.querySelector('svg.workspace-icon')).length,targetHeights:Object.fromEntries(links.filter(a=>['Models'].includes(a.innerText.trim())).map(a=>[a.innerText.trim(),a.getBoundingClientRect().height]))}}")
                assert mobile_menu["menuBottom"]<=mobile_menu["navTop"]+1 and mobile_menu["menuWidth"]<=mobile_menu["viewport"] and mobile_menu["links"]==8 and mobile_menu["iconless"]==0 and all(height>=44 for height in mobile_menu["targetHeights"].values()),mobile_menu
                page.locator(".workspace-more-links").get_by_role("link",name="Models",exact=True).click()
                page.wait_for_url("**/models")
                page.locator("#model-explorer").wait_for(state="visible")
                assert page.locator("#model-explorer").is_visible()
                page.locator(".workspace-favorites").click();page.wait_for_url("**/favorites")
                page.locator("#homes-for-sale").wait_for(state="visible")
                assert page.locator("#homes-for-sale").is_visible()
                assert page.locator(".workspace-favorites").is_visible()
                results.append("mobile menu keeps Favorites separate; header heart opens the saved-property workspace")
                page.goto(base+"/",wait_until="networkidle")
                page.locator(".workspace-more summary").click()
                page.screenshot(path=str(OUT/"overview-mobile-390.png"),full_page=True)
                page.set_viewport_size({"width":1280,"height":800})
                for route,expected in [("/build-new","build-new"),("/homes-for-sale","homes-for-sale"),("/compare","compare"),("/builders","builders"),("/models","models"),("/favorites","favorites"),("/favorites/models","model-favorites"),("/contacts","contacts"),("/configure",None),("/community","community"),("/lots","lots"),("/records","records"),("/research","research")]:
                    page.goto(base+route,wait_until="domcontentloaded")
                    actual=page.locator("body").get_attribute("data-initial-view")
                    assert actual==expected,(route,actual)
                page.goto(base+"/build-new",wait_until="domcontentloaded")
                page.goto(base+"/homes-for-sale",wait_until="domcontentloaded")
                page.go_back(wait_until="domcontentloaded");assert page.url.endswith("/build-new")
                page.go_forward(wait_until="domcontentloaded");assert page.url.endswith("/homes-for-sale")
                results.append("direct routes remain addressable and browser back/forward works")
                page.goto(base+"/builders",wait_until="networkidle")
                builder_description=page.locator(".builder-description").first
                builder_description.wait_for()
                assert builder_description.locator("p").count()>=1 or builder_description.locator("ul").count()>=1
                results.append("builder descriptions use separated paragraphs and preserve any authored lists")
                page.goto(base+"/models/st-capone",wait_until="networkidle")
                model_description=page.locator("#model-detail-content .card-description-summary")
                assert model_description.locator("p").count()>=1
                assert page.locator("#model-detail-content .card-description-list li").count()==4
                results.append("model descriptions pair readable prose with scannable highlight bullets")
                page.get_by_role("button",name="Start a build project").click()
                page.wait_for_url("**/builds/**")
                page.locator("#build-project-detail-content h1").wait_for()
                assert "Capone" in page.locator("#build-project-detail-content").inner_text(),page.locator("#build-project-detail-content").inner_text()
                results.append("model detail starts a build project that retains its model relationship")
                page.goto(base+"/",wait_until="networkidle")
                page.locator("#home-search").fill("Capone")
                page.locator("#home-search-form button").click()
                try:
                    page.locator("#home-search-results .global-search-result").filter(has_text="Capone").first.wait_for(timeout=5000)
                except Exception:
                    print("overview search debug:", page.locator("#home-search-results").inner_text(), page.locator("#home-search-results").get_attribute("hidden"), page.evaluate("({handler:document.querySelector('#home-search-form').onsubmit?.toString(),purchase:typeof window.renderPurchaseView,html:document.querySelector('#home-search-form').outerHTML})"))
                    raise
                page.locator("#home-search").fill("")
                page.locator("#home-search-form button").click()
                results.append("global search returns model records from the overview")

                page.get_by_role("link", name="Build new").click()
                page.wait_for_url("**/build-new")
                page.locator("#build-model-select").select_option("st-capone")
                page.locator("#start-build-project").click()
                page.get_by_role("link", name="Project details").wait_for()
                page.get_by_role("link", name="Project details").click()
                page.wait_for_url("**/builds/**")
                project_url = page.url
                page.locator("#build-project-detail-content h1").wait_for()
                page.locator("#build-project-detail-content details.evidence-details summary").click()
                page.get_by_label("Evidence title").fill("Builder base price and options")
                page.get_by_label("Evidence source name").fill("Daytona Homes")
                page.get_by_label("Evidence source URL").fill("https://daytonahomes.ca/harmony/fixture")
                page.get_by_label("Source observation date").fill("2026-12-01")
                page.get_by_role("button",name="Add evidence").click()
                page.locator("#build-project-detail-content details.evidence-details summary").click()
                page.get_by_text("Builder base price and options").wait_for()
                page.get_by_label("Cost item label").fill("Lot premium")
                page.get_by_label("Amount in CAD").fill("12000")
                page.get_by_label("Cost or quote source URL").fill("https://daytonahomes.ca/harmony/quote")
                page.get_by_label("Quote scope and inclusions").fill("Includes lot premium; excludes GST and landscaping.")
                page.get_by_role("button",name="Add cost").click()
                page.get_by_text("Known costs $12,000").wait_for()
                page.screenshot(path=str(OUT / "build-project-desktop.png"), full_page=True)
                page.get_by_role("link", name="Create a configuration").click()
                page.wait_for_url("**/configure?**")
                page.locator("#create").click()
                page.wait_for_selector("#configuration:not([hidden])")
                page.locator("#config-nav-features").click()
                assert not page.locator("#config-section-features").is_hidden()
                assert page.locator("#config-section-basics").is_hidden()
                page.locator("#config-nav-basics").click()
                assert not page.locator("#config-section-basics").is_hidden()
                project = page.evaluate("async id => (await (await fetch('/api/build-projects/'+id)).json()).project", project_url.rstrip("/").split("/")[-1])
                assert len(project["configurations"]) == 1
                results.append("model to build project to saved model configuration")

                page.goto(base + "/homes-for-sale", wait_until="networkidle")
                import_status=page.locator("#property-import-status")
                import_status.wait_for()
                import_status.locator("strong").get_by_text("New Properties",exact=True).wait_for()
                import_status.locator(":scope[data-state='empty']").wait_for(timeout=10000)
                empty_geometry=page.evaluate("""()=>{const status=document.querySelector('#property-import-status'),add=document.querySelector('#add-home-property'),badge=document.querySelector('#property-import-count'),a=status.getBoundingClientRect(),b=add.getBoundingClientRect();return {state:status.dataset.state,bg:getComputedStyle(status).backgroundColor,badgeHidden:badge.hidden,count:badge.textContent.trim(),sameRow:Math.abs(a.top-b.top)<5,adjacent:a.right<=b.left+1,buttonLabel:status.innerText.trim(),disabled:status.disabled}}""")
                assert empty_geometry["state"]=="empty" and empty_geometry["badgeHidden"] and empty_geometry["sameRow"] and empty_geometry["adjacent"] and "New Properties" in empty_geometry["buttonLabel"] and not empty_geometry["disabled"],f"Empty-state button mismatch: {empty_geometry}"
                page.locator("#property-import-status").click()
                page.locator("#property-import-dialog[open]").wait_for()
                import_modal=page.locator("#property-import-dialog")
                modal_geometry=import_modal.evaluate("e=>{const b=e.getBoundingClientRect();return {width:b.width,height:b.height,open:e.open}}")
                assert modal_geometry["open"] and modal_geometry["width"]<=800, f"Import inbox modal mismatch: {modal_geometry}"
                results.append("New Properties button is gray without results, sits beside Add property, and opens the import inbox")
                page.locator("#listing-alerts summary").click()
                page.get_by_label("Alert name").fill("Calgary test homes")
                page.get_by_label("City (optional)").fill("Calgary")
                page.locator("#listing-watch-form button").click()
                page.get_by_text("Alert saved. It checks listings you add here; no outside service is monitored.").wait_for()
                page.get_by_role("button", name="Find new listings").click()
                page.get_by_text("New property results (2)").wait_for()
                page.locator("#property-import-status[data-state='available']").wait_for(timeout=10000)
                page.wait_for_timeout(250)
                available_geometry=page.evaluate("""()=>{const status=document.querySelector('#property-import-status'),badge=document.querySelector('#property-import-count'),add=document.querySelector('#add-home-property'),a=status.getBoundingClientRect(),b=add.getBoundingClientRect();return {state:status.dataset.state,bg:getComputedStyle(status).backgroundColor,count:badge.textContent.trim(),badgeHidden:badge.hidden,sameRow:Math.abs(a.top-b.top)<5,adjacent:a.right<=b.left+1}}""")
                assert available_geometry["state"]=="available" and available_geometry["count"]=="2" and not available_geometry["badgeHidden"] and available_geometry["sameRow"] and available_geometry["adjacent"] and "200, 62, 56" in available_geometry["bg"],f"New results button mismatch: {available_geometry}"
                results.append("New Properties button turns red and shows the live candidate count")
                page.set_viewport_size({"width":390,"height":844})
                mobile_actions=page.evaluate("""()=>{const status=document.querySelector('#property-import-status').getBoundingClientRect(),add=document.querySelector('#add-home-property').getBoundingClientRect();return {viewport:innerWidth,scroll:document.documentElement.scrollWidth,status:{left:status.left,right:status.right,top:status.top},add:{left:add.left,right:add.right,top:add.top}}}""")
                assert mobile_actions["scroll"]<=mobile_actions["viewport"] and abs(mobile_actions["status"]["top"]-mobile_actions["add"]["top"])<5 and mobile_actions["status"]["right"]<=mobile_actions["add"]["left"]+1 and mobile_actions["add"]["right"]<=mobile_actions["viewport"],f"Mobile property action layout mismatch: {mobile_actions}"
                results.append("New Properties and Add property remain adjacent without mobile overflow")
                page.set_viewport_size({"width":1280,"height":800})
                assert import_status.get_attribute("data-state")=="available" and page.locator("#property-import-count").inner_text()=="2", "Result badge did not update after discovery search"
                failed_candidate=page.locator(".build-project-card").filter(has_text="failed.example")
                failed_candidate.get_by_role("button",name="Retrieve details and review").click()
                failed_candidate.get_by_text("remains unapproved").wait_for()
                assert failed_candidate.get_by_role("button",name="Retrieve details and review").is_enabled()
                assert page.evaluate("async()=> (await (await fetch('/api/listing-candidates')).json()).total_count") == 2
                assert page.evaluate("async()=> (await (await fetch('/api/home-properties')).json()).properties.length") == 0
                results.append("Exa failure leaves the candidate unapproved and creates no blank home")
                good_candidate=page.locator(".build-project-card").filter(has_text="broker.example")
                good_candidate.get_by_role("button",name="Retrieve details and review").click()
                page.wait_for_url("**/homes/**")
                candidate_property_id=page.url.rstrip("/").split("/")[-1]
                page.get_by_role("heading",name="66 Candidate Way").wait_for()
                page.locator(".property-listing-history-launch").click()
                candidate_source_dialog=page.locator("dialog.property-research-dialog[open]")
                assert candidate_source_dialog.get_by_role("heading",name="Listing history").is_visible()
                assert candidate_source_dialog.locator(".exa-listing-details").is_visible()
                candidate_source_dialog.get_by_role("heading",name="Details retrieved from the listing page").wait_for()
                candidate_description=page.locator(".exa-listing-description")
                assert candidate_description.locator(".description-feature-list li").count()==2
                assert candidate_description.get_by_text("Optional third-storey retreat").is_visible()
                assert candidate_description.locator(".description-feature-list strong").inner_text()=="Loft:"
                candidate_source_dialog.get_by_role("button",name="Close Listing history").click()
                results.append("listing descriptions render readable paragraphs, semantic source bullets, and bold feature labels")
                candidate_detail=page.evaluate("async id => (await (await fetch('/api/home-properties/'+id)).json()).property",candidate_property_id)
                assert candidate_detail["listings"][0]["mls_number"] == "UT-66001", candidate_detail
                assert candidate_detail["listings"][0]["asking_price_cents"] == 67500000, candidate_detail
                assert candidate_detail["listings"][0]["market_status"] == "listed", candidate_detail
                candidate_snapshot=json.loads(candidate_detail["listings"][0]["source_snapshot_json"])
                assert candidate_snapshot["exa_import"]["fields"]["bedrooms"] == 4
                assert candidate_snapshot["exa_import"]["photos"][0]["alt"] == "Front exterior"
                results.append("mocked Exa response fills address, MLS, price, status, house facts, description, features, and photos before approval")
                page.goto(base+"/homes-for-sale",wait_until="networkidle")
                candidate_card=page.get_by_role("button",name="Open 66 Candidate Way property review")
                candidate_summary=page.evaluate("async()=> (await (await fetch('/api/home-properties')).json()).properties.find(p=>p.address_line==='66 Candidate Way')")
                assert candidate_summary["photo_url"] and candidate_summary["price_per_sqft_cad"]==270,candidate_summary
                assert candidate_card.locator(".property-card-photo img").count()==1,candidate_card.evaluate("e=>e.outerHTML")
                assert candidate_card.locator(".property-card-photo img").get_attribute("alt")=="Front exterior"
                assert candidate_card.get_by_text("$270 / sq ft",exact=True).is_visible()
                page.set_viewport_size({"width":390,"height":844})
                page.screenshot(path=str(OUT/"homes-for-sale-list-mobile.png"),full_page=True)
                page.set_viewport_size({"width":1280,"height":800})
                results.append("homes-for-sale cards show available listing photo and calculated price per square foot")
                baseline_property_count=page.locator("#home-property-list .property-card").count()
                assert baseline_property_count>=1
                property_search=page.locator(".properties-search-slot #global-search")
                assert property_search.get_attribute("placeholder")=="Address or keyword"
                assert "features, status or notes" in property_search.get_attribute("aria-label")
                property_search.fill("third-storey retreat")
                page.wait_for_function("() => [...document.querySelectorAll('#home-property-list .property-card-identity strong')].map(e=>e.textContent).join('|')==='66 Candidate Way'")
                property_search.press("Enter")
                page.wait_for_function("() => document.querySelectorAll('#home-property-list .property-card').length===1")
                assert page.locator("#global-search-results").is_hidden()
                property_search.fill("Candidate Calgary")
                page.wait_for_function("() => [...document.querySelectorAll('#home-property-list .property-card-identity strong')].map(e=>e.textContent).join('|')==='66 Candidate Way'")
                page.locator(".properties-search-slot .workspace-search button").click()
                page.wait_for_function("() => document.querySelectorAll('#home-property-list .property-card').length===1")
                property_search.fill("no-such-property-phrase")
                page.locator(".property-filter-empty strong").get_by_text("No properties match",exact=False).wait_for()
                page.get_by_role("button",name="Clear search").click()
                page.wait_for_timeout(1000)
                clear_search_state=page.evaluate("async()=>({value:document.querySelector('#global-search').value,cards:[...document.querySelectorAll('#home-property-list .property-card-identity strong')].map(e=>e.textContent),message:document.querySelector('#home-property-list')?.innerText,api:await (await fetch('/api/home-properties')).json()})")
                assert len(clear_search_state["cards"])==baseline_property_count,clear_search_state
                results.append("property keyword search matches description/features and multiword address terms; Enter and Search submit filter cards; no-match and clear states work")
                before_manual_failure=page.evaluate("async()=> (await (await fetch('/api/home-properties')).json()).properties.length")
                page.get_by_role("button", name="Add property").click()
                failed_dialog=page.locator("#home-property-dialog")
                failed_dialog.locator("[name=listing_url]").fill("https://failed.example/harmony/unavailable-fixture")
                failed_dialog.locator("#save-home-property").click()
                page.get_by_text("Home not saved because its listing details could not be retrieved",exact=False).wait_for()
                assert failed_dialog.evaluate("e=>e.open")
                assert page.evaluate("async()=> (await (await fetch('/api/home-properties')).json()).properties.length") == before_manual_failure
                page.locator("#close-home-dialog").click()
                results.append("manual URL submission stays unsaved and keeps the form open when Exa fails")
                page.get_by_role("button", name="Add property").click()
                dialog = page.locator("#home-property-dialog")
                dialog.locator("[name=address_line]").fill("55 Harness Avenue")
                dialog.locator("[name=city]").fill("Calgary")
                dialog.locator("[name=region]").fill("AB")
                dialog.locator("[name=listing_url]").fill("https://housesigma.com/ab/rural-rocky-view-county-real-estate/862-harmony-parade/home/JKdOYrGWZ4By54lW/")
                dialog.locator("[name=mls_system]").fill("CREB")
                dialog.locator("[name=mls_number]").fill("UT-55001")
                dialog.locator("[name=asking_price]").fill("625000")
                dialog.locator("#save-home-property").click()
                page.wait_for_url("**/homes/**")
                property_id = page.url.rstrip("/").split("/")[-1]
                page.get_by_role("heading", name="55 Harness Avenue").wait_for()
                assert page.locator("#property-overview-section .property-description-lead p").count()==1
                assert page.locator("#property-overview-section .property-full-description .formatted-description p").count()>=1
                page.locator(".property-listing-history-launch").wait_for()
                page.locator(".property-listing-history-launch").click()
                imported_source_dialog=page.locator("dialog.property-research-dialog[open]")
                assert imported_source_dialog.get_by_role("heading",name="Listing history").is_visible()
                assert imported_source_dialog.locator(".exa-listing-details").is_visible()
                imported_source_dialog.get_by_role("button",name="Close Listing history").click()
                manual_detail=page.evaluate("async id => (await (await fetch('/api/home-properties/'+id)).json()).property",property_id)
                assert manual_detail["listings"][0]["mls_number"] == "UT-55001", manual_detail
                assert manual_detail["listings"][0]["asking_price_cents"] == 62500000, manual_detail
                assert json.loads(manual_detail["listings"][0]["source_snapshot_json"])["exa_import"]["fields"]["bedrooms"] == 3
                nav_before=page.locator(".workspace-nav").inner_text()
                assert page.locator(".property-photo-stage img").is_visible()
                assert page.locator(".property-photo-thumb").count()==4
                assert page.locator(".property-favorite-toggle svg").evaluate("e=>e.namespaceURI==='http://www.w3.org/2000/svg'")
                direct_mls_link=page.locator(".property-listing-source-link")
                assert direct_mls_link.inner_text()=="Open on HouseSigma"
                assert direct_mls_link.get_attribute("href")=="https://housesigma.com/ab/rural-rocky-view-county-real-estate/862-harmony-parade/home/JKdOYrGWZ4By54lW/"
                assert direct_mls_link.get_attribute("target")=="_blank"
                assert page.get_by_text("2,100 sq ft",exact=True).is_visible()
                assert page.get_by_text("$298 / sq ft",exact=True).is_visible()
                metric_sizes=page.evaluate("()=>[...document.querySelectorAll('.property-value-metric strong')].map(e=>getComputedStyle(e).fontSize)")
                assert len(metric_sizes)==2 and metric_sizes[0]==metric_sizes[1],metric_sizes
                assert page.get_by_text("1 / 4",exact=True).is_visible()
                page.get_by_role("button",name="Next listing photo").click()
                assert page.get_by_text("2 / 4",exact=True).is_visible()
                page.get_by_role("button",name="Show listing photo 1: Front exterior").click()
                assert page.get_by_text("1 / 4",exact=True).is_visible()
                photo_opener=page.locator(".property-photo-open")
                photo_opener.click()
                photo_viewer=page.locator("dialog.munzil-photo-lightbox")
                assert photo_viewer.is_visible()
                assert photo_viewer.get_by_role("heading",name="55 Harness Avenue photos").is_visible()
                assert photo_viewer.locator(".munzil-photo-lightbox-stage img").get_attribute("alt")=="Front exterior"
                assert photo_viewer.get_by_text("1 / 4",exact=True).is_visible()
                page.get_by_role("button",name="Next photo").click()
                assert photo_viewer.get_by_text("2 / 4",exact=True).is_visible()
                page.keyboard.press("ArrowLeft")
                assert photo_viewer.get_by_text("1 / 4",exact=True).is_visible()
                page.get_by_role("button",name="Show photo 3 of 4: Rear exterior view").click()
                assert photo_viewer.get_by_text("3 / 4",exact=True).is_visible()
                page.screenshot(path=str(OUT/"property-photo-viewer-desktop.png"))
                page.keyboard.press("Escape")
                assert not photo_viewer.is_visible()
                assert page.evaluate("()=>document.activeElement.classList.contains('property-photo-open')")
                results.append("property photo opens a reusable lightbox with source link, keyboard navigation, thumbnails, and focus restoration")
                page.get_by_role("button",name="Add to favorites").click()
                page.get_by_role("button",name="Remove from favorites").wait_for()
                assert page.evaluate("async()=> (await (await fetch('/api/home-properties?favorites=1')).json()).properties.length") == 1
                page.goto(base+"/favorites",wait_until="networkidle")
                assert page.locator("#homes-for-sale").is_visible()
                page.locator("#home-property-list .property-card").get_by_text("55 Harness Avenue").wait_for()
                assert page.locator("#property-card-result-count").inner_text()=="Showing 1 saved property"
                page.locator("#properties-table-view").click()
                assert page.locator("#property-table-mode-panel").is_visible()
                assert page.locator(".property-results-table tbody tr").count()==1
                page.locator("#properties-map-view").click()
                assert page.locator("#property-map-mode-panel").is_visible()
                page.locator("#properties-cards-view").click()
                page.locator("#property-open-filters").click()
                assert page.locator("#property-filter-dialog").is_visible()
                page.locator("#property-filter-close").click()
                assert page.locator("#workspace-favorites-count").inner_text()=="+1"
                page.get_by_role("link",name="Model favorites").click();page.wait_for_url("**/favorites/models")
                page.locator("#favorites").wait_for(state="visible")
                assert page.locator("#favorites").is_visible()
                results.append("favorites page uses property workspace filters and view modes, badge count updates, and model rankings remain available")
                page.goto(base+f"/homes/{property_id}",wait_until="networkidle")
                assert page.locator("body[data-initial-view='home-property-detail'] .workspace-search").is_hidden()
                assert page.locator(".property-heading-actions [aria-label='Property review stage']").is_visible()
                assert page.get_by_role("navigation",name="Property page sections").is_visible()
                assert page.locator(".property-content-layout .property-main-column").is_visible()
                assert page.locator(".property-content-layout .property-side-column").is_visible()
                assert page.locator("#property-overview-section h2").inner_text()=="Property overview"
                assert page.locator("#property-research-section h2").inner_text()=="Research status"
                assert page.locator("#property-location-section").is_visible()
                assert page.locator("#property-details-section").is_visible()
                assert page.locator("#property-activity-section").is_visible()
                assert page.locator(".property-activity-timeline").is_visible()
                assert page.locator("#property-activity-section h2").inner_text()=="Activity"
                activity_rows=page.locator(".property-activity-event-open")
                assert activity_rows.count()>=1
                for index in range(activity_rows.count()):
                    geometry=activity_rows.nth(index).evaluate("e=>({height:e.getBoundingClientRect().height,label:e.getAttribute('aria-label'),focus:getComputedStyle(e).outlineStyle})")
                    assert geometry["height"]>=44 and geometry["label"].startswith("View details:"),geometry
                page.locator("#property-activity-section").screenshot(path=str(OUT/"property-activity-desktop.png"))
                activity_rows.first.click()
                activity_dialog=page.locator("dialog.property-research-dialog[open]")
                assert activity_dialog.is_visible() and activity_dialog.locator(".property-activity-detail").is_visible()
                assert activity_dialog.get_by_role("heading").inner_text().strip()
                page.keyboard.press("Escape")
                assert not activity_dialog.is_visible()
                assert page.evaluate("()=>document.activeElement.classList.contains('property-activity-event-open')")
                results.append("activity entries open readable detail dialogs; closing returns focus to the selected timeline row")
                page.get_by_role("button",name="＋ Add note").click()
                note_dialog=page.locator("dialog.property-research-dialog[open]")
                assert note_dialog.get_by_role("heading",name="Add a family note").is_visible()
                note_dialog.get_by_label("Write a shared property note").fill("UAT note: ask about the west-facing yard.")
                note_dialog.get_by_role("button",name="Post note").click()
                page.locator("#property-comments").get_by_text("UAT note: ask about the west-facing yard.").wait_for()
                assert page.locator("#property-comments").get_by_text("UAT note: ask about the west-facing yard.").is_visible()
                assert page.locator(".property-activity-event-open").filter(has_text="UAT note: ask about the west-facing yard.").count()==1
                for label in ["Due diligence","Model matches","Purchase costs","Offers"]:
                    tile=page.locator(".property-research-tool").filter(has_text=label)
                    assert tile.count()==1 and tile.is_visible()
                    assert tile.evaluate("e=>{const title=e.querySelector('strong');return e.getBoundingClientRect().height>=44&&title.scrollWidth<=title.clientWidth}")
                    tile.click()
                    panel_dialog=page.locator("dialog.property-research-dialog[open]")
                    assert panel_dialog.get_by_role("heading",name=label).is_visible(),label
                    assert panel_dialog.locator(".property-research-dialog-body").is_visible(),label
                    panel_dialog.get_by_role("button",name=f"Close {label}").click()
                page.locator(".property-listing-history-launch").click()
                listing_history_dialog=page.locator("dialog.property-research-dialog[open]")
                assert listing_history_dialog.get_by_role("heading",name="Listing history").is_visible()
                assert listing_history_dialog.locator(".build-project-card").count()>=1
                assert listing_history_dialog.get_by_text("Retrieved by Exa",exact=False).is_visible()
                listing_history_dialog.get_by_role("button",name="Close Listing history").click()
                page.get_by_role("link",name="View source history").click()
                assert page.locator("dialog.property-research-dialog[open]").get_by_text("Retrieved by Exa",exact=False).is_visible()
                page.locator("dialog.property-research-dialog[open]").get_by_role("button",name="Close Listing history").click()
                assert page.locator("#property-activity-section").evaluate("e=>e.getBoundingClientRect().width>0")
                results.append("research tiles open their named editable tools; listing history includes source details and its existing source-history link opens the same dialog")
                assert page.locator("#property-notes-section #property-comments").count()==1
                page.locator(".workspace-more summary").click()
                menu_layer=page.evaluate("""()=>{
                  const menu=document.querySelector('.workspace-more-links');
                  return [...menu.querySelectorAll('a')].map(link=>{
                    const r=link.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
                    const top=document.elementFromPoint(x,y);
                    return {name:link.innerText.trim(),inViewport:r.top>=0&&r.bottom<=innerHeight,topmost:!!top&&link.contains(top)};
                  }).filter(item=>item.inViewport)
                }""")
                assert menu_layer and all(item["topmost"] for item in menu_layer),menu_layer
                page.locator(".workspace-more summary").click()
                results.append("desktop More menu stays above the sticky property section bar; every visible menu row is clickable")
                map_disclosure=page.locator("#property-location-section .property-map-disclosure")
                property_map=page.locator("#property-location-section .lot-map-viewport")
                map_toggle=map_disclosure.locator(".property-map-toggle")
                property_map.wait_for(state="visible")
                if map_toggle.get_attribute("aria-expanded")=="true":
                    map_toggle.click()
                    page.wait_for_function("() => document.querySelector('#property-location-section .lot-map-viewport')?.getBoundingClientRect().height <= 220")
                assert property_map.evaluate("e=>e.getBoundingClientRect().height<=220")
                map_toggle.click()
                assert property_map.evaluate("e=>e.getBoundingClientRect().height>=300")
                map_toggle.click()
                page.wait_for_function("() => document.querySelector('#property-location-section .lot-map-viewport')?.getBoundingClientRect().height <= 220")
                assert page.locator(".property-facts-strip").evaluate("e=>e.getBoundingClientRect().width") > page.locator(".property-photo-column").evaluate("e=>e.getBoundingClientRect().width")
                assert page.get_by_text("$298 / sq ft",exact=True).is_visible()
                assert page.get_by_text("No exact match in saved Munzil properties",exact=True).is_visible()
                page.get_by_role("button",name="Edit property").click()
                edit_dialog=page.locator("dialog.property-edit-dialog")
                edit_dialog.wait_for(state="visible")
                edit_dialog.get_by_role("button",name="Home basics").click()
                edit_dialog.locator('[name="floor_area_sqft"]').fill("2300")
                edit_dialog.locator('[name="bedrooms"]').fill("5")
                loft_yes=edit_dialog.locator('[name="loft"][value="true"]')
                assert loft_yes.count()==1 and edit_dialog.locator('[name="loft"][value="false"]').count()==1
                edit_dialog.get_by_role("button",name="Layout and parking").click()
                loft_yes.check()
                edit_dialog.get_by_role("button",name="Save property details").click()
                page.get_by_text("$272 / sq ft",exact=True).wait_for()
                edit_dialog.get_by_role("button",name="Close property editor").click()
                edit_dialog.wait_for(state="hidden")
                edited_detail=page.evaluate("async id => (await (await fetch('/api/home-properties/'+id)).json()).property",property_id)
                assert edited_detail["listings"][0]["exa_import"]["fields"]["floor_area_sqft"] == 2100
                assert edited_detail["listings"][0]["display_fields"]["floor_area_sqft"] == 2300
                assert edited_detail["listings"][0]["display_fields"]["loft"] is True
                original_campaign_id=manual_detail["listings"][0]["id"]
                page.locator("#property-comments").wait_for(state="visible")
                assert page.get_by_role("link",name="Comments, 1").is_visible()
                page.screenshot(path=str(DESIGN_OUT/"property-detail-desktop.png"))
                page.locator("#home-property-detail-content").screenshot(path=str(DESIGN_OUT/"property-detail-desktop-full.png"))
                page.get_by_label("Write a shared comment about this property").fill("Confirm the possession date and roof age.")
                page.get_by_role("button",name="Post comment").click()
                page.get_by_text("Confirm the possession date and roof age.").wait_for()
                assert page.locator("#property-comments").get_by_text("Confirm the possession date and roof age.").is_visible()
                assert page.locator(".workspace-nav").inner_text()==nav_before
                page.set_viewport_size({"width":390,"height":844})
                page.goto(base+f"/homes/{property_id}",wait_until="networkidle")
                page.wait_for_selector(".property-photo-stage img")
                mobile_metrics=page.evaluate("({viewport:innerWidth,scroll:document.documentElement.scrollWidth})")
                assert mobile_metrics["scroll"]<=mobile_metrics["viewport"],mobile_metrics
                page.locator(".property-photo-open").click()
                mobile_viewer=page.locator("dialog.munzil-photo-lightbox")
                mobile_box=page.evaluate("()=>{const r=document.querySelector('.munzil-photo-lightbox').getBoundingClientRect();return {width:r.width,height:r.height,viewportWidth:innerWidth,viewportHeight:innerHeight}}")
                assert mobile_viewer.is_visible() and mobile_box["width"]>=mobile_box["viewportWidth"]-1 and mobile_box["height"]>=mobile_box["viewportHeight"]-1,mobile_box
                page.locator(".munzil-photo-lightbox-stage").evaluate("e=>{e.dispatchEvent(new PointerEvent('pointerdown',{pointerType:'touch',clientX:300,clientY:300,bubbles:true}));e.dispatchEvent(new PointerEvent('pointerup',{pointerType:'touch',clientX:220,clientY:304,bubbles:true}))}")
                assert mobile_viewer.get_by_text("2 / 4",exact=True).is_visible()
                page.screenshot(path=str(OUT/"property-photo-viewer-mobile.png"))
                page.keyboard.press("Escape")
                assert not mobile_viewer.is_visible()
                results.append("mobile photo viewer fills the viewport, supports touch-swipe navigation, and closes with Escape")
                page.set_viewport_size({"width":1280,"height":800})
                page.goto(base+"/homes-for-sale",wait_until="networkidle")
                page.locator("#home-property-list .property-card").nth(1).wait_for()
                card_titles=page.locator("#home-property-list .property-card-identity strong")
                assert page.locator("#property-card-sort option").all_text_contents()==["Newest","Price ascending","Price descending","House size"]
                page.locator("#property-card-sort").select_option("price-asc")
                page.wait_for_function("() => [...document.querySelectorAll('#home-property-list .property-card-identity strong')].slice(0,2).map(e=>e.textContent).join('|')==='55 Harness Avenue|66 Candidate Way'")
                assert card_titles.all_text_contents()[:2]==["55 Harness Avenue","66 Candidate Way"]
                page.locator("#property-card-sort").select_option("price-desc")
                page.wait_for_function("() => [...document.querySelectorAll('#home-property-list .property-card-identity strong')].slice(0,2).map(e=>e.textContent).join('|')==='66 Candidate Way|55 Harness Avenue'")
                assert card_titles.all_text_contents()[:2]==["66 Candidate Way","55 Harness Avenue"]
                page.locator("#property-card-sort").select_option("area-desc")
                page.wait_for_function("() => [...document.querySelectorAll('#home-property-list .property-card-identity strong')].slice(0,2).map(e=>e.textContent).join('|')==='66 Candidate Way|55 Harness Avenue'")
                assert card_titles.all_text_contents()[:2]==["66 Candidate Way","55 Harness Avenue"]
                page.get_by_role("button",name="Filters").click()
                filter_dialog=page.get_by_role("dialog",name="Filter properties")
                assert filter_dialog.is_visible()
                filter_dialog.locator('[name="bedrooms_min"][value="5"]').check(force=True)
                filter_dialog.get_by_role("button",name="Under $800k").click()
                assert filter_dialog.locator('[name="price_max"]').input_value()=="800000"
                assert filter_dialog.locator("#property-filter-preview").inner_text()=="1 property match"
                filter_dialog.locator('[name="loft"][value="yes"]').check(force=True)
                assert filter_dialog.locator("#property-filter-preview").inner_text()=="1 property match"
                filter_dialog.get_by_role("button",name="Show 1 property").click()
                page.wait_for_function("() => document.querySelectorAll('#home-property-list .property-card').length===1")
                assert page.locator("#home-property-list .property-card").inner_text().find("55 Harness Avenue")>=0
                assert page.locator("#property-filter-badge").inner_text()=="3"
                page.get_by_role("button",name="Filters").click()
                page.locator("#property-filter-reset").click()
                page.wait_for_function("() => document.querySelectorAll('#home-property-list .property-card').length===2")
                results.append("card sorting covers newest, both price directions, and largest home; tap filters, price preset, live result count, and reset work")
                page.set_viewport_size({"width":390,"height":844})
                page.goto(base+"/homes-for-sale",wait_until="networkidle")
                page.get_by_role("button",name="Filters").click()
                mobile_filter=page.get_by_role("dialog",name="Filter properties")
                assert mobile_filter.is_visible()
                mobile_filter_size=page.evaluate("()=>{const r=document.querySelector('#property-filter-dialog').getBoundingClientRect();return {width:r.width,height:r.height,viewport:innerWidth,scroll:document.documentElement.scrollWidth}}")
                assert mobile_filter_size["width"]<=mobile_filter_size["viewport"] and mobile_filter_size["scroll"]<=mobile_filter_size["viewport"],mobile_filter_size
                page.screenshot(path=str(OUT/"property-filters-mobile-390.png"))
                page.get_by_role("button",name="Close filters").click()
                results.append("property filters open as a full-screen, no-overflow mobile dialog")
                page.goto(base+f"/homes/{property_id}",wait_until="networkidle")
                page.screenshot(path=str(DESIGN_OUT/"property-detail-mobile.png"))
                page.locator("#home-property-detail-content").screenshot(path=str(DESIGN_OUT/"property-detail-mobile-full.png"))
                page.set_viewport_size({"width":1280,"height":800})
                page.goto(base+f"/homes/{property_id}",wait_until="networkidle")
                evidence_disclosure=page.locator("#property-research-section .property-evidence-editor")
                evidence_disclosure.locator("summary").click()
                assert evidence_disclosure.evaluate("e=>e.open")
                page.get_by_label("Evidence title").fill("Original listing facts")
                page.get_by_label("Evidence source name").fill("Realtor listing")
                page.get_by_label("Evidence source URL").fill("https://www.realtor.ca/real-estate/harness-fixture")
                page.get_by_label("Source observation date").fill("2026-12-05")
                page.get_by_role("button",name="Add evidence").click()
                evidence_disclosure.locator("summary").click()
                assert evidence_disclosure.evaluate("e=>e.open")
                page.get_by_text("Original listing facts").wait_for()
                page.locator(".property-research-tool").filter(has_text="Due diligence").click()
                title_check=page.locator(".checklist-row").filter(has_text="Title / ownership")
                title_check.locator('input[type="radio"][value="in_progress"]').check()
                title_check.locator("details.line-more summary").click()
                page.get_by_label("Title / ownership note").fill("Request the title search")
                page.get_by_role("button",name="Save checklist item").first.click()
                page.locator("dialog.property-research-dialog[open]").get_by_role("button",name="Close Due diligence").click()
                page.locator(".property-research-tool").filter(has_text="Model matches").click()
                page.get_by_label("Related model").select_option("st-capone")
                page.get_by_label("Model match note").fill("Possible match; confirm from listing evidence.")
                page.get_by_role("button",name="Add model match").click()
                page.locator(".property-research-tool").filter(has_text="Model matches").get_by_text("1 match",exact=True).wait_for()
                page.locator(".property-research-tool").filter(has_text="Model matches").click()
                page.get_by_text("Capone · suggested · Possible match; confirm from listing evidence.").wait_for()
                page.locator("dialog.property-research-dialog[open]").get_by_role("button",name="Close Model matches").click()
                page.locator(".property-research-tool").filter(has_text="Purchase costs").click()
                page.get_by_label("Purchase cost label").fill("Home inspection")
                page.get_by_label("Cost amount in CAD").fill("650")
                page.get_by_label("Cost source URL").fill("https://www.realtor.ca/real-estate/inspection-reference")
                page.locator("fieldset").filter(has_text="Cost certainty").get_by_role("radio",name="Known",exact=True).check()
                page.get_by_role("button",name="Add cost item").click()
                page.locator(".property-research-tool").filter(has_text="Purchase costs").get_by_text("1 item · 0 unresolved",exact=True).wait_for()
                page.locator(".property-research-tool").filter(has_text="Purchase costs").click()
                page.get_by_text("Known subtotal $650").wait_for()
                page.locator("dialog.property-research-dialog[open]").get_by_role("button",name="Close Purchase costs").click()
                page.locator(".property-listing-history-launch").click()
                detail=page.locator("#home-property-detail-content")
                detail.get_by_label("MLS system",exact=True).fill("CREB")
                detail.get_by_label("MLS number",exact=True).fill("UT-55002")
                detail.get_by_label("Original listing URL").fill("https://example.org/listing/harness-relist")
                page.get_by_role("button",name="Add listing campaign").click()
                page.locator(".property-listing-history-launch").wait_for()
                page.locator(".property-listing-history-launch").click()
                assert page.locator('a[href*="realtor.ca/map#"]').count()==0
                page.get_by_role("link",name="Open original listing",exact=True).wait_for()
                assert page.get_by_role("link",name="Open original listing",exact=True).get_attribute("href")=="https://example.org/listing/harness-relist"
                results.append("HouseSigma source links open captured listings; unrelated MLS numbers do not generate broken REALTOR.ca search links")
                assert page.locator("dialog.property-research-dialog[open] .build-project-card").count()==2
                listing_snapshots=page.evaluate("async id => (await (await fetch('/api/home-properties/'+id)).json()).property.listings.map(x=>JSON.parse(x.source_snapshot_json))",property_id)
                assert len(listing_snapshots)==2 and all(snapshot.get("exa_import") for snapshot in listing_snapshots),listing_snapshots
                campaigns=page.evaluate("async id => (await (await fetch('/api/home-properties/'+id)).json()).property.listings.map(x=>({id:x.id,mls:x.mls_number}))",property_id)
                disposable=next(item for item in campaigns if item["id"]!=original_campaign_id)
                delete_listing=detail.get_by_role("button",name=f"Delete MLS {disposable['mls']}")
                page.once("dialog",lambda dialog:dialog.dismiss())
                delete_listing.click()
                assert page.evaluate("async x => (await (await fetch('/api/home-properties/'+x.id)).json()).property.listings.some(y=>y.id===x.cid)",{"id":property_id,"cid":disposable["id"]})
                page.once("dialog",lambda dialog:dialog.accept())
                detail.get_by_role("button",name=f"Delete MLS {disposable['mls']}").click()
                page.locator(".property-listing-history-launch").wait_for()
                remaining_campaigns=page.evaluate("async id => (await (await fetch('/api/home-properties/'+id)).json()).property.listings.map(x=>x.id)",property_id)
                assert remaining_campaigns==[original_campaign_id],remaining_campaigns
                results.append("listing deletion requires confirmation and removes only the selected listing campaign")
                page.locator(".property-listing-history-launch").click()
                listing_status=detail.locator('input[name^="listing-status-"][value="pending"]')
                listing_status.check(force=True)
                listing_status.locator("xpath=ancestor::form").get_by_role("button",name="Record manual update").click()
                page.locator(".property-listing-history-launch").click()
                page.get_by_text("manual_update").wait_for()
                preserved=page.evaluate("async id => (await (await fetch('/api/home-properties/'+id)).json()).property.listings",property_id)
                assert all(json.loads(item["source_snapshot_json"]).get("exa_import") for item in preserved),preserved
                page.locator("dialog.property-research-dialog[open]").get_by_role("button",name="Close Listing history").click()
                page.locator(".property-research-tool").filter(has_text="Offers").click()
                page.get_by_label("Offer amount in CAD").fill("610000")
                page.get_by_label("Offer response deadline").fill("2027-01-15")
                page.get_by_label("Offer conditions").fill("Financing; Inspection")
                page.get_by_role("button",name="Record draft offer").click()
                page.locator(".property-research-tool").filter(has_text="Offers").click()
                page.get_by_text("Conditions: Financing · Inspection").wait_for()
                page.get_by_text("Response due 2027-01-15").wait_for()
                page.get_by_text("Edit offer details",exact=True).click()
                page.get_by_label("Edit offer conditions").fill("Financing; Inspection; Insurance")
                page.get_by_role("button",name="Save offer details").click()
                page.locator(".property-research-tool").filter(has_text="Offers").click()
                page.get_by_text("Conditions: Financing · Inspection · Insurance").wait_for()
                page.locator(".checklist-row").filter(has_text="$610,000").locator('input[type="radio"][value="submitted"]').check()
                page.get_by_role("button",name="Update offer status").click()
                page.locator(".property-research-tool").filter(has_text="Offers").click()
                page.get_by_text("Status history (2)").wait_for()
                page.locator("#home-property-detail-content").screenshot(path=str(OUT / "property-detail-desktop.png"))
                page.goto(base+"/",wait_until="networkidle")
                page.locator("#home-search").fill("UT-55001")
                page.locator("#home-search-form button").click()
                page.locator(".global-search-result[href^='/homes/']").wait_for(timeout=5000)
                page.goto(base+"/homes-for-sale",wait_until="networkidle")
                page.locator("#property-import-status").click()
                page.locator("#property-import-dialog[open]").wait_for()
                page.locator("#listing-alerts summary").click()
                notification_count=page.evaluate("async()=> (await (await fetch('/api/listing-notifications')).json()).notifications.length")
                candidate_count=page.evaluate("async()=> (await (await fetch('/api/listing-candidates')).json()).total_count")
                assert page.get_by_role("button",name="Dismiss").count()==notification_count+candidate_count
                page.get_by_role("link",name="Open property review").first.click()
                page.wait_for_url(f"**/homes/{property_id}")
                page.goto(base+"/homes-for-sale",wait_until="networkidle")
                page.locator("#property-import-status").click()
                page.locator("#property-import-dialog[open]").wait_for()
                assert page.get_by_role("link",name="Open property review").count()==notification_count
                page.locator("#property-import-close").click()
                page.get_by_role("button",name="Add property").click()
                page.locator("#home-property-dialog [name=address_line]").fill("77 Comparison Way")
                page.locator("#home-property-dialog [name=city]").fill("Calgary")
                page.locator("#home-property-dialog [name=listing_url]").fill("https://example.org/listing/comparison-fixture")
                page.locator("#home-property-dialog [name=mls_system]").fill("CREB")
                page.locator("#home-property-dialog [name=mls_number]").fill("UT-COMP-77")
                page.locator("#home-property-dialog #save-home-property").click()
                page.wait_for_url("**/homes/**")
                second_property_id=page.url.rstrip("/").split("/")[-1]
                assert page.locator(".property-listing-source-link").count()==0
                assert page.get_by_role("link",name="Open original listing").get_attribute("href")=="https://example.org/listing/comparison-fixture"
                page.goto(base+f"/compare?property={property_id}",wait_until="networkidle")
                page.locator("#home-compare-options input[type=checkbox]").first.wait_for()
                assert page.locator("#home-compare-options input[type=checkbox]:checked").count()==1
                assert page.locator("#home-compare-options input[type=checkbox]:checked").get_attribute("value")==property_id
                results.append("property Compare shortcut opens the comparison workspace with that property preselected")
                page.locator(f'#home-compare-options input[value="{second_property_id}"]').check()
                page.get_by_role("button",name="Compare selected homes").click()
                page.locator("#home-comparison table").wait_for()
                assert page.locator("#home-comparison table th").count()>=3
                page.get_by_text("Core research coverage",exact=True).wait_for()
                page.screenshot(path=str(OUT/"resale-comparison-desktop.png"),full_page=True)
                page.goto(base+f"/homes/{second_property_id}",wait_until="networkidle")
                page.locator(".property-more-actions > summary").click()
                delete_property=page.get_by_role("button",name="Delete property review")
                page.once("dialog",lambda dialog:dialog.dismiss())
                delete_property.click()
                assert page.evaluate("async id => (await fetch('/api/home-properties/'+id)).status===200",second_property_id)
                page.once("dialog",lambda dialog:dialog.accept())
                delete_property.click()
                page.wait_for_url("**/homes-for-sale")
                assert page.evaluate("async id => (await fetch('/api/home-properties/'+id)).status===404",second_property_id)
                results.append("property deletion requires confirmation and removes the review")
                results.append("manual watch alerts, property comment, editable due diligence, model match, costs, listing observations, and offer transitions")
                results.append("separate resale comparison compares property facts without using model rankings")

                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(base + "/homes-for-sale", wait_until="networkidle")
                page.locator(".property-card").first.wait_for()
                view_controls = [("properties-map-view", "Map view", "property-map-mode-panel"), ("properties-cards-view", "Cards view", "property-list-mode-panel"), ("properties-table-view", "Table view", "property-table-mode-panel")]
                view_control_boxes=[]
                for control_id, accessible_name, panel_id in view_controls:
                    control = page.locator(f"#{control_id}")
                    assert control.get_attribute("aria-label") == accessible_name
                    assert control.locator("svg.property-view-icon").count() == 1
                    box = control.bounding_box()
                    assert box and box["width"] >= 44 and box["height"] >= 48, (control_id, box)
                    view_control_boxes.append(box)
                    assert control.locator(".property-view-label").evaluate("e=>getComputedStyle(e).display==='none'")
                assert max(box["y"] for box in view_control_boxes)-min(box["y"] for box in view_control_boxes)<=1,view_control_boxes
                for control_id, _, panel_id in view_controls:
                    page.locator(f"#{control_id}").click()
                    assert page.locator(f"#{control_id}").get_attribute("aria-pressed") == "true"
                    assert page.locator(f"#{panel_id}").is_visible()
                page.locator("#properties-cards-view").click()
                mobile_targets=[("Search",page.locator(".properties-search-slot .workspace-search button")),("Compact density",page.locator("[data-property-card-size=compact]")),("Comfortable density",page.locator("[data-property-card-size=comfortable]")),("Filters",page.locator("#property-open-filters")),("Sort",page.locator("#property-card-sort")),("Favorite",page.locator("#home-property-list .property-card-favorite").first)]
                for name,target in mobile_targets:
                    box=target.bounding_box()
                    assert box and box["width"]>=44 and box["height"]>=44,(name,box)
                mobile_icon_audit=page.evaluate("""()=>{
                  const facts=[...document.querySelectorAll('#home-property-list .property-card-fact')];
                  const viewIcons=[...document.querySelectorAll('.properties-toolbar .property-view-icon')];
                  return {
                    labels:viewIcons.map(svg=>svg.closest('button')?.getAttribute('aria-label')),
                    viewIconSizes:viewIcons.map(svg=>({width:svg.getBoundingClientRect().width,height:svg.getBoundingClientRect().height,stroke:svg.getAttribute('stroke-width')})),
                    factIcons:facts.map(f=>({label:f.getAttribute('aria-label'),shortLabel:f.dataset.shortLabel,icon:f.querySelector('svg')?.getBoundingClientRect().width,textSize:parseFloat(getComputedStyle(f).fontSize)})),
                    cardHasTextStatus:[...document.querySelectorAll('#home-property-list .property-state-badge')].some(el=>el.textContent.trim().length>0),
                    sortVisibleLabel:document.querySelector('.property-card-sort span')?.checkVisibility()
                  }
                }""")
                assert mobile_icon_audit["labels"]==["Map view","Cards view","Table view"],mobile_icon_audit
                assert all(22<=item["width"]<=26 and item["width"]==item["height"] and item["stroke"]=="1.8" for item in mobile_icon_audit["viewIconSizes"]),mobile_icon_audit
                assert {"stories","bd","ba"}.issubset({fact["shortLabel"] for fact in mobile_icon_audit["factIcons"]}),mobile_icon_audit
                assert all(fact["icon"]>=16 and fact["textSize"]>=12 for fact in mobile_icon_audit["factIcons"]),mobile_icon_audit
                assert mobile_icon_audit["cardHasTextStatus"] and mobile_icon_audit["sortVisibleLabel"],mobile_icon_audit
                results.append("mobile property controls use consistent semantic icons, visible metric cues, readable fact labels, and 44px touch targets")
                page.locator("#property-import-status").click()
                mobile_import=page.locator("#property-import-dialog")
                mobile_import.wait_for(state="visible")
                mobile_import_geometry=mobile_import.evaluate("e=>{const b=e.getBoundingClientRect();return {width:b.width,height:b.height,viewportWidth:innerWidth,viewportHeight:innerHeight,scrollWidth:e.scrollWidth,clientWidth:e.clientWidth}}")
                assert mobile_import_geometry["width"]==mobile_import_geometry["viewportWidth"] and mobile_import_geometry["height"]>=800 and mobile_import_geometry["scrollWidth"]<=mobile_import_geometry["clientWidth"],mobile_import_geometry
                page.locator("#property-import-close").click()
                results.append("mobile import inbox opens full-screen without horizontal overflow")
                page.screenshot(path=str(OUT / "homes-mobile-390.png"), full_page=True)
                page.set_viewport_size({"width":320,"height":780})
                compact_width_audit=page.evaluate("""()=>{const area=document.querySelector('#home-property-list .property-card-fact[data-metric="sq ft"] span'),input=document.querySelector('.properties-search-slot #global-search'),canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');ctx.font=getComputedStyle(input).font;const style=getComputedStyle(input),placeholderWidth=ctx.measureText(input.placeholder).width;return {viewport:innerWidth,scroll:document.documentElement.scrollWidth,viewButtons:[...document.querySelectorAll('.properties-toolbar .property-view-switch button')].map(b=>({y:b.getBoundingClientRect().y,height:b.getBoundingClientRect().height})),sortLabelVisible:document.querySelector('.property-card-sort span')?.checkVisibility(),sortControl:document.querySelector('#property-card-sort').getBoundingClientRect().toJSON(),areaText:area?.textContent.trim(),areaOverflow:area?area.scrollWidth>area.clientWidth:false,placeholderFits:placeholderWidth<=input.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight)}}""")
                assert compact_width_audit["scroll"]<=compact_width_audit["viewport"],compact_width_audit
                assert max(item["y"] for item in compact_width_audit["viewButtons"])-min(item["y"] for item in compact_width_audit["viewButtons"])<=1,compact_width_audit
                assert compact_width_audit["sortLabelVisible"] and compact_width_audit["sortControl"]["height"]>=44,compact_width_audit
                assert compact_width_audit["areaText"]=="2,300 sq ft" and not compact_width_audit["areaOverflow"],compact_width_audit
                assert compact_width_audit["placeholderFits"],compact_width_audit
                page.screenshot(path=str(OUT/"homes-mobile-320.png"),full_page=True)
                page.set_viewport_size({"width":390,"height":844})
                page.get_by_role("button",name="Open 55 Harness Avenue property review").click()
                page.locator("#home-property-modal").wait_for(state="visible")
                assert f"property={property_id}" in page.url
                page.wait_for_selector("#home-property-modal-content .property-detail-heading h1")
                page.locator("#home-property-modal-content").screenshot(path=str(OUT/"property-detail-top-mobile-390.png"))
                modal_url=page.url
                page.locator("#home-property-modal-content").get_by_role("button",name="Edit property").click()
                mobile_editor=page.locator("dialog.property-edit-dialog")
                mobile_editor.wait_for(state="visible")
                editor_geometry=mobile_editor.evaluate("e=>{const names=['.property-edit-form','.property-edit-workspace','.form-workspace-nav','.form-workspace-main','.property-edit-group','.property-edit-context'];return {left:e.getBoundingClientRect().left,right:e.getBoundingClientRect().right,viewport:innerWidth,document:document.documentElement.scrollWidth,boxes:names.map(s=>{const n=e.querySelector(s),r=n?.getBoundingClientRect();return {selector:s,left:r?.left,right:r?.right,width:r?.width}})}}")
                assert editor_geometry["left"]>=0 and editor_geometry["right"]<=editor_geometry["viewport"] and editor_geometry["document"]<=editor_geometry["viewport"] and all(box["left"]>=0 and box["right"]<=editor_geometry["viewport"] for box in editor_geometry["boxes"] if box["left"] is not None),editor_geometry
                nav_geometry=mobile_editor.locator(".property-edit-workspace .form-workspace-nav").evaluate("e=>({width:e.clientWidth,scroll:e.scrollWidth,display:getComputedStyle(e).display,overflow:getComputedStyle(e).overflowX,editorWidth:e.closest('.property-edit-workspace').clientWidth})")
                assert nav_geometry["width"]<=nav_geometry["editorWidth"] and nav_geometry["display"]=="flex" and nav_geometry["overflow"]=="auto",nav_geometry
                mobile_editor.get_by_role("button",name="Home basics").click()
                assert mobile_editor.locator('[name="loft"][type="radio"]').count()==3
                page.screenshot(path=str(OUT/"property-edit-mobile-390.png"))
                mobile_editor.get_by_role("button",name="Close property editor").click()
                mobile_editor.wait_for(state="hidden")
                results.append("mobile property editor uses horizontally navigable sections, visible Loft choices, and no horizontal overflow")
                page.get_by_role("navigation",name="Property page sections").get_by_role("link",name="Activity").click()
                assert page.locator("#home-property-modal").evaluate("e=>e.open")
                assert page.url==modal_url
                results.append("property section navigation keeps the modal open and preserves its URL; modal targets remain reachable")
                action_probe=page.evaluate("()=>{const b=document.createElement('button');b.className='btn btn-outline-danger';window.decorateHarmonyAction(b,'Delete property review');return b.querySelectorAll('svg.action-icon').length}")
                assert action_probe==1
                page.locator("#home-property-modal-content .property-listing-history-launch").click()
                mobile_history=page.locator("#home-property-modal-content dialog.property-research-dialog[open]")
                mobile_dialog_geometry=mobile_history.evaluate("e=>{const r=e.getBoundingClientRect();return {width:r.width,height:r.height,viewport:innerWidth,viewportHeight:innerHeight,scroll:e.scrollWidth,client:e.clientWidth}}")
                assert mobile_dialog_geometry["width"]<=mobile_dialog_geometry["viewport"] and mobile_dialog_geometry["height"]<=mobile_dialog_geometry["viewportHeight"] and mobile_dialog_geometry["scroll"]<=mobile_dialog_geometry["client"],mobile_dialog_geometry
                assert mobile_history.get_by_text("Retrieved by Exa",exact=False).is_visible()
                mobile_history.get_by_role("button",name="Close Listing history").click()
                page.locator("#home-property-modal-content .property-activity-section").screenshot(path=str(OUT/"property-activity-mobile-390.png"))
                mobile_tiles=page.locator("#home-property-modal-content .property-research-tool")
                assert mobile_tiles.count()==4
                mobile_tile_sizes=mobile_tiles.evaluate_all("els=>els.map(e=>{const r=e.getBoundingClientRect(),t=e.querySelector('strong');return {height:r.height,title:t.textContent.trim(),clipped:t.scrollWidth>t.clientWidth}})")
                assert all(item["height"]>=44 and not item["clipped"] for item in mobile_tile_sizes),mobile_tile_sizes
                for tile in mobile_tiles.all():
                    tile.click()
                    assert page.locator("#home-property-modal-content dialog.property-research-dialog[open]").is_visible()
                    page.locator("#home-property-modal-content dialog.property-research-dialog[open] .property-research-dialog-close").click()
                results.append("mobile research tiles remain readable, meet touch-target height, and open/close their named dialogs")
                width_check = page.evaluate("({viewport: innerWidth, scroll: document.documentElement.scrollWidth})")
                assert width_check["scroll"] <= width_check["viewport"], width_check
                page.screenshot(path=str(OUT / "property-mobile-390.png"), full_page=True)
                results.append("mobile list drills into property; 390px has no horizontal page overflow")

                page.set_viewport_size({"width": 195, "height": 844})
                zoom_check = page.evaluate("({viewport:innerWidth,content:[...document.querySelectorAll('.property-detail-heading,.property-detail-content,#property-comments')].filter(e=>e.checkVisibility()).map(e=>({name:e.id||e.className,right:Math.round(e.getBoundingClientRect().right),width:Math.round(e.getBoundingClientRect().width)}))})")
                assert zoom_check["content"] and all(item["right"] <= zoom_check["viewport"] for item in zoom_check["content"]), zoom_check
                page.keyboard.press("Tab")
                focused = page.evaluate("!!document.activeElement && document.activeElement !== document.body")
                assert focused
                results.append("195px effective width (200% zoom proxy) and keyboard focus remain operable")

                # Link integrity UAT: inspect each rendered destination across every
                # primary workspace and representative entity detail. Test internal
                # destinations using the authenticated browser context, and verify
                # fragment links resolve to real content on their target page.
                page.set_viewport_size({"width": 1280, "height": 800})
                link_routes = ["/", "/build-new", "/homes-for-sale", "/compare", "/builders",
                    "/models", "/favorites", "/contacts", "/configure", "/community",
                    "/lots", "/records", "/research", "/models/st-capone",
                    f"/homes/{property_id}", f"/homes/{candidate_property_id}", project_url.removeprefix(base)]
                scanned_links = []
                for source_route in dict.fromkeys(link_routes):
                    page.goto(base + source_route, wait_until="domcontentloaded")
                    page.wait_for_timeout(150)
                    anchors = page.locator("a").evaluate_all("els => els.map((a,index) => ({index,href:a.href, raw:a.getAttribute('href'), text:(a.innerText||a.getAttribute('aria-label')||'').trim(), target:a.target, rel:a.rel, visible:!!(a.offsetWidth||a.offsetHeight||a.getClientRects().length)}))")
                    for anchor in anchors:
                        anchor["visible"] = page.locator("a").nth(anchor["index"]).is_visible()
                        if not anchor["raw"]:
                            if anchor["visible"]:
                                errors.append(f"Visible link without href at {source_route}: {anchor['text'][:90]}")
                            continue
                        scanned_links.append({**anchor, "source": source_route})
                same_origin = []
                external_links = []
                fragments = []
                checked_targets = set()
                for item in scanned_links:
                    raw = item["raw"].strip()
                    if raw.startswith(("mailto:", "tel:", "javascript:")):
                        continue
                    parsed = page.evaluate("u => {const x=new URL(u,location.href);return {origin:x.origin,here:location.origin,path:x.pathname+ x.search+ x.hash,hash:x.hash}}", item["href"])
                    if parsed["origin"] != base:
                        if parsed["origin"] not in ("null", ""):
                            external_links.append(item)
                            assert parsed["path"].split("#", 1)[0], item
                            if item["target"] == "_blank":
                                assert "noopener" in item["rel"].lower() or "noreferrer" in item["rel"].lower(), item
                        continue
                    if parsed["hash"]:
                        fragments.append((item, parsed))
                    # Link targets are also requested directly so server-side
                    # redirects, auth gates, and missing routes are included.
                    if parsed["path"] not in checked_targets:
                        response = page.request.get(base + parsed["path"], timeout=10000)
                        assert response.status < 400, {"source": item["source"], "text": item["text"], "href": parsed["path"], "status": response.status}
                        checked_targets.add(parsed["path"])
                    same_origin.append((item, parsed))
                # Open each distinct same-origin destination in the authenticated
                # browser. This exercises the actual rendered page route for every
                # distinct anchor target while the existing journey UAT exercises
                # in-page click handlers and modal actions.
                opened_destinations = set()
                download_prefixes = ("/export/", "/asset/", "/media/", "/purchase-media/", "/static/")
                for item, parsed in same_origin:
                    dest = parsed["path"]
                    if dest in opened_destinations or dest.startswith(download_prefixes) or parsed["hash"]:
                        continue
                    opened_destinations.add(dest)
                    response = page.goto(base + dest, wait_until="domcontentloaded")
                    assert response and response.status < 400, {"source": item["source"], "text": item["text"], "expected": dest, "status": response.status if response else None}
                    assert page.url.removeprefix(base).split("#", 1)[0] == dest.split("#", 1)[0], {"source": item["source"], "text": item["text"], "expected": dest, "actual": page.url.removeprefix(base)}
                # In-page anchors need actual targets, including anchors on detail
                # pages reached through direct links.
                checked_fragments = set()
                for item, parsed in fragments:
                    fragment_id = parsed["hash"][1:]
                    key = (parsed["path"].split("#", 1)[0], fragment_id)
                    if key in checked_fragments or not fragment_id:
                        continue
                    checked_fragments.add(key)
                    page.goto(base + parsed["path"], wait_until="domcontentloaded")
                    target_exists = page.evaluate("id => !!document.getElementById(decodeURIComponent(id))", fragment_id)
                    assert target_exists, {"source": item["source"], "text": item["text"], "fragment": parsed["path"]}
                assert scanned_links, "No links were found during the route audit"
                results.append(f"site link audit: checked {len(scanned_links)} rendered links across {len(set(link_routes))} routes; {len(checked_targets)} distinct internal destinations returned successfully, {len(opened_destinations)} opened in the browser, {len(checked_fragments)} fragments resolved, {len(external_links)} external links validated")
                browser.close()
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
        report = {"status": "pass" if not errors and results else "fail", "run_at": datetime.now(timezone.utc).isoformat(), "isolated_data_dir": True, "exa_provider_mode": "mocked; run harness/exa_provider_smoke.py with credentials for live request validation", "steps": results, "page_errors": errors, "screenshots": [p.name for p in OUT.glob("*.png")]}
        (OUT / "uat-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
