#!/usr/bin/env python3
"""Bounded implementation, QC, browser UAT, and independent-review loop.

No agent is required to run deterministic checks. The loop only edits code when
HARMONY_PROPERTY_MAP_AGENT_COMMAND is explicitly configured, and never deploys
or connects to the production database.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from common import CONFIG_PATH, HARNESS_DIR, PLAN_PATH, ROOT, current_commit, load_json, plan_fingerprint, source_fingerprint


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_command(command: list[str], timeout: int, stdin_text: str | None = None) -> dict:
    started = time.monotonic()
    try:
        result = subprocess.run(command, cwd=ROOT, input=stdin_text, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=timeout, check=False)
        output = result.stdout or ""
        return {"command": command, "exit_code": result.returncode,
                "duration_seconds": round(time.monotonic() - started, 2),
                "output_tail": output[-12000:], "timed_out": False}
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        return {"command": command, "exit_code": None,
                "duration_seconds": round(time.monotonic() - started, 2),
                "output_tail": str(output)[-12000:], "timed_out": True}
    except OSError as exc:
        return {"command": command, "exit_code": None, "duration_seconds": 0,
                "output_tail": f"{type(exc).__name__}: {exc}", "timed_out": False}


def verification_commands(config: dict) -> list[dict]:
    python = sys.executable
    output = []
    for item in config["verification"]:
        command = [python if value == "@PYTHON@" else value for value in item["command"]]
        output.append({**item, "command": command})
    return output


def verify(config: dict) -> list[dict]:
    results = []
    for item in verification_commands(config):
        result = run_command(item["command"], int(item.get("timeout_seconds", 300)))
        result.update({"name": item["name"], "hard": item.get("hard", True)})
        results.append(result)
    return results


def failed_checks(results: list[dict]) -> list[dict]:
    return [item for item in results if item.get("hard") and item.get("exit_code") != 0]


def error_class(results: list[dict]) -> str:
    failures = failed_checks(results)
    return " | ".join(f"{item['name']}:{(item.get('output_tail') or '')[-500:]}" for item in failures)


def implementation_prompt(iteration: int, plan: dict, checks: list[dict], gate: dict | None, prior: str = "") -> str:
    incomplete = []
    for phase in plan["phases"]:
        incomplete.append({"id": phase["id"], "name": phase["name"],
                           "acceptance": phase["acceptance"], "tests": phase["tests"],
                           "red_team": phase["red_team"]})
    return "\n".join([
        f"# Property map implementation iteration {iteration}",
        "Implement the approved plan in this local checkout. Read harness/property-map/README.md, plan.json, and rubric.json first.",
        "Work only on the next coherent incomplete requirement group. Preserve existing routes, LotWorks map behavior, data and attribution.",
        "Never deploy, write to Railway/production, or claim a phase complete without criterion-level evidence.",
        "Run the harness checks and browser UAT. Update .harness/property-map/evidence.json only with real evidence artifacts; do not edit thresholds or manufacture reviewer/UAT results.",
        "The plan and remaining requirements are included below for context; implementation must stay bounded and local.",
        "## Plan requirements", json.dumps(incomplete, indent=2, ensure_ascii=False),
        "## Last verification results", json.dumps(checks, indent=2, ensure_ascii=False),
        "## Last release-gate findings", json.dumps(gate or {}, indent=2, ensure_ascii=False),
        "## Prior no-progress context", prior or "None",
        "Return a concise summary of changed files, checks run, and any remaining blockers. Do not claim completion unless the independent gate passes."
    ])


def read_gate() -> dict:
    try:
        result = subprocess.run([sys.executable, "harness/property-map/gate.py", "--json"], cwd=ROOT,
                                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=60, check=False)
        if result.returncode not in (0, 2):
            return {"status": "ERROR", "problems": [result.stdout[-4000:] or "gate failed"]}
        return json.loads(result.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError) as exc:
        return {"status": "ERROR", "problems": [f"Gate evaluation failed: {type(exc).__name__}: {exc}"]}


def save_run(config: dict, run: dict) -> None:
    directory = ROOT / config["run_directory"]
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"{stamp}-{os.getpid()}.json"
    payload = json.dumps(run, indent=2, ensure_ascii=False)
    path.write_text(payload, encoding="utf-8")
    (ROOT / config["latest_run"]).write_text(payload, encoding="utf-8")


def baseline(args, config: dict) -> int:
    plan = load_json(PLAN_PATH)
    checks = verify(config)
    gate = read_gate()
    gate_passed = gate.get("status") == "KEEP"
    output = {"plan_id": plan["plan_id"], "status": "READY_TO_IMPLEMENT" if not failed_checks(checks) and gate_passed else "QC_FAILED",
              "source_fingerprint": source_fingerprint(), "verification": checks, "gate": gate,
              "note": "Dry run executes configured QC/UAT checks. Verify-only does not invoke coding or reviewer agents."}
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 0 if not failed_checks(checks) and gate_passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Run deterministic checks once; never invoke agents")
    parser.add_argument("--verify-only", action="store_true", help="Run QC/UAT and the release gate once")
    parser.add_argument("--max-iterations", type=int, default=None)
    args = parser.parse_args()
    config = load_json(CONFIG_PATH)
    if args.dry_run or args.verify_only:
        return baseline(args, config)

    plan = load_json(PLAN_PATH)
    max_iterations = args.max_iterations or int(config["max_iterations"])
    if max_iterations < 1 or max_iterations > int(config["max_iterations"]):
        parser.error(f"--max-iterations must be between 1 and {config['max_iterations']}")
    agent_raw = os.environ.get(config["agent_command_env"], "").strip()
    reviewer_raw = os.environ.get(config["review_command_env"], "").strip()
    if not agent_raw:
        return baseline(args, config)
    if not reviewer_raw:
        print(f"Set {config['review_command_env']} to an independent reviewer command; the builder cannot self-certify.", file=sys.stderr)
        return 2
    try:
        agent_cmd, reviewer_cmd = shlex.split(agent_raw), shlex.split(reviewer_raw)
    except ValueError as exc:
        print(f"Invalid configured command: {exc}", file=sys.stderr)
        return 2
    if not agent_cmd or not reviewer_cmd or agent_cmd == reviewer_cmd:
        print("Implementation and independent reviewer must be non-empty, distinct commands.", file=sys.stderr)
        return 2

    trace = {"plan_id": plan["plan_id"], "started_at": now(), "max_iterations": max_iterations,
             "local_only": True, "production_database_writes": False, "deployment": False,
             "iterations": [], "status": "IN_PROGRESS"}
    prior_signature = None
    repeated = 0
    for iteration in range(1, max_iterations + 1):
        entry = {"iteration": iteration, "started_at": now(), "source_before": source_fingerprint()}
        checks = verify(config)
        gate = read_gate()
        entry["pre_implementation_failures"] = failed_checks(checks)
        entry["gate_before"] = gate
        if gate.get("status") == "KEEP" and not failed_checks(checks):
            entry["status"] = "ACCEPTED"
            trace["iterations"].append(entry)
            trace["status"] = "ACCEPTED"
            break

        prompt = implementation_prompt(iteration, plan, checks, gate,
                                       "Same hard failure repeated; change the causal implementation, test or configuration, not the threshold." if repeated else "")
        agent_result = None
        retry_count = int(config.get("transient_retry_attempts", 3))
        for attempt in range(1, retry_count + 1):
            agent_result = run_command(agent_cmd, int(config.get("agent_timeout_seconds", 1800)), prompt)
            entry.setdefault("implementation_attempts", []).append({"attempt": attempt, **agent_result})
            output = (agent_result.get("output_tail") or "").lower()
            if agent_result.get("exit_code") == 0:
                break
            if any(token in output for token in ("unauthorized", "authentication required", "login required", "not authenticated")):
                trace["status"] = "BLOCKED_AUTH"
                trace["blocker"] = "Implementation agent authentication is unavailable; deterministic checks remain runnable."
                break
            if attempt < retry_count:
                time.sleep(min(attempt, 3))
        if trace["status"] == "BLOCKED_AUTH":
            entry["status"] = trace["status"]
            trace["iterations"].append(entry)
            break
        if not agent_result or agent_result.get("exit_code") != 0:
            trace["status"] = "BLOCKED_AGENT"
            trace["blocker"] = "Implementation command failed after bounded retries; see iteration output."
            entry["status"] = trace["status"]
            trace["iterations"].append(entry)
            break

        post_checks = verify(config)
        entry["verification"] = post_checks
        entry["gate_before_review"] = read_gate()
        entry["reviewer_command"] = reviewer_cmd
        review_prompt = ("Independently review the current local implementation against harness/property-map/plan.json and rubric.json. "
                         "Run/inspect the current UAT and QC evidence. Do not edit code or thresholds. Write a source-fingerprinted review manifest to "
                         ".harness/property-map/review.json using review.template.json. State KEEP only if the evidence supports it; otherwise MODIFY and list precise blockers.\n\n"
                         + json.dumps({"verification": post_checks, "gate": entry["gate_before_review"]}, indent=2, ensure_ascii=False))
        review_result = run_command(reviewer_cmd, int(config.get("reviewer_timeout_seconds", 600)), review_prompt)
        entry["independent_review_execution"] = review_result
        final_gate = read_gate()
        entry["gate_after_review"] = final_gate
        entry["source_after"] = source_fingerprint()
        entry["finished_at"] = now()
        signature = json.dumps({
            "failed_check_names": sorted(item["name"] for item in failed_checks(post_checks)),
            "phase_failures": [(phase["id"], tuple(item["id"] for item in phase.get("criteria", []) if not item["passed"]))
                               for phase in final_gate.get("phase_results", []) if not phase["passed"]],
            "reviewer_blockers": (final_gate.get("problems", []) if not final_gate.get("phase_results") else
                                  [problem for problem in final_gate.get("problems", []) if "review" in problem.lower() or "UAT" in problem]),
        }, sort_keys=True)
        repeated = repeated + 1 if signature == prior_signature else 1
        prior_signature = signature
        if final_gate.get("status") == "KEEP" and not failed_checks(post_checks) and review_result.get("exit_code") == 0:
            entry["status"] = "ACCEPTED"
            trace["status"] = "ACCEPTED"
            trace["iterations"].append(entry)
            break
        entry["status"] = "MODIFY"
        trace["iterations"].append(entry)
        if repeated >= int(config.get("repeated_no_progress_iterations", 2)):
            trace["status"] = "STOPPED_NO_PROGRESS"
            trace["blocker"] = "The same hard-failure signature persisted across bounded iterations."
            break
    else:
        trace["status"] = "MAX_ITERATIONS"
    trace["finished_at"] = now()
    trace["final_source_fingerprint"] = source_fingerprint()
    trace["final_gate"] = read_gate()
    save_run(config, trace)
    print(json.dumps({"status": trace["status"], "iterations": len(trace["iterations"]),
                      "run_record": config["latest_run"], "final_gate": trace["final_gate"],
                      "blocker": trace.get("blocker")}, indent=2, ensure_ascii=False))
    return 0 if trace["status"] == "ACCEPTED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
