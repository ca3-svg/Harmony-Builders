# Harmony Property implementation harness

## Build-new and resale purchase plan

The existing bounded implementation loop can run the product plan directly; it
does not use `bug-fix-schedule.json` in this mode. The plan-specific rubric and
reviewer prevent the older IA rubric from certifying this much broader work.

```bash
python harness/run.py --plan harness/home-purchase-product-plan.json --dry-run
python harness/run.py --plan harness/home-purchase-product-plan.json --verify-only
```

To let a configured coding agent work on the next incomplete phase, set
`HARMONY_AGENT_COMMAND` as described below and omit `--verify-only`. Execution
must stay local and use an isolated `DATA_DIR`. The harness only accepts
criterion-level evidence at `.harness/product-plan/evidence.json`; a phase is
not complete merely because code, a test, or a score exists. The evidence
template is `home-purchase-evidence.template.json`, the score dimensions and
hard gates are in `home-purchase-rubric.json`, and `plan_gate.py` enforces phase
dependencies, file-backed criterion evidence, phase statuses, and independent
P2/P7 `KEEP` reviews. P7 must score at least 85. The private run ledger is
git-ignored.

The app now uses Exa for public-web Harmony listing discovery and page import. When a family member adds a candidate or a manual listing URL, Exa Contents retrieves structured address, MLS, price, status, property facts, description, and image links. The app fills blank fields, preserves family-entered values, and exposes disagreements for review. Page import is available for a user-provided public HTTPS URL without a domain allowlist.

The browser UAT stubs the Exa network response so it can run offline and without consuming credits; it verifies app behavior, not the live provider's request validation. Run `python harness/exa_provider_smoke.py` with `EXA_API_KEY` and `EXA_SMOKE_LISTING_URL` set to check the actual Exa Contents request against one public listing URL. The smoke output never prints the API key or full listing URL. The importer uses Exa-compatible scalar types for every structured summary field and includes Exa's validation diagnostic when a provider rejects a schema. The live provider smoke is a separate required release check whenever the Exa request schema or import flow changes.

A licensed MLS feed remains a separate P5A integration and is still gated on the relevant account-level agreement, permitted fields, photo rules, and credentials. This feed gate does not block Exa search or Contents imports. Listing search and import require the app-side `EXA_API_KEY`; the one-shot Railway trigger uses the app endpoint and a separate job token. See `LISTING-DISCOVERY-DESIGN.md` for the import contract and verification plan.

Review evidence includes a source fingerprint. `plan_gate.py` rejects stale
P2/P7 reviews and a ledger tied to an older plan file. After code or plan
changes, rerun the relevant review and evidence capture before using its score.

The evidence reviewer is read-only and returns `MODIFY` until all required
evidence is present. It does not manufacture UAT, source permission, or visual
review evidence. Real user acceptance remains explicitly marked as human UAT;
automated browser walkthroughs alone are not represented as user sign-off.

This harness drives the hybrid information-architecture redesign as a controlled loop instead of a single autonomous prompt.

The target experience is:

```text
Community → Builder → Model → Property / Quote / Listing → Evidence
```

with:

- a calm research hub;
- an adaptive desktop list/detail workspace;
- mobile drill-down navigation;
- summary-first entity pages;
- expandable evidence inspection;
- global search;
- a dedicated comparison workspace;
- URL-addressable selections.

## How the loop works

Each implementation iteration has bounded stages:

1. `research` — refresh the design/technical baseline and identify one narrow gap.
2. `implement` — the builder agent makes the smallest coherent change.
3. `verify` — deterministic tests, syntax checks, diff checks, and route checks run outside the model.
4. `review` — an independent reviewer scores the result against `rubric.json`.
5. `decision` — the harness chooses `KEEP`, `MODIFY`, or `REVERT`.
6. `checkpoint` — the complete trace and score are written to `.harness/runs/`.

Verification failures are passed back into the next implementation iteration; a failed command by itself does not mark the work complete. Transient agent failures are retried up to three times. Permanent authentication failures are recorded as `blocked_auth` with the underlying message instead of consuming all remaining iterations. Refresh the configured agent CLI credentials, then rerun. Deterministic checks remain runnable with `--verify-only`.

## Schedule-driven remediation

`bug-fix-schedule.json` is the source of truth for the current application audit. The implementation prompt includes every phase and requires verified evidence before changing a phase to complete. The hard `schedule-acceptance-gate` and bundled independent reviewer reject a schedule that is missing phase evidence or still marked in progress.

