import json
import unittest
from pathlib import Path

from listing_identity import classify_campaign_match, normalize_mls


class ListingIdentityTests(unittest.TestCase):
    def test_synthetic_cases(self):
        fixture = Path(__file__).parent / "harness/fixtures/listing-identity-cases.json"
        for case in json.loads(fixture.read_text())["cases"]:
            with self.subTest(case=case["name"]):
                self.assertEqual(classify_campaign_match(case["left"], case["right"]), case["expected"])

    def test_leading_zero_is_not_lost(self):
        self.assertNotEqual(normalize_mls("00123"), normalize_mls("123"))


if __name__ == "__main__":
    unittest.main()
