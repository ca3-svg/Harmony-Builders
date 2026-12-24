import os, json, sqlite3, hashlib, hmac, secrets, io, zipfile, re, math
import ipaddress
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from contextlib import contextmanager
from urllib.parse import urlsplit, urlencode
from flask import Flask, request, session, redirect, url_for, render_template, jsonify, abort, send_file, make_response
import relational, research_v5, configurator
from listing_identity import address_from_housesigma_url, normalize_address, normalize_lot_address, normalize_mls, normalize_system
import listing_reconciliation
from media_cache import file_type
import listing_discovery
import exa_listing_import
import media_storage

ROOT = Path(__file__).resolve().parent
COLLECTIONS = ("builders","models","purchase_options","web_inventory_observations","web_model_snapshots","web_asset_manifest","web_asset_page_index","sources","open_questions","specification_sets","lot_candidates","builder_purchase_terms","preference_observations","transcript_claims","transcript_feature_register","community_claims","web_conflicts","web_decision_evidence","phase_programs","attachments","messages","transcripts","source_text_extracts")
KEYS = {"builders":"builder_id","models":"model_id","purchase_options":"option_id","web_inventory_observations":"inventory_id","web_model_snapshots":"snapshot_id","web_asset_manifest":"asset_id","sources":"source_id","lot_candidates":"lot_candidate_id","transcript_claims":"claim_id"}
MAX_FILE = 100 * 1024 * 1024
FAMILY_MEMBERS = ("Shaun", "Amy", "Sabrina")
COMMENT_FILE_LIMIT = 20 * 1024 * 1024
COMMENT_FILE_COUNT = 5
def now(): return datetime.now(timezone.utc).isoformat()
def dump(v): return json.dumps(v, ensure_ascii=False, separators=(",",":"), allow_nan=False)
def safe_url(v):
    if not isinstance(v,str): return None
    try:
        u=urlsplit(v)
        return v if u.scheme in ("https","http") and u.hostname and not u.username and not u.password else None
    except ValueError: return None
def num(v):
    return v if type(v) in (int,float) and 0 <= v < 1e10 else None
def first(*values):
    return next((x for x in values if x is not None and x!=""), None)
def listing_status_info(status, mls_number, archive, observations):
    """Return a display status and only a well-supported effective date."""
    status = str(status or "unknown").lower()
    display_status = "delisted" if status in ("withdrawn", "expired") else status
    terminal = display_status in ("sold", "delisted")
    if not terminal:
        return {"status": display_status, "effective_date": None, "date_source": None}
    for observation in observations or []:
        try: payload = json.loads(observation.get("payload_json") or "{}")
        except (ValueError, TypeError): payload = {}
        effective_date = payload.get("effective_date") if isinstance(payload, dict) else None
        observed_status = str(observation.get("market_status") or "").lower()
        if display_status == ("delisted" if observed_status in ("withdrawn", "expired") else observed_status) and valid_iso_date(effective_date):
            return {"status": display_status, "effective_date": effective_date, "date_source": "Recorded by a signed-in user"}
    current_mls = normalize_mls(str(mls_number or ""))
    if not current_mls:
        return {"status": display_status, "effective_date": None, "date_source": None}
    capture = (archive or {}).get("capture") or {}
    raw_archive_status = str((archive or {}).get("raw_status") or capture.get("raw_status") or "").strip().lower()
    allowed_events = {"sold"} if display_status == "sold" else {raw_archive_status} if raw_archive_status in {"terminated", "expired", "inactive", "withdrawn", "delisted"} else set()
    for event in capture.get("events") or []:
        if not isinstance(event, dict) or normalize_mls(str(event.get("mls_number") or "")) != current_mls:
            continue
        event_status = str(event.get("raw_event") or "").strip().lower()
        if event_status in allowed_events and valid_iso_date(event.get("end_date")):
            return {"status": display_status, "effective_date": event["end_date"], "date_source": "HouseSigma listing history"}
    return {"status": display_status, "effective_date": None, "date_source": None}

def listing_display_price(status, asking_price_cents, fields):
    """Show the sale price when known; otherwise show the last ask on a sold record."""
    if str(status or "").lower()=="sold":
        value=(fields or {}).get("sold_price_cents")
        if type(value) is int and value>=0:return value
    return asking_price_cents if type(asking_price_cents) is int and asking_price_cents>=0 else None

def listing_display_price_label(status, fields=None, asking_price_cents=None):
    status=str(status or "unknown").lower()
    if status=="sold":
        value=(fields or {}).get("sold_price_cents")
        if type(value) is int and value>=0:return "Sold price"
        return "Last asking price" if type(asking_price_cents) is int and asking_price_cents>=0 else "Sold price unavailable"
    if status in ("withdrawn","expired"):return "Last asking price"
    if status in ("listed","pending"):return "Asking price"
    return "Price on record"

def valid_iso_date(value):
    if not isinstance(value, str): return False
    try: return datetime.strptime(value, "%Y-%m-%d").date().isoformat() == value
    except ValueError: return False
def parse_seed():
    from seed import catalogue
    return catalogue()
