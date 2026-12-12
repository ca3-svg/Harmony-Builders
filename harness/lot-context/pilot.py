"""Run with system GDAL Python, a HouseSigma export ZIP and county water GeoJSON."""
import argparse
import collections
import json
import re
import zipfile
from pathlib import Path
from osgeo import ogr, osr

ROOT = Path(__file__).resolve().parents[2]
RULES = {
    "Reported mountain outlook": r"the loft captures (?:beautiful )?mountain views|unobstructed mountain views",
    "Reported field backing": r"back(?:s|ing) onto (?:open fields?|farmland)",
    "Reported greenspace backing": r"back(?:s|ing) onto (?:a )?green\s?space",
    "Reported lake outlook": r"(?:lake views?|views? of the lake) from (?:the |your )?(?:deck|balcony|loft|primary bedroom)",
}


def metric_geometry(feature):
    geom = ogr.CreateGeometryFromJson(json.dumps(feature["geometry"]))
    geom.Transform(transform)
    return geom


def reference(code):
    ref = osr.SpatialReference()
    ref.ImportFromEPSG(code)
    ref.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return ref


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("archive", "water", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    transform = osr.CoordinateTransformation(reference(4326), reference(26911))
    water = json.loads(args.water.read_text())
    if water.get("exceededTransferLimit") or not water["features"]:
        raise ValueError("Incomplete county water query")
    shores = [(f["id"], metric_geometry(f)) for f in water["features"]]
    addresses = collections.defaultdict(list)
    lots = {}
    for f in json.loads((ROOT / "static/harmony-lots.geojson").read_text())["features"]:
        parcel = metric_geometry(f)
        meters, source_id = min((parcel.Distance(g), i) for i, g in shores)
        address = f["properties"].get("address") or ""
        addresses[address.strip().casefold()].append(f["id"])
        lots[f["id"]] = dict(address=address, mapped_water_distance_m=round(meters),
                             water_feature=source_id, near_mapped_water=0 <= meters <= 100,
                             listing_evidence=[])
    with zipfile.ZipFile(args.archive) as archive:
        stream = archive.open(next(n for n in archive.namelist() if n.endswith("listings.ndjson")))
        for line in stream:
            row = json.loads(line)
            address = (row["normalized"].get("address") or "").split(",")[0].strip().casefold()
            ids = addresses.get(address, [])
            if not address or len(ids) != 1 or row["normalized"].get("unit"):
                continue
            raw = row["rawSource"]
            for tag, pattern in RULES.items():
                match = re.search(pattern, raw["visiblePageText"], re.I)
                if match:
                    evidence = dict(tag=tag, excerpt=match.group(), url=raw["requestedListingUrl"],
                                    observed=row["capturedAt"], listing_date=row["normalized"].get("statusDate"))
                    if evidence not in lots[ids[0]]["listing_evidence"]:
                        lots[ids[0]]["listing_evidence"].append(evidence)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(lots, indent=2))
    print("Lots", len(lots), "within 100 m of mapped water", sum(x["near_mapped_water"] for x in lots.values()))
    for tag in RULES:
        print(tag, sum(any(e["tag"] == tag for e in x["listing_evidence"]) for x in lots.values()))
