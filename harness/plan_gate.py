#!/usr/bin/env python3
"""Evidence gate for the home-purchase product plan.

The plan is deliberately separate from the older application-remediation schedule.
An acceptance criterion passes only when a criterion-level result is recorded and
the referenced local evidence artifact exists.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from plan_fingerprint import fingerprint

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PLAN = ROOT / "harness" / "home-purchase-product-plan.json"
DEFAULT_EVIDENCE = ROOT / ".harness" / "product-plan" / "evidence.json"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate(plan_path: Path, evidence_path: Path) -> dict:
    plan = load(plan_path)
    try:
        evidence = load(evidence_path)
    except (OSError, ValueError):
        evidence = {"plan_id": plan.get("plan_id"), "phases": {}, "reviews": []}

    problems = []
    phases = plan.get("phases", [])
    phase_ids = [p.get("id") for p in phases]
    if len(phase_ids) != len(set(phase_ids)):
        problems.append("Plan contains duplicate phase IDs")
    by_id = {p.get("id"): p for p in phases}
    for phase in phases:
        for dep in phase.get("depends_on", []):
            if dep not in by_id:
                problems.append(f"{phase['id']} depends on missing phase {dep}")

    evidence_phases = evidence.get("phases", {}) if evidence.get("plan_id") == plan.get("plan_id") else {}
    current_plan_sha=hashlib.sha256(plan_path.read_bytes()).hexdigest()
    plan_sha_match=evidence.get("plan_sha256")==current_plan_sha
    phase_results = []
    for phase in phases:
        pid = phase["id"]
        recorded = evidence_phases.get(pid, {})
        criteria_results = []

        def check_item(collection, item_id, statement):
            item = recorded.get(collection, {}).get(item_id, {})
            artifacts = item.get("evidence", [])
            extant = []
            missing = []
            for artifact in artifacts:
                rel = artifact.get("path") if isinstance(artifact, dict) else artifact
                if not rel:
                    continue
                path = (ROOT / rel).resolve()
                if path.is_relative_to(ROOT.resolve()) and path.is_file():
                    extant.append(rel)
                else:
                    missing.append(rel)
            passed = item.get("result") in ("pass", "accepted_risk") and bool(extant) and not missing
            return {"id": item_id, "criterion": statement, "passed": passed, "evidence": extant, "missing_evidence": missing}

        for index, criterion in enumerate(phase.get("acceptance", []), 1):
            criteria_results.append(check_item("criteria", f"{pid}-A{index:02d}", criterion))
        for index, test in enumerate(phase.get("tests", []), 1):
            criteria_results.append(check_item("tests", f"{pid}-T{index:02d}", test))
        for index, threat in enumerate(phase.get("red_team", []), 1):
            criteria_results.append(check_item("red_team", f"{pid}-R{index:02d}", threat))
        deps_pass = all(next((r["passed"] for r in phase_results if r["id"] == dep), False) for dep in phase.get("depends_on", []))
        # A recorded completed phase is never accepted if one criterion or dependency is open.
        complete = (phase.get("status") == "complete" and bool(criteria_results)
                    and all(x["passed"] for x in criteria_results) and deps_pass)
        phase_results.append({"id": pid, "name": phase["name"], "declared_status": phase.get("status"), "passed": complete, "criteria": criteria_results})

    independent=[];stale_reviews=[]
    for review in evidence.get("reviews", []):
        scope=review.get("fingerprint_scope")
        current=fingerprint(scope).get("sha256") if scope in ("P2","P7") else None
        if review.get("independent") is True and review.get("decision")=="KEEP":
            if current and review.get("source_sha256")==current:independent.append(review)
            else:stale_reviews.append({"phase_id":review.get("phase_id"),"scope":scope,"review_sha256":review.get("source_sha256"),"current_sha256":current})
    p2_review = any(r.get("phase_id") == "P2" and r.get("score", 0) >= 85 for r in independent)
    final_review = any(r.get("phase_id") == "P7" and r.get("score", 0) >= 85 for r in independent)
    all_phases = bool(phase_results) and all(p["passed"] for p in phase_results)
    release_ready = all_phases and final_review and plan_sha_match
    return {
        "plan_id": plan.get("plan_id"),
        "evidence_plan_match": evidence.get("plan_id") == plan.get("plan_id"),
        "plan_sha_match": plan_sha_match,
        "current_plan_sha256": current_plan_sha,
        "phases": phase_results,
        "passed_phases": sum(p["passed"] for p in phase_results),
        "total_phases": len(phase_results),
        "independent_p2_review": p2_review,
        "independent_p7_review": final_review,
        "stale_reviews":stale_reviews,
        "release_ready": release_ready and p2_review,
        "problems": problems,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    parser.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = evaluate(args.plan, args.evidence)
    print(json.dumps(result, ensure_ascii=False, indent=None if args.json else 2))
    return 0 if result["release_ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
