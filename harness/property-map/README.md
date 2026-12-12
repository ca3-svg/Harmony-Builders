# Properties map workspace harness

This harness governs the map-first Properties workspace from the approved high-level plan through local implementation, data QC, scripted browser UAT, an independent review, and a bounded repair loop.

It is local-only. The browser UAT starts the app with a temporary `DATA_DIR`, intercepts property API responses with deterministic fixtures, and never reads or writes Railway data. The loop never deploys. A passing scripted UAT is evidence of tested interactions, not a claim of human preference or live LotWorks/listing-source correctness.

## Run

Run deterministic checks, including browser UAT, once without invoking agents:

```bash
python harness/property-map/run.py --dry-run
```

Run QC/UAT and release-gate evaluation only:

```bash
python harness/property-map/run.py --verify-only
```

The browser UAT runs against isolated property fixtures and checks both view modes, lot-fill versus property-marker semantics, exact-match markers, unresolved records, family-confirmed parcel locations, dense-property clustering, marker collision avoidance and screen-size scaling through zoom/rotation/mobile resize, filters, desktop/mobile layout, keyboard focus, 200% zoom, reduced motion, and failed basemap recovery. It also tests lot outdoor-context filters, map outlines, evidence notes, scenario-specific views, shared family rating, and save behavior. See `harness/lot-context/README.md` for the separate data-readiness gate and source-accuracy contract. The release gate remains fail-closed until criterion evidence and a separate independent review are recorded; verify-only does not create those artifacts.

To run the autonomous build-and-repair loop, configure distinct builder and independent reviewer commands. Each command must read a task prompt from stdin. The reviewer must write `.harness/property-map/review.json`; it must not edit implementation code or change rubric thresholds.

```bash
export HARMONY_PROPERTY_MAP_AGENT_COMMAND='your-coding-agent --stdin'
export HARMONY_PROPERTY_MAP_REVIEW_COMMAND='your-independent-reviewer --stdin'
python harness/property-map/run.py --max-iterations 12
```

The loop runs deterministic checks and browser UAT, passes concrete failures to the next build iteration, requests an independent source-matched review, then accepts only when the release gate returns `KEEP`. It retries transient command failures up to three times, stops on detected auth blockers, stops after repeated no-progress, and caps at 12 iterations. Run traces and screenshots are stored under the ignored `.harness/property-map/` directory.

The harness does not ask a human to perform scripted UAT, but a separate human usability review may still be useful for subjective preferences.

## What the checks cover

- **Plan and data integrity:** exact/unique lot matching, explicit precision/provenance, no guessed coordinates, unresolved-property coverage, listing campaign deduplication, status/review-stage separation, migrations and existing route compatibility.
- **Workflow:** map/list state synchronization, marker selection, filters, full property details, import lifecycle, favorites/comments/contact and existing actions.
- **Responsive/accessibility:** 1280×800 and 390×844 screenshots, mobile bottom sheet and list return, stable marker size through zoom/rotation/resize, collision-free clusters with accessible member selection, no horizontal overflow, keyboard selection/focus, reduced motion, non-color status meaning, and a complete list alternative.
- **Resilience:** map tiles can fail while property records remain available; loading, missing photo, empty, stale and unresolved states are explicit.
- **Quality gate:** full Python suite, JavaScript syntax checks, `git diff --check`, browser errors/request failures, evidence freshness, duplicate/coverage reconciliation and independent scoring.

## Artifacts

- [`plan.json`](plan.json): phased requirements, invariants, red-team risks, and acceptance checks.
- [`rubric.json`](rubric.json): weighted quality score and non-negotiable gates.
- [`config.json`](config.json): bounded commands, timeouts, loop caps and artifact locations.
- [`uat.py`](uat.py): isolated local Chromium UAT with desktop/mobile screenshots.
- [`gate.py`](gate.py): fail-closed evidence and score evaluator.
- [`run.py`](run.py): bounded build → QC/UAT → independent review → repair loop.
- `evidence.json`, `review.json`, UAT screenshots/reports and run ledger: ignored local evidence under `.harness/property-map/`.

The gate deliberately fails when any plan criterion lacks file-backed evidence, phase dependencies are incomplete, screenshots or UAT reports are stale, coverage does not reconcile, a duplicate marker exists, or the independent review is missing, stale, below threshold, or reports a blocker.