def create_app(config=None):
    app=Flask(__name__)
    app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY"), APP_PASSWORD=os.environ.get("APP_PASSWORD"),
        DATA_DIR=os.environ.get("DATA_DIR", str(ROOT/"data")), MAX_CONTENT_LENGTH=MAX_FILE,
        EXA_API_KEY=os.environ.get("EXA_API_KEY", ""),
        MEDIA_STORAGE_DIR=os.environ.get("MEDIA_STORAGE_DIR", ""),
        MEDIA_S3_BUCKET=os.environ.get("MEDIA_S3_BUCKET", ""),
        AWS_REGION=os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "")),
        AWS_ENDPOINT_URL_S3=os.environ.get("AWS_ENDPOINT_URL_S3", os.environ.get("AWS_ENDPOINT_URL", "")),
        AWS_S3_ADDRESSING_STYLE=os.environ.get("AWS_S3_ADDRESSING_STYLE", "path"),
        LISTING_DISCOVERY_JOB_TOKEN=os.environ.get("LISTING_DISCOVERY_JOB_TOKEN", ""),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_SECURE=os.environ.get("SESSION_SECURE","1")=="1")
    if config: app.config.update(config)
    if not app.config["SECRET_KEY"] or not app.config["APP_PASSWORD"]: raise RuntimeError("Configure SECRET_KEY and APP_PASSWORD before starting")
    path=Path(app.config["DATA_DIR"]); path.mkdir(parents=True, exist_ok=True)
    dbfile=path/"harmony.sqlite"
    @contextmanager
    def db():
        conn=sqlite3.connect(dbfile,timeout=20)
        conn.row_factory=sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except:
            conn.rollback(); raise
        finally: conn.close()
    lot_address_index={}
    lot_features_by_id={}
    county_parcel_cache={}
    try:
        lot_data=json.loads((ROOT/"static"/"harmony-lots.geojson").read_text(encoding="utf-8"))
        for feature in lot_data.get("features",[]):
            props=feature.get("properties") or {}; feature_id=str(feature.get("id") or "")
            if not feature_id:continue
            lot_features_by_id[feature_id]=feature
            for value in (props.get("address"),props.get("lotaddress")):
                key=normalize_lot_address(value)
                if key and feature_id not in lot_address_index.setdefault(key,[]):lot_address_index[key].append(feature_id)
    except (OSError,ValueError,TypeError):
        lot_address_index={};lot_features_by_id={}
    def county_parcel_location(address_line):
        """Resolve an exact Harmony municipal address to its official County parcel point."""
        key=normalize_lot_address(address_line)
        if not key or app.config.get("TESTING") or os.environ.get("HARMONY_TEST")=="1":return None
        if key in county_parcel_cache:return county_parcel_cache[key]
        escaped=str(address_line or "").strip().upper().replace("'","''")
        if not escaped:return None
        endpoint="https://atlasmap.rockyview.ca/arcgis/rest/services/Land/Parcels/MapServer/0/query"
        where=f"Neighbor = 'HARMONY' AND UPPER(MunicipalAddress) = '{escaped}'"
        params={"where":where,"outFields":"ID,EntityUID,MunicipalAddress,LotBlockPlan,Linc,Neighbor","returnGeometry":"true","outSR":"4326","f":"geojson"}
        try:
            req=urllib.request.Request(endpoint,data=urlencode(params).encode("utf-8"),headers={"User-Agent":"Munzil-Property-Research/1.0"},method="POST")
            with urllib.request.urlopen(req,timeout=4) as response:payload=json.loads(response.read().decode("utf-8"))
            matches=[feature for feature in payload.get("features",[]) if str((feature.get("properties") or {}).get("Neighbor") or "").upper()=="HARMONY" and normalize_lot_address((feature.get("properties") or {}).get("MunicipalAddress"))==key and feature.get("geometry",{}).get("type")=="Polygon"]
            if len(matches)!=1:return None
            feature=matches[0];ring=(feature.get("geometry",{}).get("coordinates") or [[]])[0]
            ring=[point for point in ring if isinstance(point,list) and len(point)>=2 and all(type(v) in (int,float) and math.isfinite(v) for v in point[:2])]
            if len(ring)<4:return None
            def inside(point):
                px,py=point;hit=False
                for i in range(len(ring)):
                    ax,ay=ring[i-1][:2];bx,by=ring[i][:2]
                    if (ay>py)!=(by>py) and px<(bx-ax)*(py-ay)/(by-ay)+ax:hit=not hit
                return hit
            cross_sum=cx=cy=0.0
            for i in range(len(ring)):
                ax,ay=ring[i][:2];bx,by=ring[(i+1)%len(ring)][:2];cross=ax*by-bx*ay;cross_sum+=cross;cx+=(ax+bx)*cross;cy+=(ay+by)*cross
            point=(cx/(3*cross_sum),cy/(3*cross_sum)) if abs(cross_sum)>1e-18 else (sum(p[0] for p in ring[:-1])/max(1,len(ring)-1),sum(p[1] for p in ring[:-1])/max(1,len(ring)-1))
            if not inside(point):
                point=(sum(p[0] for p in ring[:-1])/max(1,len(ring)-1),sum(p[1] for p in ring[:-1])/max(1,len(ring)-1))
            if not inside(point):
                min_x,max_x=min(p[0] for p in ring),max(p[0] for p in ring);min_y,max_y=min(p[1] for p in ring),max(p[1] for p in ring)
                point=next(((min_x+(max_x-min_x)*i/20,min_y+(max_y-min_y)*j/20) for i in range(1,20) for j in range(1,20) if inside((min_x+(max_x-min_x)*i/20,min_y+(max_y-min_y)*j/20))),None)
            if point is None:return None
            properties=feature.get("properties") or {}
            result={"county_parcel_id":str(properties.get("ID") or feature.get("id") or ""),"latitude":float(point[1]),"longitude":float(point[0]),"parcel_description":str(properties.get("LotBlockPlan") or "")}
            if not result["county_parcel_id"]:return None
            county_parcel_cache[key]=result
            return result
        except (OSError,ValueError,TypeError,KeyError,ZeroDivisionError):
            return None
    def save_property_map_location(c,property_id,address_line,parcel_identifier="",listing_url=""):
        previous=c.execute("SELECT state,method FROM home_property_locations WHERE property_id=?",(property_id,)).fetchone()
        if previous and previous["state"]=="confirmed":return
        explicit=str(parcel_identifier or "").strip()
        candidates=[explicit] if explicit in lot_features_by_id else lot_address_index.get(normalize_lot_address(address_line),[])
        method_override=""
        if not candidates:
            urls=[listing_url] if listing_url else [row[0] for row in c.execute("SELECT listing_url FROM listing_campaigns WHERE property_id=? AND listing_url<>''",(property_id,))]
            for source in urls:
                source_address=address_from_housesigma_url(source)
                source_candidates=lot_address_index.get(normalize_lot_address(source_address),[]) if source_address else []
                if source_candidates:
                    candidates=source_candidates;method_override="housesigma_url_address";break
        candidates=list(dict.fromkeys(candidates))
        county_location=None
        if not candidates:
            lookup_address=address_line
            county_location=county_parcel_location(lookup_address)
            if not county_location:
                for source in ([listing_url] if listing_url else [row[0] for row in c.execute("SELECT listing_url FROM listing_campaigns WHERE property_id=? AND listing_url<>''",(property_id,))]):
                    source_address=address_from_housesigma_url(source)
                    if source_address and normalize_lot_address(source_address)!=normalize_lot_address(address_line):
                        county_location=county_parcel_location(source_address)
                        if county_location:break
        if len(candidates)==1:
            feature_id=candidates[0]; state="located"; method="lot_feature_id" if explicit==feature_id else method_override or "exact_address"; precision="parcel"; confidence="high"; source="HouseSigma URL address + Harmony LotWorks public lot map" if method_override else "Harmony LotWorks public lot map"
        elif county_location:
            feature_id=None;state="located";method="county_parcel_address";precision="parcel";confidence="high";source="Rocky View County Parcel GIS"
        elif len(candidates)>1:
            feature_id=None;state="ambiguous";method="address_match";precision="unknown";confidence="ambiguous";source="Harmony LotWorks public lot map"
        else:
            feature_id=None;state="unresolved";method="none";precision="unknown";confidence="none";source=""
        c.execute("""INSERT INTO home_property_locations(property_id,state,method,lot_feature_id,precision,source,confidence,latitude,longitude,county_parcel_id,parcel_description,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(property_id) DO UPDATE SET state=excluded.state,method=excluded.method,lot_feature_id=excluded.lot_feature_id,precision=excluded.precision,source=excluded.source,confidence=excluded.confidence,latitude=excluded.latitude,longitude=excluded.longitude,county_parcel_id=excluded.county_parcel_id,parcel_description=excluded.parcel_description,updated_at=excluded.updated_at""",
        (property_id,state,method,feature_id,precision,source,confidence,county_location["latitude"] if county_location else None,county_location["longitude"] if county_location else None,county_location["county_parcel_id"] if county_location else None,county_location["parcel_description"] if county_location else None,now()))
    def asset_bytes(sha,row):
        if row is not None and row["data"] is not None:return row["data"]
        try:return media_storage.get(sha,app.config)
        except FileNotFoundError:abort(404)
        except Exception as exc:
            response=getattr(exc,"response",{}) or {}
            error=(response.get("Error") or {}).get("Code")
            status=(response.get("ResponseMetadata") or {}).get("HTTPStatusCode")
            if str(error) in ("404","NoSuchKey","NotFound") or status==404:abort(404)
            abort(503)
    def validate(d):
        if not isinstance(d,dict): raise ValueError("Expected a catalogue JSON object")
        for c in ("builders","models","purchase_options","web_inventory_observations"):
            if not isinstance(d.get(c),list): raise ValueError("Missing list: "+c)
        if not d["builders"] or not d["models"]: raise ValueError("Catalogue cannot be empty")
        for c in COLLECTIONS:
            rows=d.get(c,[])
            if not isinstance(rows,list) or len(rows)>100000: raise ValueError("Invalid collection "+c)
            if any(not isinstance(x,dict) for x in rows): raise ValueError("Expected object records in "+c)
            if c in KEYS:
                ids=[x.get(KEYS[c]) for x in rows]
                if any(not isinstance(i,str) or not i or len(i)>500 for i in ids) or len(set(ids))!=len(ids): raise ValueError("Missing or duplicate IDs in "+c)
        bs={x["builder_id"] for x in d["builders"]}
        ms={x["model_id"] for x in d["models"]}
        if any(not isinstance(x.get("builder"),str) or not x["builder"].strip() for x in d["builders"]): raise ValueError("Every builder needs a name")
        if any(not isinstance(x.get("name"),str) or not x["name"].strip() for x in d["models"]): raise ValueError("Every model needs a name")
        for c in ("models","purchase_options","web_inventory_observations"):
            for x in d[c]:
                if x.get("builder_id") not in bs: raise ValueError("Unknown builder in "+c)
                if c!="models" and x.get("model_id") and x["model_id"] not in ms: raise ValueError("Unknown model in "+c)
        return d
    def import_data(conn, d, raw, label, assets=()):
        validate(d)
        sha=hashlib.sha256(raw).hexdigest()
        exists=conn.execute("SELECT 1 FROM catalogues WHERE sha=?",(sha,)).fetchone()
        if not exists:
            conn.execute("INSERT INTO catalogues VALUES(?,?,?,?,?)",(sha,now(),str(d.get("schema_version","unknown")),label,raw))
            for col in COLLECTIONS:
                for i,x in enumerate(d.get(col,[])):
                    rid=x.get(KEYS.get(col,"id")) or str(i)
                    conn.execute("INSERT INTO records VALUES(?,?,?,?)",(sha,col,str(rid),dump(x)))
        for name,data in assets:
            digest=hashlib.sha256(data).hexdigest()
            media_storage.insert(conn,digest,name,data,config=app.config)
            conn.execute("INSERT OR IGNORE INTO catalogue_assets VALUES(?,?,?)",(sha,digest,name))
        conn.execute("INSERT INTO settings VALUES('active',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(sha,))
        return sha
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS catalogues(sha TEXT PRIMARY KEY, imported_at TEXT NOT NULL, version TEXT, label TEXT, raw BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS records(sha TEXT REFERENCES catalogues(sha), collection TEXT, rid TEXT, payload TEXT, PRIMARY KEY(sha,collection,rid));
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS assets(sha TEXT PRIMARY KEY,name TEXT NOT NULL,data BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS catalogue_assets(catalogue_sha TEXT REFERENCES catalogues(sha),asset_sha TEXT REFERENCES assets(sha),name TEXT NOT NULL,PRIMARY KEY(catalogue_sha,asset_sha,name));
        CREATE TABLE IF NOT EXISTS notes(record_id TEXT,reviewer TEXT,favourite INTEGER NOT NULL,notes TEXT NOT NULL,extras REAL,updated_at TEXT NOT NULL,PRIMARY KEY(record_id,reviewer));
        CREATE TABLE IF NOT EXISTS model_preferences(model_id TEXT,reviewer TEXT,favourite INTEGER NOT NULL,priority INTEGER NOT NULL,comment TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(model_id,reviewer));
        CREATE TABLE IF NOT EXISTS comments(
            id TEXT PRIMARY KEY,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            author_id TEXT NOT NULL,
            author_name TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            edited_by_id TEXT,
            edited_by_name TEXT
        );
        CREATE TABLE IF NOT EXISTS contacts(
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            organization TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            preferred INTEGER NOT NULL DEFAULT 0 CHECK(preferred IN (0,1)),
            preferred_method TEXT NOT NULL DEFAULT 'none' CHECK(preferred_method IN ('none','phone','email','url')),
            created_by_name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_by_name TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS contact_links(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            contact_id TEXT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
            category TEXT NOT NULL CHECK(category='URL'),
            label TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS contact_links_contact ON contact_links(contact_id,id);
        CREATE TABLE IF NOT EXISTS contact_merge_history(
            source_contact_id TEXT PRIMARY KEY,
            kept_contact_id TEXT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
            source_snapshot TEXT NOT NULL,
            merged_by_name TEXT NOT NULL,
            merged_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS contact_entities(
            contact_id TEXT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
            entity_type TEXT NOT NULL CHECK(entity_type IN ('builder','model','property')),
            entity_id TEXT NOT NULL,
            PRIMARY KEY(contact_id,entity_type,entity_id)
        );
        CREATE INDEX IF NOT EXISTS contact_entities_target ON contact_entities(entity_type,entity_id,contact_id);
        CREATE TABLE IF NOT EXISTS comment_contacts(
            comment_id TEXT NOT NULL REFERENCES comments(id) ON DELETE CASCADE,
            contact_id TEXT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
            PRIMARY KEY(comment_id,contact_id)
        );
        CREATE INDEX IF NOT EXISTS comment_contacts_contact ON comment_contacts(contact_id,comment_id);
        CREATE INDEX IF NOT EXISTS comments_target ON comments(entity_type,entity_id,created_at,id);
        CREATE TABLE IF NOT EXISTS comment_attachments(
            id INTEGER PRIMARY KEY,
            comment_id TEXT NOT NULL REFERENCES comments(id) ON DELETE CASCADE,
            asset_sha TEXT NOT NULL REFERENCES assets(sha),
            name TEXT NOT NULL,
            mime TEXT NOT NULL,
            size INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS comment_attachments_comment ON comment_attachments(comment_id,id);
        CREATE TABLE IF NOT EXISTS login_guard(id INTEGER PRIMARY KEY CHECK(id=1), failures INTEGER, until_ts REAL);
        CREATE TABLE IF NOT EXISTS research_house_status(
            property_id TEXT PRIMARY KEY,
            status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','in_progress','complete')),
            builder_url TEXT NOT NULL DEFAULT '',
            photo_status TEXT NOT NULL DEFAULT 'pending' CHECK(photo_status IN ('pending','actual','showhome_only','not_available','restricted')),
            checks_json TEXT NOT NULL DEFAULT '{}',
            completion_note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            completed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS research_candidates(
            id TEXT PRIMARY KEY,
            property_id TEXT NOT NULL,
            record_id TEXT NOT NULL,
            candidate_type TEXT NOT NULL CHECK(candidate_type IN ('fact','media')),
            field_key TEXT,
            value_json TEXT,
            check_value_json TEXT,
            evidence_status TEXT,
            source_url TEXT NOT NULL,
            check_url TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            media_url TEXT,
            media_kind TEXT,
            media_title TEXT,
            status TEXT NOT NULL CHECK(status IN ('pending','conflict','accepted','rejected')),
            created_at TEXT NOT NULL,
            reviewed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS research_candidates_house ON research_candidates(property_id,status,created_at);
        CREATE TABLE IF NOT EXISTS user_model_media(id TEXT PRIMARY KEY,model_id TEXT NOT NULL,title TEXT NOT NULL,kind TEXT NOT NULL,url TEXT NOT NULL,source_url TEXT NOT NULL,created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS model_default_photos(model_id TEXT PRIMARY KEY,image_url TEXT NOT NULL,updated_by_name TEXT NOT NULL,updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS app_schema_migrations(version INTEGER PRIMARY KEY,applied_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS home_properties(
            id TEXT PRIMARY KEY,
            address_line TEXT NOT NULL DEFAULT '', unit TEXT NOT NULL DEFAULT '', city TEXT NOT NULL DEFAULT '',
            region TEXT NOT NULL DEFAULT '', postal_code TEXT NOT NULL DEFAULT '', country TEXT NOT NULL DEFAULT 'Canada',
            parcel_identifier TEXT NOT NULL DEFAULT '', address_status TEXT NOT NULL DEFAULT 'unknown' CHECK(address_status IN ('unknown','reported','confirmed')),
            notes TEXT NOT NULL DEFAULT '', is_favorite INTEGER NOT NULL DEFAULT 0 CHECK(is_favorite IN (0,1)),
            default_photo_url TEXT NOT NULL DEFAULT '',
            created_by_name TEXT NOT NULL, created_at TEXT NOT NULL,
            updated_by_name TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS home_property_locations(
            property_id TEXT PRIMARY KEY REFERENCES home_properties(id) ON DELETE CASCADE,
            state TEXT NOT NULL CHECK(state IN ('located','ambiguous','unresolved','confirmed')),
            method TEXT NOT NULL DEFAULT 'none', lot_feature_id TEXT,
            precision TEXT NOT NULL DEFAULT 'unknown', source TEXT NOT NULL DEFAULT '', confidence TEXT NOT NULL DEFAULT 'none',
            latitude REAL, longitude REAL, county_parcel_id TEXT, parcel_description TEXT, confirmed_by TEXT, confirmed_at TEXT, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lot_context_assessments(
            lot_feature_id TEXT PRIMARY KEY,
            assessment_json TEXT NOT NULL,
            updated_by_name TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS home_properties_address ON home_properties(city,region,address_line);
        CREATE TABLE IF NOT EXISTS home_property_photos(
            id TEXT PRIMARY KEY, property_id TEXT NOT NULL REFERENCES home_properties(id) ON DELETE CASCADE,
            image_url TEXT NOT NULL, source_url TEXT NOT NULL DEFAULT '', alt TEXT NOT NULL DEFAULT '', created_by_name TEXT NOT NULL, created_at TEXT NOT NULL,
            UNIQUE(property_id,image_url)
        );
        CREATE INDEX IF NOT EXISTS home_property_photos_property ON home_property_photos(property_id,created_at,id);
        CREATE TABLE IF NOT EXISTS home_property_photo_exclusions(
            property_id TEXT NOT NULL REFERENCES home_properties(id) ON DELETE CASCADE,
            image_url TEXT NOT NULL,
            removed_by_name TEXT NOT NULL,
            removed_at TEXT NOT NULL,
            PRIMARY KEY(property_id,image_url)
        );
        CREATE TABLE IF NOT EXISTS home_property_model_links(
            id TEXT PRIMARY KEY, property_id TEXT NOT NULL REFERENCES home_properties(id) ON DELETE CASCADE,
            model_id TEXT NOT NULL, builder_id TEXT, status TEXT NOT NULL CHECK(status IN ('suggested','confirmed','rejected')),
            confidence REAL CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1), source_url TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '', created_by_name TEXT NOT NULL, created_at TEXT NOT NULL,
            UNIQUE(property_id,model_id,status)
        );
        CREATE TABLE IF NOT EXISTS listing_campaigns(
            id TEXT PRIMARY KEY, property_id TEXT NOT NULL REFERENCES home_properties(id) ON DELETE CASCADE,
            mls_system TEXT NOT NULL DEFAULT '', mls_number TEXT NOT NULL DEFAULT '', mls_number_normalized TEXT NOT NULL DEFAULT '',
            listing_url TEXT NOT NULL DEFAULT '', market_status TEXT NOT NULL DEFAULT 'unknown' CHECK(market_status IN ('unknown','listed','pending','sold','withdrawn','expired')),
            asking_price_cents INTEGER CHECK(asking_price_cents IS NULL OR asking_price_cents>=0), currency TEXT NOT NULL DEFAULT 'CAD' CHECK(currency='CAD'),
            first_seen_at TEXT, last_seen_at TEXT, source_kind TEXT NOT NULL DEFAULT 'manual' CHECK(source_kind IN ('manual','authorized_feed')),
            source_snapshot_json TEXT NOT NULL DEFAULT '{}', created_by_name TEXT NOT NULL, created_at TEXT NOT NULL,
            updated_by_name TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX IF NOT EXISTS listing_campaign_mls_identity ON listing_campaigns(mls_system,mls_number_normalized) WHERE mls_system<>'' AND mls_number_normalized<>'';
        CREATE INDEX IF NOT EXISTS listing_campaign_property ON listing_campaigns(property_id,last_seen_at);
        CREATE TABLE IF NOT EXISTS listing_observations(
            id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL REFERENCES listing_campaigns(id) ON DELETE CASCADE,
            observed_at TEXT NOT NULL, source_url TEXT NOT NULL DEFAULT '', market_status TEXT NOT NULL,
            price_cents INTEGER CHECK(price_cents IS NULL OR price_cents>=0), payload_json TEXT NOT NULL DEFAULT '{}',
            content_hash TEXT NOT NULL, event_kind TEXT NOT NULL DEFAULT 'observation', UNIQUE(campaign_id,content_hash)
        );
        CREATE INDEX IF NOT EXISTS listing_observations_history ON listing_observations(campaign_id,observed_at);
        CREATE TABLE IF NOT EXISTS property_reviews(
            id TEXT PRIMARY KEY, property_id TEXT NOT NULL UNIQUE REFERENCES home_properties(id) ON DELETE CASCADE,
            stage TEXT NOT NULL DEFAULT 'inbox' CHECK(stage IN ('inbox','researching','shortlisted','viewing','due_diligence','offer','purchased','declined','archived')),
            priority INTEGER NOT NULL DEFAULT 0 CHECK(priority BETWEEN 0 AND 5), rationale TEXT NOT NULL DEFAULT '',
            created_by_name TEXT NOT NULL, created_at TEXT NOT NULL, updated_by_name TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS property_review_stage_history(
            id TEXT PRIMARY KEY, review_id TEXT NOT NULL REFERENCES property_reviews(id) ON DELETE CASCADE,
            from_stage TEXT, to_stage TEXT NOT NULL, changed_by_name TEXT NOT NULL, changed_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS property_review_checklist(
            id TEXT PRIMARY KEY, review_id TEXT NOT NULL REFERENCES property_reviews(id) ON DELETE CASCADE,
            checklist_key TEXT NOT NULL, label TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','in_progress','complete','not_applicable')),
            note TEXT NOT NULL DEFAULT '', source_url TEXT NOT NULL DEFAULT '', updated_by_name TEXT NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(review_id,checklist_key)
        );
        CREATE TABLE IF NOT EXISTS property_review_votes(
            review_id TEXT NOT NULL REFERENCES property_reviews(id) ON DELETE CASCADE,
            voter_name TEXT NOT NULL, score INTEGER NOT NULL CHECK(score BETWEEN 1 AND 5),
            criteria_json TEXT NOT NULL DEFAULT '{}', rationale TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
            PRIMARY KEY(review_id,voter_name)
        );
        CREATE TABLE IF NOT EXISTS build_projects(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, model_id TEXT NOT NULL, builder_id TEXT NOT NULL DEFAULT '',
            stage TEXT NOT NULL DEFAULT 'researching' CHECK(stage IN ('researching','quoting','design','contract','construction','possession','complete','paused','declined')),
            target_move_date TEXT, notes TEXT NOT NULL DEFAULT '', created_by_name TEXT NOT NULL, created_at TEXT NOT NULL,
            updated_by_name TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS build_projects_model ON build_projects(model_id,created_at);
        CREATE TABLE IF NOT EXISTS build_project_stage_history(
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES build_projects(id) ON DELETE CASCADE,
            from_stage TEXT, to_stage TEXT NOT NULL, changed_by_name TEXT NOT NULL, changed_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS build_project_configurations(
            project_id TEXT NOT NULL REFERENCES build_projects(id) ON DELETE CASCADE,
            config_id TEXT NOT NULL REFERENCES c_config(id) ON DELETE CASCADE,
            created_by_name TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(project_id,config_id)
        );
        CREATE TABLE IF NOT EXISTS purchase_offers(
            id TEXT PRIMARY KEY, property_id TEXT NOT NULL REFERENCES home_properties(id) ON DELETE CASCADE,
            campaign_id TEXT REFERENCES listing_campaigns(id) ON DELETE SET NULL,
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','submitted','countered','accepted','declined','withdrawn','expired','closed')),
            amount_cents INTEGER CHECK(amount_cents IS NULL OR amount_cents>=0), submitted_at TEXT, response_due_at TEXT,
            conditions_json TEXT NOT NULL DEFAULT '[]', notes TEXT NOT NULL DEFAULT '', created_by_name TEXT NOT NULL, created_at TEXT NOT NULL,
            updated_by_name TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS purchase_offer_history(
            id TEXT PRIMARY KEY, offer_id TEXT NOT NULL REFERENCES purchase_offers(id) ON DELETE CASCADE,
            from_status TEXT, to_status TEXT NOT NULL, changed_by_name TEXT NOT NULL, changed_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS purchase_cost_items(
            id TEXT PRIMARY KEY, property_id TEXT REFERENCES home_properties(id) ON DELETE CASCADE,
            build_project_id TEXT REFERENCES build_projects(id) ON DELETE CASCADE,
            category TEXT NOT NULL, label TEXT NOT NULL, amount_cents INTEGER CHECK(amount_cents IS NULL OR amount_cents>=0),
            basis TEXT NOT NULL CHECK(basis IN ('asking','quoted','sold','estimated','user_entered')),
            status TEXT NOT NULL DEFAULT 'unknown' CHECK(status IN ('known','estimated','unknown','not_applicable')),
            source_url TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', created_by_name TEXT NOT NULL, created_at TEXT NOT NULL,
            CHECK((property_id IS NOT NULL) <> (build_project_id IS NOT NULL))
        );
        CREATE TABLE IF NOT EXISTS listing_watch_rules(
            id TEXT PRIMARY KEY, name TEXT NOT NULL, filters_json TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
            created_by_name TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS listing_events(
            id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL REFERENCES listing_campaigns(id) ON DELETE CASCADE,
            event_key TEXT NOT NULL UNIQUE, event_kind TEXT NOT NULL, occurred_at TEXT NOT NULL, payload_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS listing_notifications(
            id TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES listing_events(id) ON DELETE CASCADE,
            watch_rule_id TEXT REFERENCES listing_watch_rules(id) ON DELETE SET NULL,
            recipient_name TEXT NOT NULL DEFAULT 'shared', created_at TEXT NOT NULL, read_at TEXT, dismissed_at TEXT,
            UNIQUE(event_id,watch_rule_id,recipient_name)
        );
        CREATE TABLE IF NOT EXISTS listing_source_health(
            source_key TEXT PRIMARY KEY, mode TEXT NOT NULL DEFAULT 'manual' CHECK(mode IN ('manual','authorized_feed','disabled')),
            state TEXT NOT NULL DEFAULT 'not_configured' CHECK(state IN ('not_configured','healthy','stale','error','unauthorized')),
            last_attempt_at TEXT, last_success_at TEXT, last_error TEXT NOT NULL DEFAULT '', policy_note TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS listing_discovery_runs(
            run_id TEXT PRIMARY KEY, status TEXT NOT NULL CHECK(status IN ('running','succeeded','failed','blocked')),
            started_at TEXT NOT NULL, completed_at TEXT, result_count INTEGER NOT NULL DEFAULT 0,
            new_count INTEGER NOT NULL DEFAULT 0, source_profile_version TEXT NOT NULL DEFAULT '',
            error_message TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS listing_candidates(
            id TEXT PRIMARY KEY, url_hash TEXT NOT NULL UNIQUE, source_url TEXT NOT NULL,
            source_domain TEXT NOT NULL, first_found_at TEXT NOT NULL, last_found_at TEXT NOT NULL,
            first_run_id TEXT NOT NULL REFERENCES listing_discovery_runs(run_id),
            last_run_id TEXT NOT NULL REFERENCES listing_discovery_runs(run_id),
            review_state TEXT NOT NULL DEFAULT 'unverified' CHECK(review_state IN ('unverified','imported','dismissed','duplicate')),
            property_id TEXT REFERENCES home_properties(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS listing_candidates_queue ON listing_candidates(review_state,first_found_at DESC);
        CREATE TABLE IF NOT EXISTS listing_candidate_notifications(
            id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL UNIQUE REFERENCES listing_candidates(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL, read_at TEXT, dismissed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS app_notification_reads(
            user_name TEXT NOT NULL, source_type TEXT NOT NULL, source_id TEXT NOT NULL,
            read_at TEXT NOT NULL, PRIMARY KEY(user_name,source_type,source_id)
        );
        CREATE TABLE IF NOT EXISTS home_purchase_evidence(
            id TEXT PRIMARY KEY, entity_type TEXT NOT NULL CHECK(entity_type IN ('home_property','listing','property_review','build_project','offer')),
            entity_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', source_url TEXT NOT NULL DEFAULT '', source_label TEXT NOT NULL DEFAULT '',
            evidence_status TEXT NOT NULL DEFAULT 'unknown' CHECK(evidence_status IN ('confirmed','estimated','unknown','conflict')),
            observed_at TEXT, note TEXT NOT NULL DEFAULT '', created_by_name TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS home_purchase_evidence_target ON home_purchase_evidence(entity_type,entity_id,created_at);
        CREATE TABLE IF NOT EXISTS purchase_contact_links(
            contact_id TEXT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
            entity_type TEXT NOT NULL CHECK(entity_type IN ('home_property','listing','build_project','offer')),
            entity_id TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(contact_id,entity_type,entity_id)
        );
        CREATE INDEX IF NOT EXISTS purchase_contact_links_target ON purchase_contact_links(entity_type,entity_id,contact_id);
        INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(1,strftime('%Y-%m-%dT%H:%M:%fZ','now'));
        INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(2,strftime('%Y-%m-%dT%H:%M:%fZ','now'));
        INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(3,strftime('%Y-%m-%dT%H:%M:%fZ','now'));
        INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(4,strftime('%Y-%m-%dT%H:%M:%fZ','now'));
        INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(5,strftime('%Y-%m-%dT%H:%M:%fZ','now'));
        INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(6,strftime('%Y-%m-%dT%H:%M:%fZ','now'));
        INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(7,strftime('%Y-%m-%dT%H:%M:%fZ','now'));
        """)
        location_columns={row["name"] for row in c.execute("PRAGMA table_info(home_property_locations)")}
        if "county_parcel_id" not in location_columns:c.execute("ALTER TABLE home_property_locations ADD COLUMN county_parcel_id TEXT")
        if "parcel_description" not in location_columns:c.execute("ALTER TABLE home_property_locations ADD COLUMN parcel_description TEXT")
        c.execute("""CREATE TRIGGER IF NOT EXISTS protect_listing_photo_assets
            BEFORE DELETE ON assets
            WHEN EXISTS (
                SELECT 1 FROM listing_campaigns lc,
                    json_tree(CASE WHEN json_valid(lc.source_snapshot_json) THEN lc.source_snapshot_json ELSE '{}' END) AS photo_ref
                WHERE photo_ref.key='asset_sha' AND photo_ref.value=OLD.sha
            )
            BEGIN SELECT RAISE(ABORT,'Asset is still referenced by a listing photo'); END""")
        for existing_property in list(c.execute("SELECT id,address_line,parcel_identifier FROM home_properties")):
            location=c.execute("SELECT state FROM home_property_locations WHERE property_id=?",(existing_property["id"],)).fetchone()
            if not location or location["state"] in ("unresolved","ambiguous"):
                save_property_map_location(c,existing_property["id"],existing_property["address_line"],existing_property["parcel_identifier"])
        c.execute("INSERT OR IGNORE INTO comment_contacts(comment_id,contact_id) SELECT comments.id,comments.entity_id FROM comments JOIN contacts ON contacts.id=comments.entity_id WHERE comments.entity_type='contact'")
        contact_entity_schema=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='contact_entities'").fetchone()[0]
        if "'builder'" not in contact_entity_schema:
            c.execute("DROP INDEX IF EXISTS contact_entities_target")
            c.execute("ALTER TABLE contact_entities RENAME TO contact_entities_legacy")
            c.execute("CREATE TABLE contact_entities(contact_id TEXT NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,entity_type TEXT NOT NULL CHECK(entity_type IN ('builder','model','property')),entity_id TEXT NOT NULL,PRIMARY KEY(contact_id,entity_type,entity_id))")
            c.execute("INSERT INTO contact_entities(contact_id,entity_type,entity_id) SELECT contact_id,entity_type,entity_id FROM contact_entities_legacy")
            c.execute("DROP TABLE contact_entities_legacy")
            c.execute("CREATE INDEX contact_entities_target ON contact_entities(entity_type,entity_id,contact_id)")
        contact_columns={row["name"] for row in c.execute("PRAGMA table_info(contacts)")}
        if "preferred" not in contact_columns:
            c.execute("ALTER TABLE contacts ADD COLUMN preferred INTEGER NOT NULL DEFAULT 0 CHECK(preferred IN (0,1))")
        if "preferred_method" not in contact_columns:
            c.execute("ALTER TABLE contacts ADD COLUMN preferred_method TEXT NOT NULL DEFAULT 'none' CHECK(preferred_method IN ('none','phone','email','url'))")
        property_columns={row["name"] for row in c.execute("PRAGMA table_info(home_properties)")}
        if "default_photo_url" not in property_columns:
            c.execute("ALTER TABLE home_properties ADD COLUMN default_photo_url TEXT NOT NULL DEFAULT ''")
        photo_columns={row["name"] for row in c.execute("PRAGMA table_info(home_property_photos)")}
        if "source_url" not in photo_columns:c.execute("ALTER TABLE home_property_photos ADD COLUMN source_url TEXT NOT NULL DEFAULT ''")
        if "is_favorite" not in property_columns:
            c.execute("ALTER TABLE home_properties ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0 CHECK(is_favorite IN (0,1))")
        if "is_showhome" not in property_columns:
            c.execute("ALTER TABLE home_properties ADD COLUMN is_showhome INTEGER NOT NULL DEFAULT 0 CHECK(is_showhome IN (0,1))")
        if not c.execute("SELECT 1 FROM settings WHERE key='active'").fetchone():
            d=parse_seed(); import_data(c,d,dump(d).encode(),"Starter index; import full research ZIP")
        relational.schema(c)
        configurator.schema(c)
        migration_claim=c.execute("INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(8,?)",(now(),))
        if migration_claim.rowcount:
            reconciliation_report=listing_reconciliation.reconcile_campaigns(c,now=now())
            app.logger.warning("Property listing reconciliation v8: %s",json.dumps(reconciliation_report,sort_keys=True))
        # Correct the one verified campaign whose stale manual edit shielded it
        # from v8. Keep the exception bound to both its normalized MLS and address.
        target_mls=normalize_mls("A2318778")
        target_address=normalize_address("108 Cattail Run")
        migration_claim=c.execute("INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(9,?)",(now(),))
        if migration_claim.rowcount:
            matches=[row for row in c.execute("SELECT lc.id,hp.address_line,lc.mls_number_normalized FROM listing_campaigns lc JOIN home_properties hp ON hp.id=lc.property_id WHERE lc.source_kind='authorized_feed'") if normalize_mls(row["mls_number_normalized"])==target_mls and normalize_address(row["address_line"])==target_address]
            target_report={"target_mls":"A2318778","target_address":"108 Cattail Run","exact_match_count":len(matches)}
            if len(matches)==1:
                target_report.update(listing_reconciliation.reconcile_campaigns(c,now=now(),force_campaign_ids={matches[0]["id"]},campaign_ids={matches[0]["id"]}))
            else:
                target_report["skipped_reason"]="Expected one exact authorized-feed MLS and address match"
            app.logger.warning("Property listing reconciliation v9: %s",json.dumps(target_report,sort_keys=True))
        # Re-run the conservative primary-header audit after newer listing
        # captures have been imported. Exact address + MLS matches can refresh
        # current status/price; manual edits and unmatchable records stay intact.
        migration_claim=c.execute("INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(10,?)",(now(),))
        if migration_claim.rowcount:
            reconciliation_report=listing_reconciliation.reconcile_campaigns(c,now=now())
            app.logger.warning("Property listing reconciliation v10 full audit: %s",json.dumps(reconciliation_report,sort_keys=True))
        migration_claim=c.execute("INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(11,?)",(now(),))
        if migration_claim.rowcount:
            audit_report=listing_reconciliation.audit_campaigns(c)
            app.logger.warning("Property listing reconciliation v11 read-only verification: %s",json.dumps(audit_report,sort_keys=True))
        migration_claim=c.execute("INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(12,?)",(now(),))
        if migration_claim.rowcount:
            audit_report=listing_reconciliation.audit_campaigns(c)
            app.logger.warning("Property listing reconciliation v12 exception detail: %s",json.dumps(audit_report,sort_keys=True))
        migration_claim=c.execute("INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(13,?)",(now(),))
        if migration_claim.rowcount:
            audit_report=listing_reconciliation.audit_campaigns(c)
            app.logger.warning("Property listing reconciliation v13 final audit: %s",json.dumps(audit_report,sort_keys=True))
        migration_claim=c.execute("INSERT OR IGNORE INTO app_schema_migrations(version,applied_at) VALUES(14,?)",(now(),))
        if migration_claim.rowcount:
            audit_report=listing_reconciliation.audit_campaigns(c)
            app.logger.warning("Property listing reconciliation v14 final display audit: %s",json.dumps(audit_report,sort_keys=True))
    def active(c):
        return c.execute("SELECT value FROM settings WHERE key='active'").fetchone()[0]
    def records(c,sha,collection):
        return [json.loads(x[0]) for x in c.execute("SELECT payload FROM records WHERE sha=? AND collection=? ORDER BY rowid",(sha,collection))]
    def state(c):
        sha=active(c)
        d={k:records(c,sha,k) for k in COLLECTIONS}
        return sha,research_v5.augment(d)
    def rows(d):
        bs={x["builder_id"]:x for x in d["builders"]}
        ms={x["model_id"]:x for x in d["models"]}
        ws={x["model_id"]:x for x in d["web_model_snapshots"]}
        assets=d["web_asset_manifest"]+d["web_asset_page_index"]
        out=[]
        def common(x,m,kind,id):
            b=bs.get(x.get("builder_id"),{})
            w=ws.get(m.get("model_id"),{})
            model_id=m.get("model_id")
            name=first(x.get("model"),m.get("name"),w.get("published_model_name"),"Unidentified")
            related=[{"title":first(a.get("title"),a.get("kind"),"Asset"),"kind":a.get("kind"),"url":safe_url(a.get("url")),"status":a.get("download_status") or a.get("status")} for a in assets if a.get("model_id")==model_id and model_id and safe_url(a.get("url"))]
            link=safe_url(first(x.get("listing_url"),w.get("model_url"),m.get("model_url"),b.get("community_page"),(b.get("web_roster") or {}).get("community_page")))
            return dict(id=id,category=kind,builder=b.get("builder",x.get("builder_id")),builder_id=x.get("builder_id"),model_id=model_id,model=name,address=x.get("address"),area=num(first(x.get("area_sqft"),x.get("size_sqft"),w.get("area_sqft"),m.get("area_sqft"))),beds=num(first(x.get("bedrooms"),w.get("beds"),m.get("bedrooms"))),baths=num(first(x.get("bathrooms"),w.get("baths"))),garage=first(w.get("garage_type"),m.get("garage_type")),garage_spaces=num(m.get("garage_spaces")),home_type=x.get("home_type"),link=link,assets=related,photo=next((a["url"] for a in related if a["kind"] in ("rendering","showhome_photo","photo")),None),source_ids=list(dict.fromkeys((x.get("source_ids") or [])+(m.get("source_ids") or [])+(w.get("source_ids") or []))),details=x,model_details=m,model_snapshot=w,mls=x.get("mls_number"))
        for x in d["models"]:
            r=common(x,x,"Model",x["model_id"]); r.update(price=None,status="Design; not a purchase offer",possession=None,lot=None,price_basis="Quote required",gst=None); out.append(r)
        for x in d["purchase_options"]:
            r=common(x,ms.get(x.get("model_id"),{}),"Quote",x["option_id"]); r.update(price=num(first(x.get("calculated_start_cad"),x.get("quoted_price_cad"))),status=x.get("price_status"),possession=x.get("estimated_possession"),lot=x.get("lot_type"),price_basis=x.get("price_status"),gst=x.get("gst_included"));out.append(r)
        for x in d["web_inventory_observations"]:
            r=common(x,ms.get(x.get("model_id"),{}),"Listing",x["inventory_id"]);r.update(price=num(x.get("asking_price_cad")),status=x.get("status_raw") or "Published observation",possession=x.get("possession_raw"),lot=x.get("lot_type"),price_basis=x.get("price_type") or "Published observation",gst=x.get("gst_included"));out.append(r)
        by={}
        for r in out:
            if r["category"]=="Listing" and r["address"]:
                by.setdefault((r["builder_id"],r["address"].casefold()),[]).append(r)
        for group in by.values():
            if len(group)>1:
                for r in group: r["conflict"]=True
        for r in out:
            r["raw_id"]=r["id"]
            r["id"]=relational.identity(r["category"],r["raw_id"])
        return out
    def source_url(value):
        u=safe_url(value)
        if not u: raise ValueError("Use a public HTTP or HTTPS source link")
        if len(u)>2000: raise ValueError("Source link is too long")
        host=(urlsplit(u).hostname or "").lower().rstrip(".")
        if not host or host in ("localhost","localhost.localdomain") or host.endswith((".local",".internal")):
            raise ValueError("Use a public source website")
        try:address=ipaddress.ip_address(host)
        except ValueError:address=None
        if address is not None and not address.is_global:raise ValueError("Use a public source website")
        if domain_key(u) in {"google.com","google.ca","bing.com","duckduckgo.com","yahoo.com","brave.com","ecosia.org","yandex.com"}:
            raise ValueError("Use the original source page, not a search-results page")
        return u
    def domain_key(value):
        host=(urlsplit(value).hostname or "").lower().rstrip(".")
        if host.startswith("www."): host=host[4:]
        parts=host.split(".")
        if len(parts)<2:return host
        multi_suffix={"co.uk","org.uk","gov.uk","ac.uk","com.au","net.au","org.au","co.nz","org.nz","com.sg","com.hk","co.jp","com.br","com.mx","co.za"}
        suffix=".".join(parts[-2:])
        return ".".join(parts[-3:]) if suffix in multi_suffix and len(parts)>=3 else suffix
    def sync_research_documents(c,sha,d,base_rows,local):
        normalized=relational.read(c,sha,d,base_rows,local)
        active_models={m.get("model_id") for m in d.get("models",[])}
        existing_model_urls={(x[0],x[1]) for x in c.execute("SELECT scope_id,url FROM r_document WHERE version=? AND scope='model' AND url IS NOT NULL",(sha,))}
        for image in c.execute("SELECT * FROM user_model_media ORDER BY created_at,id").fetchall():
            if image["model_id"] in active_models and (image["model_id"],image["url"]) not in existing_model_urls:
                c.execute("INSERT OR IGNORE INTO r_document(version,id,scope,scope_id,title,kind,url,asset_sha,state) VALUES(?,?,?,?,?,?,?,NULL,?)",(sha,image["id"],"model",image["model_id"],image["title"],image["kind"],image["url"],"model_media_source:"+image["source_url"]))
                existing_model_urls.add((image["model_id"],image["url"]))
        normalized=relational.read(c,sha,d,base_rows,local)
        current_records={r["id"]:r for r in normalized["rows"]}
        active_properties={r[0] for r in c.execute("SELECT id FROM r_property WHERE version=?",(sha,))}
        # Restore public model-image links missing from the active version using
        # the pre-merge production export. Keep current and newer links intact.
        archive_path=ROOT/"model-image-recovery.json"
        if archive_path.is_file():
            try:
                archived=json.loads(archive_path.read_text(encoding="utf-8")).get("images",[])
            except (OSError,ValueError,TypeError):
                archived=[]
            model_ids={m.get("model_id") for m in d.get("models",[])}
            existing={(x[0],x[1]) for x in c.execute("SELECT scope_id,url FROM r_document WHERE version=? AND scope='model' AND url IS NOT NULL",(sha,))}
            for image in archived:
                model_id=image.get("model_id");url=image.get("url");kind=image.get("kind");title=image.get("title")
                if model_id not in model_ids or kind not in ("photo","showhome_photo","rendering","image") or not safe_url(url) or not url.startswith("https://") or (model_id,url) in existing:
                    continue
                source=image.get("source_url")
                if not safe_url(source) or not source.startswith("https://"):source=""
                image_id="restore-20261204-"+str(image.get("id") or hashlib.sha256((model_id+url).encode()).hexdigest()[:24]).replace(":","-")
                state="model_media_recovered:2026-12-04:"+source if source else "Restored from the 2026-12-04 production catalogue export"
                c.execute("INSERT OR IGNORE INTO r_document(version,id,scope,scope_id,title,kind,url,asset_sha,state) VALUES(?,?,?,?,?,?,?,NULL,?)",(sha,image_id,"model",model_id,title or model_id,kind,url,state))
                existing.add((model_id,url))
        for media in [dict(x) for x in c.execute("SELECT * FROM research_candidates WHERE candidate_type='media' AND status='accepted'")]:
            record=current_records.get(media["record_id"])
            if record and record.get("property_id")==media["property_id"]:
                c.execute("INSERT OR IGNORE INTO r_document(version,id,scope,scope_id,title,kind,url,asset_sha,state) VALUES(?,?,?,?,?,?,?,NULL,?)",(sha,"research:"+media["id"],"record",media["record_id"],media["media_title"],media["media_kind"],media["media_url"],"Reviewed external link; source: "+media["source_url"]+"; corroboration: "+media["check_url"]))
        for progress in [dict(x) for x in c.execute("SELECT * FROM research_house_status WHERE builder_url<>''")]:
            if progress["property_id"] not in active_properties:continue
            related=[r for r in current_records.values() if r.get("property_id")==progress["property_id"]]
            target=next((r for r in related if r["category"]=="Listing"),None) or (related[0] if related else None)
            if target:c.execute("INSERT INTO r_document(version,id,scope,scope_id,title,kind,url,asset_sha,state) VALUES(?,?,?,?,?,?,?,NULL,?) ON CONFLICT(version,id) DO UPDATE SET scope_id=excluded.scope_id,url=excluded.url,state=excluded.state",(sha,"research-builder:"+progress["property_id"],"record",target["id"],"Original builder house/model page","builder_page",progress["builder_url"],"Original builder source recorded by house research"))
        normalized=relational.read(c,sha,d,base_rows,local)
        for document in normalized["documents"]:
            document_id=str(document.get("id") or "")
            if not document_id.startswith("research:"):continue
            candidate=c.execute("SELECT source_url,check_url FROM research_candidates WHERE id=?",(document_id[len("research:"):],)).fetchone()
            if candidate:
                document["research_source_url"]=candidate["source_url"]
                document["corroboration_url"]=candidate["check_url"]
        return normalized
    def research_snapshot(c):
        sha,d=state(c)
        local=[dict(a) for a in c.execute("SELECT asset_sha AS sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
        base_rows=rows(d)
        normalized=sync_research_documents(c,sha,d,base_rows,local)
        builders={b["builder_id"]:b["builder"] for b in d["builders"]}
        grouped={}
        for r in normalized["rows"]:
            if r.get("property_id") and r.get("address"):
                grouped.setdefault(r["property_id"],[]).append(r)
        properties=[dict(x) for x in c.execute("SELECT id,builder_id,address,lot_id FROM r_property WHERE version=? ORDER BY address COLLATE NOCASE,id",(sha,))]
        houses=[]
        for prop in properties:
            pid=prop["id"]
            c.execute("INSERT OR IGNORE INTO research_house_status(property_id,updated_at) VALUES(?,?)",(pid,now()))
            progress=dict(c.execute("SELECT * FROM research_house_status WHERE property_id=?",(pid,)).fetchone())
            related=grouped.get(pid,[])
            candidate_rows=[dict(x) for x in c.execute("SELECT * FROM research_candidates WHERE property_id=? ORDER BY created_at DESC,id DESC",(pid,))]
            candidates=[]
            for candidate in candidate_rows:
                for key in ("value_json","check_value_json"):
                    raw=candidate.pop(key)
                    candidate[key[:-5] if key.endswith("_json") else key]=json.loads(raw) if raw else None
                candidates.append(candidate)
            hint=next((safe_url(first(r.get("details",{}).get("builder_url"),r.get("model_details",{}).get("model_url"),r.get("model_snapshot",{}).get("model_url"),r.get("link"))) for r in related if first(r.get("details",{}).get("builder_url"),r.get("model_details",{}).get("model_url"),r.get("model_snapshot",{}).get("model_url"),r.get("link"))),None)
            try:checks=json.loads(progress["checks_json"] or "{}")
            except (TypeError,json.JSONDecodeError):checks={}
            houses.append(dict(property_id=pid,address=prop["address"],builder_id=prop["builder_id"],builder=builders.get(prop["builder_id"],prop["builder_id"]),lot_id=prop.get("lot_id"),status=progress["status"],builder_url=progress["builder_url"],builder_url_hint=hint,photo_status=progress["photo_status"],checks=checks,completion_note=progress["completion_note"],updated_at=progress["updated_at"],completed_at=progress["completed_at"],records=[dict(id=r["id"],category=r["category"],model=r["model"],price=r.get("price"),area=r.get("area"),beds=r.get("beds"),baths=r.get("baths"),link=r.get("link"),field_values=r.get("field_values",{})) for r in related],candidates=candidates))
        totals={"houses":len(houses),"complete":sum(1 for x in houses if x["status"]=="complete"),"in_progress":sum(1 for x in houses if x["status"]=="in_progress"),"queued":sum(1 for x in houses if x["status"]=="queued")}
        return dict(totals=totals,houses=houses,fields=relational.fields(c))
    # Private data routes require the family session. The login shell may load local static assets anonymously.
    @app.before_request
    def authorize():
        if request.endpoint in ("login","health","static"): return
        if request.endpoint == "run_listing_discovery_job":
            expected=str(app.config.get("LISTING_DISCOVERY_JOB_TOKEN") or "")
            supplied=request.headers.get("Authorization","")
            if not expected or not hmac.compare_digest(supplied,"Bearer "+expected):
                return jsonify(error="Unauthorized scheduled job"),401
            return
        if not session.get("auth") or session.get("display_name") not in FAMILY_MEMBERS:
            session.clear()
            if request.path.startswith("/api/"): return jsonify(error="Login required"),401
            return redirect(url_for("login"))
        if request.method in ("POST","PUT","PATCH","DELETE"):
            if not hmac.compare_digest(str(session.get("csrf","")),str(request.headers.get("X-CSRF-Token") or request.form.get("csrf",""))) or not session.get("csrf"): abort(403)
    @app.after_request
    def headers(res):
        res.headers["Cache-Control"]="no-store"
        res.headers["X-Content-Type-Options"]="nosniff"
        res.headers["X-Frame-Options"]="DENY"
        res.headers["Referrer-Policy"]="no-referrer"
        res.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' https: data:; connect-src 'self'; object-src 'none'; frame-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return res
    @app.get("/health")
    def health():
        with db() as c: c.execute("SELECT 1").fetchone()
        return {"status":"ok"}
    @app.route("/login",methods=["GET","POST"])
    def login():
        import time
        error=None
        if request.method=="POST":
            with db() as c:
                g=c.execute("SELECT failures,until_ts FROM login_guard WHERE id=1").fetchone()
                if g and g["until_ts"]>time.time(): error="Too many attempts. Try again in a minute."
                elif hmac.compare_digest(request.form.get("password","").encode(),str(app.config["APP_PASSWORD"]).encode()):
                    display_name=request.form.get("display_name","")
                    if display_name not in FAMILY_MEMBERS:error="Choose your name to continue."
                    else:
                        c.execute("DELETE FROM login_guard")
                        session.clear(); session["auth"]=True; session["display_name"]=display_name; session["csrf"]=secrets.token_urlsafe(32)
                        return redirect(url_for("index"))
                else:
                    n=(g["failures"] if g and not g["until_ts"] else 0)+1
                    c.execute("INSERT OR REPLACE INTO login_guard VALUES(1,?,?)",(n,time.time()+60 if n>=5 else 0))
                    error="Incorrect password."
        return render_template("login.html",error=error), (401 if error else 200)
    @app.post("/logout")
    def logout():
        session.clear();return redirect(url_for("login"))
    def catalogue_page(view="explore", entity_id=None):
        with db() as c:
            property_favorites=c.execute("SELECT COUNT(*) FROM home_properties WHERE is_favorite=1").fetchone()[0]
            model_favorites=c.execute("SELECT COUNT(DISTINCT model_id) FROM model_preferences WHERE favourite=1").fetchone()[0]
        return render_template("index.html",csrf=session["csrf"],initial_view=view,entity_id=entity_id or "",favorites_count=int(property_favorites or 0)+int(model_favorites or 0))
    @app.get("/")
    def index(): return catalogue_page("explore")
    @app.get("/builders")
    def builders_page(): return catalogue_page("builders")
    @app.get("/builders/<builder_id>")
    def builder_page(builder_id):
        with db() as c:
            _,catalogue=state(c)
            if not any(x.get("builder_id")==builder_id for x in catalogue["builders"]):abort(404)
        return catalogue_page("builder-detail",builder_id)
    @app.get("/models")
    def models_page(): return catalogue_page("models")
    @app.get("/build-new")
    def build_new_page(): return catalogue_page("build-new")
    @app.get("/homes-for-sale")
    def homes_for_sale_page(): return catalogue_page("homes-for-sale")
    @app.get("/homes/<property_id>")
    def home_property_detail_page(property_id):
        with db() as c:
            if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():abort(404)
        return catalogue_page("home-property-detail",property_id)
    @app.get("/builds/<project_id>")
    def build_project_page(project_id):
        with db() as c:
            if not c.execute("SELECT 1 FROM build_projects WHERE id=?",(project_id,)).fetchone():abort(404)
        return catalogue_page("build-project-detail",project_id)
    @app.get("/compare")
    def compare_page(): return catalogue_page("compare")
    @app.get("/records")
    def records_page(): return catalogue_page("records")
    @app.get("/favorites")
    def favorites_page(): return catalogue_page("favorites")
    @app.get("/favorites/models")
    def model_favorites_page(): return catalogue_page("model-favorites")
    @app.get("/contacts")
    def contacts_page(): return catalogue_page("contacts")
    @app.get("/models/<model_id>")
    def model_page(model_id):
        with db() as c:
            _,catalogue=state(c)
            if not any(x.get("model_id")==model_id for x in catalogue["models"]):abort(404)
        return catalogue_page("model-detail",model_id)
    @app.get("/properties/<property_id>")
    def property_page(property_id):
        with db() as c:
            sha,catalogue=state(c)
            local=[dict(a) for a in c.execute("SELECT asset_sha AS sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
            if not any(r.get("property_id")==property_id for r in relational.read(c,sha,catalogue,rows(catalogue),local)["rows"]):abort(404)
        return catalogue_page("property-detail",property_id)
    @app.get("/community")
    def community_page(): return catalogue_page("community")
    @app.get("/lots")
    def lots_page(): return catalogue_page("lots")
    @app.get("/research")
    def research_page(): return catalogue_page("research")
    @app.get("/configure")
    def configure():
        return render_template("configure.html",csrf=session["csrf"])
    def normalized_rows(c):
        sha,d=state(c)
        local=[dict(a) for a in c.execute("SELECT asset_sha AS sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
        return sha,relational.read(c,sha,d,rows(d),local)["rows"],{s["source_id"]:s for s in d["sources"]}
    @app.get("/api/configurator-candidates")
    def config_candidates():
        with db() as c:
            sha,rs,sources=normalized_rows(c)
            result=[configurator.candidate(r,sha,sources) for r in rs]
        return jsonify(candidates=sorted(result,key=lambda x:(x["category"]=="Model",x["label"].lower())))
    @app.route("/api/configurations",methods=["GET","POST"])
    def configurations():
        if request.method=="GET":
            with db() as c:return jsonify(configurations=configurator.list_configs(c),items=configurator.item_defs(c))
        x=request.get_json(silent=True)
        if not isinstance(x,dict):return jsonify(error="Invalid configuration"),400
        try:
            with db() as c:
                copy=x.get("copy");duplicate=x.get("duplicate") is True
                if duplicate:
                    if not isinstance(copy,str):raise ValueError("Choose a configuration to duplicate")
                    source=configurator.load(c,copy)
                    snap=source["snapshot"]
                    if x.get("record_id")!=snap["record_id"]:raise ValueError("Duplicate must use same house")
                else:
                    sha,rs,sources=normalized_rows(c)
                    r=next((r for r in rs if r["id"]==x.get("record_id")),None)
                    if not r:raise ValueError("Choose a valid house")
                    snap=configurator.candidate(r,sha,sources)
                project_id=x.get("project_id")
                if project_id:
                    project=c.execute("SELECT model_id FROM build_projects WHERE id=?",(project_id,)).fetchone()
                    if not project:raise ValueError("Build project not found")
                    if snap.get("record_id")!="model:"+project["model_id"]:raise ValueError("This configuration belongs to a different model")
                cfg=configurator.create(c,snap,x.get("name"),x.get("preset","preferred"),copy,duplicate)
                if project_id:c.execute("INSERT OR IGNORE INTO build_project_configurations(project_id,config_id,created_by_name,created_at) VALUES(?,?,?,?)",(project_id,cfg["id"],session.get("display_name"),now()))
            return jsonify(configuration=cfg),201
        except (ValueError,TypeError,KeyError,sqlite3.IntegrityError) as e:return jsonify(error=str(e)[:300]),400
    @app.post("/api/configurations/<id>")
    def update_configuration(id):
        x=request.get_json(silent=True)
        if not isinstance(x,dict):return jsonify(error="Invalid configuration"),400
        try:
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                cfg=configurator.save(c,id,x)
            return jsonify(configuration=cfg)
        except RuntimeError as e:return jsonify(error=str(e)),409
        except (ValueError,TypeError,KeyError,sqlite3.IntegrityError) as e:return jsonify(error=str(e)[:300]),400
    @app.post("/api/configurations/<id>/archive")
    def archive_configuration(id):
        x=request.get_json(silent=True) or {}
        try:
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                old=configurator.load(c,id)
                if old["version"]!=x.get("version"):return jsonify(error="Configuration changed; reload first"),409
                c.execute("UPDATE c_config SET archived=1,version=version+1,updated_at=? WHERE id=?",(now(),id))
                configurator.record_revision(c,configurator.load(c,id))
            return jsonify(ok=True)
        except (ValueError,AttributeError,TypeError):return jsonify(error="Invalid configuration"),400
    @app.post("/api/configuration-items")
    def config_item():
        x=request.get_json(silent=True) or {}
        try:
            with db() as c:
                k=configurator.add_item(c,x.get("label"),x.get("category"))
                return jsonify(key=k,items=configurator.item_defs(c))
        except (ValueError,AttributeError,TypeError) as e:return jsonify(error=str(e)[:300]),400
    @app.get("/export/configurations")
    def export_configurations():
        with db() as c:
            ids=[x[0] for x in c.execute("SELECT id FROM c_config ORDER BY created_at")]
            out=dict(currency="CAD",amount_unit="cents",configurations=[configurator.load(c,id) for id in ids],items=configurator.item_defs(c),history=[dict(x) for x in c.execute("SELECT * FROM c_revision ORDER BY config_id,version")])
        return send_file(io.BytesIO(dump(out).encode()),mimetype="application/json",as_attachment=True,download_name="Harmony-move-in-configurations.json")
    def valid_comment_target(c,sha,d,entity_type,entity_id):
        if not isinstance(entity_id,str) or not entity_id or len(entity_id)>500:return False
        if entity_type in ("home_property","listing","property_review","build_project","offer"):
            table={"home_property":"home_properties","listing":"listing_campaigns","property_review":"property_reviews","build_project":"build_projects","offer":"purchase_offers"}[entity_type]
            return c.execute("SELECT 1 FROM "+table+" WHERE id=?",(entity_id,)).fetchone() is not None
        if entity_type=="model":return any(x.get("model_id")==entity_id for x in d["models"])
        if entity_type=="builder":return any(x.get("builder_id")==entity_id for x in d["builders"])
        if entity_type=="contact":return c.execute("SELECT 1 FROM contacts WHERE id=?",(entity_id,)).fetchone() is not None
        if entity_type in ("record","property"):
            local=[dict(x) for x in c.execute("SELECT asset_sha AS sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
            relational.build(c,sha,d,rows(d),local)
            table="r_record" if entity_type=="record" else "r_property"
            return c.execute("SELECT 1 FROM "+table+" WHERE version=? AND id=?",(sha,entity_id)).fetchone() is not None
        if entity_type=="community":return entity_id==research_v5.COMMUNITY_ID
        return False
    def comment_payload(c,row):
        result=dict(row)
        result["attachments"]=[dict(x,url="/media/"+x["asset_sha"],is_image=x["mime"].startswith("image/")) for x in c.execute("SELECT id,asset_sha,name,mime,size,created_at FROM comment_attachments WHERE comment_id=? ORDER BY id",(row["id"],))]
        result["contacts"]=[dict(x) for x in c.execute("SELECT p.id,p.name,p.organization,p.role,p.phone,p.email FROM comment_contacts cc JOIN contacts p ON p.id=cc.contact_id WHERE cc.comment_id=? ORDER BY p.name COLLATE NOCASE",(row["id"],))]
        return result
    def prune_unreferenced_assets(c):
        c.execute("""DELETE FROM assets WHERE
            NOT EXISTS (SELECT 1 FROM catalogue_assets a WHERE a.asset_sha=assets.sha) AND
            NOT EXISTS (SELECT 1 FROM comment_attachments a WHERE a.asset_sha=assets.sha) AND
            NOT EXISTS (SELECT 1 FROM r_document d WHERE d.asset_sha=assets.sha) AND
            NOT EXISTS (SELECT 1 FROM r_user_document d WHERE d.asset_sha=assets.sha) AND
            NOT EXISTS (SELECT 1 FROM r_media_cache m WHERE m.sha=assets.sha) AND
            NOT EXISTS (
                SELECT 1 FROM listing_campaigns lc,
                    json_tree(CASE WHEN json_valid(lc.source_snapshot_json) THEN lc.source_snapshot_json ELSE '{}' END) AS photo_ref
                WHERE photo_ref.key='asset_sha'
                  AND photo_ref.value=assets.sha
            )""")
    def contact_payload(c,row):
        result=dict(row)
        result["links"]=[dict(x) for x in c.execute("SELECT category,label,url FROM contact_links WHERE contact_id=? ORDER BY id",(row["id"],))]
        result["entities"]=[dict(x) for x in c.execute("SELECT entity_type,entity_id FROM contact_entities WHERE contact_id=? UNION SELECT entity_type,entity_id FROM purchase_contact_links WHERE contact_id=? ORDER BY entity_type,entity_id",(row["id"],row["id"]))]
        result["comment_count"]=c.execute("SELECT COUNT(DISTINCT comments.id) FROM comments LEFT JOIN comment_contacts ON comment_contacts.comment_id=comments.id WHERE comments.entity_type='contact' AND comments.entity_id=? OR comment_contacts.contact_id=?",(row["id"],row["id"])).fetchone()[0]
        result["merged_contacts"]=[dict(json.loads(x["source_snapshot"]),merged_by_name=x["merged_by_name"],merged_at=x["merged_at"]) for x in c.execute("SELECT source_snapshot,merged_by_name,merged_at FROM contact_merge_history WHERE kept_contact_id=? ORDER BY merged_at DESC",(row["id"],))]
        return result
    def contacts_payload(c,entity_type=None,entity_id=None):
        if entity_type and entity_id:
            link_table="purchase_contact_links" if entity_type in ("home_property","listing","build_project","offer") else "contact_entities"
            rows=c.execute("SELECT p.* FROM contacts p JOIN "+link_table+" e ON e.contact_id=p.id WHERE e.entity_type=? AND e.entity_id=? ORDER BY p.name COLLATE NOCASE",(entity_type,entity_id))
        else:
            rows=c.execute("SELECT * FROM contacts ORDER BY name COLLATE NOCASE,id")
        return [contact_payload(c,row) for row in rows]
    def contact_values(data):
        if not isinstance(data,dict):raise ValueError("Enter contact details")
        values={key:data.get(key,"") for key in ("name","organization","role","phone","email","notes")}
        limits={"name":160,"organization":200,"role":160,"phone":80,"email":254,"notes":2000}
        for key,value in values.items():
            if not isinstance(value,str):raise ValueError("Contact fields must be text")
            value=value.strip()
            if len(value)>limits[key]:raise ValueError("The "+key+" field is too long")
            values[key]=value
        if not values["name"]:raise ValueError("Add a contact name")
        if values["email"] and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",values["email"]):raise ValueError("Enter a valid email address")
        preferred=data.get("preferred",False)
        if type(preferred) is not bool:raise ValueError("Preferred must be true or false")
        preferred_method=data.get("preferred_method","none")
        if preferred_method not in ("none","phone","email","url"):raise ValueError("Choose phone, email, URL, or no preferred contact method")
        entities=data.get("entities",[])
        if not isinstance(entities,list) or len(entities)>50:raise ValueError("Choose up to 50 linked models or properties")
        normalized=[];seen=set()
        for entity in entities:
            if not isinstance(entity,dict):raise ValueError("Invalid contact link")
            kind=entity.get("entity_type");eid=entity.get("entity_id")
            if kind not in ("builder","model","property","home_property","listing","build_project","offer") or not isinstance(eid,str) or not eid:raise ValueError("Choose a valid builder, model, property, or purchase record")
            pair=(kind,eid)
            if pair not in seen:normalized.append(pair);seen.add(pair)
        links=data.get("links",[])
        if not isinstance(links,list) or len(links)>30:raise ValueError("Add up to 30 URLs")
        normalized_links=[];seen_urls=set()
        for link in links:
            if not isinstance(link,dict):raise ValueError("Invalid contact URL")
            label=link.get("label","");url=link.get("url","");category=link.get("category","URL")
            if category!="URL" or not isinstance(label,str) or not isinstance(url,str):raise ValueError("Contact links must use the URL category")
            label=label.strip();url=url.strip()
            if not url and not label:continue
            if not url or not safe_url(url):raise ValueError("Enter a valid http or https URL")
            if len(label)>160 or len(url)>2048:raise ValueError("A contact URL label or address is too long")
            if url not in seen_urls:normalized_links.append(("URL",label,url));seen_urls.add(url)
        if preferred_method=="phone" and not values["phone"]:raise ValueError("Add a phone number before preferring phone contact")
        if preferred_method=="email" and not values["email"]:raise ValueError("Add an email address before preferring email contact")
        if preferred_method=="url" and not normalized_links:raise ValueError("Add a URL before preferring URL contact")
        return values,normalized,normalized_links,preferred,preferred_method
    def list_comment_payloads(c,entity_type=None,entity_id=None):
        if entity_type is None:rows=c.execute("SELECT * FROM comments ORDER BY created_at,id")
        else:rows=c.execute("SELECT * FROM comments WHERE entity_type=? AND entity_id=? ORDER BY created_at,id",(entity_type,entity_id))
        return [comment_payload(c,x) for x in rows]
    def property_duplicate_check(c,prop,latest_listing):
        """Find exact MLS, canonical listing-link, and normalized-address matches among saved properties."""
        def canonical_url(value):
            result=listing_discovery.safe_candidate_url(value or "",[])
            return result[0] if result else ""
        def address_identity(row):
            line=normalize_address(row["address_line"] or "")
            city=normalize_address(row["city"] or "")
            region=normalize_address(row["region"] or "")
            unit=normalize_address(row["unit"] or "")
            postal=re.sub(r"\s+","",normalize_address(row["postal_code"] or ""))
            return (line,unit,city,region,postal) if line and city and region else None
        target_mls=(normalize_system(latest_listing.get("mls_system")),normalize_mls(latest_listing.get("mls_number")))
        target_url=canonical_url(latest_listing.get("listing_url"))
        target_address=address_identity(prop)
        has_identity=bool((target_mls[0] and target_mls[1]) or target_url or target_address)
        if not has_identity:return {"status":"incomplete","scope":"saved Munzil homes","matches":[]}
        matches={}
        rows=c.execute("SELECT p.id,p.address_line,p.unit,p.city,p.region,p.postal_code,l.mls_system,l.mls_number,l.listing_url FROM home_properties p LEFT JOIN listing_campaigns l ON l.property_id=p.id WHERE p.id<>? ORDER BY p.updated_at DESC",(prop["id"],))
        for row in rows:
            methods=[]
            system=normalize_system(row["mls_system"] or "");number=normalize_mls(row["mls_number"] or "")
            if target_mls[1] and number and target_mls[1]==number:methods.append("MLS number")
            if target_url and target_url==canonical_url(row["listing_url"]):methods.append("listing link")
            existing_address=address_identity(row)
            if target_address and existing_address:
                street_city_region_match=(target_address[0],target_address[2],target_address[3])==(existing_address[0],existing_address[2],existing_address[3])
                unit_compatible=not(target_address[1] and existing_address[1]) or target_address[1]==existing_address[1]
                postal_compatible=not(target_address[4] and existing_address[4]) or target_address[4]==existing_address[4]
                if street_city_region_match and unit_compatible and postal_compatible:
                    methods.append("address match; unit incomplete" if target_address[1]!=existing_address[1] else "normalized address")
            if methods:
                match=matches.setdefault(row["id"],{"property_id":row["id"],"address_line":row["address_line"],"unit":row["unit"],"city":row["city"],"region":row["region"],"methods":[]})
                match["methods"]=sorted(set(match["methods"]+methods))
        found=list(matches.values())
        return {"status":"possible_match" if found else "no_match","scope":"saved Munzil homes","matches":found}

    def property_photo_candidates(c,property_id,campaign=None,comments=None):
        imported=campaign.get("exa_import") if isinstance(campaign,dict) and isinstance(campaign.get("exa_import"),dict) else {}
        photos=imported.get("photos") if isinstance(imported.get("photos"),list) else []
        candidates=[]
        for photo in photos:
            if not isinstance(photo,dict) or not isinstance(photo.get("url"),str):continue
            url=photo["url"].strip()
            if not url.startswith(("https://","data:image/","/purchase-media/","/media/")):continue
            candidates.append({"url":url,"alt":str(photo.get("alt") or "Listing photo"),"source_url":photo.get("source_url") or (campaign.get("listing_url") if isinstance(campaign,dict) else "") or ""})
        if comments is None:
            attachments=c.execute("SELECT ca.asset_sha,ca.name,c.body FROM comments c JOIN comment_attachments ca ON ca.comment_id=c.id WHERE c.entity_type='home_property' AND c.entity_id=? AND ca.mime LIKE 'image/%' ORDER BY ca.created_at,ca.id",(property_id,))
            for attachment in attachments:
                candidates.append({"url":"/media/"+attachment["asset_sha"],"alt":str(attachment["body"] or attachment["name"] or "Family added property photo"),"source_url":""})
        else:
            for comment in comments:
                for attachment in comment.get("attachments") or []:
                    if attachment.get("is_image") and attachment.get("url"):
                        candidates.append({"url":attachment["url"],"alt":str(comment.get("body") or attachment.get("name") or "Family added property photo"),"source_url":""})
        for photo in c.execute("SELECT id,image_url,source_url,alt,created_by_name,created_at FROM home_property_photos WHERE property_id=? ORDER BY created_at,id",(property_id,)):
            candidates.append({"url":photo["image_url"],"alt":photo["alt"] or "Photo added from a listing page","source_url":photo["source_url"],"photo_id":photo["id"],"added_by":photo["created_by_name"],"added_at":photo["created_at"],"user_added":True})
        excluded={row[0] for row in c.execute("SELECT image_url FROM home_property_photo_exclusions WHERE property_id=?",(property_id,))}
        unique=[];seen=set()
        for photo in candidates:
            if photo["url"] in excluded:continue
            if photo["url"] in seen:continue
            seen.add(photo["url"]);unique.append(photo)
        preferred=str(c.execute("SELECT default_photo_url FROM home_properties WHERE id=?",(property_id,)).fetchone()[0] or "")
        exterior=re.compile(r"\b(exterior|outside|front elevation|facade|façade|front view)\b",re.I)
        unique.sort(key=lambda photo:(0 if preferred and photo["url"]==preferred else 1,0 if exterior.search(photo.get("alt") or "") else 1))
        for photo in unique:photo["is_default"]=bool(preferred and photo["url"]==preferred)
        return unique

    def purchase_property_payload(c,property_id):
        prop=c.execute("SELECT * FROM home_properties WHERE id=?",(property_id,)).fetchone()
        if not prop:return None
        result=dict(prop)
        result["is_showhome"]=bool(result.get("is_showhome"))
        map_location=c.execute("SELECT state,method,lot_feature_id,precision,source,confidence,latitude,longitude,county_parcel_id,parcel_description,confirmed_by,confirmed_at,updated_at FROM home_property_locations WHERE property_id=?",(property_id,)).fetchone()
        result["map_location"]=dict(map_location) if map_location else {"state":"unresolved","method":"none","precision":"unknown","confidence":"none"}
        result["location_state"]=result["map_location"]["state"]
        context_row=(c.execute("SELECT assessment_json,updated_by_name,updated_at FROM lot_context_assessments WHERE lot_feature_id=?",(str(result["map_location"].get("lot_feature_id") or ""),)).fetchone() if result["map_location"].get("lot_feature_id") else None)
        result["lot_context"]={"lot_feature_id":result["map_location"].get("lot_feature_id"),"assessments":json.loads(context_row["assessment_json"]),"updated_by_name":context_row["updated_by_name"],"updated_at":context_row["updated_at"]} if context_row else None
        review=c.execute("SELECT * FROM property_reviews WHERE property_id=?",(property_id,)).fetchone()
        result["review"]=dict(review) if review else None
        result["listings"]=[]
        for campaign in list(c.execute("SELECT * FROM listing_campaigns WHERE property_id=? ORDER BY COALESCE(last_seen_at,created_at) DESC,id",(property_id,))):
            item=dict(campaign)
            try:snapshot=json.loads(item.get("source_snapshot_json") or "{}")
            except (ValueError,TypeError):snapshot={}
            if not isinstance(snapshot,dict):snapshot={}
            item["exa_import"]=snapshot.get("exa_import") if isinstance(snapshot.get("exa_import"),dict) else {}
            item["housesigma_archive"]=snapshot.get("housesigma_archive") if isinstance(snapshot.get("housesigma_archive"),dict) else {}
            item["manual_overrides"]=snapshot.get("manual_overrides") if isinstance(snapshot.get("manual_overrides"),dict) else {}
            item["display_fields"]={**(item["exa_import"].get("fields") or {}),**item["manual_overrides"]}
            item["display_price_cents"]=listing_display_price(item.get("market_status"),item.get("asking_price_cents"),item["display_fields"])
            item["display_price_label"]=listing_display_price_label(item.get("market_status"),item["display_fields"],item.get("asking_price_cents"))
            capture=item["housesigma_archive"].get("capture") or {}
            item["sold_price_per_sqft_cad"]=(capture.get("calculations") or {}).get("sold_price_per_sqft_cad")
            item["asking_price_per_sqft_cad"]=(capture.get("calculations") or {}).get("asking_price_per_sqft_cad")
            item["history_source_url"]=(item["housesigma_archive"].get("provenance") or {}).get("source_url","")
            item["observations"]=[dict(o) for o in c.execute("SELECT observed_at,market_status,price_cents,source_url,event_kind,payload_json FROM listing_observations WHERE campaign_id=? ORDER BY observed_at DESC",(item["id"],))]
            item["status_info"]=listing_status_info(item.get("market_status"),item.get("mls_number"),item["housesigma_archive"],item["observations"])
            result["listings"].append(item)
        result["contacts"]=contacts_payload(c,"home_property",property_id)
        result["comments"]=list_comment_payloads(c,"home_property",property_id)
        result["photos"]=property_photo_candidates(c,property_id,result["listings"][0] if result["listings"] else {},result["comments"])
        result["photo_url"]=result["photos"][0]["url"] if result["photos"] else None
        result["photo_alt"]=result["photos"][0]["alt"] if result["photos"] else None
        result["evidence"]=[dict(x) for x in c.execute("SELECT * FROM home_purchase_evidence WHERE entity_type='home_property' AND entity_id=? ORDER BY created_at DESC,id",(property_id,))]
        result["costs"]=[dict(x) for x in c.execute("SELECT * FROM purchase_cost_items WHERE property_id=? ORDER BY category,label",(property_id,))]
        result["offers"]=[dict(x,history=[dict(h) for h in c.execute("SELECT from_status,to_status,changed_by_name,changed_at,note FROM purchase_offer_history WHERE offer_id=? ORDER BY changed_at",(x["id"],))]) for x in c.execute("SELECT * FROM purchase_offers WHERE property_id=? ORDER BY created_at DESC,id",(property_id,))]
        result["checklist"]=[dict(x) for x in c.execute("SELECT * FROM property_review_checklist WHERE review_id=? ORDER BY id",(review["id"],))] if review else []
        result["votes"]=[dict(x) for x in c.execute("SELECT voter_name,score,criteria_json,rationale,updated_at FROM property_review_votes WHERE review_id=? ORDER BY voter_name COLLATE NOCASE",(review["id"],))] if review else []
        result["vote_average"]=(sum(x["score"] for x in result["votes"])/len(result["votes"])) if result["votes"] else None
        latest_listing=result["listings"][0] if result["listings"] else {}
        display_fields=latest_listing.get("display_fields") or {}
        interior_area=display_fields.get("floor_area_sqft")
        price_for_sqft=latest_listing.get("display_price_cents")
        result["price_per_sqft_cad"]=(round(price_for_sqft/100/interior_area,2)
                                      if price_for_sqft is not None
                                      and isinstance(interior_area,(int,float)) and not isinstance(interior_area,bool)
                                      and interior_area>0 else None)
        result["duplicate_check"]=property_duplicate_check(c,prop,latest_listing)
        core_coverage={"address":bool(result.get("address_line")),"original_listing_link":bool(latest_listing.get("listing_url")),"mls_number":bool(latest_listing.get("mls_number")),"source_reported_market_status":latest_listing.get("market_status") not in (None,"unknown"),"asking_price":latest_listing.get("asking_price_cents") is not None,"property_evidence":bool(result.get("evidence"))}
        result["core_coverage"]={"complete":sum(core_coverage.values()),"total":len(core_coverage),"percent":round(100*sum(core_coverage.values())/len(core_coverage)),"fields":core_coverage,"explanation":"Core record completeness is shown separately. It does not alter the Munzil vote average."}
        result["rank_explanation"]="Munzil priority is the mean of signed-in household ratings, rounded to the nearest whole point. Unknown research details are not treated as a low rating; core record completeness is reported separately."
        result["stage_history"]=[dict(x) for x in c.execute("SELECT from_stage,to_stage,changed_by_name,changed_at,note FROM property_review_stage_history WHERE review_id=? ORDER BY changed_at DESC",(review["id"],))] if review else []
        result["known_subtotal_cents"]=sum(x["amount_cents"] or 0 for x in result["costs"] if x["status"]=="known")
        result["estimated_subtotal_cents"]=sum(x["amount_cents"] or 0 for x in result["costs"] if x["status"]=="estimated")
        result["unresolved_cost_count"]=sum(x["status"]=="unknown" for x in result["costs"])
        result["model_links"]=[dict(x) for x in c.execute("SELECT * FROM home_property_model_links WHERE property_id=? AND status<>'rejected' ORDER BY status,created_at DESC",(property_id,))]
        return result
    def import_listing_with_exa(property_id,actor,extracted=None):
        """Fetch a saved public listing URL via Exa, fill missing canonical fields, and retain structured source details."""
        key=str(app.config.get("EXA_API_KEY") or "").strip()
        if not key:raise exa_listing_import.ExaImportError("Exa is not configured on the app server")
        with db() as c:
            campaign=c.execute("SELECT * FROM listing_campaigns WHERE property_id=? AND listing_url<>'' ORDER BY COALESCE(last_seen_at,created_at) DESC,id DESC LIMIT 1",(property_id,)).fetchone()
            if not campaign:raise exa_listing_import.ExaImportError("Add a public listing URL before retrieving details")
            campaign_id=campaign["id"];listing_url=campaign["listing_url"]
        extracted=extracted or exa_listing_import.fetch_listing(key,listing_url)
        stamp=extracted["retrieved_at"]
        fields=extracted.get("fields",{})
        conflicts=[]
        with db() as c:
            prop=c.execute("SELECT * FROM home_properties WHERE id=?",(property_id,)).fetchone()
            campaign=c.execute("SELECT * FROM listing_campaigns WHERE id=? AND property_id=?",(campaign_id,property_id)).fetchone()
            if not prop or not campaign:raise exa_listing_import.ExaImportError("The saved listing changed before Exa results could be applied")
            property_updates={}
            for key_name in ("address_line","unit","city","region","postal_code","country","parcel_identifier"):
                incoming=fields.get(key_name)
                if not isinstance(incoming,str) or not incoming.strip():continue
                existing=str(prop[key_name] or "").strip()
                if not existing:
                    property_updates[key_name]=incoming.strip()
                elif existing.casefold()!=incoming.strip().casefold():
                    conflicts.append({"field":key_name,"saved":existing,"listing_page":incoming.strip()})
            if property_updates.get("address_line") and prop["address_status"]=="unknown":property_updates["address_status"]="reported"
            if property_updates:
                assignments=", ".join(f"{name}=?" for name in property_updates)
                c.execute(f"UPDATE home_properties SET {assignments},updated_by_name=?,updated_at=? WHERE id=?",(*property_updates.values(),actor,stamp,property_id))
                save_property_map_location(c,property_id,property_updates.get("address_line",prop["address_line"]),property_updates.get("parcel_identifier",prop["parcel_identifier"]))

            mls_system=str(campaign["mls_system"] or "").strip()
            mls_number=str(campaign["mls_number"] or "").strip()
            extracted_system=fields.get("mls_system")
            extracted_number=fields.get("mls_number")
            if extracted_number and not extracted_system:extracted_system="MLS"
            if extracted_system and extracted_number:
                try:
                    normalized_system=normalize_system(extracted_system)
                    normalized_number=normalize_mls(extracted_number)
                except ValueError:
                    normalized_system=normalized_number=""
                if normalized_system and normalized_number:
                    duplicate=c.execute("SELECT id FROM listing_campaigns WHERE mls_system=? AND mls_number_normalized=? AND id<>? LIMIT 1",(normalized_system,normalized_number,campaign_id)).fetchone()
                    if duplicate:
                        conflicts.append({"field":"mls_number","saved":"Not assigned","listing_page":f"{normalized_system} {extracted_number}","reason":"That MLS identity is already attached to another listing"})
                    elif not mls_system and not mls_number:
                        mls_system,mls_number=normalized_system,str(extracted_number).strip()
                    elif mls_system.casefold()!=normalized_system.casefold() or normalize_mls(mls_number)!=normalized_number:
                        conflicts.append({"field":"mls_number","saved":f"{mls_system} {mls_number}".strip(),"listing_page":f"{normalized_system} {extracted_number}"})
            price_cents=campaign["asking_price_cents"]
            extracted_price=fields.get("asking_price")
            currency=str(fields.get("currency") or "").upper()
            if price_cents is None and extracted_price is not None and currency=="CAD":
                try:price_cents=configurator.amount(extracted_price)
                except ValueError:price_cents=None
            elif price_cents is not None and extracted_price is not None and currency=="CAD":
                try:extracted_cents=configurator.amount(extracted_price)
                except ValueError:extracted_cents=None
                if extracted_cents is not None and extracted_cents!=price_cents:
                    conflicts.append({"field":"asking_price","saved":price_cents/100,"listing_page":extracted_price,"currency":"CAD"})
            market_status=campaign["market_status"]
            extracted_status=fields.get("market_status")
            if market_status=="unknown" and extracted_status in ("listed","pending","sold","withdrawn","expired"):
                market_status=extracted_status
            elif extracted_status and market_status not in ("unknown",extracted_status):
                conflicts.append({"field":"market_status","saved":market_status,"listing_page":extracted_status})

            try:snapshot=json.loads(campaign["source_snapshot_json"] or "{}")
            except (ValueError,TypeError):snapshot={}
            if not isinstance(snapshot,dict):snapshot={}
            extracted["fields"]=fields
            extracted["conflicts"]=conflicts
            snapshot["exa_import"]=extracted
            digest=hashlib.sha256(dump(snapshot).encode()).hexdigest()
            c.execute("UPDATE listing_campaigns SET mls_system=?,mls_number=?,mls_number_normalized=?,asking_price_cents=?,market_status=?,source_snapshot_json=?,updated_by_name=?,updated_at=? WHERE id=?",(mls_system,mls_number,normalize_mls(mls_number) if mls_number else "",price_cents,market_status,dump(snapshot),actor,stamp,campaign_id))
            c.execute("INSERT OR IGNORE INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash,event_kind) VALUES(?,?,?,?,?,?,?,?, 'exa_import')",(secrets.token_urlsafe(15),campaign_id,stamp,listing_url,market_status,price_cents,dump({"source":"Exa Contents","fields":fields,"conflicts":conflicts}),digest))
            result=purchase_property_payload(c,property_id)
        return {"property":result,"exa_import":{"status":"complete","source":"Exa Contents","retrieved_at":stamp,"filled_fields":list(property_updates)+(["mls_number"] if mls_system and mls_number and not campaign["mls_number"] else [])+(["asking_price"] if campaign["asking_price_cents"] is None and price_cents is not None else [])+(["market_status"] if campaign["market_status"]=="unknown" and market_status!="unknown" else []),"photos_count":len(extracted.get("photos",[])),"conflicts":conflicts}}
    def maybe_import_listing_with_exa(property_id,actor):
        if not str(app.config.get("EXA_API_KEY") or "").strip():return {"status":"not_configured","message":"Exa is not configured on the app server"}
        try:return import_listing_with_exa(property_id,actor)["exa_import"]
        except exa_listing_import.ExaImportError as exc:return {"status":"failed","message":str(exc)}
    @app.post("/api/home-purchase-evidence")
    def add_home_purchase_evidence():
        x=request.get_json(silent=True) or {};kind=x.get("entity_type");entity_id=x.get("entity_id");title=x.get("title","");url=x.get("source_url","");label=x.get("source_label","");status=x.get("evidence_status","unknown");observed=x.get("observed_at");note=x.get("note","")
        if kind not in ("home_property","listing","property_review","build_project","offer") or not isinstance(entity_id,str) or not entity_id:return jsonify(error="Choose a valid evidence record"),400
        if not isinstance(title,str) or not title.strip() or len(title)>160 or not isinstance(label,str) or len(label)>160 or not isinstance(note,str) or len(note)>3000:return jsonify(error="Enter a title, short source label, and note"),400
        if status not in ("confirmed","estimated","unknown","conflict"):return jsonify(error="Choose a valid evidence status"),400
        if observed is not None and observed and (not isinstance(observed,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",observed)):return jsonify(error="Enter the source observation date as YYYY-MM-DD"),400
        if url:
            try:url=source_url(url)
            except ValueError as exc:return jsonify(error=str(exc)),400
        table={"home_property":"home_properties","listing":"listing_campaigns","property_review":"property_reviews","build_project":"build_projects","offer":"purchase_offers"}[kind]
        with db() as c:
            if not c.execute(f"SELECT 1 FROM {table} WHERE id=?",(entity_id,)).fetchone():return jsonify(error="Evidence target not found"),404
            evidence_id=secrets.token_urlsafe(15);stamp=now()
            c.execute("INSERT INTO home_purchase_evidence(id,entity_type,entity_id,title,source_url,source_label,evidence_status,observed_at,note,created_by_name,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(evidence_id,kind,entity_id,title.strip(),url,label.strip(),status,observed or None,note.strip(),session.get("display_name"),stamp))
            result=dict(c.execute("SELECT * FROM home_purchase_evidence WHERE id=?",(evidence_id,)).fetchone())
        return jsonify(evidence=result),201
    def notify_manual_listing_event(c,campaign_id,event_id):
        campaign=c.execute("SELECT p.city,p.address_line,p.unit,l.mls_number,l.asking_price_cents FROM listing_campaigns l JOIN home_properties p ON p.id=l.property_id WHERE l.id=?",(campaign_id,)).fetchone()
        if not campaign:return
        haystack=" ".join(str(campaign[k] or "") for k in ("city","address_line","unit","mls_number")).casefold()
        for rule in list(c.execute("SELECT * FROM listing_watch_rules WHERE active=1")):
            try:filters=json.loads(rule["filters_json"])
            except (ValueError,TypeError):continue
            city=str(filters.get("city","")).strip().casefold();keyword=str(filters.get("keyword","")).strip().casefold()
            if city and city not in str(campaign["city"] or "").casefold():continue
            if keyword and keyword not in haystack:continue
            c.execute("INSERT OR IGNORE INTO listing_notifications(id,event_id,watch_rule_id,recipient_name,created_at) VALUES(?,?,?,?,?)",(secrets.token_urlsafe(15),event_id,rule["id"],"shared",now()))
    def discovery_status(c):
        key,domains,authorization_ref=listing_discovery.config_from_env(app.config)
        configured=listing_discovery.enabled(key,domains,authorization_ref)
        row=c.execute("SELECT * FROM listing_source_health WHERE source_key='exa_listing_discovery'").fetchone()
        last=dict(row) if row else {}
        if configured:
            mode="exa_web_search_and_page_import"
            reason="Exa searches the public web for Harmony listings and extracts details when you add a link to your research."
        else:
            mode="manual_link_only"
            reason="Automated listing search and page extraction are off until the app's Exa API key is configured."
        return {"configured":configured,"mode":mode,"reason":reason,
                "last_attempt_at":last.get("last_attempt_at"),"last_success_at":last.get("last_success_at"),
                "last_error":last.get("last_error","")}
    def run_listing_discovery(actor="scheduled"):
        key,domains,authorization_ref=listing_discovery.config_from_env(app.config)
        configured=listing_discovery.enabled(key,domains,authorization_ref)
        started=now();run_id=secrets.token_urlsafe(18)
        profile_version=hashlib.sha256(dump({"operation":"exa_web_search","query":listing_discovery.HARMONY_QUERY,"domains":domains}).encode()).hexdigest() if configured else ""
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            busy=c.execute("SELECT run_id,started_at FROM listing_discovery_runs WHERE status='running' ORDER BY started_at DESC LIMIT 1").fetchone()
            if busy:
                try:age=(datetime.now(timezone.utc)-datetime.fromisoformat(busy["started_at"].replace("Z","+00:00"))).total_seconds()
                except (ValueError,TypeError):age=0
                if age<1800:return {"busy":True,"run_id":busy["run_id"],"status":"running"},409
                c.execute("UPDATE listing_discovery_runs SET status='failed',completed_at=?,error_message='Previous run timed out' WHERE run_id=?",(started,busy["run_id"]))
            if not configured:
                reason="Automated discovery is not configured because the Exa API key is missing"
                c.execute("INSERT INTO listing_discovery_runs(run_id,status,started_at,completed_at,error_message) VALUES(?,'blocked',?,?,?)",(run_id,started,started,reason))
                c.execute("INSERT INTO listing_source_health(source_key,mode,state,last_attempt_at,last_error,policy_note) VALUES('exa_listing_discovery','disabled','not_configured',?,?,?) ON CONFLICT(source_key) DO UPDATE SET mode='disabled',state='not_configured',last_attempt_at=excluded.last_attempt_at,last_error=excluded.last_error,policy_note=excluded.policy_note",(started,reason,"Configure the app-side Exa API key to enable public-web search and page imports"))
                return {"run_id":run_id,"status":"blocked","mode":"manual_link_only","message":reason},409
            c.execute("INSERT INTO listing_discovery_runs(run_id,status,started_at,source_profile_version) VALUES(?,'running',?,?)",(run_id,started,profile_version))
            c.execute("INSERT INTO listing_source_health(source_key,mode,state,last_attempt_at,last_error,policy_note) VALUES('exa_listing_discovery','manual','stale',?,'','Exa public-web Harmony search; details are retrieved with Exa Contents when a link is added') ON CONFLICT(source_key) DO UPDATE SET mode='manual',state='stale',last_attempt_at=excluded.last_attempt_at,last_error=''",(started,))
        try:
            found=listing_discovery.search(key,domains)
        except listing_discovery.DiscoveryError as exc:
            finished=now();message=str(exc)
            health_state="unauthorized" if "authorization failed" in message.lower() else "error"
            with db() as c:
                c.execute("UPDATE listing_discovery_runs SET status='failed',completed_at=?,error_message=? WHERE run_id=?",(finished,message,run_id))
                c.execute("UPDATE listing_source_health SET state=?,last_error=? WHERE source_key='exa_listing_discovery'",(health_state,message))
            return {"run_id":run_id,"status":"failed","message":message},502
        finished=now();new_count=0;duplicate_count=0
        try:
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                for item in found:
                    normalized_candidate=listing_discovery.safe_candidate_url(item["url"],[])
                    candidate_url=normalized_candidate[0] if normalized_candidate else item["url"]
                    existing_urls=c.execute("SELECT listing_url FROM listing_campaigns WHERE listing_url<>''")
                    if any((listing_discovery.safe_candidate_url(row["listing_url"],[]) or (row["listing_url"],))[0]==candidate_url for row in existing_urls):
                        duplicate_count+=1;continue
                    existing=c.execute("SELECT id,review_state FROM listing_candidates WHERE url_hash=?",(item["url_hash"],)).fetchone()
                    if existing:
                        c.execute("UPDATE listing_candidates SET last_found_at=?,last_run_id=?,updated_at=? WHERE id=?",(finished,run_id,finished,existing["id"]))
                        continue
                    candidate_id=secrets.token_urlsafe(16)
                    c.execute("INSERT INTO listing_candidates(id,url_hash,source_url,source_domain,first_found_at,last_found_at,first_run_id,last_run_id,review_state,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?, 'unverified',?,?)",(candidate_id,item["url_hash"],item["url"],item["domain"],finished,finished,run_id,run_id,finished,finished))
                    c.execute("INSERT INTO listing_candidate_notifications(id,candidate_id,created_at) VALUES(?,?,?)",(secrets.token_urlsafe(16),candidate_id,finished));new_count+=1
                c.execute("UPDATE listing_discovery_runs SET status='succeeded',completed_at=?,result_count=?,new_count=? WHERE run_id=?",(finished,len(found),new_count,run_id))
                c.execute("UPDATE listing_source_health SET state='healthy',last_success_at=?,last_error='' WHERE source_key='exa_listing_discovery'",(finished,))
        except sqlite3.IntegrityError:
            finished=now()
            with db() as c:
                c.execute("UPDATE listing_discovery_runs SET status='failed',completed_at=?,error_message='Result could not be safely saved' WHERE run_id=?",(finished,run_id))
                c.execute("UPDATE listing_source_health SET state='error',last_error='Result could not be safely saved' WHERE source_key='exa_listing_discovery'")
            return {"run_id":run_id,"status":"failed","message":"Search results could not be safely saved."},500
        return {"run_id":run_id,"status":"succeeded","found_count":len(found),"new_count":new_count,"duplicate_count":duplicate_count,"mode":"exa_web_search"},200
    @app.get("/api/listing-discovery/status")
    def listing_discovery_status_api():
        with db() as c:return jsonify(discovery_status(c))
    @app.post("/api/listing-discovery/run")
    def listing_discovery_run_api():
        result,status=run_listing_discovery(session.get("display_name","Munzil"))
        return jsonify(result),status
    @app.post("/internal/listing-discovery/run")
    def run_listing_discovery_job():
        result,status=run_listing_discovery("scheduled")
        return jsonify(result),status
    @app.get("/api/listing-candidates")
    def list_listing_candidates_api():
        with db() as c:
            rows=c.execute("SELECT x.id,x.source_url,x.source_domain,x.first_found_at,x.last_found_at,x.review_state,x.property_id,n.id AS notification_id,n.created_at AS notified_at,n.read_at,n.dismissed_at FROM listing_candidates x LEFT JOIN listing_candidate_notifications n ON n.candidate_id=x.id WHERE x.review_state='unverified' AND COALESCE(n.dismissed_at,'')='' ORDER BY x.first_found_at DESC LIMIT 50")
            total=c.execute("SELECT COUNT(DISTINCT x.id) FROM listing_candidates x LEFT JOIN listing_candidate_notifications n ON n.candidate_id=x.id WHERE x.review_state='unverified' AND COALESCE(n.dismissed_at,'')=''").fetchone()[0]
            last=c.execute("SELECT run_id,status,started_at,completed_at,result_count,new_count,error_message FROM listing_discovery_runs ORDER BY started_at DESC LIMIT 1").fetchone()
            return jsonify(candidates=[dict(r) for r in rows],total_count=total,last_run=dict(last) if last else None)
    @app.put("/api/listing-candidates/<candidate_id>")
    def update_listing_candidate_api(candidate_id):
        action=(request.get_json(silent=True) or {}).get("action")
        if action not in ("read","dismiss"):return jsonify(error="Choose read or dismiss"),400
        stamp=now();column="read_at" if action=="read" else "dismissed_at"
        with db() as c:
            row=c.execute("SELECT id FROM listing_candidates WHERE id=? AND review_state='unverified'",(candidate_id,)).fetchone()
            if not row:return jsonify(error="Candidate not found"),404
            c.execute(f"UPDATE listing_candidate_notifications SET {column}=COALESCE({column},?) WHERE candidate_id=?",(stamp,candidate_id))
            if action=="dismiss":c.execute("UPDATE listing_candidates SET review_state='dismissed',updated_at=? WHERE id=?",(stamp,candidate_id))
        return jsonify(ok=True)
    @app.post("/api/listing-candidates/<candidate_id>/import")
    def import_listing_candidate_api(candidate_id):
        stamp=now();actor=session.get("display_name")
        try:
            with db() as c:
                candidate=c.execute("SELECT * FROM listing_candidates WHERE id=?",(candidate_id,)).fetchone()
                if not candidate:return jsonify(error="Candidate not found"),404
                if candidate["review_state"]=="imported" and candidate["property_id"]:
                    return jsonify(property=purchase_property_payload(c,candidate["property_id"]),already_imported=True),200
                if candidate["review_state"]!="unverified":return jsonify(error="This candidate has already been reviewed"),409
                source_url_value=candidate["source_url"]
            # Do not approve or create a property until Exa has retrieved the page.
            extracted=exa_listing_import.fetch_listing(str(app.config.get("EXA_API_KEY") or "").strip(),source_url_value)
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                candidate=c.execute("SELECT * FROM listing_candidates WHERE id=?",(candidate_id,)).fetchone()
                if not candidate:return jsonify(error="Candidate not found"),404
                if candidate["review_state"]=="imported" and candidate["property_id"]:
                    return jsonify(property=purchase_property_payload(c,candidate["property_id"]),already_imported=True),200
                if candidate["review_state"]!="unverified":return jsonify(error="This candidate has already been reviewed"),409
                fields=extracted.get("fields",{});conflicts=[]
                address={key:fields.get(key) for key in ("address_line","unit","city","region","postal_code","country","parcel_identifier")}
                address={key:(value.strip() if isinstance(value,str) else "") for key,value in address.items()}
                address["country"]=address["country"] or "Canada"
                mls_system=str(fields.get("mls_system") or "").strip();mls_number=str(fields.get("mls_number") or "").strip()
                if mls_number and not mls_system:mls_system="MLS"
                if mls_system and mls_number:
                    try:mls_system=normalize_system(mls_system);mls_norm=normalize_mls(mls_number)
                    except ValueError:mls_system=mls_number=mls_norm=""
                else:mls_system=mls_number=mls_norm=""
                currency=str(fields.get("currency") or "").upper()
                try:price=configurator.amount(fields.get("asking_price")) if currency=="CAD" else None
                except ValueError:price=None
                market_status=fields.get("market_status") if fields.get("market_status") in ("listed","pending","sold","withdrawn","expired") else "unknown"
                candidate_property={"id":"__candidate__",**address}
                duplicate_check=property_duplicate_check(c,candidate_property,{"mls_system":mls_system,"mls_number":mls_number,"listing_url":candidate["source_url"]})
                options=request.get_json(silent=True) or {}
                if not isinstance(options,dict):return jsonify(error="Invalid duplicate review choice"),400
                attach_id=options.get("attach_to_property_id")
                if attach_id is not None and (not isinstance(attach_id,str) or not any(match["property_id"]==attach_id for match in duplicate_check["matches"])):
                    return jsonify(error="Choose one of the properties shown in the duplicate review.",duplicate_check=duplicate_check),409
                methods={method for match in duplicate_check["matches"] for method in match["methods"]}
                if attach_id is None and duplicate_check["status"]=="possible_match" and options.get("allow_possible_duplicate") and methods.intersection({"MLS number","listing link"}):
                    return jsonify(error="An exact MLS or listing-link match cannot be added as a second record. Attach it to the saved property.",duplicate_check=duplicate_check),409
                if attach_id is None and duplicate_check["status"]=="possible_match" and not bool(options.get("allow_possible_duplicate")):
                    return jsonify(error="This listing may already be saved. Attach it to a matching property or confirm it is a separate home.",duplicate_check=duplicate_check),409
                if attach_id is not None:
                    if mls_norm:
                        identity=c.execute("SELECT id,property_id FROM listing_campaigns WHERE mls_system=? AND mls_number_normalized=? LIMIT 1",(mls_system,mls_norm)).fetchone()
                        if identity and identity["property_id"]!=attach_id:
                            return jsonify(error="This MLS number belongs to a different saved property. Attach it to the MLS match instead.",duplicate_check=duplicate_check),409
                    canonical=listing_discovery.safe_candidate_url(candidate["source_url"],[])
                    candidate_url=canonical[0] if canonical else candidate["source_url"]
                    for linked in c.execute("SELECT id,property_id,listing_url FROM listing_campaigns WHERE listing_url<>''"):
                        current=listing_discovery.safe_candidate_url(linked["listing_url"],[])
                        if current and current[0]==candidate_url and linked["property_id"]!=attach_id:
                            return jsonify(error="This listing link is attached to a different saved property. Attach it to that property instead.",duplicate_check=duplicate_check),409
                elif duplicate_check["status"]=="no_match" and options.get("allow_possible_duplicate"):
                    return jsonify(error="The candidate no longer matches a saved property. Retry the normal add action.",duplicate_check=duplicate_check),409
                extracted["conflicts"]=conflicts
                imported_snapshot={**extracted,"fields":fields,"conflicts":conflicts}
                note="Listing details retrieved by Exa from the original page. Address and listing facts are source-reported and still need verification."
                property_id=attach_id or secrets.token_urlsafe(15)
                if not attach_id:
                    review_id=secrets.token_urlsafe(15)
                    c.execute("INSERT INTO home_properties(id,address_line,unit,city,region,postal_code,country,parcel_identifier,address_status,notes,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(property_id,address["address_line"],address["unit"],address["city"],address["region"],address["postal_code"],address["country"],address["parcel_identifier"],"reported" if address["address_line"] else "unknown",note,actor,stamp,actor,stamp))
                    save_property_map_location(c,property_id,address["address_line"],address["parcel_identifier"],candidate["source_url"])
                    c.execute("INSERT INTO property_reviews(id,property_id,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?)",(review_id,property_id,actor,stamp,actor,stamp))
                    for key,label in (("title","Title / ownership"),("inspection","Home inspection"),("financing","Financing"),("insurance","Insurance"),("utilities","Utilities and operating costs"),("documents","Property documents")):
                        c.execute("INSERT INTO property_review_checklist(id,review_id,checklist_key,label,updated_by_name,updated_at) VALUES(?,?,?,?,?,?)",(secrets.token_urlsafe(12),review_id,key,label,actor,stamp))
                existing_campaign=None
                if attach_id and mls_norm:
                    existing_campaign=c.execute("SELECT * FROM listing_campaigns WHERE property_id=? AND mls_system=? AND mls_number_normalized=? LIMIT 1",(attach_id,mls_system,mls_norm)).fetchone()
                if attach_id and not existing_campaign:
                    canonical=listing_discovery.safe_candidate_url(candidate["source_url"],[])
                    candidate_url=canonical[0] if canonical else candidate["source_url"]
                    for linked in c.execute("SELECT * FROM listing_campaigns WHERE property_id=? AND listing_url<>''",(attach_id,)):
                        current=listing_discovery.safe_candidate_url(linked["listing_url"],[])
                        if current and current[0]==candidate_url:
                            existing_campaign=linked;break
                if existing_campaign:
                    campaign_id=existing_campaign["id"]
                    try:snapshot=json.loads(existing_campaign["source_snapshot_json"] or "{}")
                    except (ValueError,TypeError):snapshot={}
                    if not isinstance(snapshot,dict):snapshot={}
                    previous_exa=snapshot.get("exa_import")
                    if isinstance(previous_exa,dict):
                        prior=snapshot.get("exa_import_history") if isinstance(snapshot.get("exa_import_history"),list) else []
                        prior.append(previous_exa);snapshot["exa_import_history"]=prior[-20:]
                    snapshot.update({"source_url":candidate["source_url"],"details_verified":False,"exa_import":imported_snapshot})
                    sources=snapshot.get("candidate_sources") if isinstance(snapshot.get("candidate_sources"),list) else []
                    sources.append({"source_url":candidate["source_url"],"observed_at":stamp});snapshot["candidate_sources"]=sources[-50:]
                    next_status=market_status if market_status!="unknown" else existing_campaign["market_status"]
                    next_price=price if price is not None else existing_campaign["asking_price_cents"]
                    next_url=candidate["source_url"] or existing_campaign["listing_url"]
                    c.execute("UPDATE listing_campaigns SET listing_url=?,market_status=?,asking_price_cents=?,last_seen_at=?,source_snapshot_json=?,updated_by_name=?,updated_at=? WHERE id=?",(next_url,next_status,next_price,stamp,dump(snapshot),actor,stamp,campaign_id))
                    observation={"source":"Exa Contents","fields":fields,"photos":extracted.get("photos",[]),"candidate_id":candidate_id,"conflicts":conflicts}
                    digest=hashlib.sha256(dump(observation).encode()).hexdigest()
                    c.execute("INSERT OR IGNORE INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash,event_kind) VALUES(?,?,?,?,?,?,?,?, 'exa_candidate_refresh')",(secrets.token_urlsafe(15),campaign_id,stamp,candidate["source_url"],next_status,next_price,dump(observation),digest))
                    event_id=secrets.token_urlsafe(15)
                    c.execute("INSERT OR IGNORE INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at,payload_json) VALUES(?,?,?,'listing_changed',?,?)",(event_id,campaign_id,"candidate-refresh:"+candidate_id,stamp,dump({"source":"exa_enriched_candidate_import","candidate_id":candidate_id,"previous_status":existing_campaign["market_status"],"market_status":next_status,"previous_price_cents":existing_campaign["asking_price_cents"],"asking_price_cents":next_price})))
                else:
                    campaign_id=secrets.token_urlsafe(15)
                    snapshot={"entry_method":"exa_enriched_candidate_import","source_url":candidate["source_url"],"details_verified":False,"exa_import":imported_snapshot}
                    c.execute("INSERT INTO listing_campaigns(id,property_id,mls_system,mls_number,mls_number_normalized,listing_url,market_status,asking_price_cents,first_seen_at,last_seen_at,source_kind,source_snapshot_json,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,'manual',?,?,?,?,?)",(campaign_id,property_id,mls_system,mls_number,mls_norm,candidate["source_url"],market_status,price,stamp,stamp,dump(snapshot),actor,stamp,actor,stamp))
                    observation={"source":"Exa Contents","fields":fields,"photos":extracted.get("photos",[]),"conflicts":conflicts}
                    digest=hashlib.sha256(dump(observation).encode()).hexdigest()
                    c.execute("INSERT INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash,event_kind) VALUES(?,?,?,?,?,?,?,?, 'exa_import')",(secrets.token_urlsafe(15),campaign_id,stamp,candidate["source_url"],market_status,price,dump(observation),digest))
                    event_id=secrets.token_urlsafe(15)
                    c.execute("INSERT INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at,payload_json) VALUES(?,?,?,'listing_added',?,?)",(event_id,campaign_id,"listing-created:"+campaign_id,stamp,dump({"source":"exa_enriched_candidate_import"})))
                notify_manual_listing_event(c,campaign_id,event_id)
                c.execute("UPDATE listing_candidates SET review_state='imported',property_id=?,updated_at=? WHERE id=?",(property_id,stamp,candidate_id))
                c.execute("UPDATE listing_candidate_notifications SET read_at=COALESCE(read_at,?),dismissed_at=COALESCE(dismissed_at,?) WHERE candidate_id=?",(stamp,stamp,candidate_id))
                result=purchase_property_payload(c,property_id)
            exa_status={"status":"complete","source":"Exa Contents","retrieved_at":extracted.get("retrieved_at"),"filled_fields":[key for key,value in address.items() if value and key!="country"]+(["mls_number"] if mls_number else [])+(["asking_price"] if price is not None else [])+(["market_status"] if market_status!="unknown" else []),"photos_count":len(extracted.get("photos",[])),"conflicts":conflicts}
            return jsonify(property=result,exa_import=exa_status),201
        except exa_listing_import.ExaImportError as exc:
            return jsonify(error=f"Listing details were not imported, so this candidate remains unapproved. {exc}"),502
        except sqlite3.IntegrityError:
            return jsonify(error="Could not add candidate; check for an existing listing"),409
    @app.get("/api/favorites/count")
    def favorites_count():
        with db() as c:
            properties=c.execute("SELECT COUNT(*) FROM home_properties WHERE is_favorite=1").fetchone()[0]
            models=c.execute("SELECT COUNT(DISTINCT model_id) FROM model_preferences WHERE favourite=1").fetchone()[0]
        return jsonify(count=int(properties or 0)+int(models or 0))

    @app.get("/api/dashboard/summary")
    def dashboard_summary_api():
        """Return small dashboard aggregates and a recent, source-backed activity feed."""
        today=datetime.now(timezone.utc).date().isoformat()
        with db() as c:
            properties=[]
            for row in c.execute("""SELECT p.id,p.address_line,p.city,p.is_favorite,p.is_showhome,p.created_by_name,p.created_at,p.updated_by_name,p.updated_at,
                COALESCE(r.stage,'inbox') AS review_stage,r.priority,
                l.id AS campaign_id,l.market_status,l.asking_price_cents,l.mls_number,l.source_snapshot_json
                FROM home_properties p LEFT JOIN property_reviews r ON r.property_id=p.id
                LEFT JOIN listing_campaigns l ON l.id=(SELECT l2.id FROM listing_campaigns l2 WHERE l2.property_id=p.id ORDER BY COALESCE(l2.last_seen_at,l2.created_at) DESC,l2.id DESC LIMIT 1)
                ORDER BY p.updated_at DESC,p.id"""):
                properties.append(dict(row))
            stage_counts={}
            status_counts={}
            inbox_actionable=historical_inbox=0
            active=[]
            favorite_properties=showhomes=0
            for prop in properties:
                stage=prop["review_stage"] or "inbox";status=prop["market_status"] or "unknown"
                stage_counts[stage]=stage_counts.get(stage,0)+1
                status_counts[status]=status_counts.get(status,0)+1
                favorite_properties+=int(bool(prop["is_favorite"]));showhomes+=int(bool(prop["is_showhome"]))
                if status in ("listed","pending"):active.append(prop)
                if stage=="inbox":
                    if status in ("sold","withdrawn","expired"):historical_inbox+=1
                    else:inbox_actionable+=1
            photo_properties={row[0] for row in c.execute("SELECT DISTINCT cm.entity_id FROM comments cm JOIN comment_attachments ca ON ca.comment_id=cm.id WHERE cm.entity_type='home_property' AND ca.mime LIKE 'image/%'")}
            located_properties={row[0] for row in c.execute("SELECT property_id FROM home_property_locations WHERE state IN ('located','confirmed')")}
            confirmed_models={row[0] for row in c.execute("SELECT DISTINCT property_id FROM home_property_model_links WHERE status='confirmed'")}
            quality={"missing_price":0,"missing_floor_area":0,"missing_bedrooms":0,"missing_bathrooms":0,"missing_bedrooms_or_bathrooms":0,"missing_photo_source":0,"unlocated":0,"no_confirmed_model":0}
            for prop in active:
                try:snapshot=json.loads(prop.get("source_snapshot_json") or "{}")
                except (ValueError,TypeError):snapshot={}
                if not isinstance(snapshot,dict):snapshot={}
                imported=snapshot.get("exa_import") if isinstance(snapshot.get("exa_import"),dict) else {}
                imported_fields=imported.get("fields") if isinstance(imported.get("fields"),dict) else {}
                fields={**imported_fields,**(snapshot.get("manual_overrides") if isinstance(snapshot.get("manual_overrides"),dict) else {})}
                photos=imported.get("photos") if isinstance(imported.get("photos"),list) else []
                if prop.get("asking_price_cents") is None:quality["missing_price"]+=1
                if not (isinstance(fields.get("floor_area_sqft"),(int,float)) and not isinstance(fields.get("floor_area_sqft"),bool) and fields.get("floor_area_sqft",0)>0):quality["missing_floor_area"]+=1
                if fields.get("bedrooms") in (None,""):quality["missing_bedrooms"]+=1
                if fields.get("bathrooms") in (None,""):quality["missing_bathrooms"]+=1
                if fields.get("bedrooms") in (None,"") or fields.get("bathrooms") in (None,""):quality["missing_bedrooms_or_bathrooms"]+=1
                has_photo=any(isinstance(photo,dict) and isinstance(photo.get("url"),str) and photo["url"].startswith(("https://","data:image/","/purchase-media/","/media/")) for photo in photos)
                if not has_photo and prop["id"] not in photo_properties:quality["missing_photo_source"]+=1
                if prop["id"] not in located_properties:quality["unlocated"]+=1
                if prop["id"] not in confirmed_models:quality["no_confirmed_model"]+=1
            stages_order=("inbox","researching","shortlisted","viewing","due_diligence","offer","purchased","declined","archived")
            pipeline={stage:0 for stage in stages_order}
            for prop in properties:
                stage=prop["review_stage"] or "inbox";status=prop["market_status"] or "unknown"
                # Legacy/history imports left in Inbox remain visible as history, not as fresh leads.
                if stage=="inbox" and status in ("sold","withdrawn","expired"):continue
                pipeline[stage]=pipeline.get(stage,0)+1
            projects_by_stage={row["stage"]:row["count"] for row in c.execute("SELECT stage,COUNT(*) AS count FROM build_projects GROUP BY stage")}
            open_project_count=sum(count for stage,count in projects_by_stage.items() if stage not in ("complete","paused","declined"))
            offer_rows=[dict(row) for row in c.execute("SELECT o.id,o.status,o.response_due_at,o.amount_cents,p.id AS property_id,p.address_line FROM purchase_offers o JOIN home_properties p ON p.id=o.property_id WHERE o.status IN ('draft','submitted','countered') ORDER BY CASE WHEN o.response_due_at IS NULL THEN 1 ELSE 0 END,o.response_due_at,o.updated_at DESC")]
            due_offers=[offer for offer in offer_rows if offer.get("response_due_at") and offer["response_due_at"]<=today]
            upcoming_offers=[offer for offer in offer_rows if offer.get("response_due_at") and today<offer["response_due_at"]<=(datetime.now(timezone.utc).date()+timedelta(days=7)).isoformat()]
            candidate_run=c.execute("SELECT run_id,status,started_at,completed_at,result_count,new_count,error_message FROM listing_discovery_runs ORDER BY started_at DESC LIMIT 1").fetchone()
            candidate_count=c.execute("SELECT COUNT(*) FROM listing_candidates WHERE review_state='unverified'").fetchone()[0]
            discovery=discovery_status(c)
            campaign_count=c.execute("SELECT COUNT(*) FROM listing_campaigns").fetchone()[0]
            activity=[]
            def add_activity(kind,source_id,title,detail,href,occurred_at,actor=""):
                if occurred_at:activity.append({"id":str(source_id),"kind":kind,"title":str(title or "Research update"),"detail":str(detail or ""),"href":href or "/","occurred_at":occurred_at,"actor":str(actor or "")})
            for row in c.execute("""SELECT e.id,e.event_kind,e.occurred_at,e.payload_json,p.id AS property_id,p.address_line,l.mls_number
                FROM listing_events e JOIN listing_campaigns l ON l.id=e.campaign_id JOIN home_properties p ON p.id=l.property_id
                ORDER BY e.occurred_at DESC LIMIT 12"""):
                item=dict(row)
                try:payload=json.loads(item.get("payload_json") or "{}")
                except (ValueError,TypeError):payload={}
                event_kind=item["event_kind"]
                title={"listing_added":"Listing added","listing_changed":"Listing price or status changed","sold":"Listing marked sold","delisted":"Listing delisted","listing_history":"Listing history recorded"}.get(event_kind,"Listing research updated")
                detail=item.get("address_line") or item.get("mls_number") or "Saved property"
                old_status=payload.get("previous_status");new_status=payload.get("market_status")
                if new_status and new_status!=old_status:detail+=f" · {str(old_status or 'unknown').replace('_',' ').title()} → {str(new_status).replace('_',' ').title()}"
                old_price=payload.get("previous_price_cents");new_price=payload.get("price_cents",payload.get("asking_price_cents"))
                if new_price is not None and new_price!=old_price:detail+=f" · ${new_price/100:,.0f}"+(f" (was ${old_price/100:,.0f})" if old_price is not None else "")
                actor=payload.get("changed_by_name") or ("Research import" if "import" in str(payload.get("source","")) else "Listing source")
                add_activity("listing",item["id"],title,detail,"/homes/"+item["property_id"],item["occurred_at"],actor)
            for row in c.execute("""SELECT h.id,h.from_stage,h.to_stage,h.changed_by_name,h.changed_at,h.note,p.id property_id,p.address_line
                FROM property_review_stage_history h JOIN property_reviews r ON r.id=h.review_id JOIN home_properties p ON p.id=r.property_id ORDER BY h.changed_at DESC LIMIT 10"""):
                item=dict(row);detail=item.get("address_line") or "Property"
                detail+=f" · {str(item.get('from_stage') or 'new').replace('_',' ').title()} → {str(item['to_stage']).replace('_',' ').title()}"
                if item.get("note"):detail+=" · "+item["note"][:90]
                add_activity("property_stage",item["id"],"Property review stage changed",detail,"/homes/"+item["property_id"],item["changed_at"],item["changed_by_name"])
            for row in c.execute("""SELECT h.id,h.from_stage,h.to_stage,h.changed_by_name,h.changed_at,h.note,b.id project_id,b.name
                FROM build_project_stage_history h JOIN build_projects b ON b.id=h.project_id ORDER BY h.changed_at DESC LIMIT 10"""):
                item=dict(row);detail=item["name"]+f" · {str(item.get('from_stage') or 'new').replace('_',' ').title()} → {str(item['to_stage']).replace('_',' ').title()}"
                add_activity("build_stage",item["id"],"Build project stage changed",detail,"/builds/"+item["project_id"],item["changed_at"],item["changed_by_name"])
            for row in c.execute("""SELECT h.id,h.to_status,h.changed_by_name,h.changed_at,h.note,o.id offer_id,o.property_id,p.address_line
                FROM purchase_offer_history h JOIN purchase_offers o ON o.id=h.offer_id JOIN home_properties p ON p.id=o.property_id ORDER BY h.changed_at DESC LIMIT 10"""):
                item=dict(row);detail=(item.get("address_line") or "Property")+" · Offer "+str(item["to_status"]).replace("_"," ")
                if item.get("note"):detail+=" · "+item["note"][:90]
                add_activity("offer",item["id"],"Offer status changed",detail,"/homes/"+item["property_id"],item["changed_at"],item["changed_by_name"])
            for row in c.execute("""SELECT cm.id,cm.entity_type,cm.entity_id,cm.author_name,cm.body,cm.created_at,cm.updated_at,
                (SELECT COUNT(*) FROM comment_attachments ca WHERE ca.comment_id=cm.id) attachment_count
                FROM comments cm ORDER BY cm.updated_at DESC LIMIT 12"""):
                item=dict(row);kind=item["entity_type"];eid=item["entity_id"]
                if kind in ("home_property","property"):
                    target=c.execute("SELECT address_line FROM home_properties WHERE id=?",(eid,)).fetchone();label=target[0] if target else "Property";href="/homes/"+eid+"#property-comments"
                elif kind=="model":
                    target=c.execute("SELECT payload FROM records WHERE collection='models' AND rid=? ORDER BY rowid DESC LIMIT 1",(eid,)).fetchone()
                    try:label=json.loads(target[0]).get("name","Home model") if target else "Home model"
                    except Exception:label="Home model"
                    href="/models/"+eid+"#comments-model-"+re.sub(r"[^A-Za-z0-9_-]","-",eid)
                elif kind=="builder":
                    target=c.execute("SELECT payload FROM records WHERE collection='builders' AND rid=? ORDER BY rowid DESC LIMIT 1",(eid,)).fetchone()
                    try:label=json.loads(target[0]).get("builder","Builder") if target else "Builder"
                    except Exception:label="Builder"
                    href="/builders/"+eid+"#comments-builder-"+re.sub(r"[^A-Za-z0-9_-]","-",eid)
                elif kind=="build_project":
                    target=c.execute("SELECT name FROM build_projects WHERE id=?",(eid,)).fetchone();label=target[0] if target else "Build project";href="/builds/"+eid+"#comments-build_project-"+re.sub(r"[^A-Za-z0-9_-]","-",eid)
                else:continue
                edit=item.get("updated_at") and item["updated_at"]!=item["created_at"]
                snippet=" ".join(str(item.get("body") or "").split())[:120]
                detail=(item.get("author_name") or "Munzil member")+" · "+label+(" · "+snippet if snippet else "")+(f" · {item['attachment_count']} attachment(s)" if item["attachment_count"] else "")
                add_activity("comment",item["id"],"Comment updated" if edit else "Comment added",detail,href,item.get("updated_at") if edit else item["created_at"],item.get("author_name"))
            for row in c.execute("SELECT id,name,model_id,stage,created_by_name,created_at FROM build_projects ORDER BY created_at DESC LIMIT 8"):
                item=dict(row);add_activity("build_project",item["id"],"Build project created",item["name"]+" · "+item["stage"].replace("_"," "),"/builds/"+item["id"],item["created_at"],item["created_by_name"])
            for row in c.execute("SELECT id,source_domain,source_url,first_found_at FROM listing_candidates WHERE review_state='unverified' ORDER BY first_found_at DESC LIMIT 8"):
                item=dict(row);add_activity("discovery",item["id"],"New listing link found",item.get("source_domain") or item.get("source_url"),"/homes-for-sale#listing-alerts",item["first_found_at"],"Exa web search")
            model_names={}
            for row in c.execute("SELECT rid,payload FROM records WHERE sha=(SELECT value FROM settings WHERE key='active') AND collection='models'"):
                try:model_names[row["rid"]]=json.loads(row["payload"]).get("name",row["rid"])
                except Exception:model_names[row["rid"]]=row["rid"]
            for row in c.execute("SELECT model_id,reviewer,favourite,priority,updated_at FROM model_preferences ORDER BY updated_at DESC LIMIT 10"):
                item=dict(row);state="saved to favorites" if item["favourite"] else f"set {item['priority']}/5 priority"
                add_activity("model_preference",item["model_id"]+":"+item["reviewer"],"Model decision updated",model_names.get(item["model_id"],item["model_id"])+" · "+state,"/models/"+item["model_id"],item["updated_at"],item["reviewer"])
            activity.sort(key=lambda item:item["occurred_at"] or "",reverse=True)
            source_check={"configured":discovery["configured"],"mode":discovery["mode"],"last_attempt_at":discovery["last_attempt_at"],"last_success_at":discovery["last_success_at"],"last_error":discovery["last_error"],"last_run":dict(candidate_run) if candidate_run else None}
            return jsonify(properties={"total":len(properties),"campaigns":campaign_count,"status_counts":status_counts,"review_stage_counts":stage_counts,
                "active_listings":status_counts.get("listed",0)+status_counts.get("pending",0),"listed":status_counts.get("listed",0),"pending":status_counts.get("pending",0),
                "historical":sum(status_counts.get(status,0) for status in ("sold","withdrawn","expired")),"inbox_actionable":inbox_actionable,"historical_inbox":historical_inbox,
                "favorites":favorite_properties,"showhomes":showhomes,"pipeline":pipeline},
                builds={"active":open_project_count,"by_stage":projects_by_stage},
                offers={"open":len(offer_rows),"due":len(due_offers),"due_soon":len(upcoming_offers),"next_due":due_offers[0] if due_offers else (upcoming_offers[0] if upcoming_offers else None)},
                discovery={"unreviewed":candidate_count,"source":source_check},quality={"active_count":len(active),**quality},activity=activity[:12])

    @app.get("/api/home-properties")
    def list_home_properties():
        query=request.args.get("q","").strip().casefold()
        query_terms=[term for term in query.split() if term]
        favorites_only=request.args.get("favorites")=="1"
        with db() as c:
            total_count=c.execute("SELECT COUNT(*) FROM home_properties").fetchone()[0]
            model_names={};builder_names={}
            if query_terms:
                _,active_catalogue=state(c)
                model_names={item.get("model_id"):item.get("name","") for item in active_catalogue.get("models",[])}
                builder_names={item.get("builder_id"):item.get("builder","") for item in active_catalogue.get("builders",[])}
            rows=c.execute("SELECT p.*,r.id AS review_id,r.stage,r.priority FROM home_properties p LEFT JOIN property_reviews r ON r.property_id=p.id ORDER BY CASE WHEN r.stage='archived' THEN 1 ELSE 0 END,COALESCE(r.priority,0) DESC,p.updated_at DESC")
            result=[]
            for row in rows:
                item=dict(row)
                item["is_showhome"]=bool(item.get("is_showhome"))
                if favorites_only and not item.get("is_favorite"):continue
                saved_location=c.execute("SELECT state,method,lot_feature_id,precision,source,confidence,latitude,longitude,county_parcel_id,parcel_description,confirmed_by,confirmed_at,updated_at FROM home_property_locations WHERE property_id=?",(item["id"],)).fetchone()
                item["map_location"]=dict(saved_location) if saved_location else {"state":"unresolved","method":"none","precision":"unknown","confidence":"none"}
                item["location_state"]=item["map_location"]["state"]
                item["listings"]=[dict(x) for x in c.execute("SELECT id,mls_system,mls_number,listing_url,market_status,asking_price_cents,currency,last_seen_at,source_snapshot_json FROM listing_campaigns WHERE property_id=? ORDER BY COALESCE(last_seen_at,created_at) DESC",(item["id"],))]
                latest=item["listings"][0] if item["listings"] else {}
                try: snapshot=json.loads(latest.get("source_snapshot_json") or "{}")
                except (ValueError,TypeError): snapshot={}
                if not isinstance(snapshot,dict):snapshot={}
                imported=snapshot.get("exa_import") if isinstance(snapshot.get("exa_import"),dict) else {}
                fields={**(imported.get("fields") or {}),**(snapshot.get("manual_overrides") or {})}
                archive=snapshot.get("housesigma_archive") if isinstance(snapshot.get("housesigma_archive"),dict) else {}
                observations=[dict(x) for x in c.execute("SELECT observed_at,market_status,payload_json FROM listing_observations WHERE campaign_id=? ORDER BY observed_at DESC",(latest.get("id"),))] if latest.get("id") else []
                latest["status_info"]=listing_status_info(latest.get("market_status"),latest.get("mls_number"),archive,observations)
                area=fields.get("floor_area_sqft")
                price=latest.get("asking_price_cents")
                latest["display_fields"]=fields
                latest["display_price_cents"]=listing_display_price(latest.get("market_status"),price,fields)
                latest["display_price_label"]=listing_display_price_label(latest.get("market_status"),latest["display_fields"],latest.get("asking_price_cents"))
                item["floor_area_sqft"]=area if isinstance(area,(int,float)) and not isinstance(area,bool) and area>0 else None
                ppsf_price=latest["display_price_cents"]
                item["price_per_sqft_cad"]=(round(ppsf_price/100/area,2) if ppsf_price is not None and item["floor_area_sqft"] else None)
                latest["exa_import"]=imported
                item["photos"]=property_photo_candidates(c,item["id"],latest)
                photo=item["photos"][0] if item["photos"] else None
                item["photo_url"]=photo.get("url") if photo else None
                item["photo_alt"]=photo.get("alt") if photo else None
                latest.pop("source_snapshot_json",None)
                if query_terms:
                    model_links=[dict(link) for link in c.execute("SELECT model_id,builder_id,status,note FROM home_property_model_links WHERE property_id=? AND status<>'rejected'",(item["id"],))]
                    linked_model_ids=[link["model_id"] for link in model_links]
                    related_listings=[listing["id"] for listing in item["listings"] if listing.get("id")]
                    clauses=["(entity_type='home_property' AND entity_id=?)"]
                    comment_params=[item["id"]]
                    if related_listings:
                        clauses.append("(entity_type='listing' AND entity_id IN ("+",".join("?" for _ in related_listings)+"))")
                        comment_params.extend(related_listings)
                    if linked_model_ids:
                        clauses.append("(entity_type='model' AND entity_id IN ("+",".join("?" for _ in linked_model_ids)+"))")
                        comment_params.extend(linked_model_ids)
                    comments=[row[0] for row in c.execute("SELECT body FROM comments WHERE "+" OR ".join(clauses),comment_params)]
                    contact_clauses=["(entity_type='home_property' AND entity_id=?)"]
                    contact_params=[item["id"]]
                    if related_listings:
                        contact_clauses.append("(entity_type='listing' AND entity_id IN ("+",".join("?" for _ in related_listings)+"))")
                        contact_params.extend(related_listings)
                    contact_rows=c.execute("SELECT name,organization,role,phone,email,notes FROM contacts WHERE id IN (SELECT contact_id FROM purchase_contact_links WHERE "+" OR ".join(contact_clauses)+")",contact_params)
                    evidence=c.execute("SELECT title,source_label,note FROM home_purchase_evidence WHERE entity_type IN ('home_property','listing') AND entity_id IN (SELECT id FROM home_properties WHERE id=? UNION SELECT id FROM listing_campaigns WHERE property_id=?)",(item["id"],item["id"]))
                    price_text=[]
                    for campaign in item["listings"]:
                        cents=campaign.get("asking_price_cents")
                        if isinstance(cents,(int,float)) and not isinstance(cents,bool):
                            amount=cents/100
                            price_text.extend((f"{amount:,.0f}",f"{amount:g}"))
                    related_names=[]
                    for link in model_links:
                        related_names.extend((model_names.get(link["model_id"],""),builder_names.get(link["builder_id"],""),link.get("note",""),link.get("status","")))
                    listing_text=[]
                    for campaign in item["listings"]:
                        listing_text.extend((campaign.get("mls_system",""),campaign.get("mls_number",""),campaign.get("listing_url",""),campaign.get("market_status","")))
                        try:snapshot=json.loads(campaign.get("source_snapshot_json") or "{}")
                        except (TypeError,ValueError):snapshot={}
                        imported=snapshot.get("exa_import") if isinstance(snapshot,dict) else {}
                        if isinstance(imported,dict):
                            listing_text.append(imported.get("title",""))
                            listing_text.append(json.dumps(imported.get("fields",{}),ensure_ascii=False,default=str))
                    search_values=[item.get(key,"") for key in ("address_line","unit","city","region","postal_code","country","parcel_identifier","notes","stage")]
                    if item.get("is_showhome"):
                        search_values.extend(("show home","show homes","showhome","model home"))
                    search_values.append(json.dumps(fields,ensure_ascii=False,default=str))
                    search_values.extend(price_text+related_names+listing_text+comments)
                    search_values.extend(" ".join(str(value or "") for value in row) for row in contact_rows)
                    search_values.extend(" ".join(str(value or "") for value in row) for row in evidence)
                    searchable=" ".join(str(value) for value in search_values if value is not None).casefold()
                    if not all(term in searchable for term in query_terms):continue
                result.append(item)
        return jsonify(properties=result,source_mode="manual",count=len(result),total_count=total_count)

    @app.put("/api/home-properties/<property_id>/favorite")
    def toggle_home_property_favorite(property_id):
        x=request.get_json(silent=True) or {}
        if not isinstance(x.get("favorite"),bool):return jsonify(error="Choose whether this property is a favorite"),400
        stamp=now();actor=session.get("display_name") or "Signed-in user"
        with db() as c:
            changed=c.execute("UPDATE home_properties SET is_favorite=?,updated_by_name=?,updated_at=? WHERE id=?",(int(x["favorite"]),actor,stamp,property_id)).rowcount
            if not changed:return jsonify(error="Property not found"),404
        return jsonify(ok=True,favorite=x["favorite"],updated_by_name=actor,updated_at=stamp)
    @app.get("/api/search")
    def global_search():
        query=request.args.get("q","").strip()
        if len(query)<2:return jsonify(results=[],query=query)
        if len(query)>120:return jsonify(error="Search up to 120 characters"),400
        needle=query.casefold();found=[]
        def add(kind,label,detail,href,haystack):
            if needle in str(haystack).casefold() and len(found)<30:
                found.append({"type":kind,"label":str(label)[:200],"detail":str(detail or "")[:240],"href":href})
        with db() as c:
            sha,catalogue=state(c)
            builder_by_id={b.get("builder_id"):b for b in catalogue["builders"]}
            for model in catalogue["models"]:
                builder=builder_by_id.get(model.get("builder_id"),{})
                add("Model",model.get("name"),builder.get("builder"),"/models/"+str(model.get("model_id","")),[model.get("name"),builder.get("builder"),model.get("model_id")])
            for builder in catalogue["builders"]:
                add("Builder",builder.get("builder"),"Builder directory","/builders/"+str(builder.get("builder_id","")),[builder.get("builder"),builder.get("builder_id")])
            properties=c.execute("SELECT * FROM home_properties ORDER BY updated_at DESC")
            for prop in properties:
                campaigns=[dict(x) for x in c.execute("SELECT * FROM listing_campaigns WHERE property_id=?",(prop["id"],))]
                mls=" ".join(x.get("mls_system","")+" "+x.get("mls_number","") for x in campaigns)
                add("Property",prop["address_line"] or "Property without confirmed address",", ".join(filter(None,(prop["city"],prop["region"]))),"/homes/"+prop["id"],[prop["address_line"],prop["unit"],prop["city"],prop["region"],prop["postal_code"],mls,"show home" if prop["is_showhome"] else "","showhome" if prop["is_showhome"] else ""])
            for project in c.execute("SELECT id,name,model_id,stage FROM build_projects ORDER BY updated_at DESC"):
                add("Build project",project["name"],project["stage"],"/builds/"+project["id"],[project["name"],project["model_id"],project["stage"]])
            for contact in c.execute("SELECT * FROM contacts ORDER BY name COLLATE NOCASE"):
                item=contact_payload(c,contact)
                add("Contact",item["name"]," · ".join(filter(None,(item["organization"],item["role"]))),"/contacts#contact-"+item["id"],[item["name"],item["organization"],item["role"],item["phone"],item["email"],item["notes"],[x.get("url") for x in item["links"]]])
            for comment in c.execute("SELECT * FROM comments ORDER BY created_at DESC LIMIT 1000"):
                kind=comment["entity_type"];target=comment["entity_id"]
                href={"model":"/models/","builder":"/builders/","property":"/properties/","home_property":"/homes/","build_project":"/builds/","contact":"/contacts#contact-"}.get(kind,"/")
                if kind not in ("contact","community"):href+=target
                elif kind=="community":href="/community"
                label={"model":"Model note","builder":"Builder note","property":"Property note","home_property":"Property note","build_project":"Build note","contact":"Contact note"}.get(kind,"Research comment")
                add("Comment",label,comment["body"],href,[comment["body"],comment["author_name"]])
            for item in c.execute("SELECT * FROM home_purchase_evidence ORDER BY created_at DESC LIMIT 1000"):
                href={"home_property":"/homes/","build_project":"/builds/","listing":"/homes/","property_review":"/homes/","offer":"/homes/"}.get(item["entity_type"],"/")+str(item["entity_id"])
                add("Evidence",item["title"]," · ".join(filter(None,(item["source_label"],item["note"]))),href,[item["title"],item["source_label"],item["note"],item["source_url"]])
            _,catalogue_rows,_=normalized_rows(c)
            for row in catalogue_rows:
                label=row.get("model") or row.get("address") or row.get("builder") or row.get("category")
                desc=" · ".join(str(v) for v in (row.get("builder"),row.get("address"),row.get("category")) if v)
                href="/properties/"+str(row.get("property_id")) if row.get("property_id") else "/?record="+str(row.get("id"))
                add(str(row.get("category") or "Research"),label,desc,href,[label,desc,row.get("mls"),row.get("details"),row.get("field_values")])
        return jsonify(results=found[:24],query=query)
    @app.post("/api/home-properties")
    def create_home_property():
        x=request.get_json(silent=True)
        if not isinstance(x,dict):return jsonify(error="Enter property details"),400
        status=x.get("market_status","unknown")
        allowed_statuses=("unknown","listed","pending","sold","withdrawn","expired")
        if not isinstance(status,str) or status not in allowed_statuses:
            invalid=status.strip() if isinstance(status,str) else "That value"
            return jsonify(error=f"{invalid} is not a listing status. Choose unknown, listed, pending, sold, withdrawn, or expired."),400
        fields={"address_line":300,"unit":80,"city":120,"region":80,"postal_code":24,"country":80,"parcel_identifier":120,"notes":2000,"mls_system":100,"mls_number":80,"listing_url":2048}
        values={}
        for key,limit in fields.items():
            value=x.get(key,"Canada" if key=="country" else "")
            if not isinstance(value,str) or len(value)>limit:return jsonify(error="Invalid "+key.replace("_"," ")),400
            values[key]=value.strip()
        if not values["address_line"] and not values["listing_url"] and not values["mls_number"]:return jsonify(error="Add an address, MLS number, or original listing link"),400
        if bool(values["mls_system"])!=bool(values["mls_number"]):return jsonify(error="Enter both MLS system and MLS number, or leave both blank"),400
        if values["listing_url"]:
            try:values["listing_url"]=source_url(values["listing_url"])
            except ValueError as exc:return jsonify(error=str(exc)),400
            if urlsplit(values["listing_url"]).scheme.lower()!="https":return jsonify(error="Paste the original HTTPS listing page."),400
        mls_norm=normalize_mls(values["mls_number"])
        if values["mls_number"] and not mls_norm:return jsonify(error="Enter a valid MLS number"),400
        if values["mls_number"]:
            system=normalize_system(values["mls_system"])
            with db() as c:
                if c.execute("SELECT 1 FROM listing_campaigns WHERE mls_system=? AND mls_number_normalized=? LIMIT 1",(system,mls_norm)).fetchone():return jsonify(error="A listing with that MLS system and number is already saved"),409
        try:price_cents=configurator.amount(x.get("asking_price"))
        except ValueError as exc:return jsonify(error=str(exc)),400
        exa_extraction=None
        if values["listing_url"]:
            try:exa_extraction=exa_listing_import.fetch_listing(str(app.config.get("EXA_API_KEY") or "").strip(),values["listing_url"])
            except exa_listing_import.ExaImportError as exc:return jsonify(error=f"Home not saved because its listing details could not be retrieved. {exc}"),502
        prop_id=secrets.token_urlsafe(15);review_id=secrets.token_urlsafe(15);stamp=now();actor=session.get("display_name")
        has_listing=bool(values["listing_url"] or values["mls_number"] or price_cents is not None or status!="unknown")
        try:
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                c.execute("INSERT INTO home_properties(id,address_line,unit,city,region,postal_code,country,parcel_identifier,address_status,notes,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(prop_id,values["address_line"],values["unit"],values["city"],values["region"],values["postal_code"],values["country"],values["parcel_identifier"],"reported" if values["address_line"] else "unknown",values["notes"],actor,stamp,actor,stamp))
                save_property_map_location(c,prop_id,values["address_line"],values["parcel_identifier"],values["listing_url"])
                c.execute("INSERT INTO property_reviews(id,property_id,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?)",(review_id,prop_id,actor,stamp,actor,stamp))
                for key,label in (("title","Title / ownership"),("inspection","Home inspection"),("financing","Financing"),("insurance","Insurance"),("utilities","Utilities and operating costs"),("documents","Property documents")):
                    c.execute("INSERT INTO property_review_checklist(id,review_id,checklist_key,label,updated_by_name,updated_at) VALUES(?,?,?,?,?,?)",(secrets.token_urlsafe(12),review_id,key,label,actor,stamp))
                if has_listing:
                    campaign_id=secrets.token_urlsafe(15);system=normalize_system(values["mls_system"])
                    snapshot={"entry_method":"manual","asking_price_cents":price_cents,"listing_url":values["listing_url"]}
                    c.execute("INSERT INTO listing_campaigns(id,property_id,mls_system,mls_number,mls_number_normalized,listing_url,market_status,asking_price_cents,first_seen_at,last_seen_at,source_kind,source_snapshot_json,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,'manual',?,?,?,?,?)",(campaign_id,prop_id,system,values["mls_number"],mls_norm,values["listing_url"],status,price_cents,stamp,stamp,dump(snapshot),actor,stamp,actor,stamp))
                    digest=hashlib.sha256(dump(snapshot).encode()).hexdigest()
                    c.execute("INSERT INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash,event_kind) VALUES(?,?,?,?,?,?,?,?, 'manual_entry')",(secrets.token_urlsafe(15),campaign_id,stamp,values["listing_url"],status,price_cents,dump(snapshot),digest))
                    event_id=secrets.token_urlsafe(15)
                    c.execute("INSERT INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at,payload_json) VALUES(?,?,?,'listing_added',?,?)",(event_id,campaign_id,"listing-created:"+campaign_id,stamp,dump({"source":"manual"})))
                    notify_manual_listing_event(c,campaign_id,event_id)
                result=purchase_property_payload(c,prop_id)
            exa_status=import_listing_with_exa(prop_id,actor,extracted=exa_extraction)["exa_import"] if exa_extraction else None
            if exa_status and exa_status.get("status")=="complete":
                with db() as c:result=purchase_property_payload(c,prop_id)
            return jsonify(property=result,exa_import=exa_status),201
        except sqlite3.IntegrityError as exc:return jsonify(error="A listing with that MLS system and number is already saved" if "listing_campaign_mls_identity" in str(exc) else "The property could not be saved"),409
        except (ValueError,TypeError) as exc:return jsonify(error=str(exc)[:300]),400
    @app.get("/api/home-properties/<property_id>")
    def get_home_property(property_id):
        with db() as c:result=purchase_property_payload(c,property_id)
        return jsonify(property=result) if result else (jsonify(error="Property not found"),404)
    @app.post("/api/home-properties/<property_id>/photos/scrape")
    def scrape_home_property_photos(property_id):
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or not isinstance(payload.get("url"),str):return jsonify(error="Enter a public listing page URL"),400
        try:source=exa_listing_import.validate_page_url(payload["url"])
        except exa_listing_import.ExaImportError as exc:return jsonify(error=str(exc)),400
        key=str(app.config.get("EXA_API_KEY") or "").strip()
        if not key:return jsonify(error="Exa is not configured on the app server"),503
        with db() as c:
            if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():return jsonify(error="Property not found"),404
        try:extracted=exa_listing_import.fetch_listing(key,source,require_identity=False)
        except exa_listing_import.ExaImportError as exc:return jsonify(error=str(exc)),502
        scraped=extracted.get("photos") or []
        if not scraped:return jsonify(error="Exa could not find usable house photos on that page. Try the original listing page or a different listing source."),422
        stamp=now();actor=session.get("display_name") or "Signed-in user";added=0;duplicates=0
        with db() as c:
            if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():return jsonify(error="Property not found"),404
            current=purchase_property_payload(c,property_id)
            existing={photo.get("url") for photo in current.get("photos",[])}
            for photo in scraped:
                image_url=photo.get("url") if isinstance(photo,dict) else None
                if not isinstance(image_url,str) or image_url==source or not image_url.startswith("https://"):continue
                if image_url in existing:
                    duplicates+=1;continue
                photo_id=secrets.token_urlsafe(18)
                c.execute("INSERT OR IGNORE INTO home_property_photos(id,property_id,image_url,source_url,alt,created_by_name,created_at) VALUES(?,?,?,?,?,?,?)",(photo_id,property_id,image_url,source,str(photo.get("alt") or "Listing photo")[:300],actor,stamp))
                if c.execute("SELECT changes()").fetchone()[0]:
                    c.execute("DELETE FROM home_property_photo_exclusions WHERE property_id=? AND image_url=?",(property_id,image_url))
                    added+=1;existing.add(image_url)
            if not added and not duplicates:return jsonify(error="Exa could not import usable image links from that page",found=len(scraped)),422
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result,source_url=source,found=len(scraped),added=added,duplicates=duplicates),201
    @app.delete("/api/home-properties/<property_id>/photos/<photo_id>")
    def delete_home_property_photo(property_id,photo_id):
        stamp=now();actor=session.get("display_name") or "Signed-in user"
        with db() as c:
            row=c.execute("SELECT image_url FROM home_property_photos WHERE id=? AND property_id=?",(photo_id,property_id)).fetchone()
            if not row:return jsonify(error="Saved photo not found"),404
            c.execute("DELETE FROM home_property_photos WHERE id=?",(photo_id,))
            c.execute("UPDATE home_properties SET default_photo_url=CASE WHEN default_photo_url=? THEN '' ELSE default_photo_url END,updated_by_name=?,updated_at=? WHERE id=?",(row["image_url"],actor,stamp,property_id))
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result)
    @app.delete("/api/home-properties/<property_id>/photos/selected")
    def remove_selected_home_property_photo(property_id):
        payload=request.get_json(silent=True)
        image_url=payload.get("url","").strip() if isinstance(payload,dict) and isinstance(payload.get("url"),str) else ""
        if not image_url or len(image_url)>2048:return jsonify(error="Choose a saved photo to remove"),400
        stamp=now();actor=session.get("display_name") or "Signed-in user"
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():return jsonify(error="Property not found"),404
            current=purchase_property_payload(c,property_id)
            if image_url not in {photo.get("url") for photo in current.get("photos",[])}:
                return jsonify(error="That photo is no longer saved on this property. Refresh and choose another."),409
            c.execute("DELETE FROM home_property_photos WHERE property_id=? AND image_url=?",(property_id,image_url))
            c.execute("INSERT INTO home_property_photo_exclusions(property_id,image_url,removed_by_name,removed_at) VALUES(?,?,?,?) ON CONFLICT(property_id,image_url) DO UPDATE SET removed_by_name=excluded.removed_by_name,removed_at=excluded.removed_at",(property_id,image_url,actor,stamp))
            c.execute("UPDATE home_properties SET default_photo_url=CASE WHEN default_photo_url=? THEN '' ELSE default_photo_url END,updated_by_name=?,updated_at=? WHERE id=?",(image_url,actor,stamp,property_id))
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result)
    @app.put("/api/home-properties/<property_id>/default-photo")
    def set_home_property_default_photo(property_id):
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or (payload.get("url") is not None and (not isinstance(payload.get("url"),str) or len(payload["url"])>2048)):
            return jsonify(error="Choose a valid saved property photo"),400
        chosen=(payload.get("url") or "").strip()
        stamp=now();actor=session.get("display_name") or "Signed-in user"
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            prop=c.execute("SELECT id FROM home_properties WHERE id=?",(property_id,)).fetchone()
            if not prop:return jsonify(error="Property not found"),404
            if chosen:
                current=purchase_property_payload(c,property_id)
                if chosen not in {photo.get("url") for photo in current.get("photos",[])}:
                    return jsonify(error="That image is no longer in this property's saved photos. Refresh and choose another."),409
            c.execute("UPDATE home_properties SET default_photo_url=?,updated_by_name=?,updated_at=? WHERE id=?",(chosen,actor,stamp,property_id))
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result)
    @app.put("/api/home-properties/<property_id>/map-location")
    def confirm_home_property_map_location(property_id):
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or payload.get("confirm") is not True:return jsonify(error="Confirm the selected parcel location"),400
        feature_id=str(payload.get("lot_feature_id") or "").strip()
        if feature_id not in lot_features_by_id:return jsonify(error="Choose a lot from the Harmony map"),400
        stamp=now();actor=session.get("display_name") or "Household"
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():return jsonify(error="Property not found"),404
            c.execute("""INSERT INTO home_property_locations(property_id,state,method,lot_feature_id,precision,source,confidence,latitude,longitude,county_parcel_id,parcel_description,confirmed_by,confirmed_at,updated_at)
            VALUES(?,'confirmed','family_confirmed',?,'parcel','Manually selected on Munzil map','family_confirmed',NULL,NULL,NULL,NULL,?,?,?)
            ON CONFLICT(property_id) DO UPDATE SET state='confirmed',method='family_confirmed',lot_feature_id=excluded.lot_feature_id,precision='parcel',source=excluded.source,confidence='family_confirmed',latitude=NULL,longitude=NULL,county_parcel_id=NULL,parcel_description=NULL,confirmed_by=excluded.confirmed_by,confirmed_at=excluded.confirmed_at,updated_at=excluded.updated_at""",
            (property_id,feature_id,actor,stamp,stamp))
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result)

    @app.get("/api/lot-outdoor-evidence")
    def lot_outdoor_evidence():
        return send_file(ROOT / "resources" / "lot-outdoor-evidence.json", mimetype="application/json")

    @app.get("/api/lot-context")
    def list_lot_context():
        with db() as c:
            rows=c.execute("SELECT lot_feature_id,assessment_json,updated_by_name,updated_at FROM lot_context_assessments ORDER BY lot_feature_id").fetchall()
        return jsonify(context={row["lot_feature_id"]:{"assessments":json.loads(row["assessment_json"]),"updated_by_name":row["updated_by_name"],"updated_at":row["updated_at"]} for row in rows})

    @app.put("/api/lots/<lot_feature_id>/context")
    def save_lot_context(lot_feature_id):
        if lot_feature_id not in lot_features_by_id:return jsonify(error="Choose a lot from the Harmony map"),404
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict):return jsonify(error="Enter lot setting details"),400
        groups={
            "permanent_greenspace":{"unknown","adjacent","nearby","not_nearby"},
            "development_edge":{"unknown","current_field_edge","not_edge"},
            "west_mountain_view":{"unknown","candidate","verified","blocked"},
            "lake_view":{"unknown","candidate","verified","blocked"},
            "surrounding_homes":{"unknown","open","some_sides","surrounded"},
            "west_facing":{"unknown","candidate","yes","no"},
        }
        source_fields={}
        for key,allowed in groups.items():
            if key not in payload:continue
            value=payload.get(key)
            if not isinstance(value,dict) or value.get("status","unknown") not in allowed:
                return jsonify(error="Choose a valid value for "+key.replace("_"," ")),400
            source_url=value.get("source_url","");note=value.get("note","")
            if not isinstance(source_url,str) or len(source_url)>1000 or (source_url and not source_url.startswith(("https://","http://"))):
                return jsonify(error="Source links must begin with http:// or https://"),400
            if not isinstance(note,str) or len(note)>1000:return jsonify(error="Notes must be 1,000 characters or fewer"),400
            status=value.get("status","unknown")
            if status not in {"unknown"} and not (source_url.strip() or note.strip()):
                return jsonify(error="Add a short observation or source for a positive or evaluated setting"),400
            scenario=value.get("scenario","")
            if key in {"west_mountain_view","lake_view"} and scenario not in {"","two_storey","three_storey","loft"}:
                return jsonify(error="Choose a valid viewing-height scenario"),400
            source_fields[key]={"status":status,"source_url":source_url.strip(),"note":note.strip(),**({"scenario":scenario} if key in {"west_mountain_view","lake_view"} else {})}
        rating=payload.get("family_rating")
        if rating not in (None,""):
            if isinstance(rating,bool) or not isinstance(rating,int) or rating<1 or rating>5:return jsonify(error="Family rating must be between 1 and 5"),400
        family_note=payload.get("family_note","")
        if not isinstance(family_note,str) or len(family_note)>1000:return jsonify(error="Family note must be 1,000 characters or fewer"),400
        stamp=now();actor=session.get("display_name") or "Household"
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            existing=c.execute("SELECT assessment_json,updated_at FROM lot_context_assessments WHERE lot_feature_id=?",(lot_feature_id,)).fetchone()
            expected=payload.get("expected_updated_at","")
            if existing and expected!=existing["updated_at"]:return jsonify(error="This lot setting changed since you opened it. Refresh the map and review the latest assessment."),409
            if not existing and expected:return jsonify(error="This lot setting was added by someone else. Refresh the map and review it."),409
            # Merge omitted fields so a cached older client cannot erase newer
            # assessment categories. Each lot remains the single source of truth.
            prior=json.loads(existing["assessment_json"]) if existing else {}
            assessment={**prior,**source_fields,
                "family_rating":rating or None if "family_rating" in payload else prior.get("family_rating"),
                "family_note":family_note.strip() if "family_note" in payload else prior.get("family_note","")}
            c.execute("INSERT INTO lot_context_assessments(lot_feature_id,assessment_json,updated_by_name,updated_at) VALUES(?,?,?,?) ON CONFLICT(lot_feature_id) DO UPDATE SET assessment_json=excluded.assessment_json,updated_by_name=excluded.updated_by_name,updated_at=excluded.updated_at",(lot_feature_id,dump(assessment),actor,stamp))
        return jsonify(context={"lot_feature_id":lot_feature_id,"assessments":assessment,"updated_by_name":actor,"updated_at":stamp})

    @app.put("/api/home-properties/<property_id>")
    def update_home_property(property_id):
        x=request.get_json(silent=True)
        if not isinstance(x,dict):return jsonify(error="Enter property details"),400
        address_fields={"address_line":300,"unit":80,"city":120,"region":80,"postal_code":24,"country":80,"parcel_identifier":120,"notes":2000}
        values={}
        for key,limit in address_fields.items():
            if key not in x:continue
            value=x[key]
            if not isinstance(value,str) or len(value)>limit:return jsonify(error="Invalid "+key.replace("_"," ")),400
            values[key]=value.strip()
        address_status=x.get("address_status")
        if address_status is not None and address_status not in ("unknown","reported","confirmed"):
            return jsonify(error="Choose a valid address verification status"),400
        showhome=x.get("is_showhome")
        if showhome is not None and not isinstance(showhome,bool):return jsonify(error="Show home status must be true or false"),400
        raw_overrides=x.get("manual_overrides",{})
        if not isinstance(raw_overrides,dict):return jsonify(error="Invalid property details"),400
        text_limits={"property_type":120,"garage_type":120,"description":1200,"listing_date":40}
        number_fields={"bedrooms","bathrooms","floor_area_sqft","lot_area_sqft","stories","garage_spaces","year_built","property_tax_annual","condo_fee_monthly"}
        boolean_fields={"loft"}
        allowed=set(text_limits)|number_fields|boolean_fields|{"features"}
        if set(raw_overrides)-allowed:return jsonify(error="Unsupported property detail"),400
        overrides={}
        try:
            for key,value in raw_overrides.items():
                if value is None or value=="":overrides[key]=None;continue
                if key in text_limits:
                    if not isinstance(value,str) or len(value)>text_limits[key]:raise ValueError("Invalid "+key.replace("_"," "))
                    overrides[key]=value.strip()
                elif key=="features":
                    if isinstance(value,str):value=re.split(r"[;\n•]+",value)
                    if not isinstance(value,list) or len(value)>30 or any(not isinstance(item,str) or len(item)>160 for item in value):raise ValueError("Enter up to 30 features of 160 characters each")
                    overrides[key]=list(dict.fromkeys(item.strip() for item in value if item.strip()))
                elif key in boolean_fields:
                    if not isinstance(value,bool):raise ValueError("Loft must be Yes or No")
                    overrides[key]=value
                elif key in number_fields:
                    if isinstance(value,bool):raise ValueError("Invalid "+key.replace("_"," "))
                    number=float(value)
                    if not math.isfinite(number) or number<0 or number>100_000_000:raise ValueError("Invalid "+key.replace("_"," "))
                    if key=="year_built" and not number.is_integer():raise ValueError("Year built must be a whole year")
                    overrides[key]=int(number) if key=="year_built" else number
        except (TypeError,ValueError) as exc:return jsonify(error=str(exc)),400
        stamp=now();actor=session.get("display_name")
        try:
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                prop=c.execute("SELECT * FROM home_properties WHERE id=?",(property_id,)).fetchone()
                if not prop:return jsonify(error="Property not found"),404
                if values or address_status or showhome is not None:
                    assignments={**values}
                    if address_status:assignments["address_status"]=address_status
                    if showhome is not None:assignments["is_showhome"]=int(showhome)
                    if "address_line" in values and values["address_line"] and not address_status and prop["address_status"]=="unknown":assignments["address_status"]="reported"
                    sql=", ".join(f"{key}=?" for key in assignments)
                    c.execute(f"UPDATE home_properties SET {sql},updated_by_name=?,updated_at=? WHERE id=?",(*assignments.values(),actor,stamp,property_id))
                    if any(key in values for key in ("address_line","parcel_identifier")):
                        prior_location=c.execute("SELECT state FROM home_property_locations WHERE property_id=?",(property_id,)).fetchone()
                        location_identity_changed=any(key in values and values[key]!=prop[key] for key in ("address_line","parcel_identifier"))
                        if prior_location and prior_location["state"]=="confirmed" and location_identity_changed:c.execute("DELETE FROM home_property_locations WHERE property_id=?",(property_id,))
                        save_property_map_location(c,property_id,values.get("address_line",prop["address_line"]),values.get("parcel_identifier",prop["parcel_identifier"]))
                if overrides:
                    campaign=c.execute("SELECT * FROM listing_campaigns WHERE property_id=? ORDER BY COALESCE(last_seen_at,created_at) DESC,id DESC LIMIT 1",(property_id,)).fetchone()
                    if not campaign:return jsonify(error="Add a listing before editing listing facts"),409
                    try:snapshot=json.loads(campaign["source_snapshot_json"] or "{}")
                    except (ValueError,TypeError):snapshot={}
                    if not isinstance(snapshot,dict):snapshot={}
                    current=snapshot.get("manual_overrides") if isinstance(snapshot.get("manual_overrides"),dict) else {}
                    previous={key:current.get(key) for key in overrides if key in current}
                    for key,value in overrides.items():
                        if value is None:current.pop(key,None)
                        else:current[key]=value
                    snapshot["manual_overrides"]=current
                    history=snapshot.get("manual_override_history") if isinstance(snapshot.get("manual_override_history"),list) else []
                    history.append({"updated_at":stamp,"updated_by_name":actor,"changed_fields":sorted(overrides),"previous_values":previous,"values":{key:current.get(key) for key in overrides}})
                    snapshot["manual_override_history"]=history[-50:]
                    c.execute("UPDATE listing_campaigns SET source_snapshot_json=?,updated_by_name=?,updated_at=? WHERE id=?",(dump(snapshot),actor,stamp,campaign["id"]))
                result=purchase_property_payload(c,property_id)
        except sqlite3.IntegrityError:return jsonify(error="The property details could not be saved"),409
        return jsonify(property=result)
    @app.delete("/api/home-properties/<property_id>")
    def delete_home_property(property_id):
        """Remove a property review and its dependent purchase research, preserving discovery candidates."""
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():
                return jsonify(error="Property not found"),404
            campaign_ids=[row[0] for row in c.execute("SELECT id FROM listing_campaigns WHERE property_id=?",(property_id,))]
            review=c.execute("SELECT id FROM property_reviews WHERE property_id=?",(property_id,)).fetchone()
            targets=[("home_property",property_id)]
            if review:targets.append(("property_review",review[0]))
            targets.extend(("listing",campaign_id) for campaign_id in campaign_ids)
            for entity_type,entity_id in targets:
                c.execute("DELETE FROM comments WHERE entity_type=? AND entity_id=?",(entity_type,entity_id))
                c.execute("DELETE FROM home_purchase_evidence WHERE entity_type=? AND entity_id=?",(entity_type,entity_id))
                c.execute("DELETE FROM purchase_contact_links WHERE entity_type=? AND entity_id=?",(entity_type,entity_id))
            c.execute("DELETE FROM home_properties WHERE id=?",(property_id,))
            prune_unreferenced_assets(c)
        return jsonify(ok=True,deleted_property_id=property_id)
    @app.post("/api/home-properties/<property_id>/exa-import")
    def exa_import_home_property(property_id):
        with db() as c:
            if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():return jsonify(error="Property not found"),404
        try:return jsonify(import_listing_with_exa(property_id,session.get("display_name"))),200
        except exa_listing_import.ExaImportError as exc:return jsonify(error=str(exc)),502
    @app.route("/api/listing-watch-rules",methods=["GET","POST"])
    def listing_watch_rules_api():
        if request.method=="GET":
            with db() as c:return jsonify(rules=[dict(r,filters=json.loads(r["filters_json"])) for r in c.execute("SELECT * FROM listing_watch_rules ORDER BY created_at DESC")],source_mode="manual")
        x=request.get_json(silent=True) or {};name=x.get("name","");city=x.get("city","");keyword=x.get("keyword","")
        if not isinstance(name,str) or not name.strip() or len(name)>120 or not isinstance(city,str) or len(city)>120 or not isinstance(keyword,str) or len(keyword)>120:return jsonify(error="Enter a rule name and optional city or keyword"),400
        rid=secrets.token_urlsafe(15);stamp=now();filters={"city":city.strip(),"keyword":keyword.strip()}
        with db() as c:c.execute("INSERT INTO listing_watch_rules(id,name,filters_json,active,created_by_name,created_at,updated_at) VALUES(?,?,?,1,?,?,?)",(rid,name.strip(),dump(filters),session.get("display_name"),stamp,stamp))
        return jsonify(rule={"id":rid,"name":name.strip(),"filters":filters,"active":True,"source_mode":"manual"}),201
    @app.put("/api/listing-watch-rules/<rule_id>")
    def update_listing_watch_rule(rule_id):
        x=request.get_json(silent=True) or {};active=x.get("active");name=x.get("name");filters=x.get("filters")
        if active is not None and not isinstance(active,bool):return jsonify(error="Alert active must be true or false"),400
        if name is not None and (not isinstance(name,str) or not name.strip() or len(name)>120):return jsonify(error="Enter an alert name up to 120 characters"),400
        if filters is not None and (not isinstance(filters,dict) or any(k not in ("city","keyword") or not isinstance(v,str) or len(v)>120 for k,v in filters.items())):return jsonify(error="Enter valid city and keyword filters"),400
        with db() as c:
            old=c.execute("SELECT * FROM listing_watch_rules WHERE id=?",(rule_id,)).fetchone()
            if not old:return jsonify(error="Alert not found"),404
            next_active=old["active"] if active is None else int(active);next_name=old["name"] if name is None else name.strip();next_filters=json.loads(old["filters_json"]) if filters is None else filters
            c.execute("UPDATE listing_watch_rules SET name=?,filters_json=?,active=?,updated_at=? WHERE id=?",(next_name,dump(next_filters),next_active,now(),rule_id))
        return jsonify(rule={"id":rule_id,"name":next_name,"filters":next_filters,"active":bool(next_active),"source_mode":"manual"})
    @app.get("/api/listing-notifications")
    def listing_notifications_api():
        with db() as c:
            rows=c.execute("SELECT n.*,e.event_kind,e.occurred_at,p.id AS property_id,p.address_line,p.city,l.mls_system,l.mls_number,l.listing_url FROM listing_notifications n JOIN listing_events e ON e.id=n.event_id JOIN listing_campaigns l ON l.id=e.campaign_id JOIN home_properties p ON p.id=l.property_id WHERE n.dismissed_at IS NULL ORDER BY n.created_at DESC LIMIT 100")
            return jsonify(notifications=[dict(r) for r in rows])
    @app.put("/api/listing-notifications/<notification_id>")
    def update_listing_notification(notification_id):
        x=request.get_json(silent=True) or {};action=x.get("action")
        if action not in ("read","dismiss"):return jsonify(error="Choose read or dismiss"),400
        column="read_at" if action=="read" else "dismissed_at"
        with db() as c:
            changed=c.execute(f"UPDATE listing_notifications SET {column}=COALESCE({column},?) WHERE id=?",(now(),notification_id)).rowcount
        return (jsonify(ok=True),200) if changed else (jsonify(error="Notification not found"),404)
    @app.get("/api/notifications")
    def app_notifications_api():
        actor=session.get("display_name","Munzil")
        with db() as c:
            items=[]
            for row in c.execute("""SELECT n.id,n.created_at,n.read_at,e.event_kind,e.occurred_at,e.payload_json,
                p.id property_id,p.address_line,p.city,l.mls_number FROM listing_notifications n
                JOIN listing_events e ON e.id=n.event_id JOIN listing_campaigns l ON l.id=e.campaign_id
                JOIN home_properties p ON p.id=l.property_id WHERE n.dismissed_at IS NULL
                ORDER BY e.occurred_at DESC LIMIT 60"""):
                event=dict(row); payload=json.loads(event.get("payload_json") or "{}"); kind=event["event_kind"]
                label={"listing_added":"New property listing","listing_changed":"Property listing updated","listing_status_changed":"Property status changed","price_changed":"Property price changed"}.get(kind,"Property research update")
                detail=event.get("address_line") or event.get("mls_number") or "Saved property"
                if payload.get("market_status"): detail += " · " + str(payload["market_status"]).replace("_"," ").title()
                notification_price=payload.get("price_cents",payload.get("asking_price_cents"))
                if notification_price is not None: detail += " · $" + format(notification_price/100,",.0f")
                items.append({"id":event["id"],"type":"listing","title":label,"detail":detail,"href":"/homes/"+event["property_id"],"created_at":event["occurred_at"],"legacy_read":False})
            for row in c.execute("""SELECT x.id,x.source_url,x.source_domain,x.first_found_at,n.read_at
                FROM listing_candidates x JOIN listing_candidate_notifications n ON n.candidate_id=x.id
                WHERE x.review_state='unverified' AND n.dismissed_at IS NULL ORDER BY x.first_found_at DESC LIMIT 60"""):
                item=dict(row);items.append({"id":item["id"],"type":"discovery","title":"New listing link found","detail":item["source_domain"] or item["source_url"],"href":"/homes-for-sale#listing-alerts","created_at":item["first_found_at"],"legacy_read":False})
            for row in c.execute("""SELECT c.id,c.entity_type,c.entity_id,c.author_name,c.body,c.created_at,
                (SELECT COUNT(*) FROM comment_attachments a WHERE a.comment_id=c.id) attachment_count
                FROM comments c WHERE c.created_at>=? AND c.author_id<>? AND c.entity_type IN ('home_property','property','model','builder','build_project')
                ORDER BY c.created_at DESC LIMIT 100""",((datetime.now(timezone.utc).replace(microsecond=0)-__import__('datetime').timedelta(days=60)).isoformat(),actor.casefold())):
                comment=dict(row);kind=comment["entity_type"];eid=comment["entity_id"];target="Research item";href="/"
                if kind in ("home_property","property"):
                    target_row=c.execute("SELECT address_line FROM home_properties WHERE id=?",(eid,)).fetchone();target=target_row[0] if target_row else "Property";href="/homes/"+eid
                elif kind=="model":
                    target_row=c.execute("SELECT payload FROM records WHERE collection='models' AND rid=? ORDER BY rowid DESC LIMIT 1",(eid,)).fetchone()
                    try: target=json.loads(target_row[0]).get("name","Home model") if target_row else "Home model"
                    except Exception: target="Home model"
                    href="/models/"+eid
                elif kind=="builder":
                    target_row=c.execute("SELECT payload FROM records WHERE collection='builders' AND rid=? ORDER BY rowid DESC LIMIT 1",(eid,)).fetchone()
                    try: target=json.loads(target_row[0]).get("name","Builder") if target_row else "Builder"
                    except Exception: target="Builder"
                    href="/builders/"+eid
                else: target="Build project";href="/builds/"+eid
                body=(comment["body"] or "").strip().replace("\\n"," ")
                detail=f"{comment['author_name']} · {target}"+(f" · {body[:100]}" if body else "")+(" · photo/file attached" if comment["attachment_count"] else "")
                comment_anchor="#property-comments" if kind in ("home_property","property") else "#comments-"+kind+"-"+re.sub(r"[^A-Za-z0-9_-]","-",eid)
                items.append({"id":comment["id"],"type":"comment","title":"New comment or attachment","detail":detail,"href":href+comment_anchor,"created_at":comment["created_at"],"legacy_read":False})
            reads={(r["source_type"],r["source_id"]) for r in c.execute("SELECT source_type,source_id FROM app_notification_reads WHERE user_name=?",(actor,))}
            for item in items:item["read"]=(item["type"],item["id"]) in reads or item["legacy_read"]
            items.sort(key=lambda x:x["created_at"],reverse=True)
            return jsonify(notifications=items[:100],unread_count=sum(not x["read"] for x in items),current_user=actor)
    @app.put("/api/notifications/<source_type>/<source_id>")
    def mark_app_notification_read(source_type,source_id):
        if source_type not in ("listing","discovery","comment"):return jsonify(error="Unknown notification type"),400
        actor=session.get("display_name","Munzil");stamp=now()
        with db() as c:c.execute("INSERT INTO app_notification_reads(user_name,source_type,source_id,read_at) VALUES(?,?,?,?) ON CONFLICT(user_name,source_type,source_id) DO UPDATE SET read_at=excluded.read_at",(actor,source_type,source_id,stamp))
        return jsonify(ok=True)
    @app.post("/api/notifications/read-all")
    def mark_all_app_notifications_read():
        actor=session.get("display_name","Munzil");stamp=now()
        with db() as c:
            items=[]
            items.extend(("listing",r[0]) for r in c.execute("SELECT n.id FROM listing_notifications n WHERE n.dismissed_at IS NULL AND n.read_at IS NULL"))
            items.extend(("discovery",r[0]) for r in c.execute("SELECT x.id FROM listing_candidates x JOIN listing_candidate_notifications n ON n.candidate_id=x.id WHERE x.review_state='unverified' AND n.dismissed_at IS NULL AND n.read_at IS NULL"))
            cutoff=(datetime.now(timezone.utc).replace(microsecond=0)-__import__('datetime').timedelta(days=60)).isoformat()
            items.extend(("comment",r[0]) for r in c.execute("SELECT id FROM comments WHERE created_at>=? AND author_id<>? AND entity_type IN ('home_property','property','model','builder','build_project')",(cutoff,actor.casefold())))
            c.executemany("INSERT INTO app_notification_reads(user_name,source_type,source_id,read_at) VALUES(?,?,?,?) ON CONFLICT(user_name,source_type,source_id) DO UPDATE SET read_at=excluded.read_at",((actor,t,i,stamp) for t,i in items))
        return jsonify(ok=True,count=len(items))
    @app.put("/api/home-properties/<property_id>/stage")
    def change_property_stage(property_id):
        x=request.get_json(silent=True) or {};stage=x.get("stage")
        if stage not in ("inbox","researching","shortlisted","viewing","due_diligence","offer","purchased","declined","archived"):return jsonify(error="Choose a valid review stage"),400
        stamp=now();actor=session.get("display_name")
        with db() as c:
            c.execute("BEGIN IMMEDIATE");review=c.execute("SELECT * FROM property_reviews WHERE property_id=?",(property_id,)).fetchone()
            if not review:return jsonify(error="Property review not found"),404
            if review["stage"]!=stage:
                c.execute("UPDATE property_reviews SET stage=?,updated_by_name=?,updated_at=? WHERE id=?",(stage,actor,stamp,review["id"]))
                c.execute("INSERT INTO property_review_stage_history(id,review_id,from_stage,to_stage,changed_by_name,changed_at,note) VALUES(?,?,?,?,?,?,?)",(secrets.token_urlsafe(15),review["id"],review["stage"],stage,actor,stamp,str(x.get("note",""))[:500]))
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result)
    @app.put("/api/home-properties/<property_id>/checklist/<checklist_key>")
    def update_property_checklist(property_id,checklist_key):
        x=request.get_json(silent=True) or {};status=x.get("status");note=x.get("note","");url=x.get("source_url","")
        if status not in ("pending","in_progress","complete","not_applicable") or not isinstance(note,str) or len(note)>1500 or not isinstance(url,str):return jsonify(error="Enter a valid checklist status, note, and source"),400
        if url:
            try:url=source_url(url)
            except ValueError as exc:return jsonify(error=str(exc)),400
        with db() as c:
            review=c.execute("SELECT r.id FROM property_reviews r JOIN home_properties p ON p.id=r.property_id WHERE p.id=?",(property_id,)).fetchone()
            if not review:return jsonify(error="Property review not found"),404
            changed=c.execute("UPDATE property_review_checklist SET status=?,note=?,source_url=?,updated_by_name=?,updated_at=? WHERE review_id=? AND checklist_key=?",(status,note.strip(),url,session.get("display_name"),now(),review["id"],checklist_key)).rowcount
            if not changed:return jsonify(error="Checklist item not found"),404
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result)
    @app.put("/api/home-properties/<property_id>/vote")
    def vote_property_review(property_id):
        x=request.get_json(silent=True) or {};score=x.get("score");rationale=x.get("rationale","")
        if not isinstance(score,int) or isinstance(score,bool) or not 1<=score<=5 or not isinstance(rationale,str) or len(rationale)>1500:return jsonify(error="Choose a 1–5 score and a short rationale"),400
        criteria=x.get("criteria",{})
        if not isinstance(criteria,dict) or len(criteria)>20:return jsonify(error="Invalid vote criteria"),400
        actor=session.get("display_name") or "Signed-in user"
        with db() as c:
            review=c.execute("SELECT id FROM property_reviews WHERE property_id=?",(property_id,)).fetchone()
            if not review:return jsonify(error="Property review not found"),404
            c.execute("INSERT INTO property_review_votes(review_id,voter_name,score,criteria_json,rationale,updated_at) VALUES(?,?,?,?,?,?) ON CONFLICT(review_id,voter_name) DO UPDATE SET score=excluded.score,criteria_json=excluded.criteria_json,rationale=excluded.rationale,updated_at=excluded.updated_at",(review["id"],actor,score,json.dumps(criteria),rationale.strip(),now()))
            avg=c.execute("SELECT AVG(score) FROM property_review_votes WHERE review_id=?",(review["id"],)).fetchone()[0]
            priority=max(0,min(5,round(avg or 0)))
            c.execute("UPDATE property_reviews SET priority=?,updated_by_name=?,updated_at=? WHERE id=?",(priority,actor,now(),review["id"]))
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result)
    @app.post("/api/home-properties/<property_id>/model-links")
    def create_property_model_link(property_id):
        x=request.get_json(silent=True) or {};model_id=x.get("model_id");status=x.get("status","suggested");note=x.get("note","");url=x.get("source_url","")
        if status not in ("suggested","confirmed") or not isinstance(model_id,str) or not model_id or not isinstance(note,str) or len(note)>1000 or not isinstance(url,str):return jsonify(error="Enter a model and valid match details"),400
        if status=="confirmed" and not url:return jsonify(error="A confirmed model match needs a source URL"),400
        if url:
            try:url=source_url(url)
            except ValueError as exc:return jsonify(error=str(exc)),400
        with db() as c:
            prop=c.execute("SELECT id FROM home_properties WHERE id=?",(property_id,)).fetchone()
            if not prop:return jsonify(error="Property not found"),404
            sha,catalogue=state(c);model=next((m for m in catalogue["models"] if m.get("model_id")==model_id),None)
            if not model:return jsonify(error="Model not found"),404
            c.execute("INSERT OR IGNORE INTO home_property_model_links(id,property_id,model_id,builder_id,status,confidence,source_url,note,created_by_name,created_at) VALUES(?,?,?,?,?,NULL,?,?,?,?)",(secrets.token_urlsafe(15),property_id,model_id,model.get("builder_id"),status,url,note.strip(),session.get("display_name"),now()))
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result),201
    @app.post("/api/home-properties/<property_id>/listings")
    def add_property_listing(property_id):
        x=request.get_json(silent=True) or {};system=x.get("mls_system","");number=x.get("mls_number","");url=x.get("listing_url","");status=x.get("market_status","unknown")
        if not all(isinstance(v,str) for v in (system,number,url)) or bool(system.strip())!=bool(number.strip()) or status not in ("unknown","listed","pending","sold","withdrawn","expired"):return jsonify(error="Enter a valid listing campaign"),400
        try:url=source_url(url) if url else "";price=configurator.amount(x.get("asking_price"))
        except ValueError as exc:return jsonify(error=str(exc)),400
        if url and urlsplit(url).scheme.lower()!="https":return jsonify(error="Paste the original HTTPS listing page."),400
        exa_extraction=None
        if url:
            try:exa_extraction=exa_listing_import.fetch_listing(str(app.config.get("EXA_API_KEY") or "").strip(),url)
            except exa_listing_import.ExaImportError as exc:return jsonify(error=f"Listing not added because Exa could not retrieve its details. {exc}"),502
        stamp=now();actor=session.get("display_name");campaign_id=secrets.token_urlsafe(15);normalized=normalize_mls(number)
        if number and not normalized:return jsonify(error="Enter a valid MLS number"),400
        try:
            with db() as c:
                if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():return jsonify(error="Property not found"),404
                snapshot={"entry_method":"manual","asking_price_cents":price,"listing_url":url}
                c.execute("INSERT INTO listing_campaigns(id,property_id,mls_system,mls_number,mls_number_normalized,listing_url,market_status,asking_price_cents,first_seen_at,last_seen_at,source_kind,source_snapshot_json,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,'manual',?,?,?,?,?)",(campaign_id,property_id,normalize_system(system),number.strip(),normalized,url,status,price,stamp,stamp,dump(snapshot),actor,stamp,actor,stamp))
                c.execute("INSERT INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash,event_kind) VALUES(?,?,?,?,?,?,?,?, 'manual_entry')",(secrets.token_urlsafe(15),campaign_id,stamp,url,status,price,dump(snapshot),hashlib.sha256(dump(snapshot).encode()).hexdigest()))
                event_id=secrets.token_urlsafe(15)
                c.execute("INSERT INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at,payload_json) VALUES(?,?,?,'listing_added',?,?)",(event_id,campaign_id,"listing-created:"+campaign_id,stamp,dump({"source":"manual"})))
                notify_manual_listing_event(c,campaign_id,event_id)
                result=purchase_property_payload(c,property_id)
            exa_status=import_listing_with_exa(property_id,actor,extracted=exa_extraction)["exa_import"] if exa_extraction else None
            if exa_status and exa_status.get("status")=="complete":
                with db() as c:result=purchase_property_payload(c,property_id)
            return jsonify(property=result,exa_import=exa_status),201
        except sqlite3.IntegrityError:return jsonify(error="That MLS system and number is already saved"),409
    @app.put("/api/listings/<campaign_id>")
    def update_listing_campaign(campaign_id):
        x=request.get_json(silent=True) or {};status=x.get("market_status");price_value=x.get("asking_price");url=x.get("listing_url");note=x.get("note","");effective_date=x.get("effective_date")
        if status not in ("unknown","listed","pending","sold","withdrawn","expired") or not isinstance(note,str) or len(note)>500:return jsonify(error="Choose a valid market status and note"),400
        if effective_date not in (None,"") and (status not in ("sold","withdrawn","expired") or not valid_iso_date(effective_date)):
            return jsonify(error="Enter a valid effective date for a sold or delisted listing"),400
        try:price=configurator.amount(price_value)
        except ValueError as exc:return jsonify(error=str(exc)),400
        if url is not None:
            if not isinstance(url,str):return jsonify(error="Enter a valid source URL"),400
            try:url=source_url(url) if url else ""
            except ValueError as exc:return jsonify(error=str(exc)),400
        stamp=now();actor=session.get("display_name")
        with db() as c:
            old=c.execute("SELECT * FROM listing_campaigns WHERE id=?",(campaign_id,)).fetchone()
            if not old:return jsonify(error="Listing campaign not found"),404
            next_url=old["listing_url"] if url is None else url
            try:snapshot=json.loads(old["source_snapshot_json"] or "{}")
            except (ValueError,TypeError):snapshot={}
            if not isinstance(snapshot,dict):snapshot={}
            prior_observations=[dict(o) for o in c.execute("SELECT market_status,payload_json FROM listing_observations WHERE campaign_id=? ORDER BY observed_at DESC",(campaign_id,))]
            prior_status_info=listing_status_info(old["market_status"],old["mls_number"],snapshot.get("housesigma_archive") or {},prior_observations)
            current_overrides=snapshot.get("manual_overrides") if isinstance(snapshot.get("manual_overrides"),dict) else {}
            imported_fields=((snapshot.get("exa_import") or {}).get("fields") or {})
            previous_sold_price=current_overrides.get("sold_price_cents",imported_fields.get("sold_price_cents"))
            next_ask=old["asking_price_cents"] if status=="sold" or price is None else price
            if status=="sold":
                if price is not None:current_overrides["sold_price_cents"]=price
            else:
                current_overrides["sold_price_cents"]=None
            snapshot["manual_overrides"]=current_overrides
            snapshot["asking_price_cents"]=next_ask
            snapshot["listing_url"]=next_url
            snapshot["last_manual_update"]={"updated_at":stamp,"updated_by_name":actor,"note":note.strip(),"effective_date":effective_date or None}
            effective_price=price if price is not None else (previous_sold_price if status=="sold" else next_ask)
            material=(status!=old["market_status"] or next_ask!=old["asking_price_cents"] or (status=="sold" and price is not None and price!=previous_sold_price) or next_url!=old["listing_url"] or (effective_date is not None and effective_date!=prior_status_info.get("effective_date")))
            c.execute("UPDATE listing_campaigns SET market_status=?,asking_price_cents=?,listing_url=?,last_seen_at=?,source_snapshot_json=?,updated_by_name=?,updated_at=? WHERE id=?",(status,next_ask,next_url,stamp,dump(snapshot),actor,stamp,campaign_id))
            if material:
                digest=hashlib.sha256(dump(snapshot).encode()).hexdigest();prior_price=previous_sold_price if old["market_status"]=="sold" else old["asking_price_cents"];payload={"previous_status":old["market_status"],"previous_price_cents":prior_price,"market_status":status,"asking_price_cents":next_ask,"sold_price_cents":current_overrides.get("sold_price_cents"),"price_cents":effective_price,"listing_url":next_url,"note":note.strip(),"effective_date":effective_date or None,"changed_by_name":actor}
                c.execute("INSERT OR IGNORE INTO listing_observations(id,campaign_id,observed_at,source_url,market_status,price_cents,payload_json,content_hash,event_kind) VALUES(?,?,?,?,?,?,?,?, 'manual_update')",(secrets.token_urlsafe(15),campaign_id,stamp,next_url,status,effective_price,dump(payload),digest))
                event_id=secrets.token_urlsafe(15);event_kind="listing_changed"
                c.execute("INSERT OR IGNORE INTO listing_events(id,campaign_id,event_key,event_kind,occurred_at,payload_json) VALUES(?,?,?,?,?,?)",(event_id,campaign_id,"manual-update:"+campaign_id+":"+digest,event_kind,stamp,dump(payload)))
                notify_manual_listing_event(c,campaign_id,event_id)
            prop_id=old["property_id"];result=purchase_property_payload(c,prop_id)
        return jsonify(property=result)
    @app.delete("/api/listings/<campaign_id>")
    def delete_listing_campaign(campaign_id):
        """Remove one listing campaign while retaining its property review and sibling campaigns."""
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM listing_campaigns WHERE id=?",(campaign_id,)).fetchone():
                return jsonify(error="Listing campaign not found"),404
            c.execute("DELETE FROM comments WHERE entity_type='listing' AND entity_id=?",(campaign_id,))
            c.execute("DELETE FROM home_purchase_evidence WHERE entity_type='listing' AND entity_id=?",(campaign_id,))
            c.execute("DELETE FROM purchase_contact_links WHERE entity_type='listing' AND entity_id=?",(campaign_id,))
            c.execute("DELETE FROM listing_campaigns WHERE id=?",(campaign_id,))
            prune_unreferenced_assets(c)
        return jsonify(ok=True,deleted_listing_id=campaign_id)
    @app.route("/api/home-properties/<property_id>/offers",methods=["GET","POST"])
    def property_offers(property_id):
        if request.method=="GET":
            with db() as c:
                if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():return jsonify(error="Property not found"),404
                return jsonify(offers=[dict(r,history=[dict(h) for h in c.execute("SELECT from_status,to_status,changed_by_name,changed_at,note FROM purchase_offer_history WHERE offer_id=? ORDER BY changed_at",(r["id"],))]) for r in c.execute("SELECT * FROM purchase_offers WHERE property_id=? ORDER BY created_at DESC",(property_id,))])
        x=request.get_json(silent=True) or {};status=x.get("status","draft");notes=x.get("notes","");due=x.get("response_due_at");conditions=x.get("conditions",[])
        if status not in ("draft","submitted") or not isinstance(notes,str) or len(notes)>2000:return jsonify(error="A new offer must be draft or submitted with valid notes"),400
        if due is not None and (not isinstance(due,str) or (due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}",due))):return jsonify(error="Enter the response deadline as YYYY-MM-DD"),400
        if not isinstance(conditions,list) or len(conditions)>30 or any(not isinstance(item,str) or len(item)>250 for item in conditions):return jsonify(error="Enter up to 30 offer conditions"),400
        try:amount=configurator.amount(x.get("amount"))
        except ValueError as exc:return jsonify(error=str(exc)),400
        oid=secrets.token_urlsafe(15);stamp=now();actor=session.get("display_name")
        with db() as c:
            if not c.execute("SELECT 1 FROM home_properties WHERE id=?",(property_id,)).fetchone():return jsonify(error="Property not found"),404
            campaign=x.get("campaign_id")
            if campaign and not c.execute("SELECT 1 FROM listing_campaigns WHERE id=? AND property_id=?",(campaign,property_id)).fetchone():return jsonify(error="Listing campaign does not belong to this property"),400
            submitted=stamp if status=="submitted" else None
            c.execute("INSERT INTO purchase_offers(id,property_id,campaign_id,status,amount_cents,submitted_at,response_due_at,conditions_json,notes,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",(oid,property_id,campaign,status,amount,submitted,due or None,json.dumps(conditions),notes.strip(),actor,stamp,actor,stamp))
            c.execute("INSERT INTO purchase_offer_history(id,offer_id,from_status,to_status,changed_by_name,changed_at,note) VALUES(?, ?,NULL,?,?,?,?)",(secrets.token_urlsafe(12),oid,status,actor,stamp,"Offer created"))
        return jsonify(offer={"id":oid,"status":status,"amount_cents":amount}),201
    @app.put("/api/offers/<offer_id>")
    def update_offer(offer_id):
        x=request.get_json(silent=True) or {};allowed={"draft":{"submitted","withdrawn"},"submitted":{"countered","accepted","declined","withdrawn","expired"},"countered":{"submitted","accepted","declined","withdrawn","expired"},"accepted":{"closed","withdrawn"},"declined":set(),"withdrawn":set(),"expired":set(),"closed":set()}
        with db() as c:
            old=c.execute("SELECT * FROM purchase_offers WHERE id=?",(offer_id,)).fetchone()
            if not old:return jsonify(error="Offer not found"),404
            status=x.get("status",old["status"])
            if status!=old["status"] and status not in allowed.get(old["status"],set()):return jsonify(error=f"Cannot move offer from {old['status']} to {status}"),409
            notes=x.get("notes",old["notes"]);due=x.get("response_due_at",old["response_due_at"]);conditions=x.get("conditions",json.loads(old["conditions_json"]))
            if not isinstance(notes,str) or len(notes)>2000:return jsonify(error="Offer notes are too long"),400
            if due is not None and (not isinstance(due,str) or (due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}",due))):return jsonify(error="Enter the response deadline as YYYY-MM-DD"),400
            if not isinstance(conditions,list) or len(conditions)>30 or any(not isinstance(item,str) or len(item)>250 for item in conditions):return jsonify(error="Enter up to 30 offer conditions"),400
            amount=old["amount_cents"]
            if "amount" in x:
                try:amount=configurator.amount(x.get("amount"))
                except ValueError as exc:return jsonify(error=str(exc)),400
            stamp=now();actor=session.get("display_name")
            c.execute("UPDATE purchase_offers SET status=?,amount_cents=?,response_due_at=?,conditions_json=?,notes=?,updated_by_name=?,updated_at=? WHERE id=?",(status,amount,due,json.dumps(conditions),notes.strip(),actor,stamp,offer_id))
            if status!=old["status"]:c.execute("INSERT INTO purchase_offer_history(id,offer_id,from_status,to_status,changed_by_name,changed_at,note) VALUES(?,?,?,?,?,?,?)",(secrets.token_urlsafe(12),offer_id,old["status"],status,actor,stamp,str(x.get("note",""))[:500]))
            return jsonify(offer=dict(c.execute("SELECT * FROM purchase_offers WHERE id=?",(offer_id,)).fetchone()))
    def build_project_payload(c,project_id):
        row=c.execute("SELECT * FROM build_projects WHERE id=?",(project_id,)).fetchone()
        if not row:return None
        result=dict(row)
        result["configurations"]=[configurator.load(c,x[0]) for x in c.execute("SELECT config_id FROM build_project_configurations WHERE project_id=? ORDER BY created_at",(project_id,))]
        result["contacts"]=contacts_payload(c,"build_project",project_id)
        result["comments"]=list_comment_payloads(c,"build_project",project_id)
        result["evidence"]=[dict(x) for x in c.execute("SELECT * FROM home_purchase_evidence WHERE entity_type='build_project' AND entity_id=? ORDER BY created_at DESC",(project_id,))]
        result["costs"]=[dict(x) for x in c.execute("SELECT * FROM purchase_cost_items WHERE build_project_id=? ORDER BY category,label",(project_id,))]
        result["known_subtotal_cents"]=sum(x["amount_cents"] or 0 for x in result["costs"] if x["status"]=="known")
        result["estimated_subtotal_cents"]=sum(x["amount_cents"] or 0 for x in result["costs"] if x["status"]=="estimated")
        result["unresolved_cost_count"]=sum(x["status"]=="unknown" for x in result["costs"])
        return result
    @app.route("/api/build-projects",methods=["GET","POST"])
    def build_projects_api():
        if request.method=="GET":
            with db() as c:
                projects=[]
                for row in c.execute("SELECT * FROM build_projects ORDER BY updated_at DESC,id"):
                    item=dict(row);item["configuration_count"]=c.execute("SELECT COUNT(*) FROM build_project_configurations WHERE project_id=?",(item["id"],)).fetchone()[0];projects.append(item)
            return jsonify(projects=projects)
        x=request.get_json(silent=True) or {};model_id=x.get("model_id");name=x.get("name","")
        if not isinstance(model_id,str) or not model_id:return jsonify(error="Choose a home model"),400
        if not isinstance(name,str) or len(name)>160:return jsonify(error="Enter a project name up to 160 characters"),400
        with db() as c:
            _,catalogue=state(c);model=next((m for m in catalogue["models"] if m.get("model_id")==model_id),None)
            if not model:return jsonify(error="That model is no longer in the active catalogue"),404
            actor=session.get("display_name");stamp=now();project_id=secrets.token_urlsafe(15);label=name.strip() or (model.get("name","New build")+" project")
            c.execute("INSERT INTO build_projects(id,name,model_id,builder_id,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?)",(project_id,label,model_id,model.get("builder_id",""),actor,stamp,actor,stamp))
            result=dict(c.execute("SELECT * FROM build_projects WHERE id=?",(project_id,)).fetchone())
        return jsonify(project=result),201
    @app.get("/api/build-projects/<project_id>")
    def get_build_project(project_id):
        with db() as c:result=build_project_payload(c,project_id)
        return jsonify(project=result) if result else (jsonify(error="Build project not found"),404)
    @app.put("/api/build-projects/<project_id>")
    def update_build_project(project_id):
        x=request.get_json(silent=True) or {};allowed=("researching","quoting","design","contract","construction","possession","complete","paused","declined")
        stage=x.get("stage");name=x.get("name");notes=x.get("notes");target=x.get("target_move_date")
        if stage is not None and stage not in allowed:return jsonify(error="Choose a valid build stage"),400
        if name is not None and (not isinstance(name,str) or not name.strip() or len(name)>160):return jsonify(error="Enter a project name up to 160 characters"),400
        if notes is not None and (not isinstance(notes,str) or len(notes)>4000):return jsonify(error="Project notes are too long"),400
        if target is not None and (not isinstance(target,str) or len(target)>10 or (target and not re.fullmatch(r"\d{4}-\d{2}-\d{2}",target))):return jsonify(error="Enter a target date as YYYY-MM-DD"),400
        actor=session.get("display_name");stamp=now()
        with db() as c:
            c.execute("BEGIN IMMEDIATE");old=c.execute("SELECT * FROM build_projects WHERE id=?",(project_id,)).fetchone()
            if not old:return jsonify(error="Build project not found"),404
            next_stage=stage or old["stage"]
            if next_stage!=old["stage"]:
                c.execute("INSERT INTO build_project_stage_history(id,project_id,from_stage,to_stage,changed_by_name,changed_at,note) VALUES(?,?,?,?,?,?,?)",(secrets.token_urlsafe(15),project_id,old["stage"],next_stage,actor,stamp,str(x.get("stage_note",""))[:500]))
            c.execute("UPDATE build_projects SET name=?,stage=?,target_move_date=?,notes=?,updated_by_name=?,updated_at=? WHERE id=?",(name.strip() if name is not None else old["name"],next_stage,target if target is not None else old["target_move_date"],notes if notes is not None else old["notes"],actor,stamp,project_id))
            result=build_project_payload(c,project_id)
        return jsonify(project=result)
    @app.post("/api/build-projects/<project_id>/configurations")
    def attach_build_configuration(project_id):
        x=request.get_json(silent=True) or {};config_id=x.get("config_id")
        if not isinstance(config_id,str) or not config_id:return jsonify(error="Choose a saved configuration"),400
        with db() as c:
            project=c.execute("SELECT * FROM build_projects WHERE id=?",(project_id,)).fetchone()
            if not project:return jsonify(error="Build project not found"),404
            config=c.execute("SELECT * FROM c_config WHERE id=?",(config_id,)).fetchone()
            if not config:return jsonify(error="Saved configuration not found"),404
            snap=json.loads(config["snapshot"])
            if snap.get("record_id")!="model:"+project["model_id"]:return jsonify(error="A build project can only include configurations for its selected model"),409
            c.execute("INSERT OR IGNORE INTO build_project_configurations(project_id,config_id,created_by_name,created_at) VALUES(?,?,?,?)",(project_id,config_id,session.get("display_name"),now()))
            result=build_project_payload(c,project_id)
        return jsonify(project=result)
    def save_purchase_cost(c,entity_type,entity_id,x):
        if entity_type=="build_project":
            entity=c.execute("SELECT 1 FROM build_projects WHERE id=?",(entity_id,)).fetchone();prop_id=None;project_id=entity_id
        else:
            entity=c.execute("SELECT 1 FROM home_properties WHERE id=?",(entity_id,)).fetchone();prop_id=entity_id;project_id=None
        if not entity:return None
        category=x.get("category","Other");label=x.get("label");basis=x.get("basis","user_entered");status=x.get("status","unknown");note=x.get("note","");url=x.get("source_url","")
        if not isinstance(category,str) or not category.strip() or len(category)>100 or not isinstance(label,str) or not label.strip() or len(label)>200:return False
        if basis not in ("asking","quoted","sold","estimated","user_entered") or status not in ("known","estimated","unknown","not_applicable"):return False
        if not isinstance(note,str) or len(note)>2000 or not isinstance(url,str):return False
        if url:
            try:url=source_url(url)
            except ValueError:return False
        try:amount_cents=configurator.amount(x.get("amount"))
        except ValueError:return False
        if status in ("unknown","not_applicable"):amount_cents=None
        cost_id=secrets.token_urlsafe(15)
        c.execute("INSERT INTO purchase_cost_items(id,property_id,build_project_id,category,label,amount_cents,basis,status,source_url,note,created_by_name,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(cost_id,prop_id,project_id,category.strip(),label.strip(),amount_cents,basis,status,url,note,session.get("display_name"),now()))
        return cost_id
    @app.post("/api/build-projects/<project_id>/costs")
    def add_build_cost(project_id):
        x=request.get_json(silent=True) or {}
        with db() as c:
            cost_id=save_purchase_cost(c,"build_project",project_id,x)
            if cost_id is None:return jsonify(error="Build project not found"),404
            if not cost_id:return jsonify(error="Enter a valid cost label, basis, status, amount, and source"),400
            result=build_project_payload(c,project_id)
        return jsonify(project=result,cost_id=cost_id),201
    @app.post("/api/home-properties/<property_id>/costs")
    def add_property_cost(property_id):
        x=request.get_json(silent=True) or {}
        with db() as c:
            cost_id=save_purchase_cost(c,"home_property",property_id,x)
            if cost_id is None:return jsonify(error="Property not found"),404
            if not cost_id:return jsonify(error="Enter a valid cost label, basis, status, amount, and source"),400
            result=purchase_property_payload(c,property_id)
        return jsonify(property=result,cost_id=cost_id),201
    def save_contact_entities(c,contact_id,entities,sha,d):
        for kind,eid in entities:
            if not valid_comment_target(c,sha,d,kind,eid):raise ValueError("A linked builder, model, or property could not be found")
        c.execute("DELETE FROM contact_entities WHERE contact_id=?",(contact_id,))
        c.execute("DELETE FROM purchase_contact_links WHERE contact_id=?",(contact_id,))
        legacy=[(contact_id,kind,eid) for kind,eid in entities if kind in ("builder","model","property")]
        purchase=[(contact_id,kind,eid,now()) for kind,eid in entities if kind in ("home_property","listing","build_project","offer")]
        c.executemany("INSERT INTO contact_entities(contact_id,entity_type,entity_id) VALUES(?,?,?)",legacy)
        c.executemany("INSERT INTO purchase_contact_links(contact_id,entity_type,entity_id,created_at) VALUES(?,?,?,?)",purchase)
    def save_contact_links(c,contact_id,links):
        c.execute("DELETE FROM contact_links WHERE contact_id=?",(contact_id,))
        c.executemany("INSERT INTO contact_links(contact_id,category,label,url) VALUES(?,?,?,?)",[(contact_id,category,label,url) for category,label,url in links])
    @app.get("/api/contacts")
    def get_contacts():
        entity_type=request.args.get("entity_type");entity_id=request.args.get("entity_id")
        if bool(entity_type)!=bool(entity_id):return jsonify(error="Choose both a link type and id"),400
        if entity_type and entity_type not in ("builder","model","property","home_property","listing","build_project","offer"):return jsonify(error="Choose a valid contact link type"),400
        with db() as c:
            if entity_type:
                sha,d=state(c)
                if not valid_comment_target(c,sha,d,entity_type,entity_id):return jsonify(error="Contact location not found"),404
            contacts=contacts_payload(c,entity_type,entity_id)
        return jsonify(contacts=contacts,current_user=session.get("display_name"))
    @app.post("/api/contacts")
    def create_contact():
        try:
            values,entities,links,preferred,preferred_method=contact_values(request.get_json(silent=True))
            with db() as c:
                sha,d=state(c);contact_id=secrets.token_urlsafe(18);created=now();actor=session["display_name"]
                c.execute("INSERT INTO contacts(id,name,organization,role,phone,email,notes,preferred,preferred_method,created_by_name,created_at,updated_by_name,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",(contact_id,values["name"],values["organization"],values["role"],values["phone"],values["email"],values["notes"],int(preferred),preferred_method,actor,created,actor,created))
                save_contact_entities(c,contact_id,entities,sha,d)
                save_contact_links(c,contact_id,links)
                contact=contact_payload(c,c.execute("SELECT * FROM contacts WHERE id=?",(contact_id,)).fetchone())
            return jsonify(contact=contact),201
        except (ValueError,TypeError) as e:return jsonify(error=str(e)[:300]),400
    @app.put("/api/contacts/<contact_id>")
    def update_contact(contact_id):
        try:
            values,entities,links,preferred,preferred_method=contact_values(request.get_json(silent=True))
            with db() as c:
                existing=c.execute("SELECT 1 FROM contacts WHERE id=?",(contact_id,)).fetchone()
                if not existing:return jsonify(error="Contact not found"),404
                sha,d=state(c);save_contact_entities(c,contact_id,entities,sha,d)
                save_contact_links(c,contact_id,links)
                c.execute("UPDATE contacts SET name=?,organization=?,role=?,phone=?,email=?,notes=?,preferred=?,preferred_method=?,updated_by_name=?,updated_at=? WHERE id=?",(values["name"],values["organization"],values["role"],values["phone"],values["email"],values["notes"],int(preferred),preferred_method,session["display_name"],now(),contact_id))
                contact=contact_payload(c,c.execute("SELECT * FROM contacts WHERE id=?",(contact_id,)).fetchone())
            return jsonify(contact=contact)
        except (ValueError,TypeError) as e:return jsonify(error=str(e)[:300]),400
    @app.post("/api/contacts/merge")
    def merge_contacts():
        data=request.get_json(silent=True) or {}
        keep_id=data.get("keep_contact_id");source_ids=data.get("merge_contact_ids")
        if not isinstance(keep_id,str) or not keep_id:return jsonify(error="Choose the contact to keep"),400
        if not isinstance(source_ids,list) or not source_ids or len(source_ids)>19 or any(not isinstance(x,str) or not x for x in source_ids):return jsonify(error="Choose between 2 and 20 contacts to merge"),400
        source_ids=list(dict.fromkeys(x for x in source_ids if x!=keep_id))
        if not source_ids:return jsonify(error="Choose at least one other contact to merge"),400
        with db() as c:
            keep=c.execute("SELECT * FROM contacts WHERE id=?",(keep_id,)).fetchone()
            if not keep:return jsonify(error="The contact to keep was not found"),404
            rows={r["id"]:r for r in c.execute("SELECT * FROM contacts WHERE id IN ("+",".join("?" for _ in source_ids)+")",source_ids)}
            if len(rows)!=len(source_ids):return jsonify(error="One or more selected contacts were not found"),404
            keep_data=dict(keep)
            preferred=bool(keep_data["preferred"]);method=keep_data["preferred_method"]
            actor=session["display_name"];timestamp=now()
            for source_id in source_ids:
                source=rows[source_id]
                snapshot=contact_payload(c,source)
                c.execute("INSERT INTO contact_merge_history(source_contact_id,kept_contact_id,source_snapshot,merged_by_name,merged_at) VALUES(?,?,?,?,?)",(source_id,keep_id,dump(snapshot),actor,timestamp))
                c.execute("INSERT OR IGNORE INTO contact_entities(contact_id,entity_type,entity_id) SELECT ?,entity_type,entity_id FROM contact_entities WHERE contact_id=?",(keep_id,source_id))
                for url_row in c.execute("SELECT category,label,url FROM contact_links WHERE contact_id=?",(source_id,)).fetchall():
                    if not c.execute("SELECT 1 FROM contact_links WHERE contact_id=? AND url=?",(keep_id,url_row["url"])).fetchone():
                        c.execute("INSERT INTO contact_links(contact_id,category,label,url) VALUES(?,?,?,?)",(keep_id,url_row["category"],url_row["label"],url_row["url"]))
                c.execute("INSERT OR IGNORE INTO comment_contacts(comment_id,contact_id) SELECT comment_id,? FROM comment_contacts WHERE contact_id=?",(keep_id,source_id))
                c.execute("UPDATE comments SET entity_id=? WHERE entity_type='contact' AND entity_id=?",(keep_id,source_id))
                if not keep_data["organization"] and source["organization"]:keep_data["organization"]=source["organization"]
                if not keep_data["role"] and source["role"]:keep_data["role"]=source["role"]
                if not keep_data["phone"] and source["phone"]:keep_data["phone"]=source["phone"]
                if not keep_data["email"] and source["email"]:keep_data["email"]=source["email"]
                preferred=preferred or bool(source["preferred"])
                if method=="none" and source["preferred_method"]!="none":method=source["preferred_method"]
                c.execute("DELETE FROM contacts WHERE id=?",(source_id,))
            c.execute("UPDATE contacts SET organization=?,role=?,phone=?,email=?,preferred=?,preferred_method=?,updated_by_name=?,updated_at=? WHERE id=?",(keep_data["organization"],keep_data["role"],keep_data["phone"],keep_data["email"],int(preferred),method,actor,timestamp,keep_id))
            result=contact_payload(c,c.execute("SELECT * FROM contacts WHERE id=?",(keep_id,)).fetchone())
        return jsonify(contact=result,deleted_ids=source_ids)
    @app.delete("/api/contacts/<contact_id>")
    def delete_contact(contact_id):
        with db() as c:
            c.execute("DELETE FROM comments WHERE entity_type='contact' AND entity_id=?",(contact_id,))
            result=c.execute("DELETE FROM contacts WHERE id=?",(contact_id,))
            if not result.rowcount:return jsonify(error="Contact not found"),404
            prune_unreferenced_assets(c)
        return jsonify(ok=True)
    @app.get("/api/catalogue")
    def get_catalogue():
        with db() as c:
            sha,d=state(c)
            meta=dict(c.execute("SELECT sha,imported_at,version,label FROM catalogues WHERE sha=?",(sha,)).fetchone())
            versions=[dict(x) for x in c.execute("SELECT sha,imported_at,version,label FROM catalogues ORDER BY imported_at DESC")]
            local=[{"sha":x["asset_sha"],"name":x["name"]} for x in c.execute("SELECT asset_sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
            normalized=sync_research_documents(c,sha,d,rows(d),local)
            notes=[dict(x) for x in c.execute("SELECT * FROM notes")]
            # Keep old notes; present an unambiguous legacy identifier as its new qualified ID.
            legacy={}
            for row in normalized["rows"]:legacy.setdefault(row["raw_id"],[]).append(row["id"])
            for note in notes:
                if len(legacy.get(note["record_id"],[]))==1:note["record_id"]=legacy[note["record_id"]][0]
            model_preferences=[dict(x) for x in c.execute("SELECT * FROM model_preferences ORDER BY updated_at DESC")]
            model_photo_defaults=[dict(x) for x in c.execute("SELECT model_id,image_url,updated_by_name,updated_at FROM model_default_photos")]
            return jsonify(meta=meta,builders=d["builders"],models=d["models"],sources=d["sources"],questions=d["open_questions"],assets=d["web_asset_manifest"],local_assets=local,versions=versions,notes=notes,model_preferences=model_preferences,model_photo_defaults=model_photo_defaults,comments=list_comment_payloads(c),contacts=contacts_payload(c),current_user=session.get("display_name"),lots=d["lot_candidates"],specs=d["specification_sets"],terms=d["builder_purchase_terms"],preferences=d["preference_observations"],decision_evidence=d["web_decision_evidence"],counts={k:len(v) for k,v in d.items()},**normalized)
    @app.get("/api/research/houses")
    def get_research_houses():
        with db() as c:return jsonify(research_snapshot(c))
    @app.post("/api/research/houses/<path:property_id>")
    def update_research_house(property_id):
        x=request.get_json(silent=True) or {}
        status=x.get("status","in_progress");photo_status=x.get("photo_status","pending")
        builder_url=x.get("builder_url","");completion_note=x.get("completion_note","");checks=x.get("checks",{})
        if status not in ("queued","in_progress","complete") or photo_status not in ("pending","actual","showhome_only","not_available","restricted"):
            return jsonify(error="Invalid research status"),400
        try:
            builder_url=source_url(builder_url) if builder_url else ""
            if not isinstance(completion_note,str) or len(completion_note)>4000:raise ValueError("Research note is too long")
            lanes={"builder","independent_listings","plans_specs","images"}
            if not isinstance(checks,dict) or set(checks)-lanes or any(type(v) is not bool for v in checks.values()):raise ValueError("Invalid search checklist")
            checks={key:checks.get(key,False) for key in lanes}
            with db() as c:
                snapshot=research_snapshot(c)
                house=next((h for h in snapshot["houses"] if h["property_id"]==property_id),None)
                if not house:return jsonify(error="House is not in the active catalogue"),404
                complete_at=None
                if status=="complete":
                    if not builder_url:raise ValueError("Add the original builder link before marking this house complete")
                    if photo_status=="pending":raise ValueError("Record the photo search outcome before completing research")
                    if not all(checks.values()):raise ValueError("Finish all four source searches before marking this house complete")
                    pending=c.execute("SELECT COUNT(*) FROM research_candidates WHERE property_id=? AND status IN ('pending','conflict')",(property_id,)).fetchone()[0]
                    if pending:raise ValueError("Review or reject every staged fact and image before completing this house")
                    accepted_media=[r[0] for r in c.execute("SELECT media_kind FROM research_candidates WHERE property_id=? AND candidate_type='media' AND status='accepted'",(property_id,))]
                    if photo_status=="actual" and "photo" not in accepted_media:raise ValueError("Add and approve an address-verified house photo, or choose another photo outcome")
                    if photo_status=="showhome_only" and not any(k in accepted_media for k in ("showhome_photo","rendering")):raise ValueError("Add and approve a showhome photo or rendering, or choose another photo outcome")
                    if len(completion_note.strip())<12:raise ValueError("Summarize which source searches were exhausted and what remains unknown")
                    complete_at=now()
                c.execute("UPDATE research_house_status SET status=?,builder_url=?,photo_status=?,checks_json=?,completion_note=?,updated_at=?,completed_at=? WHERE property_id=?",(status,builder_url,photo_status,dump(checks),completion_note.strip(),now(),complete_at,property_id))
                result=research_snapshot(c)
            return jsonify(ok=True,**result)
        except (ValueError,TypeError) as e:return jsonify(error=str(e)[:300]),400
    @app.post("/api/research/candidates")
    def create_research_candidate():
        x=request.get_json(silent=True) or {}
        try:
            property_id=str(x.get("property_id") or "");record_id=str(x.get("record_id") or "");kind=x.get("candidate_type","fact")
            if kind not in ("fact","media"):raise ValueError("Choose a fact or an image/document")
            primary=source_url(x.get("source_url"));check=source_url(x.get("check_url"))
            if domain_key(primary)==domain_key(check):raise ValueError("Use an independent corroborating source from a different website domain")
            note=x.get("note","")
            if not isinstance(note,str) or len(note)>3500:raise ValueError("Research note is too long")
            with db() as c:
                sha,d=state(c);local=[dict(a) for a in c.execute("SELECT asset_sha AS sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
                normalized=relational.read(c,sha,d,rows(d),local)
                record=next((r for r in normalized["rows"] if r["id"]==record_id and r.get("property_id")==property_id),None)
                if not record:raise ValueError("Choose a record linked to this house")
                value=None;check_value=None;field_key=None;evidence_status=None;media_url=None;media_kind=None;media_title=None
                if kind=="fact":
                    field_key=str(x.get("field_key") or "");definition=c.execute("SELECT type FROM r_field WHERE key=?",(field_key,)).fetchone()
                    if not definition:raise ValueError("Choose a catalogue field")
                    typ=definition[0]
                    if len(note.strip())>1500:raise ValueError("Keep the fact note under 1,500 characters so both source links are retained")
                    evidence_status=x.get("evidence_status","reported")
                    if evidence_status not in ("reported","advertised","advertised_included","optional","not_included","verified_quote"):
                        raise ValueError("Invalid evidence status")
                    def typed(v):
                        if v is None or v=="":raise ValueError("Enter the researched value")
                        if typ in ("number","money") and isinstance(v,str):
                            try:v=float(v.replace(",","").replace("$",""))
                            except ValueError:raise ValueError("Enter a numeric value")
                        return relational.norm_value(v,typ)
                    value=typed(x.get("value"));check_value=typed(x.get("check_value"))
                    same=(" ".join(value.split()).casefold()==" ".join(check_value.split()).casefold()) if isinstance(value,str) and isinstance(check_value,str) else value==check_value
                    status="pending" if same else "conflict"
                    if evidence_status=="verified_quote" and not note.strip():raise ValueError("Explain which written quote supports this field")
                else:
                    media_url=source_url(x.get("media_url"));media_kind=x.get("media_kind")
                    if media_kind not in ("photo","showhome_photo","rendering","floorplan_image","floorplan_pdf","brochure"):
                        raise ValueError("Choose a supported image or document type")
                    media_title=str(x.get("media_title") or "").strip()
                    if not media_title or len(media_title)>200:raise ValueError("Add a descriptive title")
                    if len(note.strip())<12:raise ValueError("Explain how you verified the asset type and its relationship to this house")
                    value=media_url;check_value=None;status="pending"
                fingerprint=dump([property_id,record_id,kind,field_key,value,check_value,evidence_status,primary,check,note.strip(),media_url,media_kind,media_title])
                candidate_id=hashlib.sha256(fingerprint.encode()).hexdigest()[:24]
                c.execute("INSERT OR IGNORE INTO research_candidates(id,property_id,record_id,candidate_type,field_key,value_json,check_value_json,evidence_status,source_url,check_url,note,media_url,media_kind,media_title,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(candidate_id,property_id,record_id,kind,field_key,dump(value) if value is not None else None,dump(check_value) if check_value is not None else None,evidence_status,primary,check,note.strip(),media_url,media_kind,media_title,status,now()))
                status=c.execute("SELECT status FROM research_candidates WHERE id=?",(candidate_id,)).fetchone()[0]
                c.execute("INSERT OR IGNORE INTO research_house_status(property_id,updated_at) VALUES(?,?)",(property_id,now()))
                c.execute("UPDATE research_house_status SET status='in_progress',updated_at=? WHERE property_id=?",(now(),property_id))
                result=research_snapshot(c)
            return jsonify(ok=True,candidate_id=candidate_id,status=status,**result)
        except (ValueError,TypeError,KeyError) as e:return jsonify(error=str(e)[:300]),400
    @app.post("/api/research/candidates/<candidate_id>/review")
    def review_research_candidate(candidate_id):
        x=request.get_json(silent=True) or {};action=x.get("action")
        if action not in ("accept","reject"):return jsonify(error="Choose accept or reject"),400
        with db() as c:
            candidate=c.execute("SELECT * FROM research_candidates WHERE id=?",(candidate_id,)).fetchone()
            if not candidate:return jsonify(error="Research candidate not found"),404
            if candidate["status"] not in ("pending","conflict"):return jsonify(error="This candidate has already been reviewed"),409
            if action=="accept" and candidate["status"]!="pending":return jsonify(error="The sources disagree. Add a matching independent source before accepting this value."),409
            sha,d=state(c)
            local=[dict(a) for a in c.execute("SELECT asset_sha AS sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
            normalized=relational.read(c,sha,d,rows(d),local)
            record=next((r for r in normalized["rows"] if r["id"]==candidate["record_id"] and r.get("property_id")==candidate["property_id"]),None)
            if not record:return jsonify(error="The related house record is no longer active"),409
            if action=="accept":
                if candidate["candidate_type"]=="fact":
                    note=candidate["note"].strip()
                    note=(note+"\n" if note else "")+"Independent source matched: "+candidate["check_url"]
                    try:relational.edit(c,sha,dict(record_id=candidate["record_id"],field=candidate["field_key"],value=json.loads(candidate["value_json"]),status=candidate["evidence_status"],note=note[:4000],source_url=candidate["source_url"]))
                    except (ValueError,TypeError,KeyError) as e:return jsonify(error=str(e)[:300]),400
                else:
                    doc_id="research:"+candidate_id
                    c.execute("INSERT OR IGNORE INTO r_document(version,id,scope,scope_id,title,kind,url,asset_sha,state) VALUES(?,?,?,?,?,?,?,NULL,?)",(sha,doc_id,"record",candidate["record_id"],candidate["media_title"],candidate["media_kind"],candidate["media_url"],"Reviewed external link; source: "+candidate["source_url"]+"; corroboration: "+candidate["check_url"]))
            c.execute("UPDATE research_candidates SET status=?,reviewed_at=? WHERE id=?",("accepted" if action=="accept" else "rejected",now(),candidate_id))
            c.execute("UPDATE research_house_status SET status='in_progress',updated_at=? WHERE property_id=?",(now(),candidate["property_id"]))
            result=research_snapshot(c)
        return jsonify(ok=True,**result)
    @app.post("/api/fields")
    def save_field():
        x=request.get_json(silent=True) or {}
        if not isinstance(x,dict):return jsonify(error="Invalid field edit"),400
        try:
            with db() as c:
                sha,d=state(c)
                local=[dict(a) for a in c.execute("SELECT asset_sha AS sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
                relational.build(c,sha,d,rows(d),local)
                relational.edit(c,sha,x)
                result=relational.read(c,sha,d,rows(d),local)
                row=next(r for r in result["rows"] if r["id"]==x["record_id"])
            return jsonify(ok=True,row=row)
        except (ValueError,TypeError,KeyError) as e:return jsonify(error=str(e)[:300]),400
    @app.post("/api/field-definitions")
    def new_field():
        x=request.get_json(silent=True) or {}
        try:
            with db() as c:
                relational.add_field(c,str(x.get("key","")),str(x.get("label","")),str(x.get("group","Custom")),x.get("type"))
                return jsonify(ok=True,fields=relational.fields(c))
        except (ValueError,sqlite3.IntegrityError,AttributeError) as e:return jsonify(error="Invalid or duplicate field"),400
    @app.post("/api/media/upload")
    def upload_media():
        f=request.files.get("file");scope=request.form.get("scope");subject=request.form.get("scope_id")
        if not f or scope not in ("record","model","builder","community") or not subject:return jsonify(error="Choose media and its association"),400
        content=f.read(20*1024*1024+1)
        mime,ext=file_type(content)
        if len(content)>20*1024*1024 or mime not in ("application/pdf","image/png","image/jpeg","image/webp"):return jsonify(error="Use PDF, PNG, JPEG or WebP up to 20 MB"),400
        digest=hashlib.sha256(content).hexdigest();name=Path(f.filename or ("media"+ext)).name[:250]
        with db() as c:
            sha,d=state(c)
            allowed={"record":{r["id"] for r in rows(d)},"model":{m["model_id"] for m in d["models"]},"builder":{b["builder_id"] for b in d["builders"]},"community":{research_v5.COMMUNITY_ID}}
            if subject not in allowed[scope]:return jsonify(error="Unknown media association"),400
            media_storage.insert(c,digest,name,content,mime,app.config)
            c.execute("INSERT INTO r_user_document(scope,scope_id,title,kind,asset_sha,created_at) VALUES(?,?,?,?,?,?)",(scope,subject,name,"photo" if mime.startswith("image/") else "document",digest,now()))
        return jsonify(ok=True,sha=digest)
    @app.post("/api/model-media")
    def link_model_media():
        x=request.get_json(silent=True) or {}
        try:
            model_id=str(x.get("model_id") or "").strip()
            title=str(x.get("title") or "").strip()
            media_url=source_url(x.get("url"))
            original_url=source_url(x.get("source_url"))
            kind=x.get("kind") or "photo"
            if not model_id or len(title)>250 or not title:raise ValueError("Add a short image title")
            if kind not in ("photo","showhome_photo","rendering"):raise ValueError("Choose a photo, showhome photo or rendering")
            if urlsplit(media_url).scheme!="https" or PurePosixPath(urlsplit(media_url).path).suffix.lower() not in (".jpg",".jpeg",".png",".webp",".svg"):
                raise ValueError("Use a direct HTTPS link to a JPG, PNG, WebP or SVG image")
            with db() as c:
                sha,d=state(c)
                if not any(m.get("model_id")==model_id for m in d.get("models",[])):
                    return jsonify(error="Unknown model"),404
                relational.build(c,sha,d,rows(d),[])
                official={domain_key(r[0]) for r in c.execute("SELECT url FROM r_document WHERE version=? AND scope='model' AND scope_id=? AND kind='model_gallery' AND url IS NOT NULL",(sha,model_id))}
                accepted=official | ({"qualico.com"} if "nuvistahomes.com" in official else set())
                if accepted and domain_key(original_url) not in accepted:
                    raise ValueError("Use an image source page from the model’s official builder site")
                if PurePosixPath(urlsplit(media_url).path).suffix.lower()==".svg":
                    media_host=(urlsplit(media_url).hostname or "").lower().rstrip(".")
                    trusted_svg=(domain_key(media_url) in accepted or ("baywesthomes.com" in accepted and media_host.endswith(".blob.core.windows.net")))
                    if not trusted_svg:
                        raise ValueError("Use an SVG hosted by the model’s official builder")
                doc_id="model-image:"+secrets.token_hex(12)
                c.execute("INSERT INTO r_document(version,id,scope,scope_id,title,kind,url,asset_sha,state) VALUES(?,?,?,?,?,?,?,?,?)",(sha,doc_id,"model",model_id,title,kind,media_url,None,"model_media_source:"+original_url))
                c.execute("INSERT INTO user_model_media VALUES(?,?,?,?,?,?,?)",(doc_id,model_id,title,kind,media_url,original_url,now()))
                local=[dict(a) for a in c.execute("SELECT asset_sha AS sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
                normalized=relational.read(c,sha,d,rows(d),local)
                docs=[a for a in normalized["documents"] if a.get("id")==doc_id]
            return jsonify(ok=True,document=docs[0] if docs else None)
        except (ValueError,TypeError,KeyError) as e:return jsonify(error=str(e)[:300]),400
    @app.post("/api/models/<model_id>/photos/upload")
    def upload_model_photos(model_id):
        files=request.files.getlist("files")
        if not files or len(files)>50:return jsonify(error="Choose up to 50 model photos at a time"),400
        prepared=[];total=0
        for f in files:
            content=f.read(20*1024*1024+1)
            total+=len(content)
            mime,ext=file_type(content)
            if len(content)>20*1024*1024 or mime not in ("image/png","image/jpeg","image/webp"):
                return jsonify(error="Use JPEG, PNG or WebP photos up to 20 MB each"),400
            if total>80*1024*1024:return jsonify(error="Photos in one upload must total 80 MB or less. Upload a smaller batch."),400
            prepared.append((f,content,mime,ext,hashlib.sha256(content).hexdigest()))
        stamp=now();added=0;duplicates=0
        with db() as c:
            sha,d=state(c)
            if not any(m.get("model_id")==model_id for m in d.get("models",[])):return jsonify(error="Unknown model"),404
            relational.build(c,sha,d,rows(d),[])
            existing={r[0] for r in c.execute("SELECT url FROM user_model_media WHERE model_id=?",(model_id,))}
            normalized=relational.read(c,sha,d,rows(d),[])
            model_record_ids={r["id"] for r in normalized.get("rows",[]) if r.get("model_id")==model_id}
            for doc in normalized.get("documents",[]):
                if (doc.get("scope")=="model" and doc.get("scope_id")==model_id) or (doc.get("scope")=="record" and doc.get("scope_id") in model_record_ids):
                    if doc.get("url"):existing.add(doc["url"])
                    if doc.get("asset_sha"):existing.add("/media/"+doc["asset_sha"])
            for f,content,mime,ext,digest in prepared:
                image_url="/media/"+digest
                if image_url in existing:duplicates+=1;continue
                media_storage.insert(c,digest,Path(f.filename or ("model-photo"+ext)).name[:250],content,mime,app.config)
                photo_id="model-image:"+secrets.token_hex(12);title=Path(f.filename or "Model photo").stem[:250] or "Model photo"
                c.execute("INSERT INTO user_model_media(id,model_id,title,kind,url,source_url,created_at) VALUES(?,?,?,?,?,?,?)",(photo_id,model_id,title,"photo",image_url,"",stamp))
                c.execute("INSERT OR IGNORE INTO r_document(version,id,scope,scope_id,title,kind,url,asset_sha,state) VALUES(?,?,?,?,?,?,?,NULL,?)",(sha,photo_id,"model",model_id,title,"photo",image_url,"model_media_source:"))
                existing.add(image_url);added+=1
        return jsonify(ok=True,added=added,duplicates=duplicates),201
    @app.post("/api/models/<model_id>/photos/scrape")
    def scrape_model_photos(model_id):
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or not isinstance(payload.get("url"),str):return jsonify(error="Enter a public model or builder page URL"),400
        try:source=exa_listing_import.validate_page_url(payload["url"])
        except exa_listing_import.ExaImportError as exc:return jsonify(error=str(exc)),400
        key=str(app.config.get("EXA_API_KEY") or "").strip()
        if not key:return jsonify(error="Exa is not configured on the app server"),503
        stamp=now();added=0;duplicates=0
        with db() as c:
            sha,d=state(c)
            model=next((r for r in rows(d) if r.get("category")=="Model" and r.get("model_id")==model_id),None)
            if not model:return jsonify(error="Unknown model"),404
            known_domains={domain_key(url) for url in [model.get("link")] if safe_url(url)}
            known_domains.update(domain_key(r[0]) for r in c.execute("SELECT url FROM r_document WHERE version=? AND scope='model' AND scope_id=? AND kind='model_gallery' AND url IS NOT NULL",(sha,model_id)) if safe_url(r[0]))
            if known_domains and domain_key(source) not in known_domains:
                return jsonify(error="Use this model’s official builder page as the photo source"),400
            existing={r[0] for r in c.execute("SELECT url FROM user_model_media WHERE model_id=?",(model_id,))}
            normalized=relational.read(c,sha,d,rows(d),[])
            model_record_ids={r["id"] for r in normalized.get("rows",[]) if r.get("model_id")==model_id}
            for doc in normalized.get("documents",[]):
                if (doc.get("scope")=="model" and doc.get("scope_id")==model_id) or (doc.get("scope")=="record" and doc.get("scope_id") in model_record_ids):
                    if doc.get("url"):existing.add(doc["url"])
                    if doc.get("asset_sha"):existing.add("/media/"+doc["asset_sha"])
        try:extracted=exa_listing_import.fetch_listing(key,source,require_identity=False)
        except exa_listing_import.ExaImportError as exc:return jsonify(error=str(exc)),502
        scraped=extracted.get("photos") or []
        if not scraped:return jsonify(error="Exa could not find usable model photos on that page. Try the official model page or another builder page."),422
        with db() as c:
            sha,d=state(c)
            if not any(m.get("model_id")==model_id for m in d.get("models",[])):return jsonify(error="Unknown model"),404
            relational.build(c,sha,d,rows(d),[])
            for photo in scraped[:50]:
                image_url=photo.get("url") if isinstance(photo,dict) else None
                if not isinstance(image_url,str) or not image_url.startswith("https://") or not safe_url(image_url) or image_url==source:continue
                if image_url in existing:duplicates+=1;continue
                title=str((photo.get("alt") if isinstance(photo,dict) else "") or "Builder model photo")[:250]
                photo_id="model-image:"+secrets.token_hex(12)
                c.execute("INSERT OR IGNORE INTO user_model_media(id,model_id,title,kind,url,source_url,created_at) VALUES(?,?,?,?,?,?,?)",(photo_id,model_id,title,"photo",image_url,source,stamp))
                if c.execute("SELECT changes()").fetchone()[0]:
                    c.execute("INSERT OR IGNORE INTO r_document(version,id,scope,scope_id,title,kind,url,asset_sha,state) VALUES(?,?,?,?,?,?,?,NULL,?)",(sha,photo_id,"model",model_id,title,"photo",image_url,"model_media_source:"+source));added+=1;existing.add(image_url)
                else:duplicates+=1
            if not added and not duplicates:return jsonify(error="Exa did not return usable model photo links",found=len(scraped)),422
        return jsonify(ok=True,source_url=source,found=len(scraped),added=added,duplicates=duplicates),201
    @app.delete("/api/models/<model_id>/photos/<photo_id>")
    def delete_model_photo(model_id,photo_id):
        with db() as c:
            sha=active(c)
            photo=c.execute("SELECT url FROM user_model_media WHERE id=? AND model_id=?",(photo_id,model_id)).fetchone()
            if not photo:return jsonify(error="Added model photo not found"),404
            c.execute("DELETE FROM user_model_media WHERE id=? AND model_id=?",(photo_id,model_id))
            c.execute("DELETE FROM r_document WHERE version=? AND id=? AND scope='model' AND scope_id=?",(sha,photo_id,model_id))
            c.execute("DELETE FROM model_default_photos WHERE model_id=? AND image_url=?",(model_id,photo["url"]))
        return jsonify(ok=True)
    @app.put("/api/models/<model_id>/default-photo")
    def set_model_default_photo(model_id):
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or (payload.get("url") is not None and (not isinstance(payload["url"],str) or len(payload["url"])>2048)):
            return jsonify(error="Choose a valid saved model photo"),400
        chosen=(payload.get("url") or "").strip();actor=session.get("display_name") or "Signed-in user";stamp=now()
        with db() as c:
            c.execute("BEGIN IMMEDIATE");sha,d=state(c)
            if not any(m.get("model_id")==model_id for m in d.get("models",[])):return jsonify(error="Unknown model"),404
            if chosen:
                normalized=relational.read(c,sha,d,rows(d),[])
                model_records={r["id"] for r in normalized.get("rows",[]) if r.get("model_id")==model_id}
                allowed=set()
                for doc in normalized.get("documents",[]):
                    if (doc.get("scope")=="model" and doc.get("scope_id")==model_id) or (doc.get("scope")=="record" and doc.get("scope_id") in model_records):
                        if doc.get("url"):allowed.add(doc["url"])
                        if doc.get("asset_sha"):allowed.add("/media/"+doc["asset_sha"])
                for doc in c.execute("SELECT asset_sha FROM r_user_document WHERE scope='model' AND scope_id=?",(model_id,)):
                    allowed.add("/media/"+doc[0])
                if chosen not in allowed:return jsonify(error="That image is not among this model’s saved photos"),409
                c.execute("INSERT INTO model_default_photos(model_id,image_url,updated_by_name,updated_at) VALUES(?,?,?,?) ON CONFLICT(model_id) DO UPDATE SET image_url=excluded.image_url,updated_by_name=excluded.updated_by_name,updated_at=excluded.updated_at",(model_id,chosen,actor,stamp))
            else:c.execute("DELETE FROM model_default_photos WHERE model_id=?",(model_id,))
        return jsonify(ok=True,model_id=model_id,image_url=chosen or None)
    @app.get("/media/<sha>")
    def view_media(sha):
        if not re.fullmatch("[0-9a-f]{64}",sha):abort(404)
        with db() as c:r=c.execute("SELECT name,data FROM assets WHERE sha=?",(sha,)).fetchone()
        # Imported listing photos may have a live object in the content-addressed
        # media bucket even if an older cleanup removed their SQLite metadata row.
        # The SHA is the object key and asset_bytes verifies the contents against it.
        data=asset_bytes(sha,r)
        mime,_=file_type(data)
        # Only inert raster images are displayed inline; PDF/SVG/other data download as attachments.
        inline=mime in ("image/png","image/jpeg","image/webp")
        filename=PurePosixPath(r["name"]).name if r else sha
        return send_file(io.BytesIO(data),mimetype=mime if inline else "application/octet-stream",as_attachment=not inline,download_name=filename)
    @app.get("/export/research")
    def export_research():
        with db() as c:
            result=research_snapshot(c)
            result.update(format="Harmony house research queue",exported_at=now())
        return send_file(io.BytesIO(dump(result).encode()),mimetype="application/json",as_attachment=True,download_name="Harmony-house-research.json")
    @app.get("/export/structured")
    def export_structured():
        with db() as c:
            sha,d=state(c)
            local=[dict(a) for a in c.execute("SELECT asset_sha AS sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
            result=relational.read(c,sha,d,rows(d),local)
            result["sources"]=d["sources"]
            result["edit_history"]=[dict(a) for a in c.execute("SELECT * FROM r_edits ORDER BY id")]
        return send_file(io.BytesIO(dump(result).encode()),mimetype="application/json",as_attachment=True,download_name="Harmony-structured-export.json")
    @app.post("/api/notes")
    def save_notes():
        x=request.get_json(silent=True) or {}; rid=x.get("record_id"); reviewer=x.get("reviewer")
        if not isinstance(rid,str) or len(rid)>500 or reviewer not in ("Shaun","Amy","Sabrina"): return jsonify(error="Invalid record or reviewer"),400
        note=x.get("notes",""); extra=x.get("extras")
        if not isinstance(note,str) or len(note)>10000 or (extra is not None and (num(extra) is None or extra>10000000)): return jsonify(error="Invalid notes or cost"),400
        with db() as c:
            sha,d=state(c)
            if not any(r["id"]==rid for r in rows(d)):return jsonify(error="Unknown record"),404
            c.execute("INSERT INTO notes VALUES(?,?,?,?,?,?) ON CONFLICT(record_id,reviewer) DO UPDATE SET favourite=excluded.favourite,notes=excluded.notes,extras=excluded.extras,updated_at=excluded.updated_at",(rid,reviewer,int(x.get("favourite") is True),note,extra,now()))
        return jsonify(ok=True)
    @app.post("/api/model-preferences")
    def save_model_preferences():
        x=request.get_json(silent=True) or {}; model_id=x.get("model_id"); reviewer=x.get("reviewer")
        if not isinstance(model_id,str) or len(model_id)>500 or reviewer not in ("Shaun","Amy","Sabrina"): return jsonify(error="Invalid model or reviewer"),400
        try: priority=int(x.get("priority",0))
        except (TypeError,ValueError): return jsonify(error="Priority must be between 0 and 5"),400
        comment=x.get("comment","")
        if priority<0 or priority>5 or not isinstance(comment,str) or len(comment)>5000:return jsonify(error="Invalid priority or comment"),400
        with db() as c:
            sha,d=state(c)
            if model_id not in {m.get("model_id") for m in d["models"]}:return jsonify(error="Unknown model"),404
            c.execute("INSERT INTO model_preferences VALUES(?,?,?,?,?,?) ON CONFLICT(model_id,reviewer) DO UPDATE SET favourite=excluded.favourite,priority=excluded.priority,comment=excluded.comment,updated_at=excluded.updated_at",(model_id,reviewer,int(x.get("favourite") is True),priority,comment,now()))
            prefs=[dict(x) for x in c.execute("SELECT * FROM model_preferences WHERE model_id=? ORDER BY reviewer",(model_id,))]
        return jsonify(ok=True,preferences=prefs)
    @app.get("/api/comments")
    def get_comments():
        entity_type=request.args.get("entity_type","");entity_id=request.args.get("entity_id","")
        if entity_type not in ("model","builder","record","property","community","contact","home_property","listing","property_review","build_project","offer") or not entity_id:return jsonify(error="Choose a valid comment location"),400
        with db() as c:
            sha,d=state(c)
            if not valid_comment_target(c,sha,d,entity_type,entity_id):return jsonify(error="Comment location not found"),404
            comments=list_comment_payloads(c,entity_type,entity_id)
        return jsonify(comments=comments,current_user=session.get("display_name"))
    @app.post("/api/comments")
    def create_comment():
        entity_type=request.form.get("entity_type","");entity_id=request.form.get("entity_id","");body=request.form.get("body","").strip()
        contact_id=request.form.get("contact_id","").strip()
        if entity_type=="contact":contact_id=entity_id
        files=[f for f in request.files.getlist("files") if f and f.filename]
        if entity_type not in ("model","builder","record","property","community","contact","home_property","listing","property_review","build_project","offer") or not entity_id:return jsonify(error="Choose a valid comment location"),400
        if len(body)>5000:return jsonify(error="Comments must be 5,000 characters or less"),400
        if not body and not files:return jsonify(error="Write a comment or attach a file"),400
        if len(contact_id)>500:return jsonify(error="Invalid contact link"),400
        max_files=50 if entity_type=="home_property" else COMMENT_FILE_COUNT
        if len(files)>max_files:return jsonify(error=f"Attach up to {max_files} files per comment"),400
        author_name=session.get("display_name")
        if author_name not in FAMILY_MEMBERS:return jsonify(error="Sign in again and choose your name"),401
        try:
            prepared=[];total=0
            for f in files:
                content=f.read(COMMENT_FILE_LIMIT+1);total+=len(content)
                mime,ext=file_type(content)
                if len(content)>COMMENT_FILE_LIMIT:raise ValueError("Each attachment must be 20 MB or smaller")
                if total>80*1024*1024:raise ValueError("Attachments must total 80 MB or less")
                if mime not in ("application/pdf","image/png","image/jpeg","image/webp"):raise ValueError("Use PDF, PNG, JPEG or WebP files")
                name=Path(f.filename or ("attachment"+ext)).name[:250]
                prepared.append((hashlib.sha256(content).hexdigest(),name,mime,len(content),content))
            comment_id=secrets.token_urlsafe(18);created=now()
            with db() as c:
                sha,d=state(c)
                if not valid_comment_target(c,sha,d,entity_type,entity_id):return jsonify(error="Comment location not found"),404
                if contact_id and not c.execute("SELECT 1 FROM contacts WHERE id=?",(contact_id,)).fetchone():return jsonify(error="Contact not found"),404
                c.execute("INSERT INTO comments VALUES(?,?,?,?,?,?,?,?,NULL,NULL)",(comment_id,entity_type,entity_id,author_name.casefold(),author_name,body,created,created))
                if contact_id:c.execute("INSERT INTO comment_contacts(comment_id,contact_id) VALUES(?,?)",(comment_id,contact_id))
                for digest,name,mime,size,content in prepared:
                    media_storage.insert(c,digest,name,content,mime,app.config)
                    c.execute("INSERT INTO comment_attachments(comment_id,asset_sha,name,mime,size,created_at) VALUES(?,?,?,?,?,?)",(comment_id,digest,name,mime,size,created))
                item=comment_payload(c,c.execute("SELECT * FROM comments WHERE id=?",(comment_id,)).fetchone())
            return jsonify(comment=item),201
        except ValueError as e:return jsonify(error=str(e)),400
    @app.put("/api/comments/<comment_id>")
    def edit_comment(comment_id):
        x=request.get_json(silent=True) or {};body=x.get("body");contact_id=x.get("contact_id");expected_updated_at=x.get("expected_updated_at")
        if not isinstance(body,str) or not body.strip() or len(body)>5000:return jsonify(error="Write a comment of 5,000 characters or less"),400
        if contact_id is not None and not isinstance(contact_id,str):return jsonify(error="Invalid contact link"),400
        if isinstance(contact_id,str) and len(contact_id)>500:return jsonify(error="Invalid contact link"),400
        editor=session.get("display_name")
        if editor not in FAMILY_MEMBERS:return jsonify(error="Sign in again and choose your name"),401
        with db() as c:
            row=c.execute("SELECT * FROM comments WHERE id=?",(comment_id,)).fetchone()
            if not row:return jsonify(error="Comment not found"),404
            if expected_updated_at is not None and expected_updated_at!=row["updated_at"]:return jsonify(error="This comment changed while you were editing. Keep your draft, cancel, and reload the latest version before saving."),409
            if row["entity_type"]=="contact":contact_id=row["entity_id"]
            if contact_id is not None:
                contact_id=contact_id.strip()
                if contact_id and not c.execute("SELECT 1 FROM contacts WHERE id=?",(contact_id,)).fetchone():return jsonify(error="Contact not found"),404
            edited=now()
            c.execute("UPDATE comments SET body=?,updated_at=?,edited_by_id=?,edited_by_name=? WHERE id=?",(body.strip(),edited,editor.casefold(),editor,comment_id))
            if contact_id is not None:
                c.execute("DELETE FROM comment_contacts WHERE comment_id=?",(comment_id,))
                if contact_id:c.execute("INSERT INTO comment_contacts(comment_id,contact_id) VALUES(?,?)",(comment_id,contact_id))
            item=comment_payload(c,c.execute("SELECT * FROM comments WHERE id=?",(comment_id,)).fetchone())
        return jsonify(comment=item)
    @app.post("/api/import")
    def upload():
        f=request.files.get("catalogue")
        if not f: return jsonify(error="Choose a JSON catalogue or research ZIP"),400
        raw=f.read(MAX_FILE+1); assets=[]
        try:
            if len(raw)>MAX_FILE: raise ValueError("File too large")
            if zipfile.is_zipfile(io.BytesIO(raw)):
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    names=z.namelist()
                    candidates=[n for n in names if PurePosixPath(n).name.startswith("Harmony-Property-Catalogue") and n.endswith(".json")]
                    if len(candidates)!=1:raise ValueError("ZIP must contain exactly one Harmony catalogue JSON")
                    if sum(i.file_size for i in z.infolist())>MAX_FILE or len(names)>500: raise ValueError("ZIP exceeds expanded size or file count limit")
                    jsonraw=z.read(candidates[0]); d=json.loads(jsonraw)
                    for a in d.get("packaged_original_assets",[]):
                        name=a.get("local_path_in_zip")
                        if not isinstance(name,str) or not name.startswith("original_assets/") or ".." in PurePosixPath(name).parts or name not in names:raise ValueError("Invalid or missing manifest asset")
                        if PurePosixPath(name).suffix.lower() not in (".pdf",".png",".jpg",".jpeg",".webp"):raise ValueError("Unsupported asset")
                        data=z.read(name)
                        if hashlib.sha256(data).hexdigest()!=a.get("sha256"):raise ValueError("Asset checksum mismatch")
                        assets.append((name,data))
            else: jsonraw=raw;d=json.loads(raw)
            with db() as c:
                sha=import_data(c,d,jsonraw,Path(f.filename or "catalogue").name,assets)
            return jsonify(ok=True,sha=sha,assets=len(assets),models=len(d["models"]),observations=len(d["web_inventory_observations"]))
        except (ValueError,TypeError,KeyError,UnicodeError,zipfile.BadZipFile,RuntimeError) as e:return jsonify(error=str(e)[:300]),400
    @app.post("/api/activate")
    def activate():
        sha=(request.get_json(silent=True) or {}).get("sha")
        with db() as c:
            if not isinstance(sha,str) or not c.execute("SELECT 1 FROM catalogues WHERE sha=?",(sha,)).fetchone():return jsonify(error="Unknown version"),404
            c.execute("UPDATE settings SET value=? WHERE key='active'",(sha,))
        return jsonify(ok=True)
    @app.get("/export/catalogue")
    def export_catalogue():
        with db() as c:raw=c.execute("SELECT raw FROM catalogues WHERE sha=?",(active(c),)).fetchone()[0]
        return send_file(io.BytesIO(raw),mimetype="application/json",as_attachment=True,download_name="Harmony-catalogue.json")
    @app.get("/export/notes")
    def export_notes():
        with db() as c: data=[dict(x) for x in c.execute("SELECT * FROM notes")]
        return send_file(io.BytesIO(dump(data).encode()),mimetype="application/json",as_attachment=True,download_name="Munzil-notes.json")
    @app.get("/asset/<sha>")
    def asset(sha):
        if not re.fullmatch("[0-9a-f]{64}",sha):abort(404)
        with db() as c: r=c.execute("SELECT name,data FROM assets WHERE sha=?",(sha,)).fetchone()
        if not r:abort(404)
        data=asset_bytes(sha,r)
        # Attachment download only; never serve user-provided active content inline.
        return send_file(io.BytesIO(data),mimetype="application/octet-stream",as_attachment=True,download_name=PurePosixPath(r["name"]).name)
    @app.get("/purchase-media/<sha>")
    def purchase_media(sha):
        if not re.fullmatch("[0-9a-f]{64}",sha):abort(404)
        with db() as c:r=c.execute("SELECT name,data FROM assets WHERE sha=?",(sha,)).fetchone()
        data=asset_bytes(sha,r)
        mime,ext=file_type(data)
        if mime not in ("image/jpeg","image/png","image/webp"):abort(404)
        filename=PurePosixPath(r["name"]).name if r else sha+{"image/jpeg":".jpg","image/png":".png","image/webp":".webp"}[mime]
        response=make_response(send_file(io.BytesIO(data),mimetype=mime,as_attachment=False,download_name=filename))
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Cache-Control"]="private, max-age=86400"
        return response
    return app

# Test runner sets HARMONY_TEST before import; production always fails closed.
app=None if os.environ.get("HARMONY_TEST")=="1" else create_app()
