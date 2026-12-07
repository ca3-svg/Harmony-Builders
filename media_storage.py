"""Content-addressed media storage with legacy SQLite BLOB fallback.

Configure MEDIA_STORAGE_DIR for a local persistent directory, or MEDIA_S3_BUCKET
for an S3-compatible private bucket (Railway Buckets included). The database keeps
SHA-256, name, and references; object bytes can then live outside SQLite.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
from functools import lru_cache
from pathlib import Path


def _key(sha: str) -> str:
    if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha):
        raise ValueError("Invalid media SHA-256")
    return f"{sha[:2]}/{sha}"


def _setting(config, name):
    return (config or {}).get(name) or os.environ.get(name)


def configured(config=None) -> bool:
    return bool(_setting(config, "MEDIA_S3_BUCKET") or _setting(config, "MEDIA_STORAGE_DIR"))


@lru_cache(maxsize=8)
def _s3_client(region: str | None, endpoint: str | None, style: str):
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:
        raise RuntimeError("Install boto3 to use S3 media storage") from exc
    return boto3.client("s3", region_name=region, endpoint_url=endpoint, config=Config(s3={"addressing_style": style}))


def put(sha: str, data: bytes, content_type: str | None = None, config=None) -> str | None:
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError("Media checksum does not match its key")
    key = _key(sha)
    bucket = _setting(config, "MEDIA_S3_BUCKET")
    if bucket:
        client = _s3_client(_setting(config, "AWS_REGION") or _setting(config, "AWS_DEFAULT_REGION"), _setting(config, "AWS_ENDPOINT_URL_S3") or _setting(config, "AWS_ENDPOINT_URL"), _setting(config, "AWS_S3_ADDRESSING_STYLE") or "path")
        try:
            head = client.head_object(Bucket=bucket, Key=key)
            metadata = head.get("Metadata") or {}
            if metadata.get("sha256") == sha and head.get("ContentLength") == len(data):
                return key
        except Exception as exc:
            response = getattr(exc, "response", {})
            code = str((response.get("Error") or {}).get("Code", ""))
            status = (response.get("ResponseMetadata") or {}).get("HTTPStatusCode")
            if code not in ("404", "NoSuchKey", "NotFound") and status != 404:
                raise
        args = {"Bucket": bucket, "Key": key, "Body": data, "Metadata": {"sha256": sha}}
        if content_type:
            args["ContentType"] = content_type
        client.put_object(**args)
        return key
    root = _setting(config, "MEDIA_STORAGE_DIR")
    if not root:
        return None
    target = Path(root) / key
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        fd, tmp_name = tempfile.mkstemp(prefix=".upload-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
            os.replace(tmp_name, target)
        finally:
            if os.path.exists(tmp_name):os.unlink(tmp_name)
    return key


def get(sha: str, config=None) -> bytes:
    key = _key(sha)
    bucket = _setting(config, "MEDIA_S3_BUCKET")
    if bucket:
        response = _s3_client(_setting(config, "AWS_REGION") or _setting(config, "AWS_DEFAULT_REGION"), _setting(config, "AWS_ENDPOINT_URL_S3") or _setting(config, "AWS_ENDPOINT_URL"), _setting(config, "AWS_S3_ADDRESSING_STYLE") or "path").get_object(Bucket=bucket, Key=key)
        data = response["Body"].read()
    else:
        root = _setting(config, "MEDIA_STORAGE_DIR")
        if not root:
            raise FileNotFoundError("No external media storage is configured")
        data = (Path(root) / key).read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError("Stored media failed SHA-256 verification")
    return data


def delete(sha: str, config=None):
    key = _key(sha)
    bucket = _setting(config, "MEDIA_S3_BUCKET")
    if bucket:
        _s3_client(_setting(config, "AWS_REGION") or _setting(config, "AWS_DEFAULT_REGION"), _setting(config, "AWS_ENDPOINT_URL_S3") or _setting(config, "AWS_ENDPOINT_URL"), _setting(config, "AWS_S3_ADDRESSING_STYLE") or "path").delete_object(Bucket=bucket, Key=key)
        return
    root = _setting(config, "MEDIA_STORAGE_DIR")
    if root:
        try:(Path(root) / key).unlink()
        except FileNotFoundError:pass


def insert(conn, sha: str, name: str, data: bytes, content_type: str | None = None, config=None):
    """Persist bytes externally when configured, preserving legacy BLOBs as fallback."""
    key = put(sha, data, content_type, config)
    data_not_null = next((row[3] for row in conn.execute("PRAGMA table_info(assets)") if row[1] == "data"), 1)
    inline = data if key is None or data_not_null else None
    conn.execute("INSERT OR IGNORE INTO assets(sha,name,data) VALUES(?,?,?)", (sha, name, inline))
    return key
