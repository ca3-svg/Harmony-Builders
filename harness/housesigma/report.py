#!/usr/bin/env python3
import argparse,json
from core import Archive
p=argparse.ArgumentParser();p.add_argument('--archive',default='harness/housesigma/runtime/archive.sqlite');p.add_argument('--run-id',required=True);a=p.parse_args()
x=Archive(a.archive)
try:print(json.dumps(x.report(a.run_id),indent=2))
finally:x.close()
