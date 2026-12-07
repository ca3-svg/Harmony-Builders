#!/usr/bin/env python3
"""Validated, idempotent import of staged HouseSigma records to local Munzil SQLite."""
from __future__ import annotations
import argparse, hashlib, json, re, sqlite3, sys, os
from pathlib import Path
from core import Archive, canonical_url, normalize_address, normalize_mls, normalized_status, parse_money, parse_sqft, utcnow, json_dump
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))

def normalized_history(payload):
    events=[]
    status_terms=('sold','terminated','expired','suspended','withdrawn','inactive','listed','price change','conditional','pending','suspended')
    for table in payload.get('history_tables') or []:
        if not table or len(table)<2:continue
        headers=[str(x).strip() for x in table[0]]
        for row in table[1:]:
            if len(row)!=len(headers):continue
            values={h:v for h,v in zip(headers,row)};joined=' '.join(str(v) for v in row)
            status=next((term for term in status_terms if re.search(r'\b'+re.escape(term)+r'\b',joined,re.I)),'')
            date=next((str(v) for h,v in values.items() if re.search(r'date|occurred|time',h,re.I) and v),'')
            price=next((parse_money(v) for h,v in values.items() if re.search(r'price|amount',h,re.I) and parse_money(v) is not None),None)
            if not status:status=next((term for term in status_terms if any(re.search(r'\b'+re.escape(term)+r'\b',str(v),re.I) for v in row)),'')
            events.append({'raw_values':values,'raw_event':status,'event_date':date or None,'price_cents':price,'normalized_status':normalized_status(status) if status else 'unknown'})
    return events


def field(payload,*names):
    facts=payload.get('facts') or {}
    lookup={re.sub(r'[^a-z0-9]','',k.lower()):v for k,v in facts.items()}
    for name in names:
        nk=re.sub(r'[^a-z0-9]','',name.lower())
        if nk in lookup and lookup[nk] not in ('',None):return lookup[nk]
    return None

def get_listing_record(row):
    p=json.loads(row['payload_json'] or '{}');facts=p.get('facts') or {};title=p.get('title') or ''
    address=field(p,'Address','Property address')
    if not address:
        m=re.search(r'\b\d{1,5}\s+[\w .\'-]+\b(?:Drive|Dr|Street|St|Road|Rd|Avenue|Ave|Circle|Cir|Crescent|Cres|Way|Lane|Ln|Heath|Parade|Pass|Bend|Boulevard|Blvd)\b',title,re.I)
        address=m.group(0) if m else ''
    mls=field(p,'MLS number','MLS #','MLS','Listing ID') or ''
    unit=field(p,'Unit','Suite','Apartment number') or ''
    # URL suffix is a HouseSigma record identity, not MLS identity.
    record=re.search(r'/home/([^/]+)',row['source_url'])
    source_id=record.group(1) if record else row['listing_key'][:20]
    status_labels=p.get('status_labels') or []
    if row['raw_status']=='de-listed':
        raw_status=next((x for x in status_labels if str(x).lower() in ('terminated','expired','suspended','withdrawn','inactive','de-listed')),row['raw_status'])
    else:raw_status=next((x for x in status_labels if str(x).lower()=='sold'),row['raw_status'] or '')
    city=field(p,'City','Municipality') or 'Rural Rocky View County'
    postal=field(p,'Postal code','Postal') or ''
    price_values=p.get('prices') or {}
    events=normalized_history(p)
    sold=parse_money(price_values.get('sold_price') or field(p,'Sold price','Sale price','Sold for'))
    if sold is None:sold=next((e['price_cents'] for e in reversed(events) if e['normalized_status']=='sold' and e['price_cents'] is not None),None)
    asking=parse_money(price_values.get('final_asking_price') or price_values.get('asking_price') or field(p,'List price','Asking price','Price','Original list price'))
    if asking is None:asking=next((e['price_cents'] for e in reversed(events) if e['price_cents'] is not None and e['normalized_status']!='sold'),None)
    original_asking=next((e['price_cents'] for e in events if e['price_cents'] is not None and e['normalized_status']!='sold'),asking)
    sold_date=next((e['event_date'] for e in reversed(events) if e['normalized_status']=='sold' and e['event_date']),field(p,'Sold date','Sale date'))
    delisted_date=next((e['event_date'] for e in reversed(events) if e['normalized_status']=='delisted' and e['event_date']),field(p,'Expiry date','Terminated date','Delisted date'))
    listing_date=next((e['event_date'] for e in events if e['normalized_status']=='listed' and e['event_date']),field(p,'Listing date','Listed date','Date listed'))
    area=parse_sqft(field(p,'Living area','Floor area','Total finished area','Interior area','Above grade finished area'))
    return p,address,unit,mls,source_id,raw_status,city,postal,sold,asking,area,original_asking,sold_date,delisted_date,listing_date,events

