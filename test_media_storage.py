import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

import media_storage


class MediaStorageTests(unittest.TestCase):
    def test_external_storage_keeps_sha_and_nulls_database_blob(self):
        with tempfile.TemporaryDirectory() as temp:
            data = b"\xff\xd8\xfftest-image"
            sha = hashlib.sha256(data).hexdigest()
            path = Path(temp) / "harmony.sqlite"
            with sqlite3.connect(path) as conn:
                conn.execute("CREATE TABLE assets(sha TEXT PRIMARY KEY,name TEXT NOT NULL,data BLOB)")
                media_storage.insert(conn, sha, "test.jpg", data, "image/jpeg", {"MEDIA_STORAGE_DIR": temp})
                row = conn.execute("SELECT sha,name,data FROM assets").fetchone()
                self.assertEqual(row, (sha, "test.jpg", None))
            self.assertEqual(media_storage.get(sha, {"MEDIA_STORAGE_DIR": temp}), data)

    def test_checksum_mismatch_is_refused(self):
        with self.assertRaises(ValueError):
            media_storage.put("0" * 64, b"not that digest", config={"MEDIA_STORAGE_DIR": "/tmp"})

    def test_legacy_not_null_schema_retains_inline_blob(self):
        with tempfile.TemporaryDirectory() as temp:
            data = b"legacy bytes"
            sha = hashlib.sha256(data).hexdigest()
            with sqlite3.connect(":memory:") as conn:
                conn.execute("CREATE TABLE assets(sha TEXT PRIMARY KEY,name TEXT NOT NULL,data BLOB NOT NULL)")
                media_storage.insert(conn, sha, "legacy.bin", data, config={"MEDIA_STORAGE_DIR": temp})
                self.assertEqual(conn.execute("SELECT data FROM assets").fetchone()[0], data)
            self.assertEqual(media_storage.get(sha, {"MEDIA_STORAGE_DIR": temp}), data)


if __name__ == "__main__":
    unittest.main()
