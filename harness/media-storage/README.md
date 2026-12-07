# Media storage migration harness

The app currently stores photos and other binary assets inside SQLite. This makes routine database copies and updates scale with the entire media library. The migration preserves every SHA-256 asset ID and its relational references, while moving bytes into a private content-addressed store.

## What the harness does

`run.py` reads `data/harmony.sqlite` without modifying it, creates a timestamped compact DB and `media/` directory under ignored `data/`, verifies every asset hash, SQLite integrity, foreign keys, unchanged table counts, and runs Flask client UAT on a disposable copy. The existing source database is never overwritten. The compact DB is built table by table, omitting only the asset BLOB bytes; it does not duplicate the full source DB or run `DROP TABLE` against the live BLOB table.

```sh
python harness/media-storage/run.py
```

The report is `data/media-migration-<UTC timestamp>/final-gate.json`; detailed reports include the source fingerprint, byte counts, hash coverage, relational checks, and each UAT result.

## Storage configuration

Local persistent media storage: set `MEDIA_STORAGE_DIR=/path/to/private/media`. For Railway object storage set `MEDIA_S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, and the Railway endpoint in `AWS_ENDPOINT_URL_S3`. Credentials must be stored in Railway variables and never committed. S3-compatible access requires `boto3`.

The app retains inline BLOB reads for backward compatibility. When external storage is configured, new assets go to it. An old `NOT NULL` assets schema also keeps a BLOB copy until it is migrated. The compact output changes only the `assets.data` nullability; asset keys and all linked rows stay intact. The HTTP `/media`, `/purchase-media`, and `/asset` routes transparently serve either storage form.

## Promotion sequence

1. Run and inspect the local migration report and UAT.
2. Provision a private object bucket; upload and checksum all original assets.
3. The Railway startup harness uploads and reads back every asset before constructing a compact replacement DB alongside the source.
4. It checks row counts, SQLite integrity, foreign keys, then temporarily swaps the DB and runs authenticated `/media`, `/purchase-media`, and `/asset` UAT.
5. It removes the rollback DB only after media-route UAT succeeds, freeing the old BLOB space. If validation fails, it restores the original DB and fails startup.

The production migration runs before Gunicorn on the single Railway replica, so the site may be unavailable while the one-time asset checks complete. The harness is idempotent and leaves the existing database untouched until every object is verified. Do not replace this with an in-place `VACUUM` or a table drop on the production database.
