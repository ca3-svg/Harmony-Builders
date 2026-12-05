import os, json, sqlite3, hashlib, hmac, secrets, io, zipfile, re
import ipaddress
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from contextlib import contextmanager
from urllib.parse import urlsplit
from flask import Flask, request, session, redirect, url_for, render_template, jsonify, abort, send_file, make_response
import relational, research_v5, configurator
from media_cache import file_type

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
def parse_seed():
    from seed import catalogue
    return catalogue()
def create_app(config=None):
    app=Flask(__name__)
    app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY"), APP_PASSWORD=os.environ.get("APP_PASSWORD"),
        DATA_DIR=os.environ.get("DATA_DIR", str(ROOT/"data")), MAX_CONTENT_LENGTH=MAX_FILE,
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
            conn.execute("INSERT OR IGNORE INTO assets VALUES(?,?,?)",(digest,name,data))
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
        """)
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
        if not c.execute("SELECT 1 FROM settings WHERE key='active'").fetchone():
            d=parse_seed(); import_data(c,d,dump(d).encode(),"Starter index; import full research ZIP")
        relational.schema(c)
        configurator.schema(c)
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
        return render_template("index.html",csrf=session["csrf"],initial_view=view,entity_id=entity_id or "")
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
    @app.get("/compare")
    def compare_page(): return catalogue_page("compare")
    @app.get("/records")
    def records_page(): return catalogue_page("records")
    @app.get("/favorites")
    def favorites_page(): return catalogue_page("favorites")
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
                cfg=configurator.create(c,snap,x.get("name"),x.get("preset","preferred"),copy,duplicate)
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
    def contact_payload(c,row):
        result=dict(row)
        result["links"]=[dict(x) for x in c.execute("SELECT category,label,url FROM contact_links WHERE contact_id=? ORDER BY id",(row["id"],))]
        result["entities"]=[dict(x) for x in c.execute("SELECT entity_type,entity_id FROM contact_entities WHERE contact_id=? ORDER BY entity_type,entity_id",(row["id"],))]
        result["comment_count"]=c.execute("SELECT COUNT(DISTINCT comments.id) FROM comments LEFT JOIN comment_contacts ON comment_contacts.comment_id=comments.id WHERE comments.entity_type='contact' AND comments.entity_id=? OR comment_contacts.contact_id=?",(row["id"],row["id"])).fetchone()[0]
        result["merged_contacts"]=[dict(json.loads(x["source_snapshot"]),merged_by_name=x["merged_by_name"],merged_at=x["merged_at"]) for x in c.execute("SELECT source_snapshot,merged_by_name,merged_at FROM contact_merge_history WHERE kept_contact_id=? ORDER BY merged_at DESC",(row["id"],))]
        return result
    def contacts_payload(c,entity_type=None,entity_id=None):
        if entity_type and entity_id:
            rows=c.execute("SELECT p.* FROM contacts p JOIN contact_entities e ON e.contact_id=p.id WHERE e.entity_type=? AND e.entity_id=? ORDER BY p.name COLLATE NOCASE",(entity_type,entity_id))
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
            if kind not in ("builder","model","property") or not isinstance(eid,str) or not eid:raise ValueError("Choose a valid builder, model, or property")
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
    def save_contact_entities(c,contact_id,entities,sha,d):
        for kind,eid in entities:
            if not valid_comment_target(c,sha,d,kind,eid):raise ValueError("A linked builder, model, or property could not be found")
        c.execute("DELETE FROM contact_entities WHERE contact_id=?",(contact_id,))
        c.executemany("INSERT INTO contact_entities(contact_id,entity_type,entity_id) VALUES(?,?,?)",[(contact_id,kind,eid) for kind,eid in entities])
    def save_contact_links(c,contact_id,links):
        c.execute("DELETE FROM contact_links WHERE contact_id=?",(contact_id,))
        c.executemany("INSERT INTO contact_links(contact_id,category,label,url) VALUES(?,?,?,?)",[(contact_id,category,label,url) for category,label,url in links])
    @app.get("/api/contacts")
    def get_contacts():
        entity_type=request.args.get("entity_type");entity_id=request.args.get("entity_id")
        if bool(entity_type)!=bool(entity_id):return jsonify(error="Choose both a link type and id"),400
        if entity_type and entity_type not in ("builder","model","property"):return jsonify(error="Contacts can be linked to builders, models, or properties"),400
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
            c.execute("DELETE FROM assets WHERE sha NOT IN (SELECT asset_sha FROM catalogue_assets) AND sha NOT IN (SELECT asset_sha FROM comment_attachments) AND sha NOT IN (SELECT asset_sha FROM r_document WHERE asset_sha IS NOT NULL) AND sha NOT IN (SELECT asset_sha FROM r_user_document WHERE asset_sha IS NOT NULL)")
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
            return jsonify(meta=meta,builders=d["builders"],models=d["models"],sources=d["sources"],questions=d["open_questions"],assets=d["web_asset_manifest"],local_assets=local,versions=versions,notes=notes,model_preferences=model_preferences,comments=list_comment_payloads(c),contacts=contacts_payload(c),current_user=session.get("display_name"),lots=d["lot_candidates"],specs=d["specification_sets"],terms=d["builder_purchase_terms"],preferences=d["preference_observations"],decision_evidence=d["web_decision_evidence"],counts={k:len(v) for k,v in d.items()},**normalized)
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
            c.execute("INSERT OR IGNORE INTO assets VALUES(?,?,?)",(digest,name,content))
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
    @app.get("/media/<sha>")
    def view_media(sha):
        if not re.fullmatch("[0-9a-f]{64}",sha):abort(404)
        with db() as c:r=c.execute("SELECT name,data FROM assets WHERE sha=?",(sha,)).fetchone()
        if not r:abort(404)
        mime,_=file_type(r["data"])
        # Only inert raster images are displayed inline; PDF/SVG/other data download as attachments.
        inline=mime in ("image/png","image/jpeg","image/webp")
        return send_file(io.BytesIO(r["data"]),mimetype=mime if inline else "application/octet-stream",as_attachment=not inline,download_name=PurePosixPath(r["name"]).name)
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
        if entity_type not in ("model","builder","record","property","community","contact") or not entity_id:return jsonify(error="Choose a valid comment location"),400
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
        if entity_type not in ("model","builder","record","property","community","contact") or not entity_id:return jsonify(error="Choose a valid comment location"),400
        if len(body)>5000:return jsonify(error="Comments must be 5,000 characters or less"),400
        if not body and not files:return jsonify(error="Write a comment or attach a file"),400
        if len(contact_id)>500:return jsonify(error="Invalid contact link"),400
        if len(files)>COMMENT_FILE_COUNT:return jsonify(error="Attach up to five files per comment"),400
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
                    c.execute("INSERT OR IGNORE INTO assets VALUES(?,?,?)",(digest,name,content))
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
        return send_file(io.BytesIO(dump(data).encode()),mimetype="application/json",as_attachment=True,download_name="Harmony-family-notes.json")
    @app.get("/asset/<sha>")
    def asset(sha):
        if not re.fullmatch("[0-9a-f]{64}",sha):abort(404)
        with db() as c: r=c.execute("SELECT name,data FROM assets WHERE sha=?",(sha,)).fetchone()
        if not r:abort(404)
        # Attachment download only; never serve user-provided active content inline.
        return send_file(io.BytesIO(r["data"]),mimetype="application/octet-stream",as_attachment=True,download_name=PurePosixPath(r["name"]).name)
    return app

# Test runner sets HARMONY_TEST before import; production always fails closed.
app=None if os.environ.get("HARMONY_TEST")=="1" else create_app()
