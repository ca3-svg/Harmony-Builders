#!/usr/bin/env python3
"""Run the local quality gates and score the lot outdoor-context feature."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".harness" / "lot-context"
RUBRIC = json.loads((ROOT / "harness/lot-context/rubric.json").read_text(encoding="utf-8"))


def run(label: str, command: list[str]) -> dict:
    result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
    return {"label": label, "command": command, "exit_code": result.returncode,
            "passed": result.returncode == 0, "stdout_tail": result.stdout[-4000:],
            "stderr_tail": result.stderr[-2000:]}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    checks = [
        run("application_tests", [sys.executable, "-m", "unittest", "discover", "-q"]),
        run("javascript_syntax", ["node", "--check", "static/lot_map.js"]),
        run("property_javascript_syntax", ["node", "--check", "static/home_purchase.js"]),
        run("lot_inventory_and_assessment_audit", [sys.executable, "harness/lot-context/audit.py"]),
        run("desktop_mobile_browser_uat", [sys.executable, "harness/property-map/uat.py"]),
        run("patch_whitespace", ["git", "diff", "--check"]),
    ]
    audit = json.loads((OUT / "audit.json").read_text(encoding="utf-8")) if (OUT / "audit.json").exists() else None
    # audit.py prints to stdout and is deliberately read-only; retain its result from the gate output.
    audit_check = next((item for item in checks if item["label"] == "lot_inventory_and_assessment_audit"), None)
    if audit_check and audit_check["stdout_tail"]:
        try:
            audit = json.loads(audit_check["stdout_tail"])
        except json.JSONDecodeError:
            audit = None
    uat_path = ROOT / ".harness" / "property-map" / "uat-report.json"
    uat = json.loads(uat_path.read_text(encoding="utf-8")) if uat_path.exists() else {}
    passed = set(uat.get("passed_scenarios", []))
    required_sets = {
        "source_accuracy": {"outdoor_context_filters_highlight_only_matching_lots", "outdoor_context_rating_and_evidence_save", "linked_property_surfaces_its_lot_context"},
        "workflow_usefulness": {"outdoor_context_filters_highlight_only_matching_lots", "outdoor_context_rating_and_evidence_save", "linked_property_surfaces_its_lot_context"},
        "traceability": {"outdoor_context_rating_and_evidence_save"},
        "accessibility_responsiveness": {"mobile_outdoor_context_controls_fit_and_are_keyboard_accessible", "desktop_outdoor_context_controls_have_readable_width", "keyboard_selection_and_visible_focus", "mobile_layout_has_no_horizontal_overflow"},
        "data_integrity": {"linked_property_surfaces_its_lot_context"},
    }
    unit_ok = next((item["passed"] for item in checks if item["label"] == "application_tests"), False)
    syntax_ok = all(item["passed"] for item in checks if item["label"] in {"javascript_syntax", "property_javascript_syntax"})
    audit_ok = bool(audit and audit.get("status") == "PASS" and audit.get("source_lot_count") == audit.get("unique_lot_id_count") and audit.get("missing_lot_id_count") == 0)
    dimensions = []
    for dim in RUBRIC["dimensions"]:
        key = dim["id"]
        criteria = required_sets[key]
        score = round(100 * len(criteria & passed) / len(criteria))
        if key == "source_accuracy" and not audit_ok:
            score = min(score, 69)
        if key == "traceability" and not unit_ok:
            score = min(score, 69)
        if key == "data_integrity" and not (unit_ok and audit_ok):
            score = min(score, 69)
        dimensions.append({"id": key, "weight": dim["weight"], "score": score,
                           "passed_criteria": sorted(criteria & passed), "required_criteria": sorted(criteria)})
    score = round(sum(item["score"] * item["weight"] for item in dimensions) / sum(item["weight"] for item in dimensions))
    hard_gates = {
        "all_commands_pass": all(item["passed"] for item in checks),
        "browser_uat_passes": bool(uat.get("passed")),
        "lot_source_inventory_reconciles": audit_ok,
        "quality_score_meets_threshold": score >= RUBRIC["threshold"] and all(item["score"] >= RUBRIC["minimum_dimension"] for item in dimensions),
    }
    report = {"feature": "lot-outdoor-context", "evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "score": score, "threshold": RUBRIC["threshold"], "dimensions": dimensions,
              "hard_gates": hard_gates, "passed": all(hard_gates.values()), "checks": checks,
              "source_data_readiness": (audit or {}).get("data_readiness", "UNKNOWN"),
              "automatic_enrichment_ready": bool((audit or {}).get("authoritative_automatic_enrichment_ready")),
              "note": "This is deterministic local automation, not a claim of human preference validation. A UI pass never substitutes for missing authoritative GIS/view data."}
    (OUT / "evaluation.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "score": score, "dimensions": dimensions,
                      "hard_gates": hard_gates, "source_data_readiness": report["source_data_readiness"],
                      "automatic_enrichment_ready": report["automatic_enrichment_ready"],
                      "report": str((OUT / "evaluation.json").relative_to(ROOT)),
                      "failed_checks": [item["label"] for item in checks if not item["passed"]]}, indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
