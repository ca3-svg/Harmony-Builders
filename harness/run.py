#!/usr/bin/env python3
"""Bounded implementation/evaluation loop for the Harmony Property redesign."""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "harness" / "config.json"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def run_command(command: str, timeout: int = 180):
    command = command.replace("@PYTHON@", shlex.quote(sys.executable))
    started = time.monotonic()
    try:
        result = subprocess.run(
            command,
            shell=True,
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=timeout,
        )
        return {
            "command": command,
            "exit_code": result.returncode,
            "stdout": result.stdout[-12000:],
            "stderr": result.stderr[-12000:],
            "duration_seconds": round(time.monotonic() - started, 2),
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "command": command,
            "exit_code": 124,
            "stdout": (exc.stdout or "")[-12000:] if isinstance(exc.stdout, str) else "",
            "stderr": "Timed out after %ss" % timeout,
            "duration_seconds": round(time.monotonic() - started, 2),
        }


def verification(config):
    checks = []
    for item in config["verification"]:
        result = run_command(item["command"])
        result["name"] = item["name"]
        result["hard"] = bool(item.get("hard"))
        result["passed"] = result["exit_code"] == 0
        checks.append(result)

    for capability in config.get("required_capabilities", []):
        path = ROOT / capability["path"]
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        missing = [marker for marker in capability["contains"] if marker not in text]
        checks.append({
            "name": "capability:" + capability["name"],
            "passed": not missing,
            "hard": False,
            "missing": missing,
            "path": capability["path"],
        })
    return checks


def deterministic_score(checks):
    hard = [c for c in checks if c.get("hard")]
    capabilities = [c for c in checks if c["name"].startswith("capability:")]
    hard_score = 40 if hard and all(c["passed"] for c in hard) else 0
    capability_score = round(60 * sum(c["passed"] for c in capabilities) / max(len(capabilities), 1))
    return hard_score + capability_score


def parse_review(output: str):
    if not output:
        return None
    for line in reversed(output.splitlines()):
        try:
            value = json.loads(line)
            if isinstance(value, dict) and "score" in value:
                return value
        except json.JSONDecodeError:
            continue
    return None


def invoke_agent(command: str, prompt: str):
    if not command:
        return {"status": "not_configured", "prompt": prompt}
    command = command.replace("@PYTHON@", shlex.quote(sys.executable))
    for attempt in range(1, 4):
        try:
            result = subprocess.run(command, shell=True, cwd=ROOT, input=prompt, text=True, capture_output=True, timeout=900)
            output = result.stdout[-20000:]
            errors = result.stderr[-12000:]
            permanent_auth = any(marker in (output + errors).lower() for marker in ("sign in again", "logged out", "could not parse your authentication token", "401 unauthorized"))
            if result.returncode == 0:
                return {"status": "completed", "exit_code": 0, "attempts": attempt, "stdout": output, "stderr": errors}
            if permanent_auth:
                return {"status": "blocked_auth", "exit_code": result.returncode, "attempts": attempt, "stdout": output, "stderr": errors}
            if attempt < 3:
                time.sleep(attempt * 2)
                continue
            return {"status": "failed", "exit_code": result.returncode, "attempts": attempt, "stdout": output, "stderr": errors}
        except subprocess.TimeoutExpired:
            if attempt < 3:
                time.sleep(attempt * 2)
                continue
            return {"status": "timed_out", "attempts": attempt, "stderr": "Agent timed out after three attempts"}
    return {"status": "failed", "attempts": 3}


