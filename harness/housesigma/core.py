"""Resumable HouseSigma Harmony archive: deterministic parsing and staging."""
from __future__ import annotations
import hashlib, json, re, sqlite3, unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS runs(
 run_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, completed_at TEXT, status TEXT NOT NULL,
 filters_json TEXT NOT NULL, source_totals_json TEXT NOT NULL DEFAULT '{}', report_json TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS partitions(
 partition_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), status_key TEXT NOT NULL,
 date_label TEXT NOT NULL, start_date TEXT, end_date TEXT, source_url TEXT NOT NULL,
 source_total INTEGER, pages_expected INTEGER, pages_seen INTEGER NOT NULL DEFAULT 0,
 records_expected INTEGER, records_seen INTEGER NOT NULL DEFAULT 0, complete INTEGER NOT NULL DEFAULT 0,
 coverage_note TEXT NOT NULL DEFAULT '', UNIQUE(run_id,status_key,date_label));
CREATE TABLE IF NOT EXISTS listings(
 listing_key TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), partition_id TEXT NOT NULL REFERENCES partitions(partition_id),
 source_url TEXT NOT NULL, source_record_id TEXT NOT NULL DEFAULT '', mls_system TEXT NOT NULL DEFAULT '', mls_number TEXT NOT NULL DEFAULT '',
 raw_status TEXT NOT NULL DEFAULT '', page_number INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL DEFAULT 'queued',
 attempts INTEGER NOT NULL DEFAULT 0, captured_at TEXT, payload_json TEXT NOT NULL DEFAULT '{}', content_hash TEXT NOT NULL DEFAULT '',
 error TEXT NOT NULL DEFAULT '', imported_property_id TEXT NOT NULL DEFAULT '', imported_campaign_id TEXT NOT NULL DEFAULT '',
 UNIQUE(partition_id,source_url));
CREATE INDEX IF NOT EXISTS listings_queue ON listings(run_id,state,partition_id,page_number);
CREATE TABLE IF NOT EXISTS pages(
 partition_id TEXT NOT NULL REFERENCES partitions(partition_id), page_number INTEGER NOT NULL, page_url TEXT NOT NULL,
 result_count INTEGER NOT NULL DEFAULT 0, fetched_at TEXT NOT NULL, next_page_url TEXT NOT NULL DEFAULT '', PRIMARY KEY(partition_id,page_number));
CREATE TABLE IF NOT EXISTS page_results(
 partition_id TEXT NOT NULL REFERENCES partitions(partition_id), page_number INTEGER NOT NULL,
 ordinal INTEGER NOT NULL, listing_key TEXT NOT NULL REFERENCES listings(listing_key), PRIMARY KEY(partition_id,page_number,ordinal));
CREATE TABLE IF NOT EXISTS network_responses(
 response_id TEXT PRIMARY KEY, partition_id TEXT NOT NULL REFERENCES partitions(partition_id), page_number INTEGER NOT NULL,
 listing_key TEXT NOT NULL DEFAULT '', response_url TEXT NOT NULL, content_type TEXT NOT NULL, captured_at TEXT NOT NULL,
 payload_hash TEXT NOT NULL, payload_json TEXT NOT NULL, UNIQUE(partition_id,page_number,listing_key,response_url,payload_hash));
CREATE TABLE IF NOT EXISTS photos(
 photo_key TEXT PRIMARY KEY, listing_key TEXT NOT NULL REFERENCES listings(listing_key) ON DELETE CASCADE,
 ordinal INTEGER NOT NULL, source_url TEXT NOT NULL, local_path TEXT NOT NULL DEFAULT '', alt_text TEXT NOT NULL DEFAULT '',
 content_type TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'url_only', UNIQUE(listing_key,ordinal,source_url));
