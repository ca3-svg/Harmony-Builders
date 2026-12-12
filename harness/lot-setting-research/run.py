#!/usr/bin/env python3
"""Run a bounded, restartable, database-safe research/evaluation loop."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HARNESS_ROOT = ROOT / ".harness/lot-setting-research"
PROTECTED = [ROOT / "static/harmony-lots.geojson", ROOT / "resources/lot-outdoor-evidence.json", ROOT / "data/harmony.sqlite"]


def fingerprint(path: Path) -> dict:
    if not path.exists():
        return {"exists": False}
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    st = path.stat()
    return {"exists": True, "size": st.st_size, "sha256": h.hexdigest()}


def protected_fingerprints() -> dict:
    return {str(p.relative_to(ROOT)): fingerprint(p) for p in PROTECTED}


def run_command(args: list[str], *, env=None, check=True):
    result = subprocess.run(args, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    if check and result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(args)}\n{result.stdout[-5000:]}")
    return result


def browser_python() -> str:
    """Select a Python interpreter that can import Playwright in mixed runtimes."""
    candidates = [os.environ.get("LOT_SETTING_BROWSER_PYTHON"), sys.executable, shutil.which("python3"), shutil.which("python")]
    seen = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        check = subprocess.run([candidate, "-c", "import playwright.sync_api"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if check.returncode == 0:
            return candidate
    raise RuntimeError("Browser UAT requested, but no available Python interpreter can import playwright.sync_api")


def score(summary: dict, independent: dict, safety_ok: bool, python_ok: bool, browser_ok: bool) -> dict:
    attrs = summary["attributes"]
    source_rates = [v["source_coverage_percent"] for v in attrs.values()]
    dimensions = {
        "inventory_and_processing_coverage": {"weight": 20, "score": 100 if summary["lot_count"] == 1572 and summary["coverage_rows"] == 1572 else 0, "evidence": "one record required for every canonical lot"},
        "source_evidence_coverage": {"weight": 30, "score": round(sum(source_rates) / len(source_rates)), "evidence": attrs},
        "geographic_method_and_provenance": {"weight": 20, "score": 55 if summary.get("intersecting_planning_application_count") is not None else 25, "evidence": "County scheme, land-use, and planning sources were spatially overlaid; no authoritative open-space polygon or terrain/surface view model is established yet"},
        "data_integrity": {"weight": 15, "score": 100 if safety_ok else 0, "evidence": "Protected lot inventory, evidence sidecar, and local SQLite file SHA-256 fingerprints"},
        "automated_uat": {"weight": 15, "score": 100 if python_ok and browser_ok else 55 if python_ok else 0, "evidence": {"python": python_ok, "browser": browser_ok}},
    }
    weighted = round(sum(v["score"] * v["weight"] for v in dimensions.values()) / 100)
    hard_gates = {
        "all_lots_retained_once": summary["lot_count"] == 1572 and summary["coverage_rows"] == 1572,
        "all_four_attributes_explicit_for_every_lot": all(v["lot_records"] == 1572 for v in attrs.values()),
        "source_evidence_complete": all(v["lots_unresolved"] == 0 for v in attrs.values()),
        "no_database_or_inventory_mutation": safety_ok,
        "independent_claim_safety_passed": independent.get("all_claims_supported") and not independent.get("issues"),
        "automated_uat_passed": python_ok and browser_ok,
    }
    return {"weighted_score": weighted, "threshold": 90, "dimensions": dimensions, "hard_gates": hard_gates, "status": "PASS" if all(hard_gates.values()) and weighted >= 90 else "BLOCKED"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", action="store_true", help="Read public County ArcGIS services and save immutable snapshots")
    parser.add_argument("--offline", action="store_true", help="Audit existing artifacts only; do not make network requests")
    parser.add_argument("--browser-uat", action="store_true", help="Run the existing desktop/mobile Properties Map UAT")
    parser.add_argument("--skip-browser-uat", action="store_true", help="Skip browser UAT (score is capped and release gate fails)")
    parser.add_argument("--max-iterations", type=int, default=3)
    args = parser.parse_args()
    if args.max_iterations < 1 or args.max_iterations > 10:
        parser.error("--max-iterations must be from 1 to 10")
    if args.offline and args.network:
        parser.error("choose --offline or --network")
    do_network = args.network or not args.offline
    HARNESS_ROOT.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run = HARNESS_ROOT / f"run-{started}"
    run.mkdir()
    before = protected_fingerprints()
    (run / "baseline.json").write_text(json.dumps({"captured_at": started, "protected_files": before, "database_access": "none; hash only", "production_access": False}, indent=2) + "\n")
    events = []
    no_progress = False
    status = "IN_PROGRESS"
    python_ok = False
    browser_ok = False
    summary = {}
    independent = {}
    for iteration in range(1, args.max_iterations + 1):
        event = {"iteration": iteration, "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        try:
            if iteration == 1 and do_network:
                acquire = run_command([sys.executable, str(HERE / "acquire.py"), "--output", str(run)])
                event["acquisition"] = "success"
                event["acquisition_log"] = acquire.stdout
            elif iteration == 1:
                snapshots = [p for p in HARNESS_ROOT.glob("run-*/manifest.json") if p.parent != run]
                if not snapshots:
                    raise FileNotFoundError("Offline mode needs a prior saved source snapshot. Run once with --network to acquire official reference layers.")
                prior_manifest = max(snapshots, key=lambda p: p.stat().st_mtime)
                shutil.copytree(prior_manifest.parent / "sources", run / "sources")
                shutil.copy2(prior_manifest, run / "manifest.json")
                event["acquisition"] = "reused_immutable_snapshot"
                event["source_run"] = prior_manifest.parent.name
            print(f"[lot-setting loop {iteration}/{args.max_iterations}] acquire and validate spatial layers")
            spatial = run_command(["/usr/bin/python3", str(HERE / "spatial_audit.py"), str(run)])
            summary = json.loads((run / "spatial-summary.json").read_text())
            independent_proc = run_command([sys.executable, str(HERE / "independent_review.py"), str(run)])
            independent = json.loads((run / "independent-review.json").read_text())
            event["spatial_audit"] = "success"
            event["independent_review"] = independent["decision"]
            # UAT includes the data contract tests and, unless explicitly skipped, the existing browser journeys.
            test_env = os.environ.copy()
            test_env["LOT_SETTING_RUN_DIR"] = str(run)
            unit = run_command([sys.executable, str(HERE / "test_harness.py")], check=False, env=test_env)
            python_ok = unit.returncode == 0
            (run / "unit-test.log").write_text(unit.stdout, encoding="utf-8")
            if args.browser_uat:
                selected_browser_python = browser_python()
                browser = run_command([selected_browser_python, str(ROOT / "harness/property-map/uat.py")], check=False)
                browser_ok = browser.returncode == 0
                (run / "browser-uat.log").write_text(f"python={selected_browser_python}\n" + browser.stdout, encoding="utf-8")
            else:
                browser_ok = False
                event["browser_uat"] = "not_run; pass --browser-uat"
            after = protected_fingerprints()
            safety_ok = before == after
            event["protected_data_unchanged"] = safety_ok
            event["unit_tests_passed"] = python_ok
            event["browser_uat_passed"] = browser_ok
            report = score(summary, independent, safety_ok, python_ok, browser_ok)
            report.update({"run_id": run.name, "iteration": iteration, "summary": summary, "independent_review": independent, "protected_data_unchanged": safety_ok, "database_write_attempted": False, "production_database_accessed": False})
            (run / "scorecard.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            event["score"] = report["weighted_score"]
            event["gate_status"] = report["status"]
            events.append(event)
            if report["status"] == "PASS":
                status = "PASS"
                break
            # Stop only when identical inputs cannot improve the result; the report names external blockers.
            status = "BLOCKED_EXTERNAL_DATA_OR_UAT"
            if iteration > 1 or no_progress:
                event["stop_reason"] = "No new authoritative source layer or accepted UAT evidence was introduced; repeating the same inputs cannot truthfully remove the evidence gaps."
                break
            no_progress = True
            event["next_iteration"] = "Revalidate immutable artifacts once; no automatic source claims are created from missing data."
        except Exception as exc:
            event["error"] = f"{type(exc).__name__}: {exc}"
            events.append(event)
            status = "BLOCKED"
            break
    after = protected_fingerprints()
    safety_ok = before == after
    (run / "loop-state.json").write_text(json.dumps({"run_id": run.name, "status": status, "iterations": events, "protected_data_unchanged": safety_ok, "database_write_attempted": False, "production_database_accessed": False}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if summary:
        (run / "next-actions.md").write_text(
            "# Next actions to close the source gaps\n\n"
            "1. Obtain County GIS digital polygons for adopted municipal reserve, environmental reserve, owners-association open space, lake edge, and current approved/developed phase boundaries for all Harmony stages. County lists digital GIS data for purchase; its public REST metadata does not state redistribution terms. Confirm personal-use terms and effective dates.\n"
            "2. Obtain or verify local 1–2 m (or better) DTM and DSM/LiDAR coverage around Harmony, including flight date, vertical datum, building and vegetation treatment, licence, and tile completeness. The harness has not found a validated local surface model.\n"
            "3. If only plan figures are offered, digitize them with distributed control/check points and an RMSE acceptance limit appropriate to lot-scale adjacency; retain the original plan page, control points, transform, and reviewer sign-off.\n"
            "4. Repeat the full pipeline; test boundary strips, lots separated from greenspace by roads, false listing claims, lake-distance false positives, and 2/3/loft-height obstruction scenarios.\n"
            "5. Only after all source hard gates pass, stage an additive versioned evidence import. Back up the current database, preserve all household assessment rows, compare before/after table counts and IDs, then run app browser UAT. This harness does not import or edit the database.\n",
            encoding="utf-8")
    print(json.dumps({"run_dir": str(run), "status": status, "score": report.get("weighted_score") if summary else None, "protected_data_unchanged": safety_ok, "database_write_attempted": False, "report": str(run / "scorecard.json") if summary else str(run / "loop-state.json")}, indent=2))
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
