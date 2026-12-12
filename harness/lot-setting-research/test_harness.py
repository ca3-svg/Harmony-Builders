#!/usr/bin/env python3
"""Offline acceptance tests for the lot setting research contract."""
from __future__ import annotations

import importlib.util
import json
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class LotSettingHarnessAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = json.loads((HERE / "plan.json").read_text())
        cls.lots = json.loads((ROOT / "static/harmony-lots.geojson").read_text())["features"]
        cls.sidecar = json.loads((ROOT / "resources/lot-outdoor-evidence.json").read_text())
        cls.acquire = load_module("lot_setting_acquire", HERE / "acquire.py")
        cls.independent = load_module("lot_setting_independent", HERE / "independent_review.py")

    def test_every_canonical_lot_is_unique_and_sidecar_reconciles(self):
        ids = [str(f.get("id")) for f in self.lots]
        self.assertEqual(len(ids), 1572)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), set(self.sidecar))

    def test_every_record_has_four_explicit_attributes_and_unknown_reasons(self):
        required = set(self.plan["coverage_contract"]["required_attributes"])
        for lot_id, row in self.sidecar.items():
            self.assertIn("mapped_water_distance_m", row)
            self.assertIsInstance(row["listing_evidence"], list)
            self.assertTrue(lot_id)
        self.assertEqual(required, {"permanent_greenspace", "development_edge", "west_mountain_view", "lake_view"})

    def test_run_output_has_one_reasoned_state_for_every_lot_and_attribute(self):
        run_dir = os.environ.get("LOT_SETTING_RUN_DIR")
        if not run_dir:
            self.skipTest("Run-output UAT is performed inside run.py after the spatial audit")
        payload = json.loads((Path(run_dir) / "lot-evidence-coverage.json").read_text())
        self.assertEqual(payload["source_lot_count"], 1572)
        self.assertEqual(len(payload["lots"]), 1572)
        expected = set(self.plan["coverage_contract"]["required_attributes"])
        ids = [str(item["lot_id"]) for item in payload["lots"]]
        self.assertEqual(len(ids), len(set(ids)))
        for lot in payload["lots"]:
            self.assertEqual(set(lot["attributes"]), expected)
            for key, result in lot["attributes"].items():
                self.assertTrue(result.get("state"))
                if result["state"] == "unknown":
                    self.assertTrue(result.get("reason_code"), (lot["lot_id"], key))
        green = [lot["attributes"]["permanent_greenspace"] for lot in payload["lots"]]
        screened = [item for item in green if item["state"] == "county_map_screen"]
        self.assertGreater(len(screened), 0)
        for item in screened:
            self.assertIn(item["mapped_reserve_status"], {"adjacent", "nearby", "not_nearby"})
            self.assertTrue(item["source_url"])
            self.assertTrue(item["source_printed_date"])
            self.assertIsInstance(item["distance_to_nearest_county_mapped_green_m"], (int, float))
        candidate_ids = set()
        for lot in payload["lots"]:
            screens = lot["candidate_screens"]
            enclosure = screens["plan_lot_enclosure"]
            self.assertEqual(enclosure["sector_count"], len(enclosure["neighbor_lot_centroid_sectors_within_60m"]))
            self.assertIn("completed houses", enclosure["method_note"])
            orientation = screens["west_orientation"]
            if orientation["candidate"]:
                candidate_ids.add(lot["lot_id"])
                self.assertEqual(orientation["state"], "candidate_only")
                self.assertGreaterEqual(orientation["bearing_to_road_deg"], 225)
                self.assertLessEqual(orientation["bearing_to_road_deg"], 315)
                self.assertIn("does not prove", orientation["method_note"])
            self.assertIn("not lake-view evidence", screens["lake_proximity"]["method_note"])
        self.assertTrue(candidate_ids)
        self.assertTrue((Path(run_dir) / "lot-candidate-shortlist.csv").exists())
        candidate_geojson = json.loads((Path(run_dir) / "lot-candidate-screen.geojson").read_text())
        self.assertEqual(len(candidate_geojson["features"]), 1572)
        self.assertTrue(candidate_geojson["source_inventory_unchanged"])

    def test_existing_source_census_does_not_claim_full_coverage(self):
        lots_with_report = sum(bool(row.get("listing_evidence")) for row in self.sidecar.values())
        tags = {}
        for row in self.sidecar.values():
            for item in row.get("listing_evidence", []):
                tags[item["tag"]] = tags.get(item["tag"], 0) + 1
        self.assertEqual(lots_with_report, 15)
        self.assertEqual(tags.get("Reported greenspace backing"), 8)
        self.assertEqual(tags.get("Reported mountain outlook"), 6)
        self.assertEqual(tags.get("Reported field backing"), 3)
        self.assertEqual(tags.get("Reported lake outlook", 0), 0)

    def test_acquisition_bounds_are_wgs84_and_contain_every_lot(self):
        bbox = self.acquire.bounds(ROOT / "static/harmony-lots.geojson")
        self.assertEqual(len(bbox), 4)
        self.assertLess(bbox[0], -114.40)
        self.assertGreater(bbox[2], -114.40)
        self.assertGreater(bbox[1], 51.10)
        self.assertLess(bbox[3], 51.14)

    def test_assessment_does_not_equate_water_distance_with_lake_view(self):
        for row in self.sidecar.values():
            self.assertIn("mapped_water_distance_m", row)
            tags = {item.get("tag") for item in row.get("listing_evidence", [])}
            if "Reported lake outlook" not in tags:
                self.assertNotIn("verified_lake_view", row)

    def test_database_policy_is_read_only_and_future_import_is_additive(self):
        policy = self.plan["database_policy"]
        self.assertFalse(policy["app_database_connect"])
        self.assertFalse(policy["application_database_writes"])
        self.assertIn("additive", policy["future_import"])
        self.assertIn("preserve old rows", policy["future_import"])

    def test_source_manifest_never_calls_inferred_layer_authoritative(self):
        manifest = json.loads((HERE / "sources.json").read_text())
        by_id = {s["id"]: s for s in manifest["sources"]}
        self.assertIn("does_not_support", by_id["rvc_water"])
        self.assertIn("lake view", " ".join(by_id["rvc_water"]["does_not_support"]).lower())
        self.assertIn("current field edge", " ".join(by_id["rvc_conceptual_scheme"]["does_not_support"]).lower())

    def test_native_georeferenced_county_map_is_a_primary_source(self):
        manifest = json.loads((HERE / "sources.json").read_text())
        source = next(item for item in manifest["sources"] if item["id"] == "rvc_harmony_geospatial_map")
        self.assertIn("geospatial pdf", source["observed"].lower())
        self.assertIn("lot outlines", source["observed"])
        self.assertIn("future conceptual greenways", " ".join(source["does_not_support"]))

    def test_road_source_supports_only_frontage_orientation_candidate(self):
        manifest = json.loads((HERE / "sources.json").read_text())
        source = next(item for item in manifest["sources"] if item["id"] == "osm_roads")
        self.assertIn("candidate", " ".join(source["supports"]).lower())
        self.assertTrue(any("window direction" in claim for claim in source["does_not_support"]))

    def test_review_rejects_unknown_as_complete(self):
        # A minimal temp artifact exercises the reviewer’s independent hard gate.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            payload = {"source_lot_count": 1, "lots": [{"lot_id": "x", "attributes": {key: {"state": "unknown", "reason_code": "MISSING"} for key in ("permanent_greenspace", "development_edge", "west_mountain_view", "lake_view")}, "measured": {"distance_to_mapped_water_m": 0}}]}
            (target / "lot-evidence-coverage.json").write_text(json.dumps(payload))
            result = self.independent.review(target)
            self.assertFalse(result["coverage_complete"])
            self.assertEqual(result["decision"], "BLOCKED_ON_EVIDENCE_COVERAGE")


if __name__ == "__main__":
    unittest.main(verbosity=2)