CREATE TABLE IF NOT EXISTS conflicts(
 conflict_id INTEGER PRIMARY KEY, listing_key TEXT NOT NULL REFERENCES listings(listing_key) ON DELETE CASCADE,
 field_key TEXT NOT NULL, source_value_json TEXT NOT NULL, other_source_json TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', resolved INTEGER NOT NULL DEFAULT 0);
"""

def utcnow(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def json_dump(v): return json.dumps(v,ensure_ascii=False,separators=(",",":"),sort_keys=True)
def hash_json(v): return hashlib.sha256(json_dump(v).encode()).hexdigest()
def normalize_text(s):
    s=unicodedata.normalize("NFKD", str(s or "")).encode("ascii","ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+"," ",s).strip()
def normalize_address(s): return normalize_text(s).replace(" street"," st").replace(" avenue"," ave").replace(" drive"," dr").replace(" boulevard"," blvd").replace(" crescent"," cres")
def normalize_mls(s): return re.sub(r"[^A-Z0-9]","",str(s or "").upper())
def parse_money(value):
    if value is None:return None
    s=str(value).strip()
    if re.search(r"\b(sign.?in|required|unknown|n/?a)\b|[*]{2,}",s,re.I):return None
    m=re.search(r"(?:CAD\s*)?\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)\s*([km])?\b",s,re.I)
    if not m:return None
    scale={'k':1000,'m':1000000}.get((m.group(2) or '').lower(),1)
    n=float(m.group(1).replace(",",""))*scale
    return int(round(n*100)) if n>=0 else None
def parse_sqft(value):
    if value is None:return None
    s=str(value).strip()
    if re.search(r"\b(sign.?in|required|unknown|n/?a)\b|[*]{2,}",s,re.I):return None
    m=re.search(r"([0-9][0-9,]*(?:\.\d+)?)",s)
    if not m:return None
    n=float(m.group(1).replace(",",""))
    return n if n>0 else None
def canonical_url(url):
    try:
        u=urlsplit(url)
        if u.scheme not in ("http","https") or not u.hostname or u.hostname.lower() not in ("housesigma.com","www.housesigma.com"):return ""
        return f"https://housesigma.com{u.path.rstrip('/')}/"
    except Exception:return ""
def normalized_status(raw):
    s=normalize_text(raw)
    if "sold" in s:return "sold"
    if any(x in s for x in ("expired","terminated","suspended","withdrawn","delisted","de listed","inactive")):return "delisted"
    if "pending" in s:return "pending"
    if "active" in s or "for sale" in s:return "listed"
    return "unknown"
def calculated_prices(payload):
    facts=payload.get("facts") or {}
    area=parse_sqft(facts.get("living_area_sqft") or facts.get("floor_area_sqft") or facts.get("area"))
    asking=parse_money((payload.get("prices") or {}).get("final_asking_price") or (payload.get("prices") or {}).get("asking_price"))
    sold=parse_money((payload.get("prices") or {}).get("sold_price"))
    return {"area_sqft":area,"area_basis":facts.get("area_basis") or "source-reported; basis unverified",
            "asking_price_per_sqft_cad":round(asking/100/area,2) if asking is not None and area else None,
            "sold_price_per_sqft_cad":round(sold/100/area,2) if sold is not None and area else None,
            "inputs":{"asking_price_cents":asking,"sold_price_cents":sold,"area_sqft":area}}

class Archive:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.conn=sqlite3.connect(self.path);self.conn.row_factory=sqlite3.Row;self.conn.executescript(SCHEMA);self.conn.commit()
    def close(self):self.conn.close()
    def create_run(self,filters):
        rid="hs-"+hashlib.sha256((utcnow()+json_dump(filters)).encode()).hexdigest()[:16]
        self.conn.execute("INSERT INTO runs(run_id,started_at,status,filters_json) VALUES(?,?,?,?)",(rid,utcnow(),"running",json_dump(filters)));self.conn.commit();return rid
    def add_partition(self,rid,status,date_label,url,start_date=None,end_date=None):
        pid="pt-"+hashlib.sha256(f"{rid}|{status}|{date_label}".encode()).hexdigest()[:16]
        self.conn.execute("INSERT OR IGNORE INTO partitions(partition_id,run_id,status_key,date_label,start_date,end_date,source_url) VALUES(?,?,?,?,?,?,?)",(pid,rid,status,date_label,start_date,end_date,url));self.conn.commit();return pid
    def queue_listing(self,pid,url,page_number,raw_status=""):
        url=canonical_url(url)
        if not url: return None
        key=hashlib.sha256(url.encode()).hexdigest()
        self.conn.execute("INSERT OR IGNORE INTO listings(listing_key,run_id,partition_id,source_url,page_number,raw_status) SELECT ?,run_id,?,?,?,? FROM partitions WHERE partition_id=?",(key,pid,url,page_number,raw_status,pid));self.conn.commit();return key
    def save_page(self,pid,n,url,count,next_url="",result_keys=(),network_responses=()):
        self.conn.execute("INSERT OR REPLACE INTO pages VALUES(?,?,?,?,?,?)",(pid,n,url,count,utcnow(),next_url));self.conn.execute("UPDATE partitions SET pages_seen=(SELECT COUNT(*) FROM pages WHERE partition_id=?) WHERE partition_id=?",(pid,pid));self.conn.commit()
        self.conn.execute("DELETE FROM page_results WHERE partition_id=? AND page_number=?",(pid,n))
        for i,key in enumerate(result_keys,1):
            if key:self.conn.execute("INSERT OR IGNORE INTO page_results VALUES(?,?,?,?)",(pid,n,i,key))
        for response in network_responses:
            raw=json_dump(response.get('payload',{}));digest=hashlib.sha256(raw.encode()).hexdigest()
            resp_id=hashlib.sha256(f"{pid}|{n}|{response.get('url')}|{digest}".encode()).hexdigest()
            self.conn.execute("INSERT OR IGNORE INTO network_responses VALUES(?,?,?,?,?,?,?,?,?)",(resp_id,pid,n,'',response.get('url',''),response.get('content_type','application/json'),utcnow(),digest,raw))
        self.conn.commit()
    def update_partition_counts(self,pid,total,pages=None):
        self.conn.execute("UPDATE partitions SET source_total=?,records_expected=?,pages_expected=COALESCE(?,pages_expected) WHERE partition_id=?",(total,total,pages,pid));self.conn.commit()
    def capture_started(self,key):
        self.conn.execute("UPDATE listings SET state='opening',attempts=attempts+1,error='' WHERE listing_key=?",(key,));self.conn.commit()
    def save_capture(self,key,payload,photo_rows=()):
        payload=dict(payload);payload["calculations"]=calculated_prices(payload);raw=json_dump(payload);sha=hashlib.sha256(raw.encode()).hexdigest()
        self.conn.execute("UPDATE listings SET state='captured',captured_at=?,payload_json=?,content_hash=?,error='' WHERE listing_key=?",(utcnow(),raw,sha,key))
        for p in photo_rows:
            self.conn.execute("INSERT OR IGNORE INTO photos(photo_key,listing_key,ordinal,source_url,local_path,alt_text,content_type,sha256,status) VALUES(?,?,?,?,?,?,?,?,?)",(hashlib.sha256(f"{key}|{p['ordinal']}|{p['url']}".encode()).hexdigest(),key,p['ordinal'],p['url'],p.get('local_path',''),p.get('alt',''),p.get('content_type',''),p.get('sha256',''),'archived' if p.get('local_path') else 'url_only'))
        self.conn.commit()
    def fail(self,key,error,blocked=False):
        self.conn.execute("UPDATE listings SET state=?,error=? WHERE listing_key=?",("blocked" if blocked else "retryable_error",str(error)[:1000],key));self.conn.commit()
    def retry_auth_blocked(self,rid):
        cur=self.conn.execute("UPDATE listings SET state='queued',error='' WHERE run_id=? AND state='blocked' AND (lower(error) LIKE '%sign-in%' OR lower(error) LIKE '%login%')",(rid,));self.conn.commit();return cur.rowcount
    def reconcile(self,pid):
        p=self.conn.execute("SELECT * FROM partitions WHERE partition_id=?",(pid,)).fetchone()
        rows=self.conn.execute("SELECT state,COUNT(*) n FROM listings WHERE partition_id=? GROUP BY state",(pid,)).fetchall()
        counts={r['state']:r['n'] for r in rows}
        seen=self.conn.execute("SELECT COUNT(*) FROM page_results WHERE partition_id=?",(pid,)).fetchone()[0]
        expected=p['source_total']
        terminal=self.conn.execute("SELECT COUNT(*) FROM page_results pr JOIN listings l USING(listing_key) WHERE pr.partition_id=? AND l.state IN ('captured','imported','complete','excluded_by_scope')",(pid,)).fetchone()[0]
        complete=expected is not None and seen==expected and terminal==expected and p['pages_expected'] is not None and p['pages_seen']==p['pages_expected']
        self.conn.execute("UPDATE partitions SET records_seen=?,complete=? WHERE partition_id=?",(seen,int(complete),pid));self.conn.commit()
        return {"expected":expected,"seen":seen,"terminal":terminal,"counts":counts,"pages_expected":p['pages_expected'],"pages_seen":p['pages_seen'],"complete":bool(complete)}
    def report(self,rid):
        run=self.conn.execute("SELECT * FROM runs WHERE run_id=?",(rid,)).fetchone()
        parts=[]
        for p in self.conn.execute("SELECT * FROM partitions WHERE run_id=? ORDER BY status_key,date_label",(rid,)):
            parts.append({"partition_id":p['partition_id'],"status":p['status_key'],"date_label":p['date_label'],"source_total":p['source_total'],"pages_expected":p['pages_expected'],"pages_seen":p['pages_seen'],"records_seen":p['records_seen'],"complete":bool(p['complete']),"coverage_note":p['coverage_note']})
        counts={r['state']:r['n'] for r in self.conn.execute("SELECT state,COUNT(*) n FROM listings WHERE run_id=? GROUP BY state",(rid,))}
        return {"run_id":rid,"status":run['status'],"started_at":run['started_at'],"completed_at":run['completed_at'],"partitions":parts,"listing_states":counts,"all_partitions_reconciled":bool(parts) and all(p['complete'] for p in parts),"limitations":run['error']}
