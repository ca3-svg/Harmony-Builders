#!/usr/bin/env python3
"""Automated acceptance checks for the attached family export."""
import argparse
from import_export import records_from_zip, assessment

parser = argparse.ArgumentParser()
parser.add_argument("--zip", required=True)
ARCHIVE = parser.parse_args().zip
z, records = records_from_zip(ARCHIVE)
report = assessment(records, z)
assert report["records"] == 156, report
assert report["unique_addresses"] == 155, report
assert not report["missing_address_or_unknown_status_source_ids"], report
assert not report["mls_cross_address_conflicts"], report
assert report["photo_references"] == 4241, report
assert report["unique_photo_hashes"] == 4113, report
assert not report["missing_photos"] and not report["photo_hash_errors"], report
photo_groups = {}
for record in records:
    mls = "".join(ch for ch in record["mls"].upper() if ch.isalnum())
    campaign = mls or record["source_id"]
    photo_groups.setdefault(campaign, set()).update(photo["sha256"] for photo in record["photos"])
assert sum(len(hashes) for hashes in photo_groups.values()) == 4210
assert report["records_with_description"] == 106, report
assert report["records_missing_floor_area"] == 2, report

by_id = {r["source_id"]: r for r in records}
pending = by_id["DO1w3WqAQK6y8Jg0"]
assert pending["address"] == "105 Chokecherry Ridge"
assert pending["mls"] == "A2354066"  # Key Facts overrides stale normalized MLS.
assert pending["fields"]["floor_area_sqft"] == 2923
assert pending["fields"]["year_built"] == 2022
assert pending["fields"]["property_tax_annual"] == 4648
assert pending["fields"]["property_tax_year"] == 2026
assert pending["fields"]["source_facts"]["Listing Brokerage"] == "eXp Realty"
assert pending["fields"]["source_facts"]["Basement"] == "Full"
assert pending["fields"]["frontage"] == "42 feet"
assert pending["fields"]["parking_spaces_total"] == 4
assert pending["market_status"] == "pending"
assert pending["asking_price_cents"] == 108900000
assert pending["sold_price_cents"] is None
assert pending["price_per_sqft_cad"] == 372.56
assert pending["fields"]["description"] and pending["photos"][0]["sha256"]

sold = next(r for r in records if r["address"] == "1062 Harmony Parade")
assert sold["mls"] == "A2338046" and sold["market_status"] == "sold"
assert sold["sold_price_cents"] == 67650000
active = next(r for r in records if r["address"] == "1109 Sailfin Heath")
assert active["market_status"] == "listed" and active["sold_price_cents"] is None
loft_home = next(r for r in records if r["address"] == "443 Grayling Lane")
assert loft_home["fields"]["style"] == "Bungalow with Loft"
assert loft_home["fields"]["loft_mentioned"] is True

print("HouseSigma export UAT passed: 156 records, 155 addresses, 4,241 references map to 4,210 unique campaign photos and 4,113 deduplicated binaries; normalized fields checked.")
z.close()
