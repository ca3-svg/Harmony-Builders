#!/usr/bin/env python3
"""Railway one-time pre-Gunicorn migration; safe to retry after interruption."""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import media_storage
from media_cache import file_type


def db_counts(conn):
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    result = {}
    for table in tables:
        q = '"' + table.replace('"', '""') + '"'
        result[table] = conn.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0]
    return result


def migrate():
    if not (os.environ.get("MEDIA_S3_BUCKET") or os.environ.get("MEDIA_STORAGE_DIR")):
        print("Media migration skipped: no external media store is configured", flush=True, file=sys.stderr)
        return
    bucket_name = os.environ.get("MEDIA_S3_BUCKET") or "local-filesystem"
    data_dir = Path(os.environ.get("DATA_DIR", "/data"))
    db_path = data_dir / "harmony.sqlite"
    marker = data_dir / ".harmony-media-storage-v1.json"
    backup_path = data_dir / "harmony.sqlite.media-rollback"
    compact_path = data_dir / "harmony.sqlite.compacting"
    if marker.exists():
        saved = json.loads(marker.read_text())
        if saved.get("bucket") == bucket_name:
            print("Media migration already verified", flush=True, file=sys.stderr)
            return
    if not db_path.is_file():
        raise RuntimeError(f"Database file not found: {db_path}")
    started = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(db_path, timeout=120)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=120000")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("PRAGMA journal_mode=DELETE")
        counts_before = db_counts(conn)
        assets = [(r["sha"], r["name"]) for r in conn.execute("SELECT sha,name FROM assets ORDER BY sha")]
    finally:
        conn.close()
    if not assets:
        raise RuntimeError("No media rows found; refusing to mark storage migration complete")

    def migrate_asset(asset):
        sha, name = asset
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=120) as read_db:
            row = read_db.execute("SELECT data FROM assets WHERE sha=?", (sha,)).fetchone()
        data = row[0]
        if data is None:
            data = media_storage.get(sha)
        data = bytes(data)
        if hashlib.sha256(data).hexdigest() != sha:
            raise RuntimeError(f"Source asset checksum failure: {sha}")
        if row[0] is not None:
            mime, _ = file_type(data)
            media_storage.put(sha, data, mime)
        # Verify the actual remote bytes before the DB copy can discard its BLOB.
        remote = media_storage.get(sha)
        if hashlib.sha256(remote).hexdigest() != sha:
            raise RuntimeError(f"Object store read-back checksum failure: {sha}")
        return len(data)

    sizes = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for index, size in enumerate(pool.map(migrate_asset, assets), 1):
            sizes.append(size)
            if index % 250 == 0 or index == len(assets):
                print(f"Verified object-store media: {index}/{len(assets)}", flush=True, file=sys.stderr)

    # Rebuild just this table so its BLOB column can be NULL. References remain on
    # the same table name and asset SHA values; upload/readback was already proven.
    conn = sqlite3.connect(db_path, timeout=120)
    try:
        conn.execute("PRAGMA busy_timeout=120000")
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("PRAGMA legacy_alter_table=ON")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TABLE assets_replacement(sha TEXT PRIMARY KEY,name TEXT NOT NULL,data BLOB)")
        conn.execute("INSERT INTO assets_replacement(sha,name,data) SELECT sha,name,NULL FROM assets")
        conn.execute("DROP TABLE assets")
        conn.execute("ALTER TABLE assets_replacement RENAME TO assets")
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    if compact_path.exists():compact_path.unlink()
    with sqlite3.connect(db_path, timeout=120) as conn:
        conn.execute("VACUUM INTO ?", (str(compact_path),))
    with sqlite3.connect(compact_path) as compact:
        integrity = compact.execute("PRAGMA quick_check").fetchone()[0]
        fk_errors = [list(r) for r in compact.execute("PRAGMA foreign_key_check")]
        counts_after = db_counts(compact)
        remaining = compact.execute("SELECT COUNT(*) FROM assets WHERE data IS NOT NULL").fetchone()[0]
        if integrity != "ok" or fk_errors or counts_before != counts_after or remaining:
            compact_path.unlink(missing_ok=True)
            raise RuntimeError("Compacted database failed integrity, references, counts, or BLOB-removal check")

    # Keep the source in place until the compact copy has passed structural checks.
    # On the first run rename it to a rollback file; the backup is removed only after
    # authenticated HTTP UAT passes against the replacement.
    if not backup_path.exists():
        os.replace(db_path, backup_path)
    os.replace(compact_path, db_path)
    try:
        os.environ["HARMONY_TEST"] = "1"
        from app import create_app
        with tempfile.TemporaryDirectory(prefix="media-storage-uat-") as temp:
            test_db_dir = Path(temp) / "db"
            test_db_dir.mkdir()
            shutil.copy2(db_path, test_db_dir / "harmony.sqlite")
            test_app = create_app({
                "TESTING": True,
                "APP_PASSWORD": os.environ["APP_PASSWORD"],
                "SECRET_KEY": os.environ["SECRET_KEY"],
                "SESSION_COOKIE_SECURE": False,
                "DATA_DIR": str(test_db_dir),
                "MEDIA_S3_BUCKET": os.environ.get("MEDIA_S3_BUCKET", ""),
                "MEDIA_STORAGE_DIR": os.environ.get("MEDIA_STORAGE_DIR", ""),
                "AWS_REGION": os.environ.get("AWS_REGION", ""),
                "AWS_ENDPOINT_URL_S3": os.environ.get("AWS_ENDPOINT_URL_S3", ""),
                "AWS_S3_ADDRESSING_STYLE": os.environ.get("AWS_S3_ADDRESSING_STYLE", "path"),
            })
            client = test_app.test_client()
            if client.post("/login", data={"password": os.environ["APP_PASSWORD"], "display_name": "Shaun"}).status_code != 302:
                raise RuntimeError("Login UAT failed")
            with sqlite3.connect(db_path) as db:
                test_assets = db.execute("SELECT sha FROM assets WHERE lower(name) LIKE '%.jpg' OR lower(name) LIKE '%.jpeg' ORDER BY sha").fetchall()
            jpeg_sha = next((sha for (sha,) in test_assets if media_storage.get(sha).startswith(b"\xff\xd8\xff")), None)
            if not jpeg_sha:
                raise RuntimeError("No JPEG asset available for media-route UAT")
            for route in (f"/media/{jpeg_sha}", f"/purchase-media/{jpeg_sha}", f"/asset/{jpeg_sha}"):
                response = client.get(route)
                if response.status_code != 200 or hashlib.sha256(response.data).hexdigest() != jpeg_sha:
                    raise RuntimeError(f"HTTP media UAT failed at {route}")
        backup_path.unlink(missing_ok=True)
        report = {
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "started_at": started,
            "bucket": bucket_name,
            "asset_count": len(assets),
            "verified_bytes": sum(sizes),
            "sqlite_quick_check": integrity,
            "foreign_key_errors": fk_errors,
            "source_table_counts_match": counts_before == counts_after,
            "database_bytes": db_path.stat().st_size,
            "decision": "PASS",
        }
        marker.write_text(json.dumps(report, indent=2) + "\n")
        print("Media migration passed database checks and authenticated route UAT", flush=True, file=sys.stderr)
    except Exception:
        # The backup is retained until every HTTP read check passes.
        if backup_path.exists():
            failed_path = data_dir / "harmony.sqlite.failed-media-migration"
            failed_path.unlink(missing_ok=True)
            os.replace(db_path, failed_path)
            os.replace(backup_path, db_path)
        raise


if __name__ == "__main__":
    migrate()
