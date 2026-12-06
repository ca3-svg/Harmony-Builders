#!/usr/bin/env python3
"""Run automated inventory acceptance checks and retain review and feedback."""

import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from lotworks_harness import geometry_valid, now_iso
from track_inventory import EXPECTED_TILES, MAP, parse_price, save

ROOT = Path(__file__).resolve().parent
DETAIL_POINTS = ((580, 105), (720, 230), (660, 280), (611, 355),
                 (420, 425), (760, 520), (535, 630), (700, 710))
CASES = {
    "map": "Compare at least three lots across available, hold and sold with the official map. Record lot IDs, status and whether each polygon is in the right place.",
    "detail": "Open a sampled lot on the official map and check the captured address, builder and phase. Record which fields were present and whether they matched.",
    "history": "Read the saved changes and check that first seen, released, hold, sold and missing are understandable. Use the scenario evidence if the live captures have no changes.",
    "coverage": "Check that the reported map extent, detail coverage and price availability are clear enough to decide whether to use this snapshot.",
}
TABLES = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, created TEXT NOT NULL, fingerprint TEXT NOT NULL, report TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES runs(id), case_id TEXT NOT NULL,
    reviewer TEXT NOT NULL, result TEXT NOT NULL, note TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES runs(id), case_id TEXT NOT NULL,
    author TEXT NOT NULL, priority TEXT NOT NULL, note TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS retests (
    id INTEGER PRIMARY KEY, feedback_id INTEGER NOT NULL REFERENCES feedback(id),
    run_id INTEGER NOT NULL REFERENCES runs(id), reviewer TEXT NOT NULL,
    result TEXT NOT NULL, note TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS acceptance (
    run_id INTEGER PRIMARY KEY REFERENCES runs(id), reviewer TEXT NOT NULL,
    note TEXT NOT NULL, created TEXT NOT NULL
);
"""


def fingerprint():
    digest = sha256()
    repo = ROOT.parents[1]
    paths = [*ROOT.glob("*.py"), ROOT / "lotworks-research-plan.json", repo / "app.py",
             *sorted((repo / "templates").rglob("*.html")), *sorted((repo / "static").glob("*.js")),
             *sorted((repo / "static").glob("*.css"))]
    for path in sorted(paths):
        name = str(path.relative_to(repo))
        digest.update(name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def scenario_checks():
    def lot(key, status, price=None):
        return {"id": str(key), "properties": {"status": status, "price_cad": parse_price(price)}}

    def snapshot(second, lots, tiles=("1",)):
        return {"features": lots, "metadata": {
            "observed_at": f"2026-01-01T00:00:{second:02d}+00:00", "tiles": list(tiles),
        }}

    before = snapshot(1, [lot(1, "Coming Soon"), lot(2, "Available"), lot(3, "On Hold"),
                          lot(4, "Available", "$400,000"), lot(5, "Available"), lot(6, "Available", 100)])
    after = snapshot(2, [lot(1, "Available"), lot(2, "On Hold"), lot(3, "Sold"),
                         lot(4, "Available", 420000), lot(6, "Available"), lot(7, "Available")])
    expected = {"1": "released", "2": "hold", "3": "sold", "4": "price_changed",
                "5": "missing_from_capture", "7": "first_seen_available"}
    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "inventory.sqlite"
        baseline = save(db, before)
        events = save(db, after)
        actual = {event["lot"]: event["type"] for event in events}
        price = next((e for e in events if e["type"] == "price_changed"), {})
        checks = {
            "baseline_has_no_events": baseline == [],
            "expected_transitions": actual == expected and len(events) == len(expected),
            "price_values_and_currency": (price.get("before"), price.get("after"), price.get("currency"))
            == ("400000.00", "420000.00", "CAD"),
        }
        for name, bad in (
            ("reject_repeat_timestamp", after),
            ("reject_changed_footprint", snapshot(3, after["features"], ("2",))),
            ("reject_large_inventory_drop", snapshot(3, after["features"][:1])),
        ):
            try:
                save(db, bad)
            except ValueError:
                checks[name] = True
            else:
                checks[name] = False
        with closing(sqlite3.connect(db)) as conn:
            checks["history_survives_failed_captures"] = conn.execute(
                "SELECT COUNT(*) FROM snapshots"
            ).fetchone()[0] == 2
    return checks, events


def live_checks(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        rows = conn.execute(
            "SELECT id, observed_at, inventory, events FROM snapshots ORDER BY id DESC LIMIT 2"
        ).fetchall()
    if not rows:
        raise ValueError("Capture public inventory before running acceptance review")
    snapshot_id, observed, raw, changes = rows[0]
    doc = json.loads(raw)
    features = doc["features"]
    meta = doc["metadata"]
    identifiers = [f["id"] for f in features]
    properties = [f["properties"] for f in features]
    detail_examples = [
        {"id": f["id"], "status": f["properties"]["status"],
         "point": f["properties"].get("source_properties", {}).get("jsonpoint"),
         "details": f["properties"]["details"]}
        for f in features if f["properties"].get("details")
    ]
    samples = {}
    for f in features:
        props = f["properties"]
        status = props.get("status")
        if status in {"Available", "On Hold", "Sold"} and status not in samples:
            samples[status] = {
                "id": f["id"], "point": props.get("source_properties", {}).get("jsonpoint")
            }
    return {
        "snapshot_id": snapshot_id, "observed_at": observed, "source": MAP,
        "sha256": sha256(raw.encode()).hexdigest(), "lot_count": len(features),
        "detail_count": len(detail_examples),
        "price_count": sum(p.get("price_cad") is not None for p in properties),
        "statuses": dict(Counter(p.get("status") for p in properties)),
        "map_samples": samples, "detail_examples": detail_examples[:5],
        "coverage": meta.get("coverage"),
        "previous_observation": rows[1][1] if len(rows) > 1 else None,
        "changes": dict(Counter(e["type"] for e in json.loads(changes))),
        "checks": {
            "official_map_source": meta.get("source_url") == MAP,
            "complete_configured_footprint": set(meta.get("tiles", [])) == EXPECTED_TILES,
            "unique_stable_ids": bool(identifiers) and all(identifiers) and len(set(identifiers)) == len(identifiers),
            "polygon_geometry": bool(features) and all(
                f["geometry"]["type"] in {"Polygon", "MultiPolygon"} and geometry_valid(f["geometry"])
                for f in features
            ),
            "status_labels_present": bool(properties) and all(p.get("status") for p in properties),
            "status_codes_match_map_legend": bool(properties) and all(
                p["status"] == meta.get("legend", {}).get(p["status_raw"], "Unknown")
                for p in properties
            ),
            "sampled_address_matches_visible_panel": any(
                item["details"].get("address_visible_in_panel")
                and item["details"].get("builder")
                and item["details"].get("phase")
                for item in detail_examples
            ),
            "unpriced_lots_have_no_invented_price": all(
                p.get("price_cad") is None
                or p.get("price_source") == "supplied_authorized_export"
                for p in properties
            ),
        },
    }


def valid_lot_polygon(geom):
    if not geometry_valid(geom):
        return False
    polygons = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    return all(len(ring) >= 4 and ring[0] == ring[-1]
               and len({tuple(point[:2]) for point in ring}) >= 3
               and all(-115 < point[0] < -114 and 51 < point[1] < 52 for point in ring)
               for polygon in polygons for ring in polygon)


def full_detail_checks(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    features = data.get("features", [])
    ids = [str(f["id"]).strip() if f.get("id") is not None else "" for f in features]
    props = [f.get("properties", {}) for f in features]
    addresses = [re.sub(r"\s+", " ", (p.get("address") or "")).strip().casefold() for p in props]
    return {
        "artifact_sha256": sha256(path.read_bytes()).hexdigest(),
        "lot_count": len(features),
        "address_count": sum(bool(p.get("address")) for p in props),
        "builder_count": sum(bool(p.get("builder")) for p in props),
        "missing_builder_count": sum(not p.get("builder") for p in props),
        "price_count": sum(p.get("lotprice") is not None for p in props),
        "phase_count": len({str(p.get("phase")) for p in props if p.get("phase") is not None}),
        "checks": {
            "source_is_harmony_map": data.get("metadata", {}).get("source_url") == MAP,
            "all_response_rows_captured": len(features) == data.get("metadata", {}).get("response_total_rows"),
            "every_lot_has_stable_id": bool(features) and all(ids),
            "stable_ids_unique": len(set(ids)) == len(ids),
            "all_lots_have_addresses": bool(features) and all(addresses),
            "addresses_unique": len(set(addresses)) == len(addresses),
            "all_lots_have_valid_polygons": bool(features) and all(
                (f.get("geometry") or {}).get("type") in {"Polygon", "MultiPolygon"}
                and valid_lot_polygon(f["geometry"]) for f in features
            ),
            "detail_query_has_no_errors": not data.get("metadata", {}).get("detail_query_errors"),
        },
    }


def history_coverage(inventory, snapshot):
    full_ids = {str(f["id"]) for f in json.loads(snapshot.read_bytes())["features"]}
    with closing(sqlite3.connect(inventory.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        row = conn.execute("SELECT inventory FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
    tracked_ids = {str(f["id"]) for f in json.loads(row[0])["features"]}
    return {"captured": len(full_ids), "tracked": len(tracked_ids),
            "outside_history": sorted(full_ids - tracked_ids), "same_roster": full_ids == tracked_ids}


def converge(args):
    """Retry bounded live acquisition. Stop early for deterministic defects."""
    checks, events = scenario_checks()
    attempts = []
    live = None
    full = None
    if all(checks.values()):
        detail_cmd = [sys.executable, str(ROOT / "capture_full_details.py"),
                      "--chromium", args.chromium]
        cmd = [sys.executable, str(ROOT / "track_inventory.py"), "--database",
               str(args.inventory), "capture", "--chromium", args.chromium]
        for x, y in DETAIL_POINTS:
            cmd.extend(("--detail-point", str(x), str(y)))
        for attempt in range(1, args.attempts + 1):
            try:
                full_capture = subprocess.run(detail_cmd, capture_output=True, text=True,
                                              timeout=100, check=False)
                if full_capture.returncode:
                    attempts.append({"attempt": attempt,
                                     "capture_error": full_capture.stderr.strip()[-800:]})
                    continue
                full = full_detail_checks(ROOT.parent.parent / ".harness/lotworks/harmony-all-lots.geojson")
                if not all(full["checks"].values()):
                    attempts.append({"attempt": attempt, "full_detail_failed_checks":
                                     [name for name, passed in full["checks"].items() if not passed]})
                    continue
                capture = subprocess.run(cmd, capture_output=True, text=True, timeout=100, check=False)
            except subprocess.TimeoutExpired:
                attempts.append({"attempt": attempt, "capture_error": "Browser capture exceeded 100 seconds"})
                continue
            if capture.returncode:
                attempts.append({"attempt": attempt, "capture_error": capture.stderr.strip()[-800:]})
                continue
            live = live_checks(args.inventory)
            captured = json.loads(capture.stdout)
            same_capture = captured["observed_at"] == live["observed_at"]
            failures = [name for name, passed in live["checks"].items() if not passed]
            attempts.append({"attempt": attempt, "snapshot_id": live["snapshot_id"],
                             "same_capture": same_capture, "failed_checks": failures,
                             "full_detail_lot_count": full["lot_count"],
                             "full_detail_checks": full["checks"]})
            if same_capture and failures not in (["sampled_address_matches_visible_panel"],):
                break
    passed = bool(live and all(live["checks"].values()) and attempts[-1].get("same_capture"))
    from uat_map import review
    snapshot = ROOT.parents[1] / ".harness/lotworks/harmony-all-lots.geojson"
    product = review(args.chromium, snapshot) if snapshot.exists() else {"state": "blocked", "reason": "missing capture"}
    return {
        "interactive_map": product,
        "history_coverage": history_coverage(args.inventory, snapshot) if live else None,
        "mode": "automated", "live": live, "full_community_details": full if live else None,
        "scenarios": checks, "scenario_events": events,
        "attempts": attempts, "automated_pass": passed and all(checks.values()),
        "scope": ["configured public viewport", "sampled public detail",
                  "release, hold, sale and supplied-price scenarios"],
        "coverage_limits": ["community-wide detail and price coverage", "scheduled capture"],
    }


def get_run(conn, run_id):
    row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise ValueError(f"Unknown review run {run_id}")
    return row


def backlog(conn):
    return [dict(row) for row in conn.execute("""
        SELECT f.*, COALESCE(r.result, 'open') AS state, r.run_id AS retest_run,
               r.note AS retest_note, r.reviewer AS retested_by
        FROM feedback f LEFT JOIN retests r ON r.id =
            (SELECT MAX(id) FROM retests WHERE feedback_id = f.id)
        ORDER BY CASE f.priority WHEN 'blocker' THEN 0 WHEN 'issue' THEN 1 ELSE 2 END, f.id
    """)]


def status(conn, run_id):
    run = get_run(conn, run_id)
    reviews = {row["case_id"]: dict(row) for row in conn.execute("""
        SELECT * FROM reviews WHERE run_id = ? ORDER BY id
    """, (run_id,))}
    pending = backlog(conn)
    report = json.loads(run["report"])
    blockers = [f["id"] for f in pending if f["state"] != "fixed" and f["priority"] == "blocker"]
    reasons = []
    if run["fingerprint"] != fingerprint():
        reasons.append("Tracker or review code changed. Start a new review run.")
    if not report["automated_pass"]:
        reasons.append("Automated checks failed.")
    automated = report.get("mode") == "automated"
    if automated and report.get("interactive_map", {}).get("state") != "accepted":
        reasons.append("Interactive map acceptance outstanding.")
    if automated and not (report.get("history_coverage") or {}).get("same_roster"):
        reasons.append("Full-community change history has not covered every captured lot.")
    if not automated:
        for case in CASES:
            if reviews.get(case, {}).get("result") != "pass":
                reasons.append(f"Human acceptance check outstanding: {case}")
    if blockers:
        reasons.append(f"Open blockers: {blockers}")
    accepted = conn.execute("SELECT * FROM acceptance WHERE run_id = ?", (run_id,)).fetchone()
    return {
        "run": run_id, "created": run["created"], "evidence": report, "human_checks": CASES,
        "human_reviews": reviews, "feedback": pending, "remaining": reasons,
        "inventory_state": "passed" if report["automated_pass"] else "failed",
        "interactive_map_state": report.get("interactive_map", {}).get("state", "unverified"),
        "recorded_acceptance": dict(accepted) if accepted else None,
        "state": ("blocked" if automated else "needs_review") if reasons
        else "accepted" if accepted else "ready_for_acceptance",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, default=Path(".harness/lotworks/uat.sqlite"))
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--inventory", type=Path, default=Path(".harness/lotworks/inventory.sqlite"))
    auto = commands.add_parser("converge", help="Capture, test, retry and record automated acceptance")
    auto.add_argument("--inventory", type=Path, default=Path(".harness/lotworks/inventory.sqlite"))
    auto.add_argument("--chromium", default="/usr/bin/chromium")
    auto.add_argument("--attempts", type=int, choices=range(1, 4), default=2)
    for cmd in ("status", "review", "feedback", "retest", "accept"):
        sub = commands.add_parser(cmd)
        sub.add_argument("run", type=int)
        if cmd != "status":
            sub.add_argument("--by", required=True)
            sub.add_argument("--note", required=True)
        if cmd in {"review", "feedback"}:
            sub.add_argument("--case", choices=list(CASES) + (["other"] if cmd == "feedback" else []), required=True)
        if cmd == "review":
            sub.add_argument("--result", choices=("pass", "fail"), required=True)
        if cmd == "feedback":
            sub.add_argument("--priority", choices=("blocker", "issue", "idea"), required=True)
        if cmd == "retest":
            sub.add_argument("--feedback-id", type=int, required=True)
            sub.add_argument("--result", choices=("open", "fixed"), required=True)
    args = parser.parse_args()
    os.umask(0o077)
    if args.command not in {"run", "converge", "status"} and (not args.by.strip() or not args.note.strip()):
        parser.error("Reviewer and an evidence or feedback note are required")
    report = converge(args) if args.command == "converge" else None
    args.ledger.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with closing(sqlite3.connect(args.ledger)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(TABLES)
        # Serialize a decision with the review and blocker state that it uses.
        conn.execute("BEGIN IMMEDIATE")
        if args.command in {"run", "converge"}:
            if report is None:
                live = live_checks(args.inventory)
                checks, events = scenario_checks()
                report = {"live": live, "scenarios": checks, "scenario_events": events,
                          "automated_pass": all(checks.values()) and all(live["checks"].values())}
            cursor = conn.execute(
                "INSERT INTO runs (created, fingerprint, report) VALUES (?, ?, ?)",
                (now_iso(), fingerprint(), json.dumps(report)),
            )
            args.run = cursor.lastrowid
            if args.command == "converge" and not status(conn, args.run)["remaining"]:
                conn.execute("INSERT INTO acceptance VALUES (?, ?, ?, ?)", (
                    args.run, "Automated LotWorks UAT",
                    "Live capture checks and isolated inventory scenarios passed.", now_iso(),
                ))
        else:
            get_run(conn, args.run)
        if args.command == "review":
            conn.execute("""INSERT INTO reviews (run_id, case_id, reviewer, result, note, created)
                            VALUES (?, ?, ?, ?, ?, ?)""",
                         (args.run, args.case, args.by, args.result, args.note, now_iso()))
        elif args.command == "feedback":
            conn.execute("""INSERT INTO feedback (run_id, case_id, author, priority, note, created)
                            VALUES (?, ?, ?, ?, ?, ?)""",
                         (args.run, args.case, args.by, args.priority, args.note, now_iso()))
        elif args.command == "retest":
            finding = conn.execute("SELECT * FROM feedback WHERE id = ?", (args.feedback_id,)).fetchone()
            if finding is None or args.run < finding["run_id"]:
                raise ValueError("Use the finding's original run or a later run")
            run = get_run(conn, args.run)
            if args.result == "fixed" and (
                args.run <= finding["run_id"] or run["fingerprint"] != fingerprint()
                or not json.loads(run["report"])["automated_pass"]
            ):
                raise ValueError("Closing a finding requires a newer run with current code and passing checks")
            conn.execute("""INSERT INTO retests (feedback_id, run_id, reviewer, result, note, created)
                            VALUES (?, ?, ?, ?, ?, ?)""",
                         (args.feedback_id, args.run, args.by, args.result, args.note, now_iso()))
        elif args.command == "accept":
            current = status(conn, args.run)
            if current["remaining"]:
                raise ValueError("; ".join(current["remaining"]))
            if current["recorded_acceptance"]:
                raise ValueError("This run already has a recorded acceptance")
            conn.execute("INSERT INTO acceptance VALUES (?, ?, ?, ?)",
                         (args.run, args.by, args.note, now_iso()))
        result = status(conn, args.run)
    print(json.dumps(result, indent=2))
    if args.command == "converge":
        return 0 if result["state"] == "accepted" else 2
    return 2 if args.command == "run" and not result["evidence"]["automated_pass"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, sqlite3.Error, ValueError, KeyError) as exc:
        sys.exit(f"LotWorks UAT: {exc}")
