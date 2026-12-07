# HouseSigma Harmony archive harness

This local harness browses the signed-in HouseSigma UI one listing at a time, checkpoints search-page coverage and per-listing progress, keeps raw listing history and photo order, and imports validated records into Munzil's existing property/listing tables. It never fabricates masked fields, and its report distinguishes the source's available time window from the requested coverage.

The user's in-chat confirmation of full permission for personal/family collection is recorded in `authorization.json`. That attestation enables the requested workflow. The harness still stops at ordinary source authentication, CAPTCHA, explicit denial, or rate limits. It does not save passwords, browser cookies, or session tokens; the browser context is in-memory and ends with the run. Re-authenticate normally when resuming.

## Requirements

- Python 3.10+
- `playwright` Python package and Chromium (`python -m playwright install chromium`)
- A HouseSigma account that can view the desired history
- Run locally in a desktop session for interactive sign-in; no credentials are put in command-line arguments or files

## Capture

From the repository root:

```sh
python -m pip install playwright
python -m playwright install chromium
python harness/housesigma/capture_housesigma.py --status both --ack-authorized-use --range-label "All history (select and verify this in the signed-in HouseSigma UI)"
```

The browser opens without a saved profile. Sign in through the normal site UI when prompted. For each status, select the desired historical range in the open browser and press Enter in the terminal. The harness records the visible status and date controls plus the resulting URL and source totals. You can also pass the exact resulting query URL with `--sold-url` and `--delisted-url` when the source exposes a range-specific URL. The URL or typed label alone is not treated as proof of historical coverage: the UI's visible range and total are recorded separately. If HouseSigma only exposes a 90-day window, the run says so and cannot call that all-history.

The harness observes only normal UI network responses for HouseSigma's map filter/list/feature responses and listing `detail_v2` response. It stores response bodies but never request headers, cookies, or access-token endpoints. These structured responses complement the rendered-page capture; the harness does not call undocumented endpoints independently.

For development only, use `--max-pages 1`; capped runs cannot pass reconciliation. The source's status and date filters may be passed explicitly:

```sh
python harness/housesigma/capture_housesigma.py --status both --ack-authorized-use \
  --sold-url 'https://housesigma.com/ab/rural-rocky-view-county-real-estate/map/harmony/?status=sold' \
  --delisted-url 'https://housesigma.com/ab/rural-rocky-view-county-real-estate/map/harmony/?status=sale-delisted' \
  --range-label '90 days'
```

The archive and downloaded photo binaries live under ignored `harness/housesigma/runtime/`. Listing photographs are downloaded only from HouseSigma subdomains, stored by SHA-256, and imported into Munzil’s authenticated image route; the original photo URL, order, alt text, hash, and download result remain in the snapshot. On interruption, the run ID is printed; resume with `--run-id hs-...`. Use `--retry-auth-blocked` only after signing in normally; it retries sign-in-required records and leaves HTTP denials, challenges, and rate limits blocked. Pages and queues are saved before detail-page processing. Detail pages and photos process sequentially. The full browser session is not persisted.

## Progress and import

```sh
python harness/housesigma/report.py --run-id hs-...
python harness/housesigma/import_archive.py --run-id hs-... --database data/harmony.sqlite --dry-run
python harness/housesigma/import_archive.py --run-id hs-... --database data/harmony.sqlite
```

Import refuses incomplete source partitions by default. A sample run can be imported only with explicit `--allow-incomplete`; it will remain recorded as an incomplete sample. Missing address, ambiguous identity, unknown status, or masked content goes to `needs_review` and is not inserted as a blank home. Repeated runs are idempotent. A home can have multiple listing campaigns; each capture preserves source labels, price/status history, raw structured data, source URL, photos, and separate asking/sold price-per-square-foot inputs. Sold/delisted source status remains in the raw snapshot while Munzil's existing status enum receives a compatible normalized value.

Price-per-square-foot is calculated only when a source-reported living-area value and the matching price are both available. Asking and sold calculations remain separate. The area basis, inputs, and calculation are retained in the record; no result is produced for missing or ambiguous values.

### Importing a supplied JSON/ZIP export

For a family-provided export in the format documented in its `README.txt`, use the dedicated importer rather than the live collector archive importer:

```sh
python harness/housesigma/uat_export.py --zip /path/to/harmony-housesigma-export-harmony-live.zip
python harness/housesigma/import_export.py --zip /path/to/harmony-housesigma-export-harmony-live.zip --report harness/housesigma/runtime/family-export-review.json
python harness/housesigma/import_export.py --zip /path/to/harmony-housesigma-export-harmony-live.zip --database data/harmony.sqlite --backup --import
```

The first two commands validate the archive and produce a dry-run quality report. Import requires `--backup` if the local target already exists. Photo binaries are deduplicated by SHA-256 in Munzil's asset store; each campaign keeps its photo order, source URL, dimensions, hash, and original source capture. The importer prefers rendered HouseSigma Key Facts and listing history over known-stale normalized MLS fields on older public-record pages. It groups campaigns under exact normalized property addresses, preserves raw status and source history, and is idempotent. The captured export has partial coverage; importing its records does not certify the dataset as exhaustive.

## Automated acceptance tests

```sh
python harness/housesigma/uat.py
python harness/housesigma/uat_export.py --zip /path/to/harmony-housesigma-export-harmony-live.zip
```

UAT covers data normalization, masking, delisted subtype mapping, separate calculations, durable checkpoints/resume, count reconciliation, detail extraction, photo order, and desktop/390px browser rendering. Screenshots are written under ignored `runtime/uat-*.png`.

## Coverage limits

The current public page renders 90d as the selected Sold period and masks some details before sign-in. Neither status filter total nor the map's current route proves full historical coverage. The harness can only report complete for a date/status partition after it has a source-visible total, enumerated page count, and terminal outcome for every result. If the account exposes only a limited date window or a detail remains masked, that record/partition stays blocked or incomplete. This is recorded as a coverage limit, not papered over.
