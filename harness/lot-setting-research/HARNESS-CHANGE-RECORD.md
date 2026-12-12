# Harness change record

- **Observed defect:** Current data has complete mapped-water distances but only
  15 lots with any listing-text observations; there are no adopted open-space
  polygons or validated surface/view layers in the lot inventory.
- **Causal hypothesis:** The prior harness scored manual controls and inventory
  census without requiring source-layer acquisition and per-attribute evidence
  coverage. A successful interface score could therefore be mistaken for
  complete geographic research.
- **Change:** Add a read-only County GIS acquisition path, GDAL/OGR spatial
  overlay, explicit per-lot states/reason codes, an independent red-team gate,
  protected-file/SQLite fingerprints, iterative scoring, and a geo-specialist
  method contract.
- **Prediction:** Every lot will be processed and have four explicit states;
  the harness will fail closed on incomplete source coverage and detect any
  mutation to the local app database or canonical inventory.
- **Frozen slice:** The checked-in 1,572-lot GeoJSON, the 1,572-row outdoor
  evidence sidecar, and public County GIS queries at its computed WGS84 extent.
- **Before:** 1,572 mapped-water distances; 15 lots with listing observations
  (greenspace 8, mountain 6, field 3; overlapping); 0 comprehensive source
  layers for all four claims; no per-attribute coverage gate.
- **Independent checks:** Standalone `independent_review.py`, unit acceptance
  tests, existing desktop/mobile map UAT, immutable source checksums, and
  before/after SHA-256 snapshots of the local SQLite file and canonical inputs.
- **Decision:** KEEP the research-only harness. Do not promote source findings
  to application storage while evidence and licensing gates remain blocked.
- **Promotion condition:** All source/data hard gates and automated UAT pass,
  then a separately reviewed additive database migration preserves all current
  rows and household assessments.

## 12 December 2026: plan-context screening

- **Observed need:** The County's final Harmony map is a georeferenced visual
  plan, and the user asked to assess lot enclosure, west orientation, green
  space, water, and perimeter position from it.
- **Change:** Add planned-lot sector counts, an OpenStreetMap nearest-road-side
  candidate, mapped-water distance bands, and conceptual-boundary bands. Export
  a standalone CSV and GeoJSON for every lot without editing checked-in data.
- **Claim controls:** Lot sectors do not prove homes exist; nearest-road side
  does not prove house facade direction; water does not prove lake view; plan
  boundary proximity does not prove current fields remain open.
- **Verification:** 11 harness tests, independent review (zero claim issues),
  existing browser UAT (46 journeys), and protected-file/SQLite fingerprints
  passed. The coverage gate remains blocked on actual home footprints, current
  construction edge, and validated viewshed inputs.
