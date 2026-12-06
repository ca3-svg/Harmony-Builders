#!/usr/bin/env python3
"""Require independent, commit-matched visual QA for a design profile."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILES = {
    "overview": {
        "rubric": "harness/design-rubric.json",
        "sources": [
    "templates/index.html",
    "templates/home_filters.html",
    "templates/workspace_header.html",
    "static/app.js",
    "app.py",
    "static/home_purchase.js",
    "static/homepage.css",
    "static/homepage.js",
    "static/style.css",
    "static/munzil-homebook-mark.svg",
        ],
    },
    "property-detail": {
        "rubric": "harness/property-detail-design-rubric.json",
        "sources": [
            "templates/index.html",
            "templates/workspace_header.html",
            "static/app.js",
            "static/home_purchase.js",
            "static/homepage.css",
            "static/style.css",
            "app.py",
            "listing_identity.py",
        ],
    },
}


def source_fingerprint(source_files: list[str]) -> str:
    digest = hashlib.sha256()
    for relative in source_files:
        path = ROOT / relative
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes() if path.is_file() else b"<missing>")
        digest.update(b"\0")
    return digest.hexdigest()


def current_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def screenshot_check(entry: object, viewport: dict) -> tuple[bool, str]:
    viewport_id = viewport["id"]
    if not isinstance(entry, dict):
        return False, f"{viewport_id} screenshot entry is missing"
    raw_path = entry.get("path")
    expected = entry.get("sha256")
    if not isinstance(raw_path, str) or not raw_path or not isinstance(expected, str):
        return False, f"{viewport_id} screenshot needs a repository-relative path and SHA-256"
    path = (ROOT / raw_path).resolve()
    try:
        path.relative_to(ROOT.resolve())
    except ValueError:
        return False, f"{viewport_id} screenshot must stay inside the repository workspace"
    if not path.is_file():
        return False, f"{viewport_id} screenshot not found: {raw_path}"
    content = path.read_bytes()
    if len(content) < 1024 or not content.startswith(b"\x89PNG\r\n\x1a\n"):
        return False, f"{viewport_id} screenshot must be a non-empty PNG capture"
    width, height = struct.unpack(">II", content[16:24])
    if (width, height) != (viewport["width"], viewport["height"]):
        return False, f"{viewport_id} screenshot must be {viewport['width']}×{viewport['height']} pixels; got {width}×{height}"
    actual = hashlib.sha256(content).hexdigest()
    if actual != expected:
        return False, f"{viewport_id} screenshot hash does not match the review manifest"
    return True, ""


def review(manifest_path: Path, page: str = "overview") -> dict:
    profile = PROFILES[page]
    rubric = json.loads((ROOT / profile["rubric"]).read_text(encoding="utf-8"))
    errors: list[str] = []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"status": "MODIFY", "score": 0, "errors": [f"Cannot read review manifest: {exc}"]}
    if not isinstance(manifest, dict):
        return {"status": "MODIFY", "score": 0, "errors": ["Review manifest must be a JSON object"]}

    reviewer = manifest.get("reviewer", {})
    if not isinstance(reviewer, dict) or not reviewer.get("name") or reviewer.get("independent") is not True:
        errors.append("An identified reviewer independent of implementation is required")

    commit = current_commit()
    if manifest.get("reviewed_commit") != commit:
        errors.append("Review commit does not match current HEAD; recapture and review this build")
    route = manifest.get("capture_route")
    route_pattern = rubric.get("capture_route_pattern")
    if not isinstance(route, str) or not route_pattern or not re.fullmatch(route_pattern, route):
        errors.append(f"capture_route must match this profile's route pattern: {route_pattern}")
    fingerprint = source_fingerprint(profile["sources"])
    if manifest.get("reviewed_source_fingerprint") != fingerprint:
        errors.append("Homepage source fingerprint changed after capture or review")

    screenshots = manifest.get("screenshots", {})
    if not isinstance(screenshots, dict):
        errors.append("screenshots must be a desktop/mobile object")
        screenshots = {}
    for viewport in rubric["viewports"]:
        ok, message = screenshot_check(screenshots.get(viewport["id"]), viewport)
        if not ok:
            errors.append(message)

    scores = manifest.get("scores", {})
    if not isinstance(scores, dict):
        errors.append("scores must be an object keyed by rubric dimension")
        scores = {}
    dimensions = rubric["dimensions"]
    weighted = 0.0
    score_errors = []
    for dimension in dimensions:
        value = scores.get(dimension["id"])
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 100:
            score_errors.append(f"Missing valid 0–100 score for {dimension['id']}")
            continue
        if value < rubric["minimum_dimension_score"]:
            score_errors.append(f"{dimension['id']} is below the minimum score")
        weighted += dimension["weight"] * value / 100
    errors.extend(score_errors)
    final_score = round(weighted)

    hard_checks = manifest.get("hard_checks", {})
    if not isinstance(hard_checks, dict):
        errors.append("hard_checks must be an object keyed by rubric check")
        hard_checks = {}
    failed_hard_checks = [key for key in rubric["hard_checks"] if hard_checks.get(key) is not True]
    if failed_hard_checks:
        errors.append("Hard checks failed or missing: " + ", ".join(failed_hard_checks))
    blockers = manifest.get("blockers", [])
    if not isinstance(blockers, list):
        errors.append("blockers must be a list")
    elif blockers:
        errors.append("Unresolved visual/accessibility blockers remain")

    findings = manifest.get("findings", [])
    if not isinstance(findings, list):
        errors.append("findings must be a list")
        findings = []
    else:
        documented = {
            item.get("dimension") for item in findings
            if isinstance(item, dict) and isinstance(item.get("evidence"), str) and item["evidence"].strip()
        }
        missing_findings = [item["id"] for item in dimensions if item["id"] not in documented]
        if missing_findings:
            errors.append("Add reviewer evidence for: " + ", ".join(missing_findings))

    accepted = final_score >= rubric["acceptance_threshold"] and not errors
    return {
        "status": "KEEP" if accepted else "MODIFY",
        "page": page,
        "score": final_score,
        "threshold": rubric["acceptance_threshold"],
        "reviewed_commit": commit,
        "source_fingerprint": fingerprint,
        "errors": errors,
        "failed_hard_checks": failed_hard_checks,
        "findings": findings if isinstance(findings, list) else [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", choices=PROFILES, default="overview", help="design profile to review (default: overview)")
    parser.add_argument("--fingerprint", action="store_true", help="print current commit and visual source fingerprint")
    parser.add_argument("--manifest", type=Path, help="independent visual-review JSON manifest")
    args = parser.parse_args()
    profile = PROFILES[args.page]
    if args.fingerprint:
        print(json.dumps({"page": args.page, "commit": current_commit(), "source_fingerprint": source_fingerprint(profile["sources"])}, indent=2))
        return 0
    if not args.manifest:
        parser.error("provide --manifest or use --fingerprint")
    result = review(args.manifest if args.manifest.is_absolute() else ROOT / args.manifest, args.page)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "KEEP" else 1


if __name__ == "__main__":
    sys.exit(main())
