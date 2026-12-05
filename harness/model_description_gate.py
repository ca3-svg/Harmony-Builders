#!/usr/bin/env python3
"""Completeness gate for sourced, model-specific catalogue descriptions."""
import argparse, json, sqlite3, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / 'data' / 'harmony.sqlite'
DEFAULT_CONTENT = ROOT / 'static' / 'model-descriptions.json'

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=DEFAULT_DB)
    parser.add_argument('--content', type=Path, default=DEFAULT_CONTENT)
    parser.add_argument('--report', type=Path, help='Write a JSON coverage report')
    args = parser.parse_args()
    if not args.db.exists():
        print(f'Catalogue database not found: {args.db}', file=sys.stderr); return 2
    with sqlite3.connect(args.db) as conn:
        roster = {row[0]: json.loads(row[1])['name'] for row in conn.execute("select rid,payload from records where collection='models'")}
    content = json.loads(args.content.read_text())
    missing = sorted(set(roster) - set(content)); extra = sorted(set(content) - set(roster)); invalid=[]; pending=[]
    pending_details = []
    for mid, item in content.items():
        if mid not in roster: continue
        if item.get('status') not in ('published', 'needs_research'):
            invalid.append(f'{mid}: status must be published or needs_research')
        if item.get('status') == 'needs_research':
            pending.append(mid)
            note = item.get('research_note', '').strip()
            if len(note) < 40 or note.lower().startswith('queued for'):
                invalid.append(f'{mid}: pending entry needs a specific research blocker')
            pending_details.append({
                'id': mid,
                'model': roster[mid],
                'blocker': note,
                'sources': item.get('sources', []),
            })
        if item.get('status') == 'published':
            summary=item.get('summary','').strip(); highlights=item.get('highlights'); sources=item.get('sources')
            if len(summary)<100 or len(summary)>600: invalid.append(f'{mid}: summary must be 100–600 characters')
            if not isinstance(highlights,list) or len(highlights)<2: invalid.append(f'{mid}: at least two scannable highlights required')
            if not isinstance(sources,list) or not sources: invalid.append(f'{mid}: at least one attributed source required')
            for source in sources or []:
                if not isinstance(source.get('url'),str) or not source['url'].startswith('https://') or not source.get('title'):
                    invalid.append(f'{mid}: source requires a title and HTTPS URL')
            for label in highlights or []:
                if not isinstance(label,str) or not label.strip(): invalid.append(f'{mid}: empty highlight')
    report={'catalogue_models':len(roster),'entries':len(content),'published':len(roster)-len(pending)-len(missing),'pending':pending_details,'missing':missing,'unexpected':extra,'invalid':invalid,'gate':'PASS' if not (pending or missing or extra or invalid) else 'INCOMPLETE'}
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(f"Model descriptions: {report['published']}/{len(roster)} published; {len(pending)} pending; {len(missing)} missing; {len(invalid)} invalid")
    for item in pending_details: print(f"PENDING {item['id']} · {item['model']}: {item['blocker']}")
    for issue in invalid: print('INVALID',issue)
    print('Gate:',report['gate'])
    return 0 if report['gate']=='PASS' else 1
if __name__ == '__main__': raise SystemExit(main())
