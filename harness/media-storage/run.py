#!/usr/bin/env python3
"""Run database migration gates and application UAT end-to-end."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def run():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = ROOT / "data" / f"media-migration-{stamp}"
    run_dir.mkdir(parents=True, exist_ok=False)
    compact = run_dir / "harmony.compact.sqlite"
    media = run_dir / "media"
    migration_report = run_dir / "migration-report.json"
    uat_report = run_dir / "uat-report.json"
    py = sys.executable
    subprocess.run([py, str(HERE / "migrate.py"), "--source", str(ROOT / "data/harmony.sqlite"), "--output", str(compact), "--media-dir", str(media), "--report", str(migration_report)], check=True)
    subprocess.run([py, str(HERE / "uat.py"), str(compact), str(media), str(uat_report)], check=True)
    migration = json.loads(migration_report.read_text())
    uat = json.loads(uat_report.read_text())
    retry_dir = run_dir / "retry-simulation"
    retry_dir.mkdir()
    shutil.copy2(compact, retry_dir / "harmony.sqlite")
    env = os.environ.copy()
    env.update({
        "DATA_DIR": str(retry_dir),
        "MEDIA_STORAGE_DIR": str(media),
        "MEDIA_S3_BUCKET": "",
        "APP_PASSWORD": "retry-simulation-password",
        "SECRET_KEY": "retry-simulation-secret",
        "HARMONY_TEST": "1",
    })
    retry = subprocess.run([py, str(HERE / "remote_migrate.py")], env=env, capture_output=True, text=True)
    retry_report = json.loads((retry_dir / ".harmony-media-storage-v1.json").read_text()) if (retry_dir / ".harmony-media-storage-v1.json").exists() else {}
    retry_pass = retry.returncode == 0 and retry_report.get("decision") == "PASS" and not (retry_dir / "harmony.sqlite.media-rollback").exists()
    retry_result = {"return_code": retry.returncode, "report": retry_report, "stderr": retry.stderr[-2000:], "pass": retry_pass}
    (run_dir / "retry-simulation.json").write_text(json.dumps(retry_result, indent=2) + "\n")
    result = {
        "harness": "media-storage",
        "started_at": stamp,
        "run_dir": str(run_dir),
        "migration_report": str(migration_report),
        "uat_report": str(uat_report),
        "retry_simulation_report": str(run_dir / "retry-simulation.json"),
        "migration_pass": migration["pass"],
        "uat_pass": uat["pass"],
        "retry_simulation_pass": retry_pass,
        "score": round((sum([migration["pass"], uat["pass"], retry_pass]) / 3) * 100),
        "decision": "PASS" if migration["pass"] and uat["pass"] and retry_pass else "FAIL",
    }
    final = run_dir / "final-gate.json"
    final.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    if result["decision"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    run()
