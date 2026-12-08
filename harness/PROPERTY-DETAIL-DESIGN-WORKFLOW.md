# Property detail visual QA workflow

This is a page-scoped companion to the product-plan harness. It prevents a passing backend/UAT run from being mistaken for a visual review.

## Automated build and UAT

Run the focused browser walkthrough and full checks:

```bash
python harness/uat_home_purchase.py
python -m unittest discover -v
node --check static/home_purchase.js
python -m py_compile app.py
python harness/design_gate.py --page property-detail --fingerprint
```

The browser UAT writes exact 1280×800 and 390×844 viewport captures to `.harness/design-evidence/`, plus full-content captures (`*-full.png`) for reviewing the entire page flow. It uses a temporary isolated database and mocked Exa response. It does not modify the live Railway database or prove live Exa access.

## Independent visual review

After final code changes and successful captures:

1. Provide both captures and `PROPERTY-DETAIL-DESIGN-PLAN.md` to a reviewer who did not implement the page.
2. Reviewer records findings and a 0–100 score for every dimension in `property-detail-design-review.template.json`.
3. Check the shared navigation, photo source, calculations, duplicate scope, source-preserving edits, comment interactions, responsive layout, keyboard focus, contrast, 200% zoom, and reduced motion.
4. Copy the current `reviewed_commit` and source fingerprint from `design_gate.py --page property-detail --fingerprint` into the manifest; hash each screenshot with SHA-256.
5. Run:

```bash
python harness/design_gate.py --page property-detail --manifest .harness/property-detail-design-review.json
```

The manifest and screenshots remain local/ignored. A source or screenshot change invalidates the review. The gate returns `KEEP` only at or above the rubric threshold with all hard checks, reviewer evidence, and no blockers. Automated browser tests are not human acceptance or an independent visual review.
