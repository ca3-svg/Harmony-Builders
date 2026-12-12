#!/usr/bin/env python3
"""Read-only acquisition of public Rocky View County GIS reference layers."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "https://atlasmap.rockyview.ca/arcgis/rest/services"
SERVICES = {
    "land_use": ("LandUse/LandUse/MapServer/0", "1=1", True),
    "county_legal_parcels": ("Land/Parcels_LegalDescriptions/MapServer/0", "1=1", True),
    "planning_applications": ("DevMaps/Planning_Applications/MapServer/0", "1=1", True),
    "water": ("BaseMaps/BaseMapPublic/MapServer/15", "1=1", True),
}


def request_json(url: str, params: dict[str, str], retries: int = 3) -> dict:
    request_url = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(retries):
        try:
            req = urllib.request.Request(request_url, headers={"User-Agent": "MunzilLotResearch/1.0 (read-only personal research)"})
            with urllib.request.urlopen(req, timeout=90) as response:
                body = response.read()
            payload = json.loads(body)
            if "error" in payload:
                raise RuntimeError(f"ArcGIS error: {payload['error']}")
            return payload
        except Exception:
            if attempt + 1 == retries:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise AssertionError("unreachable")


def bounds(geojson_path: Path) -> tuple[float, float, float, float]:
    data = json.loads(geojson_path.read_text(encoding="utf-8"))
    coords: list[tuple[float, float]] = []
    def walk(value):
        if isinstance(value, list) and len(value) == 2 and all(isinstance(n, (int, float)) for n in value):
            coords.append((float(value[0]), float(value[1])))
        elif isinstance(value, list):
            for item in value:
                walk(item)
    for feature in data.get("features", []):
        walk((feature.get("geometry") or {}).get("coordinates", []))
    if not coords:
        raise ValueError("Lot inventory has no coordinates")
    xs, ys = zip(*coords)
    pad = 0.001
    return min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad


def query_layer(path: str, where: str, extent: tuple[float, float, float, float], return_geometry: bool) -> dict:
    endpoint = f"{BASE}/{path}/query"
    geom = ",".join(str(round(n, 8)) for n in extent)
    common = {
        "where": where,
        "geometry": geom,
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "returnGeometry": "false",
        "returnIdsOnly": "true",
        "f": "json",
    }
    ids = request_json(endpoint, common).get("objectIds") or []
    features = []
    # County's edge server can return an opaque 404 for long GET query strings;
    # small stable chunks avoid that and remain easy to retry/audit.
    for start in range(0, len(ids), 100):
        params = {
            "objectIds": ",".join(str(i) for i in ids[start:start + 100]),
            "outFields": "*",
            "returnGeometry": str(return_geometry).lower(),
            "outSR": "4326",
            "f": "geojson" if return_geometry else "json",
        }
        page = request_json(endpoint, params)
        features.extend(page.get("features", []))
    if return_geometry:
        return {"type": "FeatureCollection", "features": features}
    return {"features": features}


def query_osm_roads(extent: tuple[float, float, float, float]) -> dict:
    """Acquire public OSM road centerlines as an orientation-only aid (ODbL)."""
    west, south, east, north = extent
    query = f'[out:json][timeout:120];way["highway"]({south},{west},{north},{east});out geom;'
    endpoint = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
    request = urllib.request.Request(endpoint, data=urllib.parse.urlencode({"data": query}).encode(), headers={"User-Agent": "Munzil personal property research/1.0"})
    with urllib.request.urlopen(request, timeout=150) as response:
        payload = json.loads(response.read())
    features = []
    for element in payload.get("elements", []):
        points = [[point["lon"], point["lat"]] for point in element.get("geometry", [])]
        if len(points) >= 2:
            features.append({"type": "Feature", "id": element["id"], "geometry": {"type": "LineString", "coordinates": points}, "properties": {"osm_id": element["id"], "name": element.get("tags", {}).get("name"), "highway": element.get("tags", {}).get("highway")}})
    if not features:
        raise RuntimeError("OpenStreetMap road query returned no usable road lines")
    return {"type": "FeatureCollection", "features": features}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New isolated run directory under .harness")
    args = parser.parse_args()
    out = args.output.resolve()
    protected = (ROOT / "static/harmony-lots.geojson").resolve()
    if not out.is_relative_to((ROOT / ".harness/lot-setting-research").resolve()):
        raise SystemExit("Refusing output outside ignored .harness/lot-setting-research")
    if (out / "sources").exists() or (out / "manifest.json").exists():
        raise SystemExit(f"Refusing to overwrite an existing acquisition: {out}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "sources").mkdir()
    extent = bounds(protected)
    manifest = {"retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "method": "ArcGIS REST read-only queries, extent derived from the canonical lot GeoJSON", "bbox_wgs84": extent, "artifacts": []}
    for key, (service, where, geometry) in SERVICES.items():
        payload = query_layer(service, where, extent, geometry)
        target = out / "sources" / f"{key}.geojson"
        blob = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        target.write_bytes(blob)
        manifest["artifacts"].append({"id": key, "url": f"{BASE}/{service}", "query": where, "feature_count": len(payload.get("features", [])), "path": str(target.relative_to(out)), "sha256": hashlib.sha256(blob).hexdigest(), "raw_source_preserved": True, "rights_note": "Layer metadata does not state redistribution terms; source geometry retained locally for audit only."})
    osm_roads = query_osm_roads(extent)
    osm_path = out / "sources" / "osm_roads.geojson"
    osm_blob = (json.dumps(osm_roads, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    osm_path.write_bytes(osm_blob)
    manifest["artifacts"].append({"id": "osm_roads", "url": "https://www.openstreetmap.org/", "query": "highway ways within canonical Harmony lot extent", "feature_count": len(osm_roads["features"]), "path": str(osm_path.relative_to(out)), "sha256": hashlib.sha256(osm_blob).hexdigest(), "raw_source_preserved": True, "rights_note": "© OpenStreetMap contributors; ODbL. Attribution required. Road side is a frontage proxy only."})
    # Fetch the adopted Harmony conceptual-scheme boundary separately by name.
    scheme_service = f"{BASE}/Land/ASP_ConceptualSchemes/MapServer/0"
    scheme = request_json(scheme_service + "/query", {"where": "vchPlanName='HARMONY'", "outFields": "*", "returnGeometry": "true", "outSR": "4326", "f": "geojson"})
    if "error" in scheme or not scheme.get("features"):
        raise RuntimeError("County query did not return the adopted Harmony conceptual-scheme boundary")
    scheme_path = out / "sources" / "harmony_conceptual_scheme.geojson"
    scheme_blob = (json.dumps(scheme, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    scheme_path.write_bytes(scheme_blob)
    manifest["artifacts"].append({"id": "harmony_conceptual_scheme", "url": scheme_service, "query": "vchPlanName='HARMONY'", "feature_count": len(scheme["features"]), "path": str(scheme_path.relative_to(out)), "sha256": hashlib.sha256(scheme_blob).hexdigest(), "raw_source_preserved": True, "rights_note": "Layer metadata does not state redistribution terms; source geometry retained locally for audit only."})
    # Capture raster-service metadata only; imagery itself is not downloaded.
    image_url = f"{BASE}/Raster/Aerial_2026/ImageServer"
    image_info = request_json(image_url, {"f": "pjson"})
    image_path = out / "sources" / "rvc_aerial_2026_metadata.json"
    image_blob = (json.dumps(image_info, ensure_ascii=False, indent=2) + "\n").encode()
    image_path.write_bytes(image_blob)
    manifest["artifacts"].append({"id": "rvc_aerial_2026_metadata", "url": image_url, "feature_count": None, "path": str(image_path.relative_to(out)), "sha256": hashlib.sha256(image_blob).hexdigest(), "raw_source_preserved": True, "rights_note": "Metadata only. Imagery not copied; confirm reuse rights before export."})
    # County's large-scale, geospatial Harmony map is a better lot-level
    # reference than the broad neighbourhood-plan figures. Preserve the PDF.
    map_url = "https://www.rockyview.ca/Portals/0/Files/Maps/Communities/Harmony-Map.pdf"
    map_req = urllib.request.Request(map_url, headers={"User-Agent": "MunzilLotResearch/1.0 (read-only personal research)"})
    with urllib.request.urlopen(map_req, timeout=120) as response:
        map_blob = response.read()
        map_content_type = response.headers.get("Content-Type", "")
    if not map_blob.startswith(b"%PDF") or len(map_blob) > 100_000_000:
        raise RuntimeError("County Harmony map response was not a plausible PDF")
    map_path = out / "sources" / "harmony_county_map.pdf"
    map_path.write_bytes(map_blob)
    info = json.loads(subprocess.check_output(["gdalinfo", "-json", str(map_path)], text=True))
    if not info.get("geoTransform") or not info.get("coordinateSystem"):
        raise RuntimeError("County Harmony PDF is not georeferenced; refusing spatial classification")
    manifest["artifacts"].append({"id": "rvc_harmony_geospatial_map", "url": map_url, "content_type": map_content_type, "feature_count": None, "printed_date": "December 2026 (from map legend)", "map_scale": "1:4,000", "crs": info.get("coordinateSystem", {}).get("wkt", ""), "pixel_size_map_units": [info["geoTransform"][1], info["geoTransform"][5]], "neatline": info.get("metadata", {}).get("", {}).get("NEATLINE"), "path": str(map_path.relative_to(out)), "sha256": hashlib.sha256(map_blob).hexdigest(), "raw_source_preserved": True, "rights_note": "Official County map includes a discrepancy disclaimer; derived screening results retain its publication date and source URL."})
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"run_dir": str(out), "artifact_count": len(manifest["artifacts"]), "features": {a["id"]: a["feature_count"] for a in manifest["artifacts"]}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
