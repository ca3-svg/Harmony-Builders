# Harness change record

- **ID/date:** LOTWORKS-HARNESS-001 / 2026-12-06
- **Issue:** The `/lots` experience currently links out to Harmony's live LotWorks map but does not provide a source-backed lot inventory/geometry feed. A reliable in-app replication needs a documented source contract, provenance, freshness, and an accuracy gate.
- **Baseline:** No LotWorks-specific research harness, lot map source inventory, or independent acceptance gate existed in the repository. Existing app and product plans remain untouched. On 2026-12-06, the user supplied a source discovery export reporting official embed docs and an indexed NuVista Harmony map; no vendor API contract or complete community inventory was included.
- **Hypothesis:** A local deterministic capture/normalize/report/diff workflow that consumes only vendor-authorized data will make completeness, provenance, duplicates, and change visible; independent visual and source spot checks will prevent schema-valid data from being misrepresented as accurate.
- **Smallest change:** Add a separate LotWorks research plan and standard-library CLI for user-exported HAR inventory, authorized GeoJSON normalization, structural quality reports, and stable-ID snapshot diffs. Add usage and permission guidance.
- **Predicted benefit:** Repeatable research evidence and an explicit stop point before any application data write or map redesign.
- **Risks/limits:** No LotWorks Embed API docs or authorized structured Harmony export were available in this change. The provided field map uses illustrative keys only. The CLI does not fetch the public map, perform deep polygon topology validation, download images, certify values, or write application data.
- **Evaluation slice:** No vendor-approved GeoJSON/HAR fixture is included, and this harness has not been run against Harmony source data. Before data ingestion, run deterministic fixture checks for status aliasing, unknown status, duplicate IDs, malformed geometry, query/header redaction, and snapshot diffs; then compare export counts and sampled lots with contemporaneous public map observations.
- **Versions/config:** Python standard library only; capture output is configured under `.harness/lotworks/` and ignored by Git.
- **Metrics:** Feature and status count reconciliation, stable ID coverage, geometry shape validity, duplicate keys, per-field coverage, image references, human-verified sample agreement, and snapshot freshness/change count.
- **Independent review:** Pending. No independent source accuracy review has been performed.
- **Decision:** MODIFY / provisional. Harness scaffolding is ready; accuracy certification is blocked on LotWorks source documentation/export and independent review.
- **Approval:** User reports personal-use approval. Scope of API calls, retention, and image copying should be recorded from the approval and confirmed in vendor docs before automated access or copying binaries.
- **Reconsideration:** Update the harness when LotWorks supplies its Embed API contract, an export, update method, or image policy; remove any field assumptions contradicted by that contract. Verify whether the indexed NuVista map covers one builder or the full community before using it for completeness counts.

## Follow-up LOTWORKS-HARNESS-002

- **Date:** 2026-12-06
- **Issue:** The user clarified that the target includes an interactive duplicate of the map experience and reusable contextual maps, not only inventory research.
- **Baseline:** Full community snapshot captured with 1,572 records. The existing app has a text-only lots directory and no reusable map module.
- **Change:** Extend the plan with implementation, browser UAT, and convergence phases for pan/zoom, selectable polygons, filters, address matching, property-page linking, accessibility, and mobile layout.
- **Decision:** MODIFIED / product implementation remains outstanding. The inventory UAT cannot certify the interactive map until the L6-L8 acceptance gates pass.
- **Review:** Pending after map module implementation.

## Follow-up LOTWORKS-HARNESS-003

- **Date:** 2026-12-06
- **Issue:** The initial lot map had no road/water context and users asked whether they could rotate the view.
- **Change:** Add an OpenStreetMap basemap with visible attribution, issue-report link, in-view tile loading, browser caching, strict-origin tile referrers, a clear unavailable state, and 15-degree 2D rotation buttons/keyboard controls.
- **Verification:** Fixture and live OpenStreetMap browser UAT both accepted at 1280px and 390px. UAT checked tile responses, Referer, attribution, rotation and keyboard control in addition to the prior lot interactions. A single sample tile request also returned HTTP 200 during research.
- **Trade-off:** Basemap tiles are a third-party network request. OpenStreetMap's tile provider receives the visitor's network address and the map extent; the raster background is unavailable offline, while lot polygons continue working.
- **Decision:** ACCEPT for the family map. Standard OSM tiles are best-effort and the map retains a neutral background if they fail.

## Follow-up LOTWORKS-HARNESS-004

- **Date:** 2026-12-06
- **Issue:** The official Harmony map showed substantially more detailed community imagery and more surrounding context than the app's OSM-only background.
- **Finding:** The public map loads a LotWorks/Qualico Harmony phase-map tile layer at zoom 15 on top of its general basemap. The exposed phase tiles show the internal street layout, lakes, parks, and community plan; the app previously framed only the lot-polygon extent.
- **Change:** Layer the publicly served Harmony plan tiles over the OSM road-and-water context and widen the map frame to the observed community-plan footprint (seven tile columns by four rows). Lot polygons remain separately rendered and interactive from the app's GeoJSON.
- **Verification:** Fixture and live-tile UAT accepted at 1280px and 390px. Tests verify LotWorks plan tile requests, 28 tile coverage, both source attributions, referrer headers, loading state, desktop/mobile layout, and existing lot interactions.
- **Trade-off:** The plan layer adds third-party tile requests and can load blank around the plan's coverage boundary; the OSM underlay remains visible where the plan has no tile artwork. Both providers see the visitor's IP address and map extent.
- **Decision:** ACCEPT for the personal Harmony research map under the user's stated permission. Keep the layer optional through the map tile URL configuration and retain the OSM fallback.

## Follow-up LOTWORKS-HARNESS-005

- **Date:** 2026-12-06
- **Issue:** Background tiles blurred when users zoomed in because the map continued enlarging the original zoom-15 raster tiles.
- **Change:** At map zoom levels 2, 4, and 8, request native zoom-16, -17, and -18 road and Harmony-plan tiles for only the visible extent. Keep existing imagery visible until the new tile set is ready, then crossfade it in. Retain lower-resolution tiles underneath as a fallback.
- **Verification:** Fixture and live-tile browser UAT accepted at 1280px and 390px. Both modes confirm zoom-16 and zoom-17 requests, visible plan tiles, no page errors, and continued lot selection/rotation/pan behavior. Zoom-18 request behavior follows the same bounded tile path and remains limited by the map's maximum zoom.
- **Trade-off:** Zoomed browsing creates additional third-party requests for the viewport, and provider blank/error tiles may leave some context at its lower-resolution fallback. Both providers receive the visitor's IP address and map extent.
- **Decision:** ACCEPT for the personal Harmony research map. Continue to use native public tile levels from the existing sources; do not add another map library or paid tile service.