def build_prompt(iteration, checks, previous_review):
    schedule = load_json(ROOT / "harness" / "bug-fix-schedule.json")
    failed = [c for c in checks if not c.get("passed")]
    failures = json.dumps(failed, ensure_ascii=False, indent=2)
    prior = json.dumps(previous_review or {}, ensure_ascii=False, indent=2)
    return f"""You are the implementation agent for Harmony Property. This is remediation iteration {iteration}.

Read and execute every phase in harness/bug-fix-schedule.json. The schedule is the source of truth. Do not stop because a verification command or environment call fails. Diagnose and retry recoverable failures, then continue with independent phases. Update phase status only after the phase acceptance criteria pass and record evidence. Stop only when every phase passes or you demonstrate a specific unrecoverable blocker.

Full schedule:
{json.dumps(schedule, ensure_ascii=False, indent=2)}

Target experience:
- calm research hub;
- desktop adaptive collection/detail panes;
- mobile drill-down navigation;
- summary-first entity pages with expandable evidence;
- global search and URL-addressable selection;
- dedicated comparison workspace;
- hierarchy Community -> Builder -> Model -> Property/Quote/Listing -> Evidence.

Rules:
- inspect the repository before editing;
- use deterministic code for routing, sorting, filtering, ranking, validation, and persistence;
- preserve provenance and never treat model evidence as property confirmation;
- implement the remaining scheduled fixes, grouping related changes safely;
- do not change tests or thresholds merely to make the score pass;
- do not deploy or change credentials.

Failed checks:
{failures}

Previous independent review:
{prior}

Implement the smallest safe improvement, run relevant tests, and summarize changed files and remaining risks."""


def build_product_plan_prompt(iteration, checks, previous_review, plan_path):
    plan = load_json(plan_path)
    incomplete = [phase for phase in plan.get("phases", []) if phase.get("status") != "complete"]
    next_phase = incomplete[0] if incomplete else None
    failed = [c for c in checks if not c.get("passed")]
    return f"""You are implementing the Harmony home-purchase product plan. This is bounded iteration {iteration}.

Source of truth: {plan_path.relative_to(ROOT)}. Do not switch back to the legacy bug-fix schedule.
Next phase in dependency order:
{json.dumps(next_phase, ensure_ascii=False, indent=2)}

Read the complete plan and implement the next coherent increment. Preserve unrelated working-tree edits. Use an isolated local DATA_DIR for all migrations and UAT. Never modify production data, deploy, send email, or enable an unapproved feed. Do not mark a phase complete until criterion-level evidence exists in .harness/product-plan/evidence.json and harness/plan_gate.py accepts it. A score cannot override a hard-gate failure. If a source authorization decision is unknown, choose the documented manual-only path.

Full plan:
{json.dumps(plan, ensure_ascii=False, indent=2)}

Failed deterministic checks:
{json.dumps(failed, ensure_ascii=False, indent=2)}

Previous independent review:
{json.dumps(previous_review or {}, ensure_ascii=False, indent=2)}

Make the smallest safe increment toward all acceptance criteria, add and run the tests needed for this change, preserve user data, and report remaining risks. Do not claim completion without evidence."""