def validate_record(row,record):
    p,address,unit,mls,source_id,raw,*_=record
    reasons=[]
    if not canonical_url(row['source_url']):reasons.append('invalid HouseSigma source URL')
    if not source_id:reasons.append('missing source record ID')
    if not address:reasons.append('address missing or masked; cannot create canonical home')
    if normalized_status(raw)=='unknown':reasons.append('source status unknown')
    if not (mls or source_id):reasons.append('no listing identity')
    return reasons

def initialise_app_db(path):
    os.environ['HARMONY_TEST']='1'
    import app as munzil
    # create_app runs its idempotent schema initializer against this explicit local DB directory.
    munzil.create_app({'SECRET_KEY':'local-housesigma-import-schema-init','APP_PASSWORD':'local-schema-init-only','DATA_DIR':str(Path(path).resolve().parent)})
    return Path(path)

def import_one(c,row,actor):
    rec=get_listing_record(row);p,address,unit,mls,source_id,raw,city,postal,sold,asking,area,original_asking,sold_date,delisted_date,listing_date,history=rec
    reasons=validate_record(row,rec)
    if reasons:
        c.execute("UPDATE hs.listings SET state='needs_review',error=? WHERE listing_key=?",('; '.join(reasons),row['listing_key']))
        return {'state':'needs_review','reasons':reasons}
    payload=json.loads(row['payload_json']);status=normalized_status(raw)
    # Source app status enum: preserve raw subtype in snapshots, map to supported values.
    market={'sold':'sold','delisted':'withdrawn','listed':'listed','pending':'pending'}.get(status,'unknown')
    mls_norm=normalize_mls(mls)
    existing=None
    if mls and mls_norm:
        existing=c.execute("SELECT lc.*,hp.address_line,hp.city,hp.unit,hp.region,hp.postal_code FROM listing_campaigns lc JOIN home_properties hp ON hp.id=lc.property_id WHERE lc.mls_system='HouseSigma/MLS' AND lc.mls_number_normalized=?",(mls_norm,)).fetchone()
        if existing and (normalize_address(existing['address_line'])!=normalize_address(address) or normalize_address(existing['unit'])!=normalize_address(unit)):
            c.execute("UPDATE hs.listings SET state='needs_review',error='MLS identity matched a different normalized address/unit; merge withheld.' WHERE listing_key=?",(row['listing_key'],))
            return {'state':'needs_review','reasons':['MLS/address identity conflict']}
    if not existing:
        target=normalize_address(address);matches=[]
        for prop in c.execute("SELECT * FROM home_properties WHERE city=? OR city='' OR city LIKE '%Rocky View%' OR city='Harmony'",(city,)):
            city1=normalize_address(city);city2=normalize_address(prop['city'])
            compatible=(not city1 or not city2 or city1==city2 or ('rocky view' in city1 and ('rocky view' in city2 or 'harmony' in city2)) or ('harmony' in city1 and ('rocky view' in city2 or 'harmony' in city2)))
            if compatible and normalize_address(prop['address_line'])==target and normalize_address(prop['unit'])==normalize_address(unit):matches.append(prop)
        if len(matches)==1:property_id=matches[0]['id']
        elif len(matches)>1:
            c.execute("UPDATE hs.listings SET state='needs_review',error='Ambiguous normalized address match.' WHERE listing_key=?",(row['listing_key'],));return {'state':'needs_review','reasons':['ambiguous home match']}
        else:property_id='hs-home-'+hashlib.sha256(f'{target}|{city}'.encode()).hexdigest()[:18]
    else:property_id=existing['property_id']
    stamp=payload.get('captured_at') or utcnow()
    if not existing and not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():
        c.execute("INSERT INTO home_properties(id,address_line,unit,city,region,postal_code,address_status,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,'reported',?,?,?,?)",(property_id,address,unit,city,'Alberta',postal,actor,stamp,actor,stamp))
        c.execute("INSERT INTO property_reviews(id,property_id,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?)",('hs-review-'+property_id,property_id,actor,stamp,actor,stamp))
    # Campaign identity is MLS first, stable HouseSigma ID fallback; relists stay separate.
    campaign_key=mls_norm or source_id
    campaign_id='hs-listing-'+hashlib.sha256(campaign_key.encode()).hexdigest()[:20]
    exists=c.execute("SELECT id FROM listing_campaigns WHERE id=?",(campaign_id,)).fetchone()
    photos=[]
    for ph in payload.get('images',[]):
        url=ph.get('url','')
        if url.startswith('https://'):
            archived_url=url;asset_sha=ph.get('sha256');local_path=ph.get('local_path')
            if asset_sha and local_path and Path(local_path).is_file():
                content=Path(local_path).read_bytes()
                if hashlib.sha256(content).hexdigest()==asset_sha and len(content)<=20*1024*1024:
                    suffix=Path(local_path).suffix.lower()
                    mime=ph.get('content_type') or {'.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.webp':'image/webp'}.get(suffix,'')
                    if mime in ('image/jpeg','image/png','image/webp'):
                        c.execute("INSERT OR IGNORE INTO assets(sha,name,data) VALUES(?,?,?)",(asset_sha,Path(local_path).name,content))
                        archived_url=f"/purchase-media/{asset_sha}"
            photos.append({'url':archived_url,'source_url':url,'alt':ph.get('alt',''),'ordinal':ph.get('ordinal'),'asset_sha':asset_sha if archived_url!=url else None})
    normalized={"source":"HouseSigma","retrieved_at":stamp,"fields":{"mls_number":mls or None,"market_status":market,"raw_market_status":raw,"asking_price_cents":asking,"original_asking_price_cents":original_asking,"sold_price_cents":sold,"floor_area_sqft":area,"address":address,"unit":unit,"city":city,"postal_code":postal,"listing_date":listing_date,"sold_date":sold_date,"delisted_date":delisted_date,"history":history},"photos":photos}
    snapshot={"exa_import":normalized,"housesigma_archive":{"source_record_id":source_id,"raw_status":raw,"capture":payload,"calculation_inputs":payload.get('calculations',{}),"provenance":{"source_url":row['source_url'],"captured_at":stamp,"harness_listing_key":row['listing_key']}}}
    # Existing imported campaigns are never overwritten by blank fields; retain prior/source data in snapshots.
    if not exists:
        c.execute("INSERT INTO listing_campaigns(id,property_id,mls_system,mls_number,mls_number_normalized,listing_url,market_status,asking_price_cents,currency,first_seen_at,last_seen_at,source_kind,source_snapshot_json,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (campaign_id,property_id,'HouseSigma/MLS' if mls else 'HouseSigma',mls,mls_norm,row['source_url'],market,asking,'CAD',stamp,stamp,'authorized_feed',json_dump(snapshot),actor,stamp,actor,stamp))
    else:
        current=c.execute("SELECT source_snapshot_json FROM listing_campaigns WHERE id=?",(campaign_id,)).fetchone()
        try:prior=json.loads(current['source_snapshot_json'] or '{}')
        except Exception:prior={}
        merged={**prior,**snapshot}
        c.execute("UPDATE listing_campaigns SET market_status=CASE WHEN market_status='unknown' THEN ? ELSE market_status END,asking_price_cents=COALESCE(asking_price_cents,?),last_seen_at=?,source_snapshot_json=?,updated_by_name=?,updated_at=? WHERE id=?",(market,asking,stamp,json_dump(merged),actor,stamp,campaign_id))
    # Add unique observation per immutable capture content hash.
    digest=hashlib.sha256(json_dump(payload).encode()).hexdigest()
    c.execute("INSERT OR IGNORE INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash,event_kind) VALUES(?,?,?,?,?,?,?,?,?)",('hs-obs-'+digest[:24],campaign_id,stamp,row['source_url'],market,sold if status=='sold' and sold is not None else asking,json_dump({"source":"HouseSigma","capture":payload}),digest,'housesigma_archive'))
    c.execute("INSERT OR IGNORE INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at,payload_json) VALUES(?,?,?,?,?,?)",('hs-event-'+digest[:24],campaign_id,'housesigma:'+digest,'housesigma_observed',stamp,json_dump({"raw_status":raw,"normalized_status":status,"source_url":row['source_url']})))
    c.execute("UPDATE hs.listings SET state='imported',imported_property_id=?,imported_campaign_id=?,error='' WHERE listing_key=?",(property_id,campaign_id,row['listing_key']))
    return {'state':'imported','property_id':property_id,'campaign_id':campaign_id,'status':status,'sold_price_cents':sold,'asking_price_cents':asking,'area_sqft':area}

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--archive',default='harness/housesigma/runtime/archive.sqlite');ap.add_argument('--database',default='data/harmony.sqlite');ap.add_argument('--run-id');ap.add_argument('--actor',default='HouseSigma research harness');ap.add_argument('--dry-run',action='store_true');ap.add_argument('--allow-incomplete',action='store_true');args=ap.parse_args()
    archive=Archive(args.archive)
    try:
        runs=[args.run_id] if args.run_id else [r['run_id'] for r in archive.conn.execute("SELECT run_id FROM runs ORDER BY started_at DESC LIMIT 1")]
        if not runs:print('No archive run found.',file=sys.stderr);return 2
        rid=runs[0];parts=archive.conn.execute("SELECT * FROM partitions WHERE run_id=?",(rid,)).fetchall()
        if not args.allow_incomplete and (not parts or any(not p['complete'] for p in parts)):
            print('Import blocked: source page coverage is incomplete. Use --allow-incomplete only for a clearly marked sample.',file=sys.stderr);return 2
        dbpath=Path(args.database).resolve()
        if args.dry_run:
            if not dbpath.exists():
                print('Dry-run validated staged records; target DB not initialized. No database writes performed.')
                for row in archive.conn.execute("SELECT * FROM listings WHERE run_id=? AND state='captured'",(rid,)):
                    rec=get_listing_record(row);print(json.dumps({'listing_key':row['listing_key'],'reasons':validate_record(row,rec),'source_url':row['source_url']}))
                return 0
        else:initialise_app_db(dbpath)
        target=sqlite3.connect(dbpath);target.row_factory=sqlite3.Row;target.execute('PRAGMA foreign_keys=ON');target.execute('ATTACH DATABASE ? AS hs',(str(archive.path.resolve()),))
        out=[]
        try:
            target.execute('BEGIN IMMEDIATE')
            records=target.execute("SELECT * FROM hs.listings WHERE run_id=? AND state='captured' ORDER BY partition_id,page_number,listing_key",(rid,)).fetchall()
            for row in records:
                result=import_one(target,row,args.actor);out.append({'listing_key':row['listing_key'],**result})
            target.commit()
        except Exception:target.rollback();raise
        finally:target.close()
        print(json.dumps({'run_id':rid,'processed':len(out),'imported':sum(x['state']=='imported' for x in out),'needs_review':sum(x['state']=='needs_review' for x in out),'dry_run':args.dry_run,'results':out},indent=2));return 0
    finally:archive.close()
if __name__=='__main__':sys.exit(main())