Run deterministic verification after the fixes are in the local checkout:

```bash
python -m pip install -r requirements.txt
python harness/run.py --verify-only
```

Run the implementation loop when the configured coding-agent CLI is authenticated:

```bash
HARMONY_AGENT_COMMAND='your-agent-cli --reads-prompt-from-stdin' python harness/run.py
```

The harness does not repair agent credentials or claim that an unauthenticated implementation agent completed code changes. It records that as a specific blocker; the repository maintainer must restore the CLI session before a later autonomous implementation run.

## Run it

Dry-run the plan and verify the local configuration:

```bash
python harness/run.py --dry-run
```

Run deterministic verification only:

```bash
python harness/run.py --verify-only
```

The harness always runs the bundled independent reviewer (`harness/reviewer.py`) in a separate process. It inspects repository evidence without editing files. To connect a coding agent, provide a command that reads the prompt from stdin and edits the repository in place:

```bash
export HARMONY_AGENT_COMMAND='your-agent-cli --stdin'
export HARMONY_REVIEW_COMMAND='your-reviewer-cli --stdin' # optional replacement reviewer
python harness/run.py --max-iterations 5
```

The reviewer should return JSON matching this shape:

```json
{
  "score": 84,
  "decision": "KEEP",
  "findings": ["..."],
  "next_change": "..."
}
```

If no agent command is supplied, the harness never mutates code and performs one independent baseline review. The bundled reviewer is repository-aware, but it cannot certify visual browser behavior; desktop and 390px visual QA remains an explicit follow-up gate.

## Promotion rules

`KEEP` requires:

- all hard verification commands to pass;
- no security or regression gate to fail;
- score at or above `acceptance_threshold`;
- an independent review result, unless the run is explicitly marked human-reviewed.

`MODIFY` creates the next bounded iteration with only the failed criteria in context.

`REVERT` is selected for hard regressions, security failures, score regression beyond the configured tolerance, or repeated non-progress.

The harness stores raw command output and derived scores separately so summaries never replace the original evidence.

## Munzil Overview dashboard visual gate

The information-architecture harness does not measure dashboard composition. Use the separate Overview plan and independent screenshot gate for presentation work:

- [`HOMEPAGE-DESIGN-PLAN.md`](../HOMEPAGE-DESIGN-PLAN.md) defines the Overview dashboard hierarchy, data contract, responsive targets, and acceptance criteria.
- [`DESIGN-WORKFLOW.md`](DESIGN-WORKFLOW.md) defines capture, independent review, and iteration responsibilities.
- [`design-rubric.json`](design-rubric.json) sets the scored criteria and hard accessibility/responsive checks.

The visual gate requires screenshots at 1280×800 and 390×844, fingerprints them to the reviewed homepage source, and returns `KEEP` only when every dimension and hard check passes:

```bash
python harness/design_gate.py --fingerprint
python harness/design_gate.py --manifest /tmp/munzil-overview-dashboard-review.json
```

## Property detail page design and behavior

The saved home/listing detail redesign has its own plan, rubric, and source-matched review gate. It preserves the shared top menu and covers price per square foot, duplicate scope, source-preserving manual edits, imagery, and shared comments.

- [`PROPERTY-DETAIL-DESIGN-PLAN.md`](../PROPERTY-DETAIL-DESIGN-PLAN.md) defines page hierarchy and acceptance criteria.
- [`PROPERTY-DETAIL-DESIGN-WORKFLOW.md`](PROPERTY-DETAIL-DESIGN-WORKFLOW.md) defines implementation UAT and independent visual review.
- [`property-detail-design-rubric.json`](property-detail-design-rubric.json) contains hard checks and score dimensions.

Run the focused local browser UAT and inspect its desktop/mobile captures in `.harness/design-evidence/`. Then record independent review evidence and validate it with `python harness/design_gate.py --page property-detail --manifest .harness/property-detail-design-review.json`. The gate rejects missing, stale, incomplete, or non-independent reviews.

## Model description research gate

Model card copy must come from a model-specific builder or other attributable source. The app reads curated records from [`static/model-descriptions.json`](../static/model-descriptions.json); it no longer turns bedroom, bathroom, and floor-area fields into a pretend builder description. Each record contains a readable summary, scannable highlights, source titles and URLs, and an explicit research status. Optional and showhome-specific claims must stay qualified.

