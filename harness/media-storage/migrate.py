#!/usr/bin/env python3
"""Create a verified compact SQLite copy and content-addressed media directory."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def safe_json_counts(conn):
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    counts = {}
    for name in names:
        quoted = '"' + name.replace('"', '""') + '"'
        counts[name] = conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
    return counts


def build_compact_database(source_path: Path, output_path: Path):
    """Copy tables into a new DB, omitting only assets.data payloads.

    This avoids a second full-size SQLite backup and avoids journaling a DROP of the
    large BLOB table on a volume with limited free space.
    """
    source_path = Path(source_path).resolve(); output_path = Path(output_path).resolve()
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite {output_path}")
    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True, timeout=120)
    source.row_factory = sqlite3.Row
    target = sqlite3.connect(output_path, timeout=120)
    try:
        target.execute("PRAGMA foreign_keys=OFF")
        schema = source.execute("SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 WHEN 'trigger' THEN 2 WHEN 'view' THEN 3 ELSE 4 END,name").fetchall()
        tables = [row for row in schema if row["type"] == "table"]
        for row in tables:
            sql = row["sql"]
            if row["name"] == "assets":
                if "data BLOB NOT NULL" in sql:
                    sql = sql.replace("data BLOB NOT NULL", "data BLOB")
                elif "data BLOB" not in sql:
                    raise ValueError("Unexpected assets schema; refusing an unsafe compact copy")
            target.execute(sql)
        for table in tables:
            name = table["name"]
            quoted = '"' + name.replace('"', '""') + '"'
            columns = [r["name"] for r in source.execute(f"PRAGMA table_info({quoted})")]
            quoted_columns = ",".join('"' + col.replace('"','""') + '"' for col in columns)
            if name == "assets":
                if columns != ["sha", "name", "data"]:
                    raise ValueError("Unexpected asset columns; refusing a lossy migration")
                rows = source.execute("SELECT sha,name FROM assets")
                sql_insert = "INSERT INTO assets(sha,name,data) VALUES(?,?,NULL)"
                while batch := rows.fetchmany(250):
                    target.executemany(sql_insert, [tuple(row) for row in batch])
                continue
            rows = source.execute(f"SELECT {quoted_columns} FROM {quoted}")
            placeholders = ",".join("?" for _ in columns)
            sql_insert = f"INSERT INTO {quoted}({quoted_columns}) VALUES({placeholders})"
            while batch := rows.fetchmany(500):
                target.executemany(sql_insert, [tuple(row) for row in batch])
        # Indexes, triggers, and views are recreated only after all data is copied.
        for row in schema:
            if row["type"] in ("index", "trigger", "view"):
                target.execute(row["sql"])
        if source.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'").fetchone():
            sequence_rows = source.execute("SELECT name,seq FROM sqlite_sequence").fetchall()
            for name, seq in sequence_rows:
                target.execute("UPDATE sqlite_sequence SET seq=? WHERE name=?", (seq, name))
                if not target.execute("SELECT changes()").fetchone()[0]:
                    target.execute("INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", (name, seq))
        target.execute(f"PRAGMA application_id={source.execute('PRAGMA application_id').fetchone()[0]}")
        target.execute(f"PRAGMA user_version={source.execute('PRAGMA user_version').fetchone()[0]}")
        target.commit()
    except Exception:
        target.rollback()
        target.close(); source.close()
        output_path.unlink(missing_ok=True)
        raise
    finally:
        try:target.close()
        except Exception:pass
        source.close()


def migrate(source: Path, output: Path, media_dir: Path):
    source = source.resolve(); output = output.resolve(); media_dir = media_dir.resolve()
    if not source.is_file() or source == output:
        raise ValueError("Source must exist and output must be a different file")
    if output.exists() or media_dir.exists():
        raise FileExistsError("Refusing to overwrite an existing output database or media directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    media_dir.mkdir(parents=True, exist_ok=False)
    source_sha_before = file_digest(source)
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as conn:
        source_counts = safe_json_counts(conn)
        assets = conn.execute("SELECT sha,name,data FROM assets ORDER BY sha")
        for row in assets:
            sha, name, data = row
            if data is None:
                raise ValueError(f"Source asset {sha} is already external but no migration source is configured")
            data = bytes(data)
            if digest(data) != sha:
                raise ValueError(f"Source asset checksum does not match key: {sha}")
            target = media_dir / sha[:2] / sha
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    build_compact_database(source, output)
    source_sha_after = file_digest(source)
    if source_sha_before != source_sha_after:
        raise RuntimeError("Source database changed during the read-only migration")
    return source_sha_before, source_counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=ROOT / "data/harmony.sqlite")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--media-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    started = datetime.now(timezone.utc).isoformat()
    source_bytes = args.source.stat().st_size
    src_sha, source_counts = migrate(args.source, args.output, args.media_dir)
    with sqlite3.connect(args.output) as db:
        db.row_factory = sqlite3.Row
        quick = db.execute("PRAGMA quick_check").fetchone()[0]
        fk_errors = [list(r) for r in db.execute("PRAGMA foreign_key_check")]
        records = db.execute("SELECT sha,name,data FROM assets ORDER BY sha").fetchall()
        null_blob = sum(row["data"] is None for row in records)
        byte_total = 0
        checksum_ok = 0
        for row in records:
            path = args.media_dir / row["sha"][:2] / row["sha"]
            data = path.read_bytes()
            byte_total += len(data)
            checksum_ok += digest(data) == row["sha"]
        output_counts = safe_json_counts(db)
    output_bytes = args.output.stat().st_size
    source_asset_bytes = args.source.stat().st_size
    reduction = (source_asset_bytes - output_bytes) / source_asset_bytes
    report = {
        "started_at": started,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "source": str(args.source.resolve()),
        "source_sha256": src_sha,
        "source_bytes": source_bytes,
        "output": str(args.output.resolve()),
        "output_bytes": output_bytes,
        "media_dir": str(args.media_dir.resolve()),
        "asset_count": len(records),
        "externalized_asset_count": null_blob,
        "verified_asset_count": checksum_ok,
        "externalized_media_bytes": byte_total,
        "asset_checksum_fraction": checksum_ok / len(records) if records else 1.0,
        "database_size_reduction_fraction": reduction,
        "sqlite_quick_check": quick,
        "foreign_key_errors": fk_errors,
        "source_table_counts": source_counts,
        "output_table_counts": output_counts,
        "source_unchanged": file_digest(args.source) == src_sha,
        "pass": quick == "ok" and not fk_errors and len(records) == null_blob == checksum_ok and source_counts == output_counts and reduction >= 0.95,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    if not report["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
