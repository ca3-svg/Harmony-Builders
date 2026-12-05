#!/usr/bin/env python3
"""Fail the implementation harness until all scheduled acceptance work is evidenced."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
schedule=json.loads((ROOT/'harness/bug-fix-schedule.json').read_text())
open_phases=[]
for phase in schedule['phases']:
    if phase.get('id')=='GATE':
        continue
    if phase.get('status')!='complete' or not phase.get('evidence'):
        open_phases.append(phase.get('id',phase.get('name')))
if open_phases or schedule.get('status')!='complete':
    print('Schedule incomplete:', ', '.join(open_phases) or schedule.get('status'))
    raise SystemExit(1)
print('All scheduled phases have recorded acceptance evidence.')
