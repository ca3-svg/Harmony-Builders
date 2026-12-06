# LotWorks harness

Start with [`RESEARCH-PLAN.md`](RESEARCH-PLAN.md). This tool is a local evidence
processor; it does not fetch the live site, invoke undocumented endpoints, or
modify application data.

The source inventory supplied on 2026-12-06 is retained in
[`source-discovery-2026-12-06.json`](source-discovery-2026-12-06.json). It lists
the indexed NuVista/Harmony map as a lead only: all-builder and all-phase
coverage are unknown. It also marks API/export/webhook claims as provisional
unless supported by official documentation.

## Prepare a run

1. Record the approval scope and obtain the Harmony Embed API/export docs using
   [`REQUEST-TO-LOTWORKS.md`](REQUEST-TO-LOTWORKS.md).
2. Capture the public map at desktop/mobile sizes and record the map's visible
   filters, legend, lot detail fields, and counts.
3. If useful for mapping observed network behavior, export a browser HAR for
   the public page. Do not include login sessions. Review/redact cookies,
   authorization values, and personal information before processing. The HAR
   inventory tool strips URL query values and header values from its report,
   but the original HAR remains sensitive and should stay local.
4. Use a vendor-authorized GeoJSON export and adapt `field-map.example.json` to
   exact source field names. The example names are not claims about LotWorks'
   schema.

## Commands

```bash
python harness/lotworks/lotworks_harness.py --help
python harness/lotworks/lotworks_harness.py analyze-har --har /local/redacted.har --output .harness/lotworks/har-inventory.json
python harness/lotworks/lotworks_harness.py normalize --geojson /local/authorized.geojson --field-map harness/lotworks/field-map.example.json --source-url 'https://maps.lotworks.ca/maps/your-map/' --output .harness/lotworks/snapshot-001.geojson
python harness/lotworks/lotworks_harness.py report --geojson .harness/lotworks/snapshot-001.geojson --output .harness/lotworks/report-001.json
python harness/lotworks/lotworks_harness.py diff --before .harness/lotworks/snapshot-001.geojson --after .harness/lotworks/snapshot-002.geojson
```

The `report` command's `technical_gate` covers stable IDs, duplicates,
required fields, and basic GeoJSON coordinate shape. It does not validate
polygon topology, source truth, status accuracy, CRS suitability, or whether a
price is current. Its `accuracy_gate` is always `NOT_EVALUATED`; human source
comparison and independent review are mandatory. Unknown values remain
unknown. Do not use sample field aliases as a substitute for vendor docs.

All run artifacts belong under `.harness/lotworks/`, which is git-ignored.

## Public inventory tracker

Harmony's official page embeds [the Harmony community map](https://qcmaps.lotworks.ca/maps/harmony/).
The browser loads JSON map settings and a Carto-style map layer configuration.
Interactive tiles are UTFGrid JSON. Their lot records contain a stable
`unitid`, status code, and a GeoJSON polygon encoded inside a JSON string.
Phase label tiles, rendered overlays, and the Google basemap are separate.
Selecting a lot loads an individual JSON detail response. The public panel
template has no price field, and the sampled response had no price.

Run from the repository root with Python Playwright and Chromium installed.

```bash
python harness/lotworks/track_inventory.py capture
python harness/lotworks/track_inventory.py history
python harness/lotworks/track_inventory.py latest > .harness/lotworks/harmony-latest.geojson
```

Each capture opens the public map and moves the pointer across the initial
viewport. Chromium makes the ordinary map requests. The tracker expects all
20 baseline tiles and keeps one record per stable lot ID. The fixed footprint
covers the map's observed default extent. New phases beyond it, omitted lots,
and future map layout or tile host changes require a fresh review. A missing
lot stays a missing observation. A release requires a transition from Coming
Soon to Available. A lot appearing for the first time is reported separately.

Optional `capture --detail-point X Y` repeats a normal click in the 1280×900
map viewport and retains supported public detail fields for the lot the map
opens. Use repeated flags for selected lots. Coordinates can select a
different lot after the map moves or zooms. The tracker associates details by
the response's lot ID. Available builder or feature image references remain
URLs. The product map layers the public Harmony community-plan tiles served by
LotWorks/Qualico over OpenStreetMap road-and-water tiles. The frame extends one
tile west and two tiles east of the parcel footprint to show the wider plan and
its lakes, streets, parks, and nearby context. Lot outlines and status colors
remain the live app's own GeoJSON layer. Both basemaps load only while the map
is visible, with source attribution. The LotWorks inventory capture remains
separate from those map imagery tiles.

