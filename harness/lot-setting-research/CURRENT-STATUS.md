# Lot setting research: current evidence status

**As of 12 December 2026.** The local, read-only GIS pass processes all 1,572
canonical Harmony lots. It adds lot-by-lot map screens for mapped reserve
proximity, surrounding planned lots, nearest-road side, mapped-water distance,
and conceptual-scheme perimeter distance. It does not write to the application
database or the source lot inventory.

## Findings from the current run

- **Mapped reserve / park proximity:** 56 lots are within 5 m; 106 more are
  within 50 m; 1,410 are beyond 50 m of the County map's reserve/park classes.
  The County map is dated December 2026 and has about 1.41 m native pixels.
  The screen does not include every private Owners' Association/golf open-space
  area or future plan greenway. "Beyond 50 m" does not mean no greenspace nearby.
- **Planned-lot surround:** 420 lots have neighboring lot centroids in at least
  7 of 8 compass sectors within 60 m; 882 have 4–6 sectors; 270 have 0–3.
  This describes the plan's lot pattern. It does not prove those parcels have
  houses, so these are enclosure candidates for review.
- **West road-side orientation:** 214 lot centroids have the nearest mapped
  OpenStreetMap road in the west sector (225°–315°). This is a frontage proxy,
  not proof that a home's facade or windows face west.
- **Mapped-water distance:** 49 lots are within 50 m, 129 are 51–150 m away,
  and 1,394 are farther than 150 m. This is water proximity, not lake-view
  evidence.
- **Conceptual-plan perimeter:** 56 lots are within 50 m, 206 are 51–150 m
  away, and 1,310 are farther. This is not the current construction edge or
  a guarantee of fields remaining open.
- The County-map polygonization is a screening method. The independent review
  accepted its provenance while retaining unresolved view and current-edge
  claims. Exact adopted vector open-space and current phase/build-out layers
  would improve confidence.

## Quality and safety

- Latest run: `.harness/lot-setting-research/run-20261212T215202Z/`.
- **11/11 harness tests passed.** Browser UAT passed, including its 46 map
  journeys, with no console errors or failed requests.
- Independent review found **0 unsupported-claim issues** and correctly
  blocked full evidence coverage because current development edge, west/mountain
  view, and lake view remain unresolved for the inventory.
- All 1,572 lot IDs are retained exactly once. Protected local files and the
  SQLite database fingerprint are unchanged; no database write was attempted.
- Overall score is **68/100, blocked**. The block is evidence coverage, not
  inventory integrity or automated UAT.

## Output files

- `lot-evidence-coverage.json` — per-lot evidence states and measurements.
- `lot-candidate-shortlist.csv` — compact columns for sorting/filtering lots.
- `lot-candidate-screen.geojson` — original lot geometries copied into a
  separate run artifact with screen attributes; the source inventory is
  untouched.
- `spatial-summary.json`, `independent-review.json`, `scorecard.json`,
  `browser-uat.log`, and `loop-state.json` — quality evidence.

The main remaining gap is identifying actual completed neighboring homes and
modeling terrain/building/vegetation obstruction. The available County aerial
service can support a dated visual check, but no complete building-footprint
layer or validated local surface model is currently part of the run. Candidate
flags must not be imported as verified facts.