def review_prompt(iteration, checks, score):
    return f"""Review the current Harmony Property repository as an independent evaluator.
Score the target experience against harness/rubric.json. Do not edit files.
Inspect implementation and test output; do not assume a feature exists because it was described.
Return exactly one final JSON line with keys: score (0-100), decision (KEEP or MODIFY), findings (array), next_change (string).

Iteration: {iteration}
Deterministic score: {score}
Checks:
{json.dumps(checks, ensure_ascii=False, indent=2)}"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--max-iterations", type=int, default=None)
    parser.add_argument("--plan", type=Path, default=None, help="Run the product plan rather than the legacy audit schedule")
    args = parser.parse_args()
    plan_path = (ROOT / args.plan).resolve() if args.plan and not args.plan.is_absolute() else args.plan
    config = load_json(ROOT / "harness" / "home-purchase-config.json") if plan_path else load_json(CONFIG_PATH)
    agent_command = os.environ.get(config["agent_command_env"])
    max_iterations = args.max_iterations or (config["max_iterations"] if agent_command else 1)
    run_id = now().replace(":", "") + "-" + uuid.uuid4().hex[:8]
    run_dir = ROOT / ".harness" / "runs"
    run_dir.mkdir(parents=True, exist_ok=True)
    trace = {"run_id": run_id, "started_at": now(), "iterations": [], "status": "running"}

    if args.dry_run:
        print(json.dumps({"config": config, "run_id": run_id, "mode": "dry-run"}, indent=2))
        return 0

    previous_review = None
    for iteration in range(1, max_iterations + 1):
        checks = verification(config)
        deterministic = deterministic_score(checks)
        record = {"iteration": iteration, "started_at": now(), "checks": checks, "deterministic_score": deterministic}
        if args.verify_only:
            trace["iterations"].append(record)
            continue

        if deterministic >= config["acceptance_threshold"] and previous_review and previous_review.get("score", 0) >= config["acceptance_threshold"]:
            record["decision"] = "KEEP"
            trace["iterations"].append(record)
            trace["status"] = "accepted"
            break

        prompt = build_product_plan_prompt(iteration, checks, previous_review, plan_path) if plan_path else build_prompt(iteration, checks, previous_review)
        if agent_command:
            record["agent"] = invoke_agent(agent_command, prompt)
            if record["agent"].get("status") == "blocked_auth":
                # Authentication will not recover through retries. Capture the exact
                # blocker and stop this loop rather than burning the remaining rounds.
                trace["iterations"].append(record)
                trace["status"] = "blocked_auth"
                trace["blocker"] = {
                    "kind": "implementation_agent_authentication",
                    "detail": (record["agent"].get("stderr") or record["agent"].get("stdout") or "Agent authentication required")[-3000:],
                    "action": "Refresh the configured agent CLI credentials, then rerun the harness. Deterministic verification remains available with --verify-only.",
                }
                break
            checks = verification(config)
            deterministic = deterministic_score(checks)
            record["checks_after_agent"] = checks
            record["deterministic_score_after_agent"] = deterministic
        else:
            record["agent"] = {"status": "not_configured"}

        reviewer_command = os.environ.get(config["review_command_env"], config.get("default_review_command"))
        if reviewer_command:
            review = parse_review(invoke_agent(reviewer_command, review_prompt(iteration, checks, deterministic)).get("stdout", ""))
        else:
            review = None
        record["review"] = review
        if review and review.get("decision") == "KEEP" and review.get("score", 0) >= config["acceptance_threshold"] and all(c.get("passed") for c in checks if c.get("hard")):
            record["decision"] = "KEEP"
            trace["status"] = "accepted"
            previous_review = review
            trace["iterations"].append(record)
            break
        record["decision"] = "MODIFY" if iteration < max_iterations else "HUMAN_REVIEW_REQUIRED"
        previous_review = review
        trace["iterations"].append(record)

    if args.verify_only:
        hard_failed = any(not c.get("passed") for c in trace["iterations"][-1].get("checks", []) if c.get("hard")) if trace["iterations"] else False
        trace["status"] = "verification_failed" if hard_failed else "verification_complete"
    elif trace["status"] == "running":
        trace["status"] = "human_review_required"
    trace["finished_at"] = now()
    out = run_dir / (run_id + ".json")
    out.write_text(json.dumps(trace, indent=2, ensure_ascii=False), encoding="utf-8")
    final_iteration = trace["iterations"][-1] if trace["iterations"] else {}
    print(json.dumps({"run_id": run_id, "status": trace["status"], "score": final_iteration.get("deterministic_score_after_agent", final_iteration.get("deterministic_score")), "failed_checks": [c["name"] for c in final_iteration.get("checks_after_agent", final_iteration.get("checks", [])) if not c.get("passed")], "trace": str(out.relative_to(ROOT))}, indent=2))
    return 0 if trace["status"] in ("accepted", "verification_complete") else 2


if __name__ == "__main__":
    sys.exit(main())