At zoom-in levels, the map loads only the visible road and Harmony-plan tiles
at native zoom 16–18. It leaves the current tiles in place while sharper tiles
load, then swaps them in; lower-resolution tiles remain underneath when a
sharper request fails.

The two tile sources receive the visitor's network address and requested map
extent. LotWorks plan images may resolve to blank tiles outside their published
coverage; the OSM underlay continues to provide general context there.

For price tracking, supply `capture --prices /private/prices.json` on each
priced observation. Use an authorized source and a JSON object keyed by the
exact public lot IDs, with CAD prices as numbers or strings. A missing price
is allowed. A price change requires two consecutive captures with reported
prices for that lot. The public source currently provides status tracking.
Prices require a separate input.

Snapshots and events are recorded together in local SQLite. The first capture
establishes the baseline without creating release alerts. Each subsequent
capture records observed transitions for holds, sales, releases and other
status changes. This command runs once per invocation.

## Automated acceptance and feedback

Run from the repository root.

```bash
python harness/lotworks/uat_inventory.py converge
```

The harness exercises release, hold, sale, price change and failed captures in
an isolated database, then opens the live public map in Chromium. It verifies
the configured tile footprint, lot IDs, geometry, legend mapping, and a
sampled lot address against the rendered details panel. It retries transient
capture failures or a missing detail sample with two attempts by default and a
maximum of three total attempts via `--attempts`. Deterministic failures stop
the run with a list of failed checks. The command writes the evidence and
decision to the private ledger and returns a nonzero exit status if blocked.
A passing run with no open blockers records automated acceptance.

The current gate covers the configured public viewport, sampled lot details
and change tracking with supplied prices. Community-wide detail coverage, a
verified live price feed, and scheduled refresh remain separate milestones.

Give feedback in the Codex conversation or record it against the run ID
returned by the harness.

```bash
python harness/lotworks/uat_inventory.py feedback 3 --case detail --priority issue --by 'Reviewer' --note 'Describe the gap and expected behavior'
python harness/lotworks/uat_inventory.py status 3
```

Codex uses the backlog and failed checks to choose a fix and reruns the gate.
For a blocker, record its retest on a newer run with passing checks and rerun
`converge` for a new acceptance decision. The script retries capture and
records the outcome. Codex handles code changes and verifies the fix against
the reported behavior. The legacy review commands remain available for
historical entries. The automated command needs no human sign-off.

```bash
python harness/lotworks/uat_inventory.py retest 4 --feedback-id 1 --result fixed --by 'Codex' --note 'Record the check and its result'
```

The local review ledger is `.harness/lotworks/uat.sqlite`.

## Capture every Harmony lot detail

The full-community capture currently returns **1,572 records** from the map's
Harmony community layer. It includes a unique lot ID, street address, lot
status and polygon for every returned record, plus builder and phase when
present. It also captures the lot attributes exposed by the map's public
detail fields. The capture reported 43 records without a builder assignment
and no lot prices. A blank value means the map response did not supply it.

```bash
python harness/lotworks/capture_full_details.py
```

The script opens the public Harmony map in Chromium, queries the same
read-only public map data service used by the page, and writes
`.harness/lotworks/harmony-all-lots.geojson`. The automated acceptance command
refreshes and validates this full-community file on each run. It checks the
response count, IDs, unique addresses, polygon validity and missing fields
before accepting the result.

For realtor listing matches, normalize the street address and compare it to
the captured `address` field. If there is no unique exact match, keep the
listing unmatched for review. Use coordinates/polygon containment as a
secondary check only when the listing page provides reliable coordinates.

### Product acceptance after the independent review

The `converge` exit status now represents product acceptance. Inspect
`inventory_state`, `interactive_map_state`, `history_coverage` (within evidence)
and `remaining` independently. Previously accepted capture runs retain their
historical decision. They have no interactive browser evidence.

The browser signs in to a disposable local app and visits the lots directory
and a saved property at 1280px and 390px. Screenshots stay in
`.harness/lotworks/map-uat/`. The UAT adapter in `uat_map.py` uses stable
map element identifiers, accessible control names, and a fixture response
for ambiguous addresses. It verifies all captured lot IDs, filters, pointer
and keyboard navigation, search/selection, contextual address matching,
saved-property links, map centering, 2D rotation, OSM attribution and tile
loading, zoomed responsive layout, and browser errors. Run with fixture tiles
for repeatable browser acceptance; `python harness/lotworks/uat_map.py
--live-tiles` also checks the live OSM tile service. The shared map component
is mounted on both the lots directory and property detail pages.
`converge` still remains blocked when the history tracker and full-detail
capture do not cover the same set of lot IDs; interactive-map acceptance is
reported separately from that coverage gap.
