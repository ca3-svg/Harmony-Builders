#!/usr/bin/env python3
"""Independent, read-only red-team checks for a completed lot research run."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REQUIRED = ("permanent_greenspace", "development_edge", "west_mountain_view", "lake_view")
FORBIDDEN_CONFIRMED = {"unknown", "reported_historical"}


def review(run: Path) -> dict:
    payload = json.loads((run / "lot-evidence-coverage.json").read_text(encoding="utf-8"))
    ids = [str(row.get("lot_id")) for row in payload.get("lots", [])]
    issues = []
    if len(ids) != len(set(ids)):
        issues.append("duplicate lot IDs in evidence coverage")
    if len(ids) != payload.get("source_lot_count"):
        issues.append("coverage row count does not match source lot count")
    counts = {key: {"unknown": 0, "reported_historical": 0, "county_map_screen": 0, "candidate": 0, "verified": 0, "invalid": 0} for key in REQUIRED}
    for row in payload.get("lots", []):
        screens = row.get("candidate_screens", {})
        enclosure = screens.get("plan_lot_enclosure", {})
        if enclosure and (enclosure.get("sector_count") != len(enclosure.get("neighbor_lot_centroid_sectors_within_60m", [])) or "does not establish" not in enclosure.get("method_note", "").lower()):
            issues.append(f"{row.get('lot_id')}: enclosure screen overstates or miscounts planned-lot context")
        orientation = screens.get("west_orientation", {})
        if orientation.get("candidate"):
            bearing = orientation.get("bearing_to_road_deg")
            if orientation.get("state") != "candidate_only" or not orientation.get("nearest_road_id") or bearing is None or not 225 <= bearing <= 315 or "does not prove" not in orientation.get("method_note", ""):
                issues.append(f"{row.get('lot_id')}: west orientation candidate lacks road/bearing/limitations")
        water = screens.get("lake_proximity", {})
        if water and "not lake-view evidence" not in water.get("method_note", ""):
            issues.append(f"{row.get('lot_id')}: water proximity is not separated from lake-view evidence")
        for key in REQUIRED:
            item = row.get("attributes", {}).get(key)
            if not isinstance(item, dict) or item.get("state") not in counts[key]:
                counts[key]["invalid"] += 1
                continue
            state = item["state"]
            counts[key][state] += 1
            if state == "reported_historical" and not item.get("observations"):
                issues.append(f"{row.get('lot_id')} {key}: reported state without attributed source observation")
            if state == "verified" and not item.get("source_id"):
                issues.append(f"{row.get('lot_id')} {key}: verified state without source ID")
            if state == "county_map_screen" and (key != "permanent_greenspace" or not item.get("source_url") or not item.get("source_printed_date") or item.get("distance_to_nearest_county_mapped_green_m") is None):
                issues.append(f"{row.get('lot_id')} {key}: County map screen lacks source, date, or measured distance")
            if key == "lake_view" and item.get("state") == "verified" and row.get("measured", {}).get("distance_to_mapped_water_m") is not None and not item.get("viewshed"):
                issues.append(f"{row.get('lot_id')} lake view appears to rely only on water proximity")
    # The reviewer deliberately rejects a source-coverage pass when data is merely processed.
    no_unresolved = all(v["unknown"] == 0 and v["reported_historical"] == 0 for key, v in counts.items() if key != "permanent_greenspace") and counts["permanent_greenspace"]["unknown"] == 0
    return {"reviewer": "deterministic_independent_red_team", "lot_count": len(ids), "attribute_states": counts, "issues": sorted(set(issues)), "all_claims_supported": not issues, "coverage_complete": no_unresolved, "decision": "PASS" if not issues and no_unresolved else "BLOCKED_ON_EVIDENCE_COVERAGE" if not issues else "FAIL"}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: independent_review.py RUN_DIR")
    result = review(Path(sys.argv[1]).resolve())
    target = Path(sys.argv[1]).resolve() / "independent-review.json"
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
