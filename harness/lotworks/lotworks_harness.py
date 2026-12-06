#!/usr/bin/env python3
"""Local, deterministic tools for authorized LotWorks map research artifacts.

This script does not fetch the target website or guess/replay map endpoints.
It analyzes a user-exported HAR for a redacted public-page inventory and
normalizes an authorized GeoJSON export supplied by LotWorks/documentation.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


STATUSES = ("available", "hold", "sold", "unknown")
REQUIRED = ("lot_key", "community", "status", "geometry", "_provenance")
OPTIONAL_COVERAGE = ("lot_number", "address", "lot_type", "area", "price", "builder", "model", "image_refs")
PRIVATE_HEADERS = {"authorization", "cookie", "set-cookie", "proxy-authorization", "x-api-key"}


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def redact_url(url: str) -> str:
    """Remove query and fragment values; retain host/path for source inventory."""
    try:
        p = urlsplit(url)
        return urlunsplit((p.scheme, p.netloc, p.path, "[REDACTED]" if p.query else "", ""))
    except Exception:
        return "[unparseable-url]"


def safe_header_names(headers: list[dict]) -> list[str]:
    return sorted({str(h.get("name", "")).lower() for h in headers if str(h.get("name", "")).lower() not in PRIVATE_HEADERS})


def cmd_har(args: argparse.Namespace) -> int:
    har_bytes = Path(args.har).read_bytes()
    doc = json.loads(har_bytes)
    entries = doc.get("log", {}).get("entries", [])
    rows = []
    candidate_structured = []
    for e in entries:
        req, resp = e.get("request", {}), e.get("response", {})
        url = req.get("url", "")
        mime = str(resp.get("content", {}).get("mimeType", "")).split(";")[0].lower()
        row = {
            "method": req.get("method"), "url": redact_url(url),
            "status": resp.get("status"), "mime_type": mime,
            "body_size": resp.get("content", {}).get("size"),
            "request_header_names_redacted": safe_header_names(req.get("headers", [])),
            "response_header_names_redacted": safe_header_names(resp.get("headers", [])),
        }
        rows.append(row)
        if mime in ("application/json", "application/geo+json", "application/vnd.geo+json") or "json" in mime:
            candidate_structured.append({"url": row["url"], "status": row["status"], "mime_type": mime})
    host_counts = Counter(urlsplit(r["url"]).netloc for r in rows if urlsplit(r["url"]).netloc)
    mime_counts = Counter(r["mime_type"] or "(missing)" for r in rows)
    report = {
        "report_type": "redacted_har_inventory",
        "generated_at": now_iso(),
        "input_sha256": sha256_bytes(har_bytes),
        "entry_count": len(rows),
        "hosts": dict(sorted(host_counts.items())),
        "mime_types": dict(sorted(mime_counts.items())),
        "structured_response_candidates": candidate_structured,
        "entries": rows,
        "limits": [
            "HAR analysis is an inventory of requests made by the public page, not permission to replay endpoints or proof an endpoint is a supported data interface.",
            "Query values, fragments, and sensitive header values are not written to this report.",
            "Review the original HAR locally and remove cookies/authentication before sharing or retaining it."
        ]
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(out), "requests": len(rows), "hosts": dict(host_counts), "structured_candidates": len(candidate_structured)}, indent=2))
    return 0


def first_value(props: dict, keys: list[str]):
    for key in keys:
        if key in props and props[key] not in (None, ""):
            return props[key]
    return None


def normalize_status(value, mapping: dict) -> str:
    if value is None:
        return "unknown"
    folded = re.sub(r"\s+", " ", str(value).strip().lower())
    for canonical in STATUSES:
        if folded == canonical:
            return canonical
    for canonical, aliases in mapping.items():
        if folded in [re.sub(r"\s+", " ", str(a).strip().lower()) for a in aliases]:
            return canonical
    return "unknown"


def cmd_normalize(args: argparse.Namespace) -> int:
    source_path, map_path = Path(args.geojson), Path(args.field_map)
    raw_bytes = source_path.read_bytes()
    source = json.loads(raw_bytes)
    fmap = json.loads(map_path.read_text(encoding="utf-8"))
    features = source.get("features")
    if not isinstance(features, list):
        raise ValueError("Input must be a GeoJSON FeatureCollection with a features array")
    field_map = fmap.get("fields", {})
    status_map = fmap.get("status_values", {})
    captured_at = args.captured_at or now_iso()
    normalized, warnings = [], []
    for index, feat in enumerate(features):
        props = feat.get("properties") or {}
        raw_status = first_value(props, field_map.get("status_raw", []))
        key = first_value(props, field_map.get("lot_key", []))
        status = normalize_status(raw_status, status_map)
        images = first_value(props, field_map.get("image_refs", []))
        if isinstance(images, str):
            images = [images]
        if not isinstance(images, list):
            images = []
        geom = feat.get("geometry")
        if not key:
            warnings.append({"feature_index": index, "issue": "missing_stable_lot_key"})
        if not isinstance(geom, dict) or not geom.get("type") or geom.get("coordinates") is None:
            warnings.append({"feature_index": index, "issue": "missing_geometry"})
        normalized_props = {
            "lot_key": str(key) if key is not None else None,
            "community": first_value(props, field_map.get("community", [])),
            "status_raw": raw_status,
            "status": status,
            "lot_number": first_value(props, field_map.get("lot_number", [])),
            "address": first_value(props, field_map.get("address", [])),
            "lot_type": first_value(props, field_map.get("lot_type", [])),
            "area": first_value(props, field_map.get("area", [])),
            "price": first_value(props, field_map.get("price", [])),
            "builder": first_value(props, field_map.get("builder", [])),
            "model": first_value(props, field_map.get("model", [])),
            "image_refs": images,
            "source_properties": props,
            "_provenance": {
                "source_file": source_path.name,
                "source_sha256": sha256_bytes(raw_bytes),
                "source_type": "authorized_geojson_input",
                "captured_at": captured_at,
                "field_mapping_file": map_path.name,
                "field_mapping_version": fmap.get("mapping_version", "unspecified"),
                "source_url": args.source_url,
                "geometry_crs": source.get("crs")
            }
        }
        normalized.append({"type": "Feature", "id": feat.get("id"), "geometry": geom, "properties": normalized_props})
    out_doc = {"type": "FeatureCollection", "features": normalized, "metadata": {
        "generated_at": now_iso(), "source_sha256": sha256_bytes(raw_bytes),
        "source_url": args.source_url, "capture_time": captured_at,
        "source_feature_count": len(features), "normalizer_version": 1
    }}
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(out_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(out), "features": len(normalized), "warnings": warnings}, indent=2))
    return 0


def geometry_valid(geom) -> bool:
    if not isinstance(geom, dict):
        return False
    typ, c = geom.get("type"), geom.get("coordinates")
    if typ == "GeometryCollection":
        return isinstance(geom.get("geometries"), list) and all(geometry_valid(g) for g in geom["geometries"])
    dims = {"Point": 1, "MultiPoint": 2, "LineString": 2, "MultiLineString": 3, "Polygon": 3, "MultiPolygon": 4}
    if typ not in dims or c is None:
        return False
    try:
        def walk(node, depth):
            if depth == 1:
                return isinstance(node, (list, tuple)) and len(node) >= 2 and all(isinstance(x, (int, float)) for x in node[:2])
            return isinstance(node, (list, tuple)) and len(node) > 0 and all(walk(n, depth - 1) for n in node)
        return walk(c, dims[typ])
    except (TypeError, ValueError):
        return False


def cmd_report(args: argparse.Namespace) -> int:
    path = Path(args.geojson)
    doc = json.loads(path.read_text(encoding="utf-8"))
    features = doc.get("features", [])
    props = [f.get("properties") or {} for f in features]
    counts = Counter(p.get("status", "unknown") for p in props)
    ids = [p.get("lot_key") for p in props if p.get("lot_key")]
    duplicate_ids = sorted(k for k, v in Counter(ids).items() if v > 1)
    valid_geom = sum(geometry_valid(f.get("geometry")) for f in features)
    coverage = {field: sum(bool(p.get(field)) for p in props) for field in OPTIONAL_COVERAGE}
    missing_required = [i for i, p in enumerate(props) if any(not p.get(k) for k in REQUIRED if k != "geometry") or not geometry_valid(features[i].get("geometry"))]
    report = {
        "report_type": "lotworks_data_quality",
        "generated_at": now_iso(),
        "input": path.name,
        "feature_count": len(features),
        "status_counts": dict(sorted(counts.items())),
        "stable_id_coverage": len(ids) / len(features) if features else 0,
        "duplicate_lot_keys": duplicate_ids,
        "valid_geometry_count": valid_geom,
        "valid_geometry_rate": valid_geom / len(features) if features else 0,
        "optional_field_coverage_count": coverage,
        "optional_field_coverage_rate": {k: (v / len(features) if features else 0) for k, v in coverage.items()},
        "missing_required_feature_indexes": missing_required,
        "technical_gate": "PASS" if features and not duplicate_ids and not missing_required and valid_geom == len(features) else "FAIL",
        "accuracy_gate": "NOT_EVALUATED",
        "accuracy_gate_note": "A passing schema/geometry gate does not establish truth; contemporaneous map comparison and independent spot checks are still required."
    }
    out = Path(args.output) if args.output else None
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["technical_gate"] == "PASS" else 2


def cmd_diff(args: argparse.Namespace) -> int:
    old, new = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (args.before, args.after))
    def keyed(doc):
        return {f.get("properties", {}).get("lot_key"): f for f in doc.get("features", []) if f.get("properties", {}).get("lot_key")}
    a, b = keyed(old), keyed(new)
    added, removed, changed = [], [], []
    for k in sorted(b.keys() - a.keys()):
        added.append(k)
    for k in sorted(a.keys() - b.keys()):
        removed.append(k)
    compare_fields = ("status_raw", "status", "lot_number", "address", "lot_type", "area", "price", "builder", "model", "image_refs")
    for k in sorted(a.keys() & b.keys()):
        pa, pb = a[k].get("properties", {}), b[k].get("properties", {})
        delta = {f: {"before": pa.get(f), "after": pb.get(f)} for f in compare_fields if pa.get(f) != pb.get(f)}
        if a[k].get("geometry") != b[k].get("geometry"):
            delta["geometry"] = {"before": "changed", "after": "changed"}
        if delta:
            changed.append({"lot_key": k, "changes": delta})
    report = {"generated_at": now_iso(), "before": str(args.before), "after": str(args.after), "keyed_feature_count_before": len(a), "keyed_feature_count_after": len(b), "added": added, "removed": removed, "changed": changed, "unkeyed_feature_count_before": len(old.get("features", [])) - len(a), "unkeyed_feature_count_after": len(new.get("features", [])) - len(b), "freshness": "REVIEW_REQUIRED"}
    print(json.dumps(report, indent=2))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    har = sub.add_parser("analyze-har", help="Create a redacted inventory of a user-exported public-map HAR")
    har.add_argument("--har", required=True)
    har.add_argument("--output", required=True)
    har.set_defaults(func=cmd_har)
    norm = sub.add_parser("normalize", help="Normalize an authorized LotWorks GeoJSON export without losing source properties")
    norm.add_argument("--geojson", required=True)
    norm.add_argument("--field-map", required=True)
    norm.add_argument("--output", required=True)
    norm.add_argument("--source-url", default="")
    norm.add_argument("--captured-at", help="ISO 8601 source observation time")
    norm.set_defaults(func=cmd_normalize)
    rep = sub.add_parser("report", help="Report deterministic quality/coverage metrics")
    rep.add_argument("--geojson", required=True)
    rep.add_argument("--output")
    rep.set_defaults(func=cmd_report)
    diff = sub.add_parser("diff", help="Compare two immutable normalized snapshots by stable lot key")
    diff.add_argument("--before", required=True)
    diff.add_argument("--after", required=True)
    diff.set_defaults(func=cmd_diff)
    args = p.parse_args()
    try:
        return args.func(args)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"lotworks-harness: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
