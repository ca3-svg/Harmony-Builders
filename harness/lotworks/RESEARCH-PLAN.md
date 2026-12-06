# LotWorks Harmony Map Research Harness

## Purpose and scope

This is a separate, local-only workstream to document and reproduce the Harmony
lot map accurately for the Munzil family. It covers the map's visible behavior,
lot inventory, status and filters, spatial geometry, displayed details, and
image references. It does not change the app's `/lots` route or import map data
into the application database.

The public Harmony site embeds the community map at
`https://qcmaps.lotworks.ca/maps/harmony/`. Chromium observation on 2026-12-06
confirmed JSON map settings, UTFGrid JSON containing lot IDs and GeoJSON
polygons, and a separate detail response triggered by lot selection. The
NuVista map is a separate lead. See the tracker runbook for current inventory
coverage and the priced export option.

The user reports personal-use approval. Retain observations and data in the
private family workspace. The capture reads responses generated during ordinary
map interaction. A vendor export remains a path to full detail and price
coverage, and LotWorks offers Embed API documentation on request.

## Product identity and relationships

Treat each LotWorks lot as a distinct land inventory record. Do not conflate a
vacant lot with a resale listing, a completed property, or a house model.

```text
Community → Lot → (Builder assignment, Model/build option, Property/Listing)
                     └→ status observations, image references, source evidence
```

Status belongs to a time-stamped source observation. Preserve LotWorks' raw
status label and map color; normalize only into `available`, `hold`, `sold`, or
`unknown` when the source meaning is clear. Unknown status must never become
available by default. Keep LotWorks geometry separate from county parcel data;
link parcel/address records only when a stable key or human-reviewed match
supports it.

## Workflow

1. **Authorization and source contract** — save the approval scope, community
   identifier, public map URL, and any LotWorks Embed API/export documentation
   in the private run record. Ask support for the API docs and a permitted
   structured export (GeoJSON or equivalent), status definitions, stable lot
   identifiers, image usage/retention rules, update cadence, and whether the
   API supports status-change timestamps or webhooks. Verify whether the
   NuVista-branded Harmony map is one builder's inventory or community-wide;
   do not assume it covers all builders or phases.
2. **Baseline observation** — capture desktop and mobile screenshots and
   manually record map controls, filters, legends, lot selection panel fields,
   interactions, and the visible lot/status counts. Record observation time
   and map URL. Use a user-operated browser DevTools HAR export only to
   understand requests needed to render the public map; redact cookies,
   authorization headers, and query values before retaining it.
3. **Approved source discovery** — identify the map iframe and its public
   assets. Map interaction notes and request inventory are evidence, not proof
   of an undocumented endpoint being an allowed data interface. Do not replay
   hidden/private calls, enumerate identifiers, bypass access controls, or
   evade rate limits. Obtain vendor documentation for any programmatic reads.
4. **Structured capture** — ingest a vendor-provided export or response from a
   documented public Embed API. Preserve the raw source artifact unchanged;
   write a normalized GeoJSON copy plus a manifest and field mapping. Keep
   image URLs and attribution. Download images only when the recorded approval
   explicitly permits it.
5. **Data quality review** — run deterministic schema, provenance, geometry,
   duplicate, and coverage checks. Report unknown/unmapped source fields rather
   than discarding them. Compare lot counts and status counts to the map at the
   same observation time.
6. **Independent spot checks** — select lots across every status, phase, and
   builder. Compare identity, status, geometry placement, address/lot number,
   dimensions, price, assigned builder/model, photos, and filters against the
   visible map and source export. Record screenshots or evidence references.
7. **Change and freshness review** — capture a second snapshot after a known
   source update or appropriate interval. Diff by stable lot ID; report added,
   removed, changed, and stale records. Never overwrite source snapshots.
8. **Promotion decision** — only after all hard gates pass, propose a separate
   app integration plan. Keep map embed fallback available. Do not claim a live
   sync unless a documented interface and repeatable freshness check prove it.

## Data contract

Each normalized Feature should retain its exact input properties under
`source_properties` and include:

| Field | Rule |
| --- | --- |
| `lot_key` | Stable LotWorks ID, otherwise explicitly marked provisional and not used for automated merge |
| `community` | Exact source community label/ID |
| `status_raw` | Verbatim source status |
| `status` | `available`, `hold`, `sold`, or `unknown`; no unsupported inference |
| `lot_number`, `address` | Nullable; preserve source representation |
| `lot_type`, `area`, `price` | Nullable, with original units/currency retained in source fields |
| `builder`, `model` | Nullable source associations; do not guess model links |
| `image_refs` | URL plus source/attribution metadata when available |
| `geometry` | Original valid GeoJSON geometry; record CRS/source declaration |
| `_provenance` | Source URL, capture time, source type/version, raw artifact hash, and field mapping version |

