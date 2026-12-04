import os, json, sqlite3, hashlib, hmac, secrets, io, zipfile, re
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
        CREATE TABLE IF NOT EXISTS login_guard(id INTEGER PRIMARY KEY CHECK(id=1), failures INTEGER, until_ts REAL);
        """)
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
    # Private data routes require the family session. The login shell may load local static assets anonymously.
    @app.before_request
    def authorize():
        if request.endpoint in ("login","health","static"): return
        if not session.get("auth"):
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
                    c.execute("DELETE FROM login_guard")
                    session.clear(); session["auth"]=True; session["csrf"]=secrets.token_urlsafe(32)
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
    def builder_page(builder_id): return catalogue_page("builder-detail",builder_id)
    @app.get("/models")
    def models_page(): return catalogue_page("models")
    @app.get("/compare")
    def compare_page(): return catalogue_page("compare")
    @app.get("/records")
    def records_page(): return catalogue_page("records")
    @app.get("/favorites")
    def favorites_page(): return catalogue_page("favorites")
    @app.get("/models/<model_id>")
    def model_page(model_id): return catalogue_page("model-detail",model_id)
    @app.get("/properties/<property_id>")
    def property_page(property_id): return catalogue_page("property-detail",property_id)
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
    @app.get("/api/catalogue")
    def get_catalogue():
        with db() as c:
            sha,d=state(c)
            meta=dict(c.execute("SELECT sha,imported_at,version,label FROM catalogues WHERE sha=?",(sha,)).fetchone())
            versions=[dict(x) for x in c.execute("SELECT sha,imported_at,version,label FROM catalogues ORDER BY imported_at DESC")]
            local=[{"sha":x["asset_sha"],"name":x["name"]} for x in c.execute("SELECT asset_sha,name FROM catalogue_assets WHERE catalogue_sha=?",(sha,))]
            normalized=relational.read(c,sha,d,rows(d),local)
            notes=[dict(x) for x in c.execute("SELECT * FROM notes")]
            # Keep old notes; present an unambiguous legacy identifier as its new qualified ID.
            legacy={}
            for row in normalized["rows"]:legacy.setdefault(row["raw_id"],[]).append(row["id"])
            for note in notes:
                if len(legacy.get(note["record_id"],[]))==1:note["record_id"]=legacy[note["record_id"]][0]
            model_preferences=[dict(x) for x in c.execute("SELECT * FROM model_preferences ORDER BY updated_at DESC")]
            return jsonify(meta=meta,builders=d["builders"],sources=d["sources"],questions=d["open_questions"],assets=d["web_asset_manifest"],local_assets=local,versions=versions,notes=notes,model_preferences=model_preferences,lots=d["lot_candidates"],specs=d["specification_sets"],terms=d["builder_purchase_terms"],preferences=d["preference_observations"],decision_evidence=d["web_decision_evidence"],counts={k:len(v) for k,v in d.items()},**normalized)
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
    @app.get("/media/<sha>")
    def view_media(sha):
        if not re.fullmatch("[0-9a-f]{64}",sha):abort(404)
        with db() as c:r=c.execute("SELECT name,data FROM assets WHERE sha=?",(sha,)).fetchone()
        if not r:abort(404)
        mime,_=file_type(r["data"])
        # Only inert raster images are displayed inline; PDF/SVG/other data download as attachments.
        inline=mime in ("image/png","image/jpeg","image/webp")
        return send_file(io.BytesIO(r["data"]),mimetype=mime if inline else "application/octet-stream",as_attachment=not inline,download_name=PurePosixPath(r["name"]).name)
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
