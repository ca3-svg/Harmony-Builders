# Media storage migration harness

The app currently stores photos and other binary assets inside SQLite. This makes routine database copies and updates scale with the entire media library. The migration preserves every SHA-256 asset ID and its relational references, while moving bytes into a private content-addressed store.

## What the harness does

`run.py` reads `data/harmony.sqlite` without modifying it, creates a timestamped compact DB and `media/` directory under ignored `data/`, verifies every asset hash, SQLite integrity, foreign keys, unchanged table counts, and runs Flask client UAT on a disposable copy. The existing source database is never overwritten.

```sh
python harness/media-storage/run.py
```

The report is `data/media-migration-<UTC timestamp>/final-gate.json`; detailed reports include the source fingerprint, byte counts, hash coverage, relational checks, and each UAT result.

## Storage configuration

Local persistent media storage: set `MEDIA_STORAGE_DIR=/path/to/private/media`. For Railway object storage set `MEDIA_S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, and the Railway endpoint in `AWS_ENDPOINT_URL_S3`. Credentials must be stored in Railway variables and never committed. S3-compatible access requires `boto3`.

The app retains inline BLOB reads for backward compatibility. When external storage is configured, new assets go to it. An old `NOT NULL` assets schema also keeps a BLOB copy until it is migrated. The migration output changes only the `assets.data` nullability; asset keys and all linked rows stay intact. The HTTP `/media`, `/purchase-media`, and `/asset` routes transparently serve either storage form.

## Promotion sequence

1. Run and inspect the local migration report and UAT.
2. Provision a private object bucket; upload and checksum all original assets.
3. Create a compact copy of the Railway DB without replacing its source; verify counts and references.
4. Deploy code configured for object storage and test authenticated media routes.
5. Swap the DB only after health, integrity, media, and listing UAT pass. Retain the prior DB until post-swap verification passes.

Never run `VACUUM` in place on the production volume. `VACUUM INTO` writes a new compact file and leaves the source intact.
