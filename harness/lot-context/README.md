# Lot outdoor-setting harness

This work extends the existing map workspace. The lot inventory is the canonical parcel source; this harness governs a separate, additive household assessment layer for adopted greenspace, today's development edge, west/mountain outlook, and lake view.

## Run locally

```bash
python harness/lot-context/evaluate.py
```

The evaluator runs the complete local test suite, JavaScript syntax checks, inventory audit, browser UAT, and whitespace gate. It writes a weighted, evidence-linked score to `.harness/lot-context/evaluation.json`. The browser UAT uses a temporary app database and deterministic context fixtures at desktop and mobile sizes. No Railway access or production writes occur.

## What the harness scores

- **Claim accuracy:** unknown stays unknown; greenspace requires an adopted-plan source; current field edge is temporary; candidate/verified/blocked views are separate.
- **Traceability:** every evaluated positive status has a note or URL and every saved assessment has editor and timestamp.
- **Usefulness:** all four categories can be filtered and highlighted, and users can record a view-height scenario and rate a lot.
- **Household workflow:** saved setting is visible to other signed-in family members and to a property only through its saved lot link.
- **Integrity/accessibility:** source lot geometry/status remains unchanged; keyboard labels and text carry meaning in addition to colors; mobile remains usable.

`pilot.py` generates the checked-in map evidence from the local HouseSigma export and the County water layer. It attaches listing observations only on a unique exact street-address match, and the browser labels them as reported claims with the original listing link and capture date. Water distance appears under a separate `Mapped water` filter. It does not establish a lake view.

The census audit still reports `SOURCE_LAYERS_REQUIRED` for claims that need approved open-space boundaries, a current development boundary, or building and terrain obstruction data. That finding limits those specific classifications. Do not label reported listing text or proximity as verified greenspace or a verified view.

To regenerate the pilot, use Python with GDAL/OGR installed and provide the HouseSigma export ZIP and complete County water GeoJSON query. Validate that the County query did not hit its transfer limit before accepting the output.

See `plan.json` for the design contract and acceptance tests, and `rubric.json` for quality dimensions. The score is deterministic automated evidence, not a substitute for family preference feedback or missing authoritative GIS layers.