Unmapped fields stay available under `source_properties`. Missing values stay
null and appear as gaps in reports. Each snapshot is append-only.

## Acceptance gates

The run is **not complete** until all are true:

- Approval and permitted data/image use are recorded for personal use.
- LotWorks source contract is documented; every automated field comes from a
  documented export/API or otherwise approved source.
- All features have stable unique keys, valid geometry, status with explicit
  unknown handling, and per-snapshot provenance.
- Source and normalized feature totals reconcile; status and phase totals match
  a contemporaneous map observation, or every discrepancy is dispositioned.
- Duplicate candidates are reported and resolved or explicitly retained as
  distinct lots with evidence.
- Field coverage is reported for address, lot number, lot type, area, price,
  builder/model assignment, and image references; absence is not silently
  counted as complete.
- Visual and data spot checks cover every status, phase, and represented
  builder, including keyboard-accessible lot selection and mobile layout.
- A second snapshot produces a reviewed diff and a freshness result.
- Independent reviewer signs off on evidence; the harness cannot certify its
  own source accuracy merely because the schema is valid.

Schema validity is a technical check, not proof that source values are true.
Visual inspection alone is not a complete or live inventory.

## Interactive map replication requirements

The tracked product outcome is a reusable in-app map, not only a data export.
The interface should use the captured GeoJSON for lot polygons, retain the
LotWorks status meanings and colors, and provide pan, zoom, 2D rotation, reset,
filters, lot selection, and a detail summary. Add OpenStreetMap road-and-water
tiles plus the publicly served Harmony/Qualico community-plan tiles, with clear
attribution for both. Request tiles only when the map is visible, honor tile
caching, and show an explicit fallback when a provider is unavailable. Frame
the wider published plan area while keeping lot geometry separately rendered.
When the user zooms in, request matching viewport tiles at higher native zoom
levels (16–18), keep the existing tiles visible until replacements load, and
retain lower-resolution imagery underneath as a fallback.
Mount the same component in the lots directory and on
individual property pages. A property address should select only one exact
normalized address match. Ambiguous and unmatched addresses must be visible
states and must not snap to the nearest lot.

The automated browser UAT must exercise desktop and 390px mobile layouts,
pointer and keyboard interactions, search/filter result changes, selection by
stable lot ID, address-to-lot linking, rotation controls, visible attribution,
deferred tile loading, and property-page initialization. It must verify higher
native tiles load at zoom levels 16 and 17 while the lower-resolution layer
remains available as a fallback. Run a separate live tile check as well as
deterministic fixture UAT.
Screenshots, console errors, failed requests, feature counts, and interaction
results are evidence attached to each code fingerprint. A passing inventory
capture cannot mark the interactive product phases complete.

The target preserves the online map's core browsing behavior and source
context. OSM tile requests reveal the map extent and visitor network address to
the tile provider. The source map's live pricing or backend-driven status
refresh is not claimed unless the public source exposes it and the tracker
verifies it.

## Security, privacy, and operational limits

- Local private artifacts live under `.harness/lotworks/` and are git-ignored.
- Do not store credentials, cookies, or authorization headers in HAR files.
- Redact URL query values and sensitive headers in reports.
- Use conservative access limited to the public Harmony map and vendor-approved
  API/export. Stop on access-denied, throttling, or terms/approval ambiguity.
- No login automation, endpoint guessing, ID enumeration, CAPTCHA avoidance,
  access-control bypass, or public redistribution of map data/images.
- Capture the minimum fields and assets needed for the family research use.
- Preserve original source snapshots and hashes so corrections are reversible.

## Reconsideration triggers

Revisit this approach if LotWorks provides a sanctioned API/webhook, an
exportable GeoJSON/CSV with geometry, explicit image permissions, a changing
map provider, or the map becomes unavailable. If no structured approved source
is provided, use the LotWorks public embed in the app with a link to open it
full size and maintain only manually verified lot notes; do not build a
pixel-traced map and label it accurate.

## References checked 2026-12-06

- LotWorks, Public Website Maps – Setup & Embedding:
  https://support.lotworks.ca/hc/en-gb/articles/38583920360212-Public-Website-Maps-Setup-Embedding
- LotWorks, Website Maps – Side Panel Options:
  https://support.lotworks.ca/hc/en-gb/articles/38584120562324-Website-Maps-Side-Panel-Options
- LotWorks Maps product overview:
  https://www.lotworks.ca/platform/maps
- Harmony public lot map:
  https://liveinharmony.ca/choose-your-home/lot-availability/

LotWorks documents public HTTPS embedding and states that JavaScript Embed API
documentation is available upon request. It describes lot status colors,
click-through lot details, filtering, images, and integrations. Public product
claims about real-time sync are not treated as evidence that Harmony's page
exposes a usable feed or that a feed is included in personal-use approval.
