#!/usr/bin/env python3
"""Independent, read-only repository reviewer for the Harmony harness.

This process deliberately does not share implementation state with the builder
agent. It scores observable repository evidence and emits one machine-readable
review line for the loop to consume.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(relative: str) -> str:
    path = ROOT / relative
    return path.read_text(encoding="utf-8") if path.exists() else ""


def evidence(path: str, patterns: list[str]) -> tuple[bool, list[str]]:
    text = read(path)
    missing = [pattern for pattern in patterns if not re.search(pattern, text, re.MULTILINE)]
    return not missing, missing


def evaluate() -> dict:
    findings: list[dict] = []
    dimensions = {
        "hierarchy": (20, [
            ("app.py", r"/builders/<builder_id>"),
            ("app.py", r"/models/<model_id>"),
            ("app.py", r"/properties/<property_id>"),
            ("static/app.js", r"renderBuilderDetail|renderModelDetail|renderPropertyDetail"),
        ]),
        "desktop_navigation": (20, [
            ("templates/index.html", r"collection-pane"),
            ("templates/index.html", r"detail-pane"),
            ("static/style.css", r"grid-template-columns[^;]*(?:minmax|1fr)"),
            ("static/app.js", r"selection|selected|pushState|replaceState"),
        ]),
        "mobile_navigation": (15, [
            ("static/style.css", r"@media\s*\(max-width"),
            ("static/style.css", r"@media\s*\(prefers-reduced-motion"),
            ("static/app.js", r"history|location|navigate|render"),
        ]),
        "readability": (15, [
            ("static/homepage.js", r"el\(['\"]details"),
            ("static/app.js", r"summary|evidence|renderModelDetail|renderPropertyDetail"),
        ]),
        "search_and_state": (10, [
            ("templates/index.html", r"global-search"),
            ("static/app.js", r"search|URLSearchParams|pushState|replaceState"),
        ]),
        "comparison": (10, [
            ("templates/index.html", r"compare"),
            ("static/app.js", r"compare|comparison"),
        ]),
        "accessibility": (10, [
            ("templates/index.html", r"aria-label|aria-live|role="),
            ("static/style.css", r"focus-visible|prefers-reduced-motion"),
        ]),
    }

    score = 0
    for name, (weight, checks) in dimensions.items():
        passed = 0
        missing_for_dimension = []
        for path, pattern in checks:
            ok, missing = evidence(path, [pattern])
            if ok:
                passed += 1
            else:
                missing_for_dimension.append(f"{path}: {pattern}")
        dimension_score = round(weight * passed / len(checks))
        score += dimension_score
        if missing_for_dimension:
            findings.append({"dimension": name, "score": dimension_score, "weight": weight, "missing": missing_for_dimension})

    # Security/data integrity are explicit review gates, not inferred from UI markers.
    security_text = read("app.py") + read("static/app.js")
    schedule_path = ROOT / "harness" / "bug-fix-schedule.json"
    try:
        schedule = json.loads(schedule_path.read_text(encoding="utf-8"))
        phases = [p for p in schedule.get("phases", []) if p.get("id") != "GATE"]
        schedule_complete = bool(phases) and schedule.get("status") == "complete" and all(
            p.get("status") == "complete" and bool(p.get("evidence")) for p in phases
        )
        incomplete_phases = [p.get("id", "?") for p in phases if p.get("status") != "complete" or not p.get("evidence")]
    except (OSError, ValueError, TypeError):
        schedule_complete = False
        incomplete_phases = ["schedule unreadable"]

    gates = {
        "route_hierarchy_present": all(x in read("app.py") for x in ["/builders/<builder_id>", "/models/<model_id>", "/properties/<property_id>"]),
        "preference_persistence_present": "model_preferences" in security_text and "/api/model-preferences" in security_text,
        "no_obvious_destructive_shell": "git reset --hard" not in security_text and "rm -rf" not in security_text,
        "remediation_schedule_complete_with_evidence": schedule_complete,
    }
    if not all(gates.values()):
        findings.append({"dimension": "hard_gates", "gates": gates, "incomplete_schedule_phases": incomplete_phases})

    missing = [f for item in findings for f in item.get("missing", [])]
    decision = "KEEP" if score >= 85 and not missing and all(gates.values()) else "MODIFY"
    next_change = (
        "Address the listed source-evidence gaps and rerun the schedule gate."
        if decision == "MODIFY" else
        "No further scheduled changes are recommended; all recorded acceptance evidence and hard gates pass."
    )
    return {
        "score": score,
        "decision": decision,
        "findings": findings,
        "gates": gates,
        "next_change": next_change,
        "reviewer": "harmony-independent-reviewer-v1",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="emit the machine-readable review line")
    args = parser.parse_args()
    result = evaluate()
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
