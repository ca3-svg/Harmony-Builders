#!/usr/bin/env python3
"""Audit Harmony lot source coverage and outdoor-context evidence readiness.

The default audit reads only the checked-in LotWorks lot GeoJSON. An optional
context JSON can be supplied for offline validation. It never opens the app
database, contacts external services, or writes application/production data.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GROUPS = {
    "permanent_greenspace": {"unknown", "adjacent", "nearby", "not_nearby"},
    "development_edge": {"unknown", "current_field_edge", "not_edge"},
    "west_mountain_view": {"unknown", "candidate", "verified", "blocked"},
    "lake_view": {"unknown", "candidate", "verified", "blocked"},
}
EVIDENCED = {"adjacent", "nearby", "current_field_edge", "candidate", "verified", "blocked"}


def audit(geo_path: Path, context_path: Path | None = None) -> dict:
    geo = json.loads(geo_path.read_text(encoding="utf-8"))
    features = geo.get("features", [])
    ids = [str(item.get("id")) for item in features if item.get("id") is not None]
    duplicate_ids = sorted({value for value in ids if ids.count(value) > 1})
    context = json.loads(context_path.read_text(encoding="utf-8")) if context_path else {}
    if "context" in context:
        context = context["context"]
    errors: list[str] = []
    valid_ids = set(ids)
    for lot_id, record in context.items():
        if str(lot_id) not in valid_ids:
            errors.append(f"Context references missing lot id {lot_id}")
        if not isinstance(record, dict):
            errors.append(f"Context for lot {lot_id} must be an object")
            continue
        assessments = record.get("assessments", record)
        if not isinstance(assessments, dict):
            errors.append(f"Assessments for lot {lot_id} must be an object")
            continue
        for key, allowed in GROUPS.items():
            item = assessments.get(key, {"status": "unknown"})
            status = item.get("status", "unknown") if isinstance(item, dict) else None
            if status not in allowed:
                errors.append(f"Invalid {key} status {status!r} for lot {lot_id}")
                continue
            if status in EVIDENCED and not (str(item.get("note", "")).strip() or str(item.get("source_url", "")).strip()):
                errors.append(f"{key}={status} has no source or observation for lot {lot_id}")
            if key in {"west_mountain_view", "lake_view"} and item.get("scenario", "") not in {"", "two_storey", "three_storey", "loft"}:
                errors.append(f"Invalid viewing-height scenario for {key} on lot {lot_id}")
        if assessments.get("family_rating") not in (None, "") and (isinstance(assessments.get("family_rating"), bool) or assessments["family_rating"] not in range(1, 6)):
            errors.append(f"Family rating must be 1–5 for lot {lot_id}")
        if not record.get("updated_by_name") or not record.get("updated_at"):
            errors.append(f"Missing editor or update timestamp for lot {lot_id}")

    source_keys = set().union(*(item.get("properties", {}).keys() for item in features)) if features else set()
    adopted_space_layer_present = any(key in source_keys for key in ("protected_greenspace", "open_space_designation", "plan_land_use"))
    terrain_or_viewshed_present = any(key in source_keys for key in ("viewshed", "elevation_m", "building_height_m", "view_obstruction"))
    existing_ids = set(map(str, context))
    return {
        "source": str(geo_path.relative_to(ROOT) if geo_path.is_relative_to(ROOT) else geo_path),
        "source_lot_count": len(features),
        "unique_lot_id_count": len(set(ids)),
        "missing_lot_id_count": len(features) - len(ids),
        "duplicate_lot_ids": duplicate_ids,
        "lot_geometry_count": sum(bool(item.get("geometry")) for item in features),
        "assessment_count": len(context),
        "not_yet_assessed_count": len(valid_ids - existing_ids),
        "adopted_greenspace_source_layer_present": adopted_space_layer_present,
        "terrain_or_viewshed_source_layer_present": terrain_or_viewshed_present,
        "authoritative_automatic_enrichment_ready": adopted_space_layer_present and terrain_or_viewshed_present,
        "production_data_read": False,
        "errors": errors,
        "status": "PASS" if not errors and len(ids) == len(features) and not duplicate_ids else "FAIL",
        "data_readiness": "READY" if adopted_space_layer_present and terrain_or_viewshed_present else "SOURCE_LAYERS_REQUIRED",
        "note": "The current lot inventory does not establish permanent greenspace boundaries, field-edge permanence, or view obstructions. Empty lots and Lake Estate product labels are not treated as view/greenspace evidence."
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--geojson", type=Path, default=ROOT / "static" / "harmony-lots.geojson")
    parser.add_argument("--context-json", type=Path, help="Optional exported context object for structural QA")
    parser.add_argument("--require-authoritative-layers", action="store_true", help="Fail unless source attributes prove permanent greenspace and viewsheds")
    args = parser.parse_args()
    result = audit(args.geojson, args.context_json)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result["status"] != "PASS":
        return 1
    if args.require_authoritative_layers and not result["authoritative_automatic_enrichment_ready"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
