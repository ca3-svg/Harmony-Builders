#!/usr/bin/env python3
"""Release gate for the map-first Properties workspace.

The gate trusts neither declared phase status nor a score by itself. It requires
criterion-level artifacts, current browser evidence, and a separate current
review whose source fingerprint matches the code under review.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

from common import CONFIG_PATH, PLAN_PATH, ROOT, current_commit, load_json, plan_fingerprint, safe_repo_file, source_fingerprint

EVIDENCE = ROOT / ".harness" / "property-map" / "evidence.json"
REVIEW = ROOT / ".harness" / "property-map" / "review.json"
UAT = ROOT / ".harness" / "property-map" / "uat-report.json"
REQUIRED_UAT = {
    "properties_cards_default",
    "property_cards_grid_layout",
    "compact_card_density_and_key_facts",
    "comfortable_card_density_four_columns",
    "card_density_preference_persists",
    "card_opens_fullscreen_modal",
    "modal_close_restores_focus",
    "browser_back_closes_property_modal",
    "property_table_view_sorting",
    "mobile_cards_grid_and_modal",
    "mobile_compact_card_row_layout",
    "mobile_comfortable_cards_stack_photo_and_details",
    "mobile_modal_escape_and_focus",
    "mobile_modal_stacks_property_media_and_summary",
    "map_first_mockup_layout",
    "mobile_default_inspector_collapsed",
    "workspace_initial_state",
    "located_and_unlocated_coverage",
    "one_marker_per_property_identity",
    "google_style_pin_status_color_and_selected_scale",
    "selected_property_pin_renders_above_all_map_symbols",
    "lot_outlines_are_thin_translucent_and_readable",
    "deep_zoom_reaches_stable_maximum",
    "max_detail_tile_zoom_19_requested",
    "marker_selection_and_detail_panel",
    "list_selection_and_marker_sync",
    "market_status_and_review_stage_filters",
    "list_view_preserves_all_properties",
    "mobile_bottom_sheet_and_list_return",
    "mobile_layout_has_no_horizontal_overflow",
    "tablet_two_finger_pinch_rotate_preserves_selection",
    "mobile_touch_tap_selects_lot",
    "mobile_touch_drag_does_not_select_lot",
    "mobile_touch_tap_selects_property",
    "map_property_touch_targets_at_least_44px",
    "keyboard_selection_and_visible_focus",
    "reduced_motion_and_failed_tiles_recover",
    "existing_property_detail_route_remains_openable",
}


def _read(path: Path, problems: list[str]):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("must be a JSON object")
        return value
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        problems.append(f"Cannot read {path.relative_to(ROOT)}: {exc}")
        return {}


def _check_screenshot(entry, viewport, problems, name):
    if not isinstance(entry, dict):
        problems.append(f"{name} screenshot entry is missing")
        return
    path = safe_repo_file(entry.get("path"))
    if not path:
        problems.append(f"{name} screenshot path is missing, outside the workspace, or not a file")
        return
    raw = path.read_bytes()
    if len(raw) < 1024 or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        problems.append(f"{name} screenshot is not a valid non-empty PNG")
        return
    width, height = struct.unpack(">II", raw[16:24])
    if (width, height) != (viewport["width"], viewport["height"]):
        problems.append(f"{name} screenshot is {width}x{height}; expected {viewport['width']}x{viewport['height']}")
    from common import sha256_bytes
    if entry.get("sha256") != sha256_bytes(raw):
        problems.append(f"{name} screenshot hash does not match its manifest")


def evaluate(evidence_path: Path = EVIDENCE, review_path: Path = REVIEW, uat_path: Path = UAT) -> dict:
    plan = load_json(PLAN_PATH)
    rubric = load_json(ROOT / "harness" / "property-map" / "rubric.json")
    config = load_json(CONFIG_PATH)
    problems: list[str] = []
    evidence = _read(evidence_path, problems)
    review = _read(review_path, problems)
    uat = _read(uat_path, problems)
    current_source = source_fingerprint()
    current_plan = plan_fingerprint()
    commit = current_commit()

    if evidence.get("plan_id") != plan.get("plan_id"):
        problems.append("Evidence plan_id does not match the current plan")
    if evidence.get("plan_sha256") != current_plan:
        problems.append("Evidence is stale or does not fingerprint the current plan")
    if evidence.get("source_fingerprint") != current_source:
        problems.append("Evidence is stale or does not fingerprint the current implementation")

    phase_results = []
    phases = evidence.get("phases", {}) if isinstance(evidence.get("phases"), dict) else {}
    seen_phase_ids = set()
    for phase in plan.get("phases", []):
        phase_id = phase.get("id")
        if not phase_id or phase_id in seen_phase_ids:
            problems.append("Plan contains a missing or duplicate phase ID")
            continue
        seen_phase_ids.add(phase_id)
        recorded = phases.get(phase_id, {}) if isinstance(phases.get(phase_id), dict) else {}
        recorded_criteria = recorded.get("criteria", {}) if isinstance(recorded.get("criteria"), dict) else {}
        criterion_results = []
        requirements = []
        for collection, prefix in (("acceptance", "A"), ("tests", "T"), ("red_team", "R")):
            for index, statement in enumerate(phase.get(collection, []), 1):
                key = f"{phase_id}-{prefix}{index:02d}"
                entry = recorded_criteria.get(key, {}) if isinstance(recorded_criteria.get(key), dict) else {}
                refs = entry.get("evidence", []) if isinstance(entry.get("evidence"), list) else []
                existing = []
                for ref in refs:
                    if not isinstance(ref, dict) or ref.get("criterion_id") != key:
                        continue
                    artifact = safe_repo_file(ref.get("path"))
                    if not artifact or ref.get("sha256") != __import__("hashlib").sha256(artifact.read_bytes()).hexdigest():
                        continue
                    existing.append(ref)
                accepted_risk = False
                passed = entry.get("result") == "pass" and bool(existing)
                requirements.append(passed)
                criterion_results.append({"id": key, "statement": statement, "passed": passed,
                                          "evidence": [ref["path"] for ref in existing]})
        dep_results = {item["id"]: item["passed"] for item in phase_results}
        deps_pass = all(dep_results.get(dep, False) for dep in phase.get("depends_on", []))
        complete = recorded.get("status") == "complete" and bool(requirements) and all(requirements) and deps_pass
        if recorded.get("status") == "complete" and not complete:
            problems.append(f"{phase_id} is marked complete without full criterion evidence or passing dependencies")
        phase_results.append({"id": phase_id, "name": phase.get("name"), "passed": complete,
                              "depends_on_pass": deps_pass, "criteria": criterion_results})

    uat_current = uat.get("plan_id") == plan.get("plan_id") and uat.get("source_fingerprint") == current_source and uat.get("reviewed_commit") == commit
    if not uat_current:
        problems.append("UAT report is missing or stale for the current source/commit")
    if uat.get("passed") is not True:
        problems.append("Automated browser UAT did not pass")
    missing_uat = sorted(REQUIRED_UAT - set(uat.get("passed_scenarios", [])))
    if missing_uat:
        problems.append("UAT is missing passed scenarios: " + ", ".join(missing_uat))
    coverage = uat.get("coverage", {}) if isinstance(uat.get("coverage"), dict) else {}
    if coverage.get("saved_properties") != coverage.get("located_markers", 0) + coverage.get("unlocated_rows", 0):
        problems.append("UAT property coverage does not reconcile to located markers plus unresolved rows")
    if coverage.get("duplicate_markers", 0) != 0:
        problems.append("UAT reports duplicate property markers")
    screenshots = uat.get("screenshots", {}) if isinstance(uat.get("screenshots"), dict) else {}
    for viewport in rubric["viewports"]:
        _check_screenshot(screenshots.get(viewport["id"]), viewport, problems, viewport["id"])

    reviewer = review.get("reviewer", {}) if isinstance(review.get("reviewer"), dict) else {}
    if review.get("plan_id") != plan.get("plan_id"):
        problems.append("Review references a different plan")
    if reviewer.get("independent") is not True or not str(reviewer.get("id", "")).strip():
        problems.append("A named independent reviewer is required")
    if review.get("reviewed_commit") != commit or review.get("reviewed_source_fingerprint") != current_source:
        problems.append("Independent review is stale for the current source/commit")
    scores = review.get("scores", {}) if isinstance(review.get("scores"), dict) else {}
    weighted = 0.0
    score_errors = []
    for dimension in rubric.get("dimensions", []):
        score = scores.get(dimension["id"])
        if not isinstance(score, int) or isinstance(score, bool) or not 0 <= score <= 100:
            score_errors.append(f"Missing valid score for {dimension['id']}")
            continue
        if score < rubric["minimum_dimension_score"]:
            score_errors.append(f"{dimension['id']} is below {rubric['minimum_dimension_score']}")
        weighted += dimension["weight"] * score / 100
    score = round(weighted)
    problems.extend(score_errors)
    if score < rubric["acceptance_threshold"]:
        problems.append(f"Review score {score} is below {rubric['acceptance_threshold']}")
    if review.get("decision") != "KEEP":
        problems.append("Independent reviewer decision must be KEEP")
    if review.get("blockers"):
        problems.append("Independent review reports unresolved blockers")
    hard_checks = review.get("hard_gates", {}) if isinstance(review.get("hard_gates"), dict) else {}
    failed_review_gates = [name for name in rubric.get("hard_gates", []) if hard_checks.get(name) is not True]
    if failed_review_gates:
        problems.append("Independent review hard gates failed or missing: " + ", ".join(failed_review_gates))

    phase_pass = bool(phase_results) and all(item["passed"] for item in phase_results)
    ready = phase_pass and uat_current and uat.get("passed") is True and not problems
    return {
        "status": "KEEP" if ready else "MODIFY",
        "plan_id": plan.get("plan_id"),
        "source_fingerprint": current_source,
        "plan_sha256": current_plan,
        "reviewed_commit": commit,
        "phase_results": phase_results,
        "passed_phases": sum(bool(item["passed"]) for item in phase_results),
        "total_phases": len(phase_results),
        "uat_current": uat_current,
        "independent_review_score": score,
        "weighted_review_score": score,
        "failed_review_gates": failed_review_gates,
        "problems": problems,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=EVIDENCE)
    parser.add_argument("--review", type=Path, default=REVIEW)
    parser.add_argument("--uat", type=Path, default=UAT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    paths = [p if p.is_absolute() else ROOT / p for p in (args.evidence, args.review, args.uat)]
    result = evaluate(*paths)
    print(json.dumps(result, ensure_ascii=False, indent=None if args.json else 2))
    return 0 if result["status"] == "KEEP" else 2


if __name__ == "__main__":
    sys.exit(main())
