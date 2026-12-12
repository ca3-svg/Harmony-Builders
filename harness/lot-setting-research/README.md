# Lot setting research harness

This harness is the evidence and safety gate for greenspace, development-edge,
west/mountain-view, and lake-view research across the complete Harmony lot map.
It keeps the raw County sources and all derived work in `.harness/`; it never
connects to or writes to the application database.

## Current scope and honest limit

Every run creates one assessment envelope for every lot, including explicit
reason codes where source evidence is missing. It separates:

- adopted, enduring open-space evidence;
- the current development boundary and today's field edge;
- reported listing language from a measured sightline;
- terrain-only view potential from a verified, unobstructed view;
- water distance from a lake view.

The harness cannot truthfully call all lots verified until open-space layers
beyond the County map's reserve/park categories and suitable terrain/surface
data have been acquired and validated. A missing layer is a blocking work
item, not a green-space or view negative. Run
`python harness/lot-setting-research/run.py --network` to refresh
the publicly queryable County sources and produce a complete per-lot coverage
report. Run without `--network` for a repeatable offline audit.

## Research workflow

1. Capture protected-input and local database fingerprints.
2. Read the canonical 1,572-lot inventory and existing observation sidecar.
3. Download read-only County GIS sources and the County's native-georeferenced
   1:4,000 Harmony PDF map to an isolated, ignored run directory. Raw files are
   checksummed and never overwrite prior snapshots.
4. Use GDAL/OGR to compare each lot with the adopted Harmony boundary, land-use
   polygons, and color-coded reserve/park features extracted from the PDF.
   Add conservative plan-context screens for surrounding lot sectors, nearest
   road side, mapped-water proximity, and conceptual-boundary distance.
5. Emit an append-only run record and one evidence-coverage row per lot.
6. Score source coverage, evidence quality, safety, geographic quality, and
   UAT. Hard gates prevent a high UI score from masking a source-data gap.
7. Repeat acquisition and review up to the configured iteration limit. Stop
   only on a passing gate or a named external-data blocker with a concrete next
   action; never silently convert missing evidence to a negative.

## Commands

```bash
python harness/lot-setting-research/run.py
python harness/lot-setting-research/run.py --network --max-iterations 3
python harness/lot-setting-research/run.py --network --browser-uat
python harness/lot-setting-research/test_harness.py
```

Network mode uses public, read-only Rocky View County ArcGIS REST endpoints.
Browser UAT invokes the existing Properties Map UAT against its temporary test
database. Do not run that UAT against production. Any future database import
must be a separate, reviewed migration that uses an additive evidence table,
backs up first, validates the row-level merge, and preserves household edits.

## GIS specialist workflow

Read `GEO-SPECIALIST.md` before adding layers or deriving claims. It defines
coordinate, licensing, positional-accuracy, temporal, viewshed, confidence,
and independent spot-check requirements. Raw plans and raster inputs stay
outside Git; the committed outputs are small manifests and scripts only.

## Output

Run state, source snapshots, spatial audit, candidate shortlist CSV, UAT logs,
and scorecards are written under `.harness/lot-setting-research/`. Plan-lot
context does not prove that adjacent parcels contain completed houses; nearest
road side does not prove a home facade direction; and water proximity does not
prove a view. The summary distinguishes candidate screens from complete
evidence coverage. No app or database changes are made by this harness.