Run the completeness gate against the local active catalogue roster:

```bash
python harness/model_description_gate.py --report .harness/model-description-report.json
```

The gate compares all catalogue model IDs, requires source attribution and structured copy for published records, and exits nonzero while any model is missing or still queued. Pending records must include a specific research blocker; the JSON report lists that blocker and the URLs already reviewed so the next research pass has a concrete starting point. The app keeps unsupported claims unpublished and exposes the blocker in a compact expandable note.

The gate currently reports 55 published and 9 pending out of 64 local catalogue models. The pending records are Daytona pages with only generic boilerplate, unresolved NuVista model identities or spec conflicts, Birchwood (gallery imagery but no plan description), and Baywest Ernest (no exact model page located). Those are not counted as completed descriptions. Re-run after resolving each identity or finding an attributable model-specific source. A passing result means every catalogue model has a source-backed entry; it does not replace review that each claim is supported by its source.

Start a review manifest from `harness/design-review.template.json`. Captures and the completed local manifest are ignored by git; do not submit personal or environment-specific screenshot evidence as source files.

## LotWorks Harmony map research

The [public inventory tracker](lotworks/README.md#public-inventory-tracker)
captures Harmony's map through Chromium and keeps an observed lot history in
local SQLite. It exports lot polygons and status as GeoJSON and compares
availability and supplied prices across snapshots.

The separate LotWorks workstream is defined in [`lotworks/RESEARCH-PLAN.md`](lotworks/RESEARCH-PLAN.md) and `lotworks/lotworks-research-plan.json`. It documents permission/source requirements, a lot-specific data contract, map behavior review, immutable capture, status/geometry/duplicate checks, independent spot checks, snapshot diffs, and accuracy/freshness gates. It does not write to the app database or change the `/lots` page.

LotWorks' published guidance describes a public HTTPS map embed and says the JavaScript Embed API docs are available from support on request. Begin by obtaining the Harmony community's approved export/API contract and image retention rules. The bundled script deliberately does not call undocumented endpoints. It can analyze a user-exported, sanitized browser HAR, normalize a LotWorks-approved GeoJSON file without dropping original source fields, report coverage/geometry/duplicate issues, and compare snapshots:

```bash
python harness/lotworks/lotworks_harness.py analyze-har --har /path/to/redacted.har --output .harness/lotworks/har-inventory.json
python harness/lotworks/lotworks_harness.py normalize --geojson /path/to/authorized-export.geojson --field-map harness/lotworks/field-map.example.json --source-url 'https://maps.lotworks.ca/maps/...' --output .harness/lotworks/snapshot-001.geojson
python harness/lotworks/lotworks_harness.py report --geojson .harness/lotworks/snapshot-001.geojson --output .harness/lotworks/report-001.json
python harness/lotworks/lotworks_harness.py diff --before .harness/lotworks/snapshot-001.geojson --after .harness/lotworks/snapshot-002.geojson
```

The example field map is only a starter and must be aligned to the exact authorized export fields. A passing report checks structure, not factual correctness; phase/status reconciliation and an independent visual/data review are still required. Private captures and reports under `.harness/lotworks/` are git-ignored.

The reusable map module is mounted on the Lots directory and saved-property details. It renders the locally captured 1,572 lot polygons over an OpenStreetMap road-and-water background and offers lot search, filters, selection, zoom, pan, rotation, exact-address matching, and saved-property links. It displays map attribution and loads public tiles only when the map enters view. Run deterministic desktop/mobile UAT with `python harness/lotworks/uat_map.py`; check the live tile integration with `python harness/lotworks/uat_map.py --live-tiles`. The overall `uat_inventory.py converge` gate also checks the tracker’s full-roster coverage.

## Map-first Properties workspace

The new [Properties map workspace harness](property-map/README.md) plans and gates the map/list redesign for saved properties. It preserves the LotWorks Lots map and existing property detail routes, tracks location precision and provenance, separates listing status from family review stage, and exercises an unresolved-location fallback.

Run local QC and scripted desktop/mobile UAT with `python harness/property-map/run.py --dry-run`. When distinct implementation and independent-reviewer commands are configured, `python harness/property-map/run.py` runs the bounded build, verification, independent review, and repair loop. This harness never deploys or writes to production.
