#!/usr/bin/env python3
"""Produce an explicit, non-destructive per-lot evidence coverage assessment."""
from __future__ import annotations

import collections
import csv
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from osgeo import ogr, osr
    from osgeo import gdal
    import numpy as np
except ImportError as exc:
    raise SystemExit("GDAL/OGR Python bindings are required. Use the system Python that matches gdalinfo.") from exc

ROOT = Path(__file__).resolve().parents[2]
RESOURCE = ROOT / "resources/lot-outdoor-evidence.json"
LOTS = ROOT / "static/harmony-lots.geojson"


def srs(epsg: int):
    result = osr.SpatialReference()
    result.ImportFromEPSG(epsg)
    result.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return result


def geom(feature: dict, transform=None):
    result = ogr.CreateGeometryFromJson(json.dumps(feature["geometry"]))
    if result is None or result.IsEmpty():
        raise ValueError(f"Bad geometry for feature {feature.get('id')}")
    if not result.IsValid():
        result = result.MakeValid()
    if transform:
        result.Transform(transform)
    return result


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


RESERVE_COLORS = {
    "public_utility_lot": (152, 230, 0),
    "provincial_park": (38, 115, 0),
    "environmental_reserve": (199, 215, 158),
    "municipal_reserve": (112, 168, 0),
    "municipal_school_reserve": (119, 106, 81),
}
PERMANENT_GREEN_TYPES = ("provincial_park", "environmental_reserve", "municipal_reserve")
LOT_CONTEXT_RADIUS_M = 60.0
WEST_SECTOR_DEGREES = 45.0


def line_segments(geometry):
    """Yield projected line segments from a roads feature, including multipart lines."""
    if geometry.GetGeometryType() in (ogr.wkbLineString, ogr.wkbLinearRing):
        points = geometry.GetPoints()
        for first, second in zip(points, points[1:]):
            yield first[0], first[1], second[0], second[1]
    else:
        for index in range(geometry.GetGeometryCount()):
            yield from line_segments(geometry.GetGeometryRef(index))


def nearest_road_bearing(point, segments):
    """Return bearing from a lot centroid to nearest point on County road centerline."""
    px, py = point.GetX(), point.GetY()
    nearest = None
    for segment in segments:
        x1, y1, x2, y2, road_id, road_name = segment
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy
        t = 0.0 if not length2 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length2))
        qx, qy = x1 + t * dx, y1 + t * dy
        distance = math.hypot(qx - px, qy - py)
        if nearest is None or distance < nearest[0]:
            bearing = math.degrees(math.atan2(qx - px, qy - py)) % 360.0
            nearest = (distance, bearing, road_id, road_name)
    return nearest


