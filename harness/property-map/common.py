"""Shared, deterministic helpers for the Properties map harness."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
import fnmatch

ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = ROOT / "harness" / "property-map"
PLAN_PATH = HARNESS_DIR / "plan.json"
CONFIG_PATH = HARNESS_DIR / "config.json"
SOURCE_PATHS = [
    "app.py",
    "listing_identity.py",
    "relational.py",
    "templates/index.html",
    "templates/workspace_header.html",
    "static/app.js",
    "static/home_purchase.js",
    "static/lot_map.js",
    "static/homepage.css",
    "static/style.css",
    "static/harmony-lots.geojson",
    "harness/property-map/plan.json",
    "harness/property-map/rubric.json",
    "harness/property-map/uat.py",
    "harness/property-map/gate.py",
    "harness/property-map/run.py",
    "harness/property-map/config.json",
    "harness/property-map/evidence.template.json",
    "harness/property-map/review.template.json",
    "harness/property-map/README.md",
    "test_property_map_harness.py",
    "harness/property-map/common.py",
]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def current_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def source_fingerprint() -> str:
    digest = hashlib.sha256()
    paths = set(SOURCE_PATHS)
    for base in (ROOT / "templates", ROOT / "static", ROOT / "harness" / "property-map"):
        for path in base.rglob("*"):
            if not path.is_file() or "vendor" in path.parts:
                continue
            relative = path.relative_to(ROOT).as_posix()
            if base.name == "templates" and path.suffix in {".html", ".jinja", ".j2"}:
                paths.add(relative)
            elif base.name == "static" and path.suffix in {".js", ".css", ".json", ".svg"}:
                paths.add(relative)
            elif base.name == "property-map" and path.suffix in {".py", ".json", ".md"}:
                paths.add(relative)
    for relative in sorted(paths):
        path = ROOT / relative
        digest.update(relative.encode("utf-8") + b"\0")
        digest.update(path.read_bytes() if path.is_file() else b"<missing>")
        digest.update(b"\0")
    return digest.hexdigest()


def plan_fingerprint() -> str:
    return sha256_bytes(PLAN_PATH.read_bytes())


def safe_repo_file(raw: object) -> Path | None:
    if not isinstance(raw, str) or not raw:
        return None
    candidate = (ROOT / raw).resolve()
    try:
        candidate.relative_to(ROOT.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None
