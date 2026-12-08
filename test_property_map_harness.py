"""Fail-closed self-tests for the Properties map release gate."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_PATH = Path(__file__).parent / "harness" / "property-map"
sys.path.insert(0, str(HARNESS_PATH))
from gate import evaluate
from common import PLAN_PATH, plan_fingerprint, source_fingerprint


class PropertyMapGateTests(unittest.TestCase):
    def test_missing_manifests_cannot_pass(self):
        with tempfile.TemporaryDirectory(prefix="map-gate-empty-", dir=Path(__file__).parent) as folder:
            root = Path(folder)
            result = evaluate(root / "evidence.json", root / "review.json", root / "uat.json")
        self.assertEqual(result["status"], "MODIFY")
        self.assertGreater(len(result["problems"]), 0)

    def test_claimed_pass_without_criterion_evidence_or_artifacts_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="map-gate-fabricated-", dir=Path(__file__).parent) as folder:
            root = Path(folder)
            plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
            rubric = json.loads((PLAN_PATH.parent / "rubric.json").read_text(encoding="utf-8"))
            evidence = {"plan_id": plan["plan_id"], "plan_sha256": plan_fingerprint(),
                        "source_fingerprint": source_fingerprint(),
                        "phases": {phase["id"]: {"status": "complete", "criteria": {}}
                                   for phase in plan["phases"]}}
            uat = {"plan_id": plan["plan_id"], "source_fingerprint": source_fingerprint(),
                   "reviewed_commit": "intentionally-stale-test-commit", "passed": True,
                   "passed_scenarios": ["properties_cards_default", "property_cards_grid_layout", "compact_card_density_and_key_facts", "comfortable_card_density_four_columns", "card_density_preference_persists", "mobile_compact_card_row_layout", "mobile_comfortable_cards_stack_photo_and_details",
                                         "card_opens_fullscreen_modal", "modal_close_restores_focus", "browser_back_closes_property_modal",
                                         "property_table_view_sorting", "mobile_cards_grid_and_modal",
                                         "mobile_modal_escape_and_focus", "mobile_modal_stacks_property_media_and_summary", "map_first_mockup_layout",
                                         "mobile_default_inspector_collapsed",
                                         "workspace_initial_state", "located_and_unlocated_coverage",
                                         "one_marker_per_property_identity", "marker_selection_and_detail_panel",
                                         "list_selection_and_marker_sync", "market_status_and_review_stage_filters",
                                         "list_view_preserves_all_properties", "mobile_bottom_sheet_and_list_return",
                                         "mobile_layout_has_no_horizontal_overflow", "keyboard_selection_and_visible_focus",
                                         "reduced_motion_and_failed_tiles_recover", "existing_property_detail_route_remains_openable"],
                   "coverage": {"saved_properties": 5, "located_markers": 4, "unlocated_rows": 1,
                                "duplicate_markers": 0}, "screenshots": {}}
            review = {"plan_id": plan["plan_id"], "reviewer": {"id": "fake", "independent": True},
                      "reviewed_commit": "intentionally-stale-test-commit", "reviewed_source_fingerprint": source_fingerprint(),
                      "decision": "KEEP", "scores": {item["id"]: 100 for item in rubric["dimensions"]},
                      "hard_gates": {name: True for name in rubric["hard_gates"]}, "blockers": []}
            paths = [root / name for name in ("evidence.json", "review.json", "uat.json")]
            for path, value in zip(paths, (evidence, review, uat)):
                path.write_text(json.dumps(value), encoding="utf-8")
            result = evaluate(*paths)
        self.assertEqual(result["status"], "MODIFY")
        self.assertTrue(any("criterion evidence" in issue for issue in result["problems"]))
        self.assertTrue(any("UAT report is missing or stale for the current source/commit" in issue
                            for issue in result["problems"]))
        self.assertTrue(any("screenshot" in issue for issue in result["problems"]))


if __name__ == "__main__":
    unittest.main()