def compass_sector(bearing: float) -> str:
    sectors = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return sectors[int(((bearing + 22.5) % 360) // 45)]


def extract_map_polygons(pdf_path: Path):
    """Vectorize official map fill colors at the PDF's native geospatial resolution."""
    pdf = gdal.Open(str(pdf_path))
    if not pdf or pdf.RasterCount < 3 or not pdf.GetGeoTransform() or not pdf.GetProjection():
        raise ValueError("County Harmony PDF lacks georeferenced RGB map data")
    raster = np.stack([pdf.GetRasterBand(i).ReadAsArray() for i in (1, 2, 3)], axis=2)
    map_srs = osr.SpatialReference()
    map_srs.ImportFromWkt(pdf.GetProjection())
    map_srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    mem_raster = gdal.GetDriverByName("MEM")
    mem_vector = ogr.GetDriverByName("Memory")
    vector_ds = mem_vector.CreateDataSource("reserve-colors")
    polygons = {}
    pixel_counts = {}
    for name, rgb in RESERVE_COLORS.items():
        mask = np.all(raster == np.asarray(rgb, dtype=np.uint8), axis=2).astype(np.uint8)
        pixel_counts[name] = int(mask.sum())
        if not pixel_counts[name]:
            raise ValueError(f"Expected County map legend color not found: {name} {rgb}")
        band_ds = mem_raster.Create("", pdf.RasterXSize, pdf.RasterYSize, 1, gdal.GDT_Byte)
        band_ds.SetGeoTransform(pdf.GetGeoTransform())
        band_ds.SetProjection(pdf.GetProjection())
        band = band_ds.GetRasterBand(1)
        band.WriteArray(mask)
        layer = vector_ds.CreateLayer(name, map_srs, ogr.wkbPolygon)
        layer.CreateField(ogr.FieldDefn("present", ogr.OFTInteger))
        gdal.Polygonize(band, band.GetMaskBand(), layer, 0, [])
        polygons[name] = [f.GetGeometryRef().Clone() for f in layer if f.GetField("present") == 1]
        if not polygons[name]:
            raise ValueError(f"County map color polygonization produced no features: {name}")
    # GDAL's Python API returns the default metadata domain as a flat dict
    # (unlike gdalinfo -json, which nests it beneath the empty-string key).
    # Reading it as nested silently made every lot appear outside map coverage.
    neatline_wkt = pdf.GetMetadata().get("NEATLINE")
    neatline = ogr.CreateGeometryFromWkt(neatline_wkt) if neatline_wkt else None
    return pdf, map_srs, polygons, pixel_counts, neatline


def build(run: Path) -> dict:
    lot_data = load(LOTS)
    lot_features = lot_data.get("features", [])
    if not lot_features:
        raise ValueError("Canonical Harmony lot inventory is empty")
    ids = [str(f.get("id", "")) for f in lot_features]
    if any(not i for i in ids) or len(ids) != len(set(ids)):
        raise ValueError("Lot IDs are missing or duplicated")
    sidecar = load(RESOURCE)
    if set(sidecar) != set(ids):
        raise ValueError("Existing outdoor evidence sidecar does not reconcile to all lot IDs")
    src_dir = run / "sources"
    land_data = load(src_dir / "land_use.geojson")
    county_parcels_data = load(src_dir / "county_legal_parcels.geojson")
    apps_data = load(src_dir / "planning_applications.geojson")
    roads_data = load(src_dir / "osm_roads.geojson")
    scheme_data = load(src_dir / "harmony_conceptual_scheme.geojson")
    if len(scheme_data.get("features", [])) != 1:
        raise ValueError("Expected exactly one adopted Harmony conceptual-scheme polygon")
    project = osr.CoordinateTransformation(srs(4326), srs(26911))
    map_pdf = src_dir / "harmony_county_map.pdf"
    county_map, county_srs, reserve_polygons, reserve_pixel_counts, map_neatline = extract_map_polygons(map_pdf)
    lot_to_map = osr.CoordinateTransformation(srs(4326), county_srs)
    lot_map_geometries = [geom(feature, lot_to_map) for feature in lot_features]
    lot_centroids = [shape.Centroid() for shape in lot_map_geometries]
    land = [(f, geom(f, project)) for f in land_data.get("features", [])]
    county_parcels = [(f, geom(f, lot_to_map)) for f in county_parcels_data.get("features", []) if f.get("geometry")]
    apps = [(f, geom(f, project)) for f in apps_data.get("features", []) if f.get("geometry")]
    roads = [(f, geom(f, lot_to_map)) for f in roads_data.get("features", []) if f.get("geometry")]
    road_segments = []
    for road_feature, road_geometry in roads:
        p = road_feature.get("properties", {})
        road_segments.extend((*segment, p.get("osm_id"), p.get("name")) for segment in line_segments(road_geometry))
    if not road_segments:
        raise ValueError("County road layer returned no usable line segments")
    scheme = geom(scheme_data["features"][0], project)
    evidence_tags = {
        "Reported greenspace backing": "permanent_greenspace",
        "Reported field backing": "development_edge",
        "Reported mountain outlook": "west_mountain_view",
        "Reported lake outlook": "lake_view",
    }
    evidence_counts = collections.Counter()
    coverage = []
    green_screen_counts = collections.Counter()
    map_coverage_count = 0
    county_parcel_matched = 0
    county_parcel_fallback = 0
    enclosure_counts = collections.Counter()
    orientation_counts = collections.Counter()
    water_screen_counts = collections.Counter()
    perimeter_counts = collections.Counter()
    for lot_index, feature in enumerate(lot_features):
        lot_id = str(feature["id"])
        lot = geom(feature, project)
        lot_map_original = lot_map_geometries[lot_index]
        # Crosswalk the LotWorks parcel to Rocky View's cadastral parcel. Use
        # the County polygon for map-distance calculations only on a strong
        # area match; otherwise retain the LotWorks geometry and flag review.
        lot_envelope = lot_map_original.GetEnvelope()
        best_share, best_county, best_county_geom = 0.0, None, None
        for county_feature, county_geom in county_parcels:
            env = county_geom.GetEnvelope()
            if env[0] > lot_envelope[1] or env[1] < lot_envelope[0] or env[2] > lot_envelope[3] or env[3] < lot_envelope[2]:
                continue
            if not lot_map_original.Intersects(county_geom):
                continue
            intersection = lot_map_original.Intersection(county_geom)
            if intersection is None or intersection.IsEmpty() or intersection.GetArea() <= 0:
                continue
            share = intersection.GetArea() / max(lot_map_original.GetArea(), 0.0001)
            if share > best_share:
                best_share, best_county, best_county_geom = share, county_feature, county_geom
        if best_share >= 0.85 and best_county_geom is not None:
            county_parcel_matched += 1
            lot_map = best_county_geom
        else:
            county_parcel_fallback += 1
            lot_map = lot_map_original
        props = feature.get("properties", {})
        source_record = sidecar[lot_id]
        observations = {key: [] for key in evidence_tags.values()}
        for item in source_record.get("listing_evidence", []):
            attr = evidence_tags.get(item.get("tag"))
            if attr:
                observations[attr].append({"evidence_class": "reported_listing", "tag": item.get("tag"), "excerpt": item.get("excerpt"), "url": item.get("url"), "observed_at": item.get("observed") or item.get("listing_date"), "status": "reported_historical_not_verified"})
                evidence_counts[attr] += 1
        land_hits = []
        for source, source_geom in land:
            if not lot.Intersects(source_geom):
                continue
            overlap = lot.Intersection(source_geom)
            if overlap is None or overlap.IsEmpty() or overlap.GetArea() <= 0:
                continue
            land_hits.append({"source_id": source.get("properties", {}).get("OBJECTID"), "land_use": source.get("properties", {}).get("LandUse"), "category": source.get("properties", {}).get("LandUse_Category"), "bylaw": source.get("properties", {}).get("vchBylaw"), "overlap_share": round(min(1.0, overlap.GetArea() / max(lot.GetArea(), 0.0001)), 4)})
        land_hits.sort(key=lambda row: row["overlap_share"], reverse=True)
        boundary_distance = lot.Distance(scheme.Boundary())
        boundary_relation = "inside_conceptual_scheme" if lot.Intersection(scheme).GetArea() >= lot.GetArea() * 0.99 else "crosses_or_outside_conceptual_scheme"
        touching_apps = []
        for source, source_geom in apps:
            if lot.Intersects(source_geom):
                p = source.get("properties", {})
                touching_apps.append({"source_id": p.get("OBJECTID"), "status": p.get("Status"), "stage": p.get("Stage"), "type": p.get("Type"), "purpose": p.get("Purpose"), "date_entered": p.get("DateEntered")})
        reserve_distances = {name: min((lot_map.Distance(poly) for poly in shapes), default=None) for name, shapes in reserve_polygons.items()}
        green_distances = {name: reserve_distances[name] for name in PERMANENT_GREEN_TYPES}
        green_type = min(green_distances, key=lambda name: green_distances[name] if green_distances[name] is not None else float("inf"))
        green_distance = green_distances[green_type]
        in_map = bool(map_neatline and map_neatline.Intersects(lot_map.Centroid()))
        map_coverage_count += int(in_map)
        green_status = "unknown" if not in_map or green_distance is None else "adjacent" if green_distance <= 5 else "nearby" if green_distance <= 50 else "not_nearby"
        attrs = {}
        for key in evidence_tags.values():
            if observations[key]:
                state = "reported_historical"
                reason = "EXACT_ADDRESS_LISTING_OBSERVATION_ONLY"
            elif key == "permanent_greenspace":
                state = "unknown"
                reason = "ADOPTED_OPEN_SPACE_POLYGONS_NOT_AVAILABLE_OR_NOT_CLASSIFIED"
            elif key == "development_edge":
                state = "unknown"
                reason = "CURRENT_APPROVED_DEVELOPMENT_BOUNDARY_AND_CURRENT_FIELD_CHECK_REQUIRED"
            elif key == "west_mountain_view":
                state = "unknown"
                reason = "SCENARIO_SPECIFIC_DTM_DSM_AND_BUILDING_OBSTRUCTION_DATA_REQUIRED"
            else:
                state = "unknown"
                reason = "WATER_DISTANCE_DOES_NOT_ESTABLISH_SIGHTLINE"
            if key == "permanent_greenspace" and in_map and green_distance is not None:
                state = "county_map_screen"
                reason = "COUNTY_2026_MAP_SCREEN_FOR_MUNICIPAL_RESERVE_ENVIRONMENTAL_RESERVE_AND_PROVINCIAL_PARK"
                green_screen_counts[green_status] += 1
            attrs[key] = {"state": state, "reason_code": reason, "observations": observations[key]}
        attrs["permanent_greenspace"].update({
            "mapped_reserve_status": green_status,
            "nearest_county_mapped_green_type": green_type,
            "distance_to_nearest_county_mapped_green_m": None if green_distance is None else round(green_distance, 1),
            "other_county_reserve_distances_m": {key: None if value is None else round(value, 1) for key, value in reserve_distances.items()},
            "source_url": "https://www.rockyview.ca/Portals/0/Files/Maps/Communities/Harmony-Map.pdf",
            "source_printed_date": "2026-12",
            "scope_note": "Screening against reserve/park categories printed on the County map; excludes private Owners' Association/golf-course open space and future conceptual greenways.",
            "distance_uncertainty_m": 2.0,
        })
        # Plan-lot context only. This helps shortlist interior lots, but the
        # map does not prove whether an adjacent parcel has a completed home.
        centroid = lot_centroids[lot_index]
        sectors = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
        sector_nearest = {sector: None for sector in sectors}
        for other_index, other_centroid in enumerate(lot_centroids):
            if other_index == lot_index:
                continue
            distance = centroid.Distance(other_centroid)
            if distance > LOT_CONTEXT_RADIUS_M:
                continue
            bearing = math.degrees(math.atan2(other_centroid.GetX() - centroid.GetX(), other_centroid.GetY() - centroid.GetY())) % 360.0
            sector = compass_sector(bearing)
            if sector_nearest[sector] is None or distance < sector_nearest[sector]:
                sector_nearest[sector] = round(distance, 1)
        occupied_sectors = [sector for sector, distance in sector_nearest.items() if distance is not None]
        enclosure_sector_count = len(occupied_sectors)
        enclosure_level = "high_plan_lot_surround" if enclosure_sector_count >= 7 else "moderate_plan_lot_surround" if enclosure_sector_count >= 4 else "lower_plan_lot_surround"
        enclosure_counts[enclosure_level] += 1

        nearest_road = nearest_road_bearing(centroid, road_segments)
        if nearest_road is None:
            road_distance, frontage_bearing, road_id, road_name = None, None, None, None
        else:
            road_distance, frontage_bearing, road_id, road_name = nearest_road
        west_candidate = bool(road_distance is not None and road_distance <= 100 and 225 <= frontage_bearing <= 315)
        orientation_counts["west_sector_candidate" if west_candidate else "other_or_unknown_orientation"] += 1

        water_distance = source_record.get("mapped_water_distance_m")
        water_band = "unknown" if water_distance is None else "near_water_le_50m" if water_distance <= 50 else "water_51_to_150m" if water_distance <= 150 else "water_over_150m"
        water_screen_counts[water_band] += 1
        perimeter_band = "plan_perimeter_le_50m" if boundary_distance <= 50 else "plan_perimeter_51_to_150m" if boundary_distance <= 150 else "plan_perimeter_over_150m"
        perimeter_counts[perimeter_band] += 1
        coverage.append({
            "lot_id": lot_id,
            "address": props.get("address"),
            "attributes": attrs,
            "measured": {
                "county_conceptual_scheme_relation": boundary_relation,
                "distance_to_conceptual_scheme_boundary_m": round(boundary_distance, 1),
                "county_land_use_intersections": land_hits[:8],
                "intersecting_planning_applications": touching_apps,
                "distance_to_mapped_water_m": source_record.get("mapped_water_distance_m"),
                "water_feature_id": source_record.get("water_feature"),
                "county_map_page_covered": in_map,
                "county_map_pixel_size_m": [abs(county_map.GetGeoTransform()[1]), abs(county_map.GetGeoTransform()[5])],
                "county_legal_parcel_match": {"matched": bool(best_county_geom is not None and best_share >= 0.85), "overlap_share": round(best_share, 4), "parcel_id": best_county.get("properties", {}).get("ID") if best_county else None, "legal_description": best_county.get("properties", {}).get("LotBlockPlan") if best_county else None},
            },
            "candidate_screens": {
                "plan_lot_enclosure": {"level": enclosure_level, "neighbor_lot_centroid_sectors_within_60m": occupied_sectors, "nearest_lot_distance_by_sector_m": sector_nearest, "sector_count": enclosure_sector_count, "method_note": "Planned-lot geometry only. Does not establish neighboring lots contain completed houses."},
                "west_orientation": {"candidate": west_candidate, "state": "candidate_only" if west_candidate else "not_screened_as_west_frontage", "nearest_road_id": road_id, "nearest_road_name": road_name, "lot_centroid_to_road_m": None if road_distance is None else round(road_distance, 1), "bearing_to_road_deg": None if frontage_bearing is None else round(frontage_bearing, 1), "method_note": "Nearest-road side is a frontage proxy; does not prove house facade, window direction, mountain visibility, or an unobstructed view."},
                "lake_proximity": {"band": water_band, "distance_to_mapped_water_m": water_distance, "method_note": "Mapped water proximity only; not lake-view evidence."},
                "plan_perimeter": {"band": perimeter_band, "distance_to_conceptual_scheme_boundary_m": round(boundary_distance, 1), "method_note": "Conceptual-scheme boundary proximity, not current construction edge or permanent greenspace."},
            },
        })
    observed = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = {"schema_version": 1, "created_at": observed, "source_lot_count": len(lot_features), "source_lot_sha256": hashlib.sha256(LOTS.read_bytes()).hexdigest(), "assessment_scope": "read-only research; no application database or source inventory changes", "lots": coverage}
    (run / "lot-evidence-coverage.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rows_by_id = {item["lot_id"]: item for item in coverage}
    screened_features = []
    for feature in lot_features:
        clone = json.loads(json.dumps(feature))
        clone.setdefault("properties", {})["munzil_candidate_screen"] = rows_by_id[str(feature["id"])]["candidate_screens"]
        clone["properties"]["munzil_mapped_greenspace_screen"] = rows_by_id[str(feature["id"])]["attributes"]["permanent_greenspace"]
        screened_features.append(clone)
    screened_geojson = {"type": "FeatureCollection", "name": "harmony_lot_candidate_screens", "source_inventory_unchanged": True, "source_lot_sha256": out["source_lot_sha256"], "features": screened_features}
    (run / "lot-candidate-screen.geojson").write_text(json.dumps(screened_geojson, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    with (run / "lot-candidate-shortlist.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["lot_id", "address", "mapped_green_status", "green_type", "green_distance_m", "plan_lot_surround_level", "neighbor_sectors_within_60m", "west_road_side_candidate", "nearest_road", "bearing_to_road_deg", "water_distance_m", "plan_boundary_distance_m", "limitations"])
        for item in coverage:
            green = item["attributes"]["permanent_greenspace"]
            screens = item["candidate_screens"]
            writer.writerow([item["lot_id"], item.get("address"), green.get("mapped_reserve_status"), green.get("nearest_county_mapped_green_type"), green.get("distance_to_nearest_county_mapped_green_m"), screens["plan_lot_enclosure"]["level"], ",".join(screens["plan_lot_enclosure"]["neighbor_lot_centroid_sectors_within_60m"]), screens["west_orientation"]["candidate"], screens["west_orientation"]["nearest_road_name"], screens["west_orientation"]["bearing_to_road_deg"], screens["lake_proximity"]["distance_to_mapped_water_m"], screens["plan_perimeter"]["distance_to_conceptual_scheme_boundary_m"], "Plan lot context and road-side orientation are candidates only; neither confirms completed neighboring houses or a view."])
    all_keys = list(evidence_tags.values())
    record_count = collections.Counter()
    evidence_count = collections.Counter()
    adjudicated_count = collections.Counter()
    unresolved_count = collections.Counter()
    for item in coverage:
        for key in all_keys:
            record_count[key] += 1
            state = item["attributes"][key]["state"]
            if item["attributes"][key]["observations"]:
                evidence_count[key] += 1
            if state in {"unknown", "reported_historical"} and not (key == "permanent_greenspace" and item["attributes"][key].get("mapped_reserve_status") != "unknown"):
                unresolved_count[key] += 1
            else:
                adjudicated_count[key] += 1
    return {
        "lot_count": len(coverage),
        "coverage_rows": len(coverage),
        "attributes": {key: {"lot_records": record_count[key], "lots_with_historical_listing_observation": evidence_count[key], "lots_with_adjudicated_assessment": adjudicated_count[key], "lots_unresolved": unresolved_count[key], "source_coverage_percent": round(100 * adjudicated_count[key] / max(1, len(coverage)), 2)} for key in all_keys},
        "distinct_historical_observation_counts": dict(evidence_counts),
        "county_map_permanent_green_screen": {"status_counts": dict(green_screen_counts), "map_coverage_count": map_coverage_count, "reserve_map_pixels": reserve_pixel_counts, "map_resolution_m": [abs(county_map.GetGeoTransform()[1]), abs(county_map.GetGeoTransform()[5])], "scope_note": "County mapped municipal/environmental reserves and provincial parks only; not the full planned or private open-space network."},
        "county_legal_parcel_crosswalk": {"matched_at_85_percent_overlap": county_parcel_matched, "fallback_to_lotworks_geometry": county_parcel_fallback, "county_parcel_features_queried": len(county_parcels)},
        "plan_lot_enclosure_screen": {"levels": dict(enclosure_counts), "radius_m": LOT_CONTEXT_RADIUS_M, "scope_note": "Plan-lot arrangement only; neighboring lot presence is not proof of a completed house."},
        "west_orientation_screen": {"counts": dict(orientation_counts), "west_bearing_sector_degrees": [225, 315], "road_feature_count": len(roads), "road_segment_count": len(road_segments), "source": "OpenStreetMap ODbL road lines", "scope_note": "Nearest-road side proxy only; does not establish facade/window orientation or viewshed."},
        "lake_proximity_screen": dict(water_screen_counts),
        "conceptual_plan_perimeter_screen": dict(perimeter_counts),
        "conceptual_scheme_relation": dict(collections.Counter(x["measured"]["county_conceptual_scheme_relation"] for x in coverage)),
        "land_use_code_counts_by_lot_intersection": dict(collections.Counter(next((p["land_use"] for p in x["measured"]["county_land_use_intersections"] if p["land_use"]), "no_match") for x in coverage)),
        "intersecting_planning_application_count": sum(bool(x["measured"]["intersecting_planning_applications"]) for x in coverage),
        "note": "Processing coverage means all lots were evaluated. Source coverage is separate; unknown means no defensible claim was established.",
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: spatial_audit.py RUN_DIR")
    summary = build(Path(sys.argv[1]).resolve())
    target = Path(sys.argv[1]).resolve() / "spatial-summary.json"
    target.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
