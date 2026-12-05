#!/usr/bin/env python3
"""Stable source fingerprints for design and release review evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P2_PATHS=["templates/index.html","templates/workspace_header.html","static/app.js","static/home_purchase.js","static/homepage.css","static/style.css"]


def files(scope: str):
    if scope=="P2":
        return P2_PATHS
    listing=subprocess.check_output(["git","ls-files","--cached","--others","--exclude-standard","-z"],cwd=ROOT)
    paths=sorted({x.decode() for x in listing.split(b"\0") if x})
    return [p for p in paths if not p.startswith((".git/",".harness/","data/","static/vendor/","harness/reports/")) and Path(p).is_file() and Path(p).suffix in {".py",".js",".css",".html",".json",".md",".txt"}]


def fingerprint(scope: str):
    digest=hashlib.sha256()
    selected=files(scope)
    for relative in selected:
        path=ROOT/relative
        digest.update(relative.encode()+b"\0")
        digest.update(path.read_bytes()+b"\0")
    return {"scope":scope,"sha256":digest.hexdigest(),"files":selected}


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--scope",default="P7",choices=["P2","P7"]);args=parser.parse_args()
    print(json.dumps(fingerprint(args.scope),indent=2))


if __name__=="__main__":main()
