# Home-purchase data schema and rollback notes

Migration versions 1 and 2 are additive and run during application
initialization. They add the `home_*`, `listing_*`, `property_review*`,
`build_*`, `purchase_*`, and `app_schema_migrations` tables plus indexes and constraints. Existing
catalogue, contact, comment, and move-in configuration tables are not renamed,
recreated, or deleted. New property and project IDs are app-owned and do not
depend on catalogue-version IDs. Model/builder crosswalk IDs remain external
references to stable catalogue IDs; uncertain matches are held in a separate
reviewable link row.

All user-entered monetary values are integer CAD cents. Market status, property
review stage, offer status, and build-project stage are independent enums. A
listing observation cannot advance a property review or mark an offer accepted
or closed. Listing identity is scoped by MLS system and normalized number;
original values and source observations are retained.

## Local migration and rollback procedure

1. Stop writers and make a byte-for-byte copy of `DATA_DIR/harmony.sqlite` (and
   its WAL/SHM files after a clean checkpoint) before starting the new version.
2. Start the new code against an isolated copy first. Record table row counts for
   contacts, comments, `c_config`, and catalogue version tables. Run
   `PRAGMA foreign_key_check`, migration tests, and repeated catalogue-import
   tests. Keep the untouched copy as the rollback point.
3. Version 1 has no destructive down migration. To roll back application code,
   restore the application release; the additive tables can remain unused.
   Restore the pre-migration database backup only if the newer application has
   not accepted new household records. If it has, export and reconcile those
   records first; never drop tables as a routine rollback.
4. Before restoring any backup, stop writers, preserve a copy of the current
   database for recovery, restore the chosen snapshot, restart, and verify
   contact/comment/configuration counts and foreign keys.

The test suite simulates an older schema with user-owned contacts, comments,
and a saved configuration, boots the additive migration, and verifies all three
remain. It also attaches comments and contacts to a durable home record and
imports two catalogue revisions while asserting that the home, listing,
project, and review survive. These are isolated temporary databases, never the
local `data/` database or production.
