#!/usr/bin/env python3
"""Read-only evidence reviewer for the build-new / resale product plan."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "harness"))
from plan_gate import DEFAULT_EVIDENCE, DEFAULT_PLAN, evaluate  # noqa: E402


def review() -> dict:
    plan = json.loads(DEFAULT_PLAN.read_text(encoding="utf-8"))
    rubric = json.loads((ROOT / "harness" / "home-purchase-rubric.json").read_text(encoding="utf-8"))
    gate = evaluate(DEFAULT_PLAN, DEFAULT_EVIDENCE)
    evidence = json.loads(DEFAULT_EVIDENCE.read_text(encoding="utf-8")) if DEFAULT_EVIDENCE.exists() else {}
    dimensions = {}
    # Direct acceptance evidence is the only way to earn requirements points.
    passed_criteria = sum(sum(c["passed"] for c in p["criteria"]) for p in gate["phases"])
    total_criteria = sum(len(p["criteria"]) for p in gate["phases"])
    dimensions["requirements"] = round(20 * passed_criteria / max(total_criteria, 1))
    weights = {d["id"]: d["weight"] for d in rubric["dimensions"]}
    # Non-requirements scores require an independent review record at P7.
    final = next((r for r in evidence.get("reviews", []) if r.get("phase_id") == "P7" and r.get("independent") is True), None)
    findings = []
    if final:
        scored = final.get("dimensions", {})
        for dimension in ("data_integrity", "workflow_correctness", "clean_information_design", "security_and_sources", "accessibility_and_responsive", "operability"):
            raw = scored.get(dimension)
            dimensions[dimension] = round(weights[dimension] * max(0, min(100, float(raw))) / 100) if raw is not None else 0
            if raw is None:
                findings.append(f"Independent reviewer omitted dimension {dimension}")
        findings.extend(final.get("findings", []))
    else:
        for dimension in ("data_integrity", "workflow_correctness", "clean_information_design", "security_and_sources", "accessibility_and_responsive", "operability"):
            dimensions[dimension] = 0
        findings.append("No independent P7 scoring review is recorded")
    score = sum(dimensions.values())
    hard_pass = gate["release_ready"] and final is not None and all(dimensions.get(k, 0) > 0 for k in dimensions)
    decision = "KEEP" if score >= rubric["acceptance_threshold"] and hard_pass else "MODIFY"
    return {
        "score": score,
        "decision": decision,
        "dimensions": dimensions,
        "hard_gates_pass": hard_pass,
        "phase_gate": gate,
        "findings": findings,
        "next_change": "Complete the first failed phase criterion and attach reproducible evidence." if decision == "MODIFY" else "All plan gates and review dimensions pass.",
        "reviewer": "home-purchase-evidence-reviewer-v1",
        "plan_id": plan.get("plan_id"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = review()
    print(json.dumps(result, ensure_ascii=False, indent=None if args.json else 2))
    return 0 if result["decision"] == "KEEP" else 2


if __name__ == "__main__":
    raise SystemExit(main())
