#!/usr/bin/env python3
"""Automated app-level UAT against a disposable copy of a compact migration."""
from __future__ import annotations

import hashlib
import json
import io
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["HARMONY_TEST"] = "1"
from app import create_app  # noqa: E402


def main():
    if len(sys.argv) != 4:
        raise SystemExit("usage: uat.py MIGRATED_DB MEDIA_DIR REPORT")
    source_db, media_dir, report_path = map(Path, sys.argv[1:])
    checks = []
    with tempfile.TemporaryDirectory(prefix="harmony-media-uat-") as work:
        data_dir = Path(work) / "db"
        data_dir.mkdir()
        shutil.copy2(source_db, data_dir / "harmony.sqlite")
        app = create_app({
            "TESTING": True,
            "APP_PASSWORD": "uat-password",
            "SECRET_KEY": "local-harness-secret",
            "SESSION_COOKIE_SECURE": False,
            "DATA_DIR": str(data_dir),
            "MEDIA_STORAGE_DIR": str(media_dir),
        })
        client = app.test_client()
        denied = client.get("/media/" + "a" * 64)
        checks.append({"id": "auth_guard", "pass": denied.status_code == 302, "status": denied.status_code})
        logged_in = client.post("/login", data={"password": "uat-password", "display_name": "Shaun"})
        checks.append({"id": "login", "pass": logged_in.status_code == 302, "status": logged_in.status_code})
        with client.session_transaction() as session:
            csrf = session.get("csrf", "")
        with sqlite3.connect(source_db) as db:
            asset = db.execute("SELECT sha,name FROM assets ORDER BY sha").fetchall()
        jpeg = None
        for sha, name in asset:
            path = media_dir / sha[:2] / sha
            data = path.read_bytes()
            if data.startswith(b"\xff\xd8\xff"):
                jpeg = (sha, name, data)
                break
        if not jpeg:
            raise RuntimeError("No JPEG fixture found in externalized assets for purchase media route")
        sha, name, expected = jpeg
        for case, route, expected_type in (
            ("media_route", f"/media/{sha}", "image/jpeg"),
            ("purchase_media_route", f"/purchase-media/{sha}", "image/jpeg"),
            ("asset_download_route", f"/asset/{sha}", "application/octet-stream"),
        ):
            response = client.get(route)
            body_sha = hashlib.sha256(response.data).hexdigest()
            ok = response.status_code == 200 and body_sha == sha and response.mimetype == expected_type
            if case == "purchase_media_route":
                ok = ok and response.headers.get("X-Content-Type-Options") == "nosniff"
            if case == "asset_download_route":
                ok = ok and "attachment" in response.headers.get("Content-Disposition", "")
            checks.append({"id": case, "pass": ok, "status": response.status_code, "sha256": body_sha, "mimetype": response.mimetype})
        fresh = expected + b"\nexternal-storage-write-path-uat"
        created = client.post(
            "/api/media/upload",
            data={"scope": "model", "scope_id": "st-capone", "file": (io.BytesIO(fresh), "uat.jpg")},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        fresh_sha = hashlib.sha256(fresh).hexdigest()
        check_write = created.status_code == 200 and created.json.get("sha") == fresh_sha
        with sqlite3.connect(data_dir / "harmony.sqlite") as db:
            stored = db.execute("SELECT data FROM assets WHERE sha=?", (fresh_sha,)).fetchone()
        check_write = check_write and stored is not None and stored[0] is None
        fetched = client.get(f"/media/{fresh_sha}")
        check_write = check_write and fetched.status_code == 200 and fetched.data == fresh
        checks.append({"id": "new_media_upload_externalized", "pass": check_write, "create_status": created.status_code, "read_status": fetched.status_code, "sha256": fresh_sha, "sqlite_blob_null": stored is not None and stored[0] is None})
    result = {"checks": checks, "pass": all(item["pass"] for item in checks)}
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    if not result["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
