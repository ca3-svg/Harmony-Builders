# Harmony Property

Private, single-service property research and comparison app. Flask, SQLite, Bootstrap, Tabulator. Railway builds from main using the Dockerfile. /data is a persistent volume; no second database service.

## Start
Set APP_PASSWORD (long unique password), SECRET_KEY, DATA_DIR (/data in Railway), SESSION_SECURE=1 in production. Build using Docker. The password is shared for this family-only MVP; the selected reviewer is a label, not a separate authenticated identity. Do not expose the application without strong credentials and HTTPS. Public /health returns no research or private data.

## Data
The initial seed is an indexed subset of the Dec 3, 2026 v4 research: 9 builders, model records, purchase options, inventory observations and asset links. All prices are historical observations, not guaranteed offers. Import the full original Harmony-Research-Package-v4-2026-12-03.zip or JSON through Research > Import to preserve all claims, raw evidence and attachments. ZIP files are read by manifest, never extracted into a web root. Imports are validated, content-addressed, versioned, and retained; a new full catalogue becomes active without deleting notes or prior versions. Import a complete catalogue, not a partial delta. Family notes and cost estimates are separate from original source data. Existing conflicting listings remain separate. Download the active catalogue and notes from Research for backup; use Railway volume backups as well. External builder assets are links, not locally copied photos. Source PDFs may open in the browser.

## Scope
Search/filter/sort, row selection comparison, models/quotes/listings/builders, links, private import and export, family notes/favourites and illustrative cost estimates. No live MLS access, automated scraping, mortgage integration, or separate user accounts yet. Never use historical advertised prices as current affordability determinations. 
