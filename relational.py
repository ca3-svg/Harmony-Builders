"""Versioned normalized SQLite catalogue. Original JSON remains immutable."""
import json, re, hashlib, datetime
from research_v5 import REVISION,COMMUNITY_ID,community_items,feature_facts
# Field key | user label | group | type | initially visible
FIELD_TEXT="""model|Model|Identity|text|1
address|Address|Identity|text|1
home_type|Dwelling type|Identity|text|0
home_style|Home style|Identity|text|0
mls|MLS number|Identity|text|0
price|Observed price CAD|Costs|money|1
quoted_price_cad|Original quoted price|Costs|money|0
presale_discount_cad|Price discount|Costs|money|0
upgrades_credit_cad|Upgrade credit|Costs|money|0
all_in_move_in_price_cad|Confirmed all-in price|Costs|money|0
gst|GST included|Costs|bool|0
hoa_monthly_cad|HOA monthly CAD|Costs|money|0
garage_type|Garage configuration|Garage|text|1
garage_spaces|Garage car spaces|Garage|number|1
garage_included|Garage included|Garage|bool|0
garage_cost_cad|Garage upgrade CAD|Garage|money|0
garage_width_ft|Garage width ft|Garage|number|0
garage_depth_ft|Garage depth ft|Garage|number|0
garage_widening|Garage widening|Garage|bool|0
garage_heated|Heated garage|Garage|bool|0
garage_door_height_ft|Garage door height ft|Garage|number|0
area|Advertised area sqft|Layout|number|1
beds|Advertised bedrooms|Layout|number|1
baths|Advertised bathrooms|Layout|number|1
storeys|Storeys|Layout|number|0
main_floor_sqft|Main floor sqft|Layout|number|0
upper_floor_sqft|Upper floor sqft|Layout|number|0
office|Office / den|Layout|bool|0
bonus_room|Bonus / family room|Layout|bool|0
main_floor_bedroom|Main-floor bedroom|Layout|bool|0
main_floor_laundry|Main-floor laundry|Layout|bool|0
upper_laundry|Upper-floor laundry|Layout|bool|0
fourth_bedroom|Fourth bedroom option|Layout|bool|0
loft|Loft|Layout|bool|0
loft_sqft|Loft sqft|Layout|number|0
loft_cost_cad|Loft upgrade CAD|Layout|money|0
open_to_below|Open to below|Layout|bool|0
basement_finished|Basement development|Basement / accessibility|bool|0
basement_area_sqft|Basement area sqft|Basement / accessibility|number|0
basement_bedrooms|Basement bedrooms|Basement / accessibility|number|0
basement_development_cost_cad|Basement development CAD|Basement / accessibility|money|0
basement_options|Basement plan options|Basement / accessibility|text|0
basement_ceiling_ft|Foundation / basement height ft|Basement / accessibility|number|0
basement_plumbing_rough_in|Basement plumbing rough-in|Basement / accessibility|bool|0
side_entry|Separate / side entry|Basement / accessibility|bool|0
suite_possible|Suite plan option|Basement / accessibility|bool|0
legal_suite_installed|Approved legal suite|Basement / accessibility|bool|0
accessible_entry|Step-free entrance|Basement / accessibility|bool|0
wet_bar|Wet bar|Kitchen / finishes|bool|0
pantry|Walk-in / walk-through pantry|Kitchen / finishes|bool|0
butlers_pantry|Butler pantry|Kitchen / finishes|bool|0
spice_kitchen|Spice kitchen|Kitchen / finishes|bool|0
executive_kitchen|Executive kitchen|Kitchen / finishes|bool|0
kitchen_options|Kitchen alternatives|Kitchen / finishes|text|0
range_type|Range type|Kitchen / finishes|text|0
kitchen_countertops|Countertop material|Kitchen / finishes|text|0
appliances|Appliances / package|Kitchen / finishes|text|0
flooring|Flooring|Kitchen / finishes|text|0
fireplace|Fireplace|Kitchen / finishes|bool|0
window_coverings|Window coverings|Kitchen / finishes|bool|0
main_ceiling_ft|Main ceiling height ft|Construction|number|0
upper_ceiling_ft|Upper ceiling height ft|Construction|number|0
window_panes|Window glazing panes|Construction|number|0
attic_r_value|Attic R value|Construction|number|0
exterior_wall_r_value|Exterior wall R value|Construction|number|0
basement_wall_r_value|Basement wall R value|Construction|number|0
furnace_efficiency_pct|Furnace efficiency %|Mechanical / energy|number|0
hrv|Heat recovery ventilation|Mechanical / energy|bool|0
tankless_water_heater|Tankless water heater|Mechanical / energy|bool|0
air_conditioning|Air conditioning|Mechanical / energy|bool|0
air_conditioning_cost_cad|Air conditioning upgrade CAD|Mechanical / energy|money|0
electrical_service_amps|Electrical service amps|Mechanical / energy|number|0
ev_rough_in_amps|EV rough-in amps|Mechanical / energy|number|0
solar_rough_in|Solar rough-in|Mechanical / energy|bool|0
bbq_gas_line|BBQ gas line|Mechanical / energy|bool|0
spa_pad|Hot tub pad|Outdoor|bool|0
spa_circuit|Hot tub circuit|Outdoor|bool|0
deck|Deck|Outdoor|bool|0
deck_size|Deck dimensions|Outdoor|text|0
balcony|Balcony|Outdoor|bool|0
landscaping|Landscaping included|Outdoor|bool|0
fencing|Fencing included|Outdoor|bool|0
lot_type|Lot / backing type|Lot|text|1
lot_width_ft|Lot width ft|Lot|number|0
lot_depth_ft|Lot depth ft|Lot|number|0
lot_premium_cad|Lot premium CAD|Lot|money|0
backyard_orientation|Backyard orientation|Lot|text|0
walkout|Actual walkout|Lot|bool|0
walkout_available|Walkout option|Lot|bool|0
possession|Possession|Purchase terms|text|1
availability|Availability|Purchase terms|text|0
deposit_pct|Deposit %|Purchase terms|number|0
leaseback|Leaseback offered|Purchase terms|bool|0
warranty_start|Warranty commencement|Purchase terms|text|0
"""
def builtins():
    return [dict(key=k,label=l,group=g,type=t,visible=v=="1") for k,l,g,t,v in (x.split("|") for x in FIELD_TEXT.strip().splitlines())]
def j(v):return json.dumps(v,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def schema(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS r_versions(sha TEXT PRIMARY KEY REFERENCES catalogues(sha),revision TEXT);
    CREATE TABLE IF NOT EXISTS r_community(id TEXT PRIMARY KEY,name TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS r_builder(version TEXT REFERENCES r_versions(sha) ON DELETE CASCADE,id TEXT,name TEXT NOT NULL,community_id TEXT REFERENCES r_community(id),PRIMARY KEY(version,id));
    CREATE TABLE IF NOT EXISTS r_model(version TEXT,id TEXT,builder_id TEXT,name TEXT NOT NULL,PRIMARY KEY(version,id),FOREIGN KEY(version,builder_id) REFERENCES r_builder(version,id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS r_lot(version TEXT,id TEXT,builder_id TEXT,community_id TEXT REFERENCES r_community(id),payload TEXT NOT NULL,PRIMARY KEY(version,id),FOREIGN KEY(version,builder_id) REFERENCES r_builder(version,id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS r_property(version TEXT,id TEXT,builder_id TEXT,community_id TEXT REFERENCES r_community(id),address TEXT NOT NULL,lot_id TEXT,PRIMARY KEY(version,id),FOREIGN KEY(version,builder_id) REFERENCES r_builder(version,id) ON DELETE CASCADE,FOREIGN KEY(version,lot_id) REFERENCES r_lot(version,id));
    CREATE TABLE IF NOT EXISTS r_record(version TEXT,id TEXT,raw_id TEXT,kind TEXT,builder_id TEXT,model_id TEXT,property_id TEXT,lot_id TEXT,payload TEXT NOT NULL,PRIMARY KEY(version,id),FOREIGN KEY(version,builder_id) REFERENCES r_builder(version,id) ON DELETE CASCADE,FOREIGN KEY(version,model_id) REFERENCES r_model(version,id),FOREIGN KEY(version,property_id) REFERENCES r_property(version,id),FOREIGN KEY(version,lot_id) REFERENCES r_lot(version,id));
    CREATE TABLE IF NOT EXISTS r_source(version TEXT REFERENCES r_versions(sha) ON DELETE CASCADE,id TEXT,payload TEXT NOT NULL,PRIMARY KEY(version,id));
    CREATE TABLE IF NOT EXISTS r_field(key TEXT PRIMARY KEY,label TEXT NOT NULL,grp TEXT NOT NULL,type TEXT NOT NULL,visible INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS r_fact(id INTEGER PRIMARY KEY,version TEXT,record_id TEXT,field_key TEXT REFERENCES r_field(key),value_json TEXT,value_num REAL,value_text TEXT,status TEXT NOT NULL,cost REAL,note TEXT,observed_at TEXT,FOREIGN KEY(version,record_id) REFERENCES r_record(version,id) ON DELETE CASCADE);
    CREATE INDEX IF NOT EXISTS r_fact_field ON r_fact(version,field_key,value_num,value_text);
    CREATE TABLE IF NOT EXISTS r_fact_source(fact_id INTEGER REFERENCES r_fact(id) ON DELETE CASCADE,version TEXT,source_id TEXT,PRIMARY KEY(fact_id,source_id),FOREIGN KEY(version,source_id) REFERENCES r_source(version,id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS r_edits(id INTEGER PRIMARY KEY,record_id TEXT,field_key TEXT REFERENCES r_field(key),value_json TEXT,status TEXT,cost REAL,note TEXT,source_url TEXT,created_at TEXT,action TEXT DEFAULT 'set');
    CREATE INDEX IF NOT EXISTS r_edits_lookup ON r_edits(record_id,field_key,id);
    CREATE TABLE IF NOT EXISTS r_community_topic(id TEXT PRIMARY KEY,community_id TEXT REFERENCES r_community(id),payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS r_document(version TEXT REFERENCES r_versions(sha) ON DELETE CASCADE,id TEXT,scope TEXT,scope_id TEXT,title TEXT,kind TEXT,url TEXT,asset_sha TEXT REFERENCES assets(sha),state TEXT,PRIMARY KEY(version,id));
    CREATE TABLE IF NOT EXISTS r_user_document(id INTEGER PRIMARY KEY,scope TEXT,scope_id TEXT,title TEXT,kind TEXT,asset_sha TEXT REFERENCES assets(sha),created_at TEXT);
    CREATE TABLE IF NOT EXISTS r_media_cache(url TEXT PRIMARY KEY,sha TEXT REFERENCES assets(sha),status TEXT NOT NULL,updated_at TEXT NOT NULL);
    """)
    c.execute("INSERT OR IGNORE INTO r_community VALUES(?,?)",(COMMUNITY_ID,"Harmony, Springbank"))
    for f in builtins():c.execute("INSERT OR IGNORE INTO r_field VALUES(?,?,?,?,?)",(f["key"],f["label"],f["group"],f["type"],f["visible"]))
    for item in community_items():
        c.execute("INSERT INTO r_community_topic VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",(item["id"],COMMUNITY_ID,j(item)))
def fields(c):
    return [dict(key=x[0],label=x[1],group=x[2],type=x[3],visible=bool(x[4])) for x in c.execute("SELECT key,label,grp,type,visible FROM r_field ORDER BY rowid")]
def identity(kind,raw):return kind.lower()+":"+str(raw)
def property_key(builder,address):return "property:"+hashlib.sha256((COMMUNITY_ID+"|"+builder+"|"+re.sub(r"\s+"," ",address.strip().lower())).encode()).hexdigest()[:20]
def norm_value(v,typ):
    if v is None:return None
    if typ=="bool":
        if isinstance(v,bool):return v
        if type(v) is str and v.lower() in ("yes","no","true","false"):return v.lower() in ("yes","true")
        raise ValueError("Expected Yes / No")
    if typ in ("money","number"):
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not 0<=v<1e10:raise ValueError("Expected non-negative number")
        return v
    if isinstance(v,(dict,list)):v=j(v)
    if not isinstance(v,str):v=str(v)
    if len(v)>4000:raise ValueError("Value too long")
    return v
def add_field(c,key,label,grp,typ):
    if not re.fullmatch(r"custom_[a-z0-9_]{2,45}",key) or typ not in ("text","number","money","bool") or not 1<=len(label)<=70 or not 1<=len(grp)<=50:raise ValueError("Invalid custom field")
    c.execute("INSERT INTO r_field VALUES(?,?,?,?,0)",(key,label,grp,typ))
def build(c,sha,d,base_rows,local):
    # A version's normalized projection is reproducible; source catalogues and edits are retained.
    exists=c.execute("SELECT revision FROM r_versions WHERE sha=?",(sha,)).fetchone()
    if exists and exists[0]==REVISION:
        add_local_documents(c,sha,local)
        return
    if exists:
        # Delete in dependency order; do not touch historical user edits or uploaded documents.
        for t in ("r_document","r_fact_source","r_fact","r_record","r_property","r_lot","r_model","r_builder","r_source"):
            c.execute("DELETE FROM "+t+" WHERE version=?",(sha,))
        c.execute("UPDATE r_versions SET revision=? WHERE sha=?",(REVISION,sha))
    else:c.execute("INSERT INTO r_versions VALUES(?,?)",(sha,REVISION))
    for b in d["builders"]:c.execute("INSERT INTO r_builder VALUES(?,?,?,?)",(sha,b["builder_id"],b["builder"],COMMUNITY_ID))
    for m in d["models"]:c.execute("INSERT INTO r_model VALUES(?,?,?,?)",(sha,m["model_id"],m["builder_id"],m["name"]))
    lotids=set()
    for x in d.get("lot_candidates",[]):
        i=x["lot_candidate_id"];lotids.add(i)
        c.execute("INSERT INTO r_lot VALUES(?,?,?,?,?)",(sha,i,x["builder_id"],COMMUNITY_ID,j(x)))
    srcs={x["source_id"]:x for x in d.get("sources",[])}
    for sid,x in srcs.items():c.execute("INSERT INTO r_source VALUES(?,?,?)",(sha,sid,j(x)))
    properties={}
    for r in base_rows:
        if r["category"]=="Listing" and r.get("address"):
            pid=property_key(r["builder_id"],r["address"])
            if pid not in properties:
                properties[pid]=r["address"]
                c.execute("INSERT INTO r_property VALUES(?,?,?,?,?,NULL)",(sha,pid,r["builder_id"],COMMUNITY_ID,r["address"]))
    ids=set(); types={x["key"]:x["type"] for x in fields(c)}
    def fact(rid,k,v,status,sources=(),note="",cost=None,date=None):
        if rid not in ids or k not in types or v is None:return
        try:v=norm_value(v,types[k])
        except ValueError:return
        sid=[i for i in dict.fromkeys(sources or []) if i in srcs]
        vs=j(v)
        # Avoid duplicating identical evidence from the same projection.
        f=c.execute("INSERT INTO r_fact(version,record_id,field_key,value_json,value_num,value_text,status,cost,note,observed_at) VALUES(?,?,?,?,?,?,?,?,?,?)",(sha,rid,k,vs,v if type(v) in (int,float) else None,str(v) if v is not None else None,status,cost,note,date)).lastrowid
        for s in sid:c.execute("INSERT INTO r_fact_source VALUES(?,?,?)",(f,sha,s))
    for r in base_rows:
        rid=r["id"];ids.add(rid)
        pid=property_key(r["builder_id"],r["address"]) if r.get("address") else None
        pid=pid if pid in properties else None
        lid=r["details"].get("lot_id");lid=lid if lid in lotids else None
        c.execute("INSERT INTO r_record VALUES(?,?,?,?,?,?,?,?,?)",(sha,rid,r["raw_id"],r["category"],r["builder_id"],r.get("model_id"),pid,lid,j(r)))
    base_mapping={"model":"model","address":"address","home_type":"home_type","mls":"mls","price":"price","area":"area","beds":"beds","baths":"baths","gst":"gst","lot":"lot_type","possession":"possession"}
    # Prefer direct facts from the observation. Model specs are only model claims.
    direct_map={"storeys":"storeys","main_floor_sqft":"main_floor_sqft","upper_floor_sqft":"upper_floor_sqft","loft_sqft":"loft_sqft","office":"office","main_floor_bedroom":"main_floor_bedroom","bonus_room":"bonus_room","walkout_option":"walkout_available","garage_type":"garage_type","garage_spaces":"garage_spaces","quoted_price_cad":"quoted_price_cad","presale_discount_cad":"presale_discount_cad","upgrades_credit_cad":"upgrades_credit_cad","all_in_move_in_price_cad":"all_in_move_in_price_cad","hoa_monthly_cad":"hoa_monthly_cad","lot_width_ft":"lot_width_ft","lot_depth_ft":"lot_depth_ft","backyard_orientation":"backyard_orientation","basement_finished":"basement_finished","availability_status":"availability","leaseback_possible":"leaseback"}
    for r in base_rows:
        rid=r["id"];x=r["details"];m=r["model_details"];w=r["model_snapshot"];kind=r["category"];ss=x.get("source_ids") or r.get("source_ids",[]);date=x.get("observed_at") or w.get("observed_at")
        status={"Model":"advertised","Quote":"quoted_or_reported","Listing":"advertised"}[kind]
        for a,k in base_mapping.items():
            v=r.get(a)
            # area, beds and baths may be inherited from model: never label them actual.
            st=status
            if kind!="Model" and a in ("area","beds","baths") and not any(x.get(z) is not None for z in {"area":["area_sqft","size_sqft"],"beds":["bedrooms"],"baths":["bathrooms"]}[a]):
                st="model_reference"
            fact(rid,k,v,st,ss,"Source price/size basis may differ; see original record.",date=date)
        for a,k in direct_map.items():
            fact(rid,k,x.get(a),status,ss,date=date)
            if kind=="Model":
                fact(rid,k,w.get(a),"advertised",w.get("source_ids",[]),w.get("qualification",""),date=w.get("observed_at"))
        # Listing descriptions are not silently parsed into a feature if the assertion is ambiguous.
        # Only explicit, field-specific research and imported structured facts are normalized below.
        if kind=="Model" and w.get("optional_loft_sqft"):
            fact(rid,"loft",True,"optional",w.get("source_ids",[]))
            fact(rid,"loft_sqft",w["optional_loft_sqft"],"optional",w.get("source_ids",[]))
        if kind=="Model" and w.get("optional_basement_sqft"):
            fact(rid,"basement_area_sqft",w["optional_basement_sqft"],"optional",w.get("source_ids",[]))
        if kind=="Quote":
            config=x.get("garage_configuration")
            if config in ("rear_attached_triple","triple_tandem"):
                fact(rid,"garage_type","rear_attached" if config=="rear_attached_triple" else "triple_tandem","reported",ss)
                fact(rid,"garage_spaces",3,"reported",ss)
            if x.get("walkout_construction_included_in_starting_quote") is True:fact(rid,"walkout",True,"quoted_or_reported",ss)
    # Transcript features and builder standards from complete private import.
    claims={x.get("claim_id"):x for x in d.get("transcript_claims",[])}
    raw_to_ids={}
    for r in base_rows:raw_to_ids.setdefault(r["raw_id"],[]).append(r["id"])
    trans_alias={"above_grade_area_sqft":"area","main_floor_area_sqft":"main_floor_sqft","basement_finish_estimate_cad":"basement_development_cost_cad","basement_development_estimate_cad":"basement_development_cost_cad","bathrooms_reported":"baths"}
    for x in d.get("transcript_feature_register",[]):
        targets=raw_to_ids.get(x.get("subject_id"),[])
        if len(targets)!=1:continue
        cl=claims.get(x.get("claim_id"),{})
        ss=cl.get("source_ids") or ([cl["source_id"]] if cl.get("source_id") else [])
        k=trans_alias.get(x.get("feature"),x.get("feature"))
        # Quote/showhome-specific data stays on the quote; model scope ambiguities remain visible.
        fact(targets[0],k,x.get("value"),"reported",ss,x.get("qualification",""))
    for s in d.get("specification_sets",[]):
        for r in base_rows:
            if r["category"]=="Model" and r["builder_id"]==s.get("builder_id"):
                for k,v in s.get("features",{}).items():
                    fact(r["id"],k,v,"builder_standard_unverified",s.get("source_ids",[]),"Builder collection standard; exact plan, specification and contract must be checked.")
    for x in feature_facts():
        fact(x["record_id"],x["field"],x["value"],x["status"],x.get("source_ids") or [x["source_id"]],x["note"],x["cost"],x["observed_at"])
    # Media belongs to the explicit model, builder, or community. No guessed property photo.
    for i,a in enumerate(d.get("web_asset_manifest",[])+d.get("web_asset_page_index",[])):
        scope,subject=("model",a["model_id"]) if a.get("model_id") else ("builder",a["builder_id"]) if a.get("builder_id") else ("community",COMMUNITY_ID)
        c.execute("INSERT OR IGNORE INTO r_document VALUES(?,?,?,?,?,?,?,?,?)",(sha,str(a.get("asset_id") or "page-"+str(i)),scope,subject,a.get("title") or a.get("kind") or "Source page",a.get("kind"),a.get("url"),None,a.get("download_status") or a.get("status") or "linked"))
    # Model pages provide galleries and floor plan links even where binary files were not retrieved.
    for r in base_rows:
        if r["category"]=="Model" and r.get("link"):
            c.execute("INSERT OR IGNORE INTO r_document VALUES(?,?,?,?,?,?,?,?,?)",(sha,"modelpage:"+r["model_id"],"model",r["model_id"],r["model"]+" official page","model_gallery",r["link"],None,"linked"))
    add_local_documents(c,sha,local)

def add_local_documents(c,sha,local):
    for a in local:
        if c.execute("SELECT 1 FROM r_document WHERE version=? AND id=?",(sha,"local:"+a["sha"])).fetchone():continue
        name=a["name"];parts=name.lower().split("/");builder=parts[1] if len(parts)>2 and parts[0]=="original_assets" else None
        scope,subject=("builder",builder) if builder in ("sterling","daytona","broadview","baywest","nuvista","avi","genesis","streetside","taradar") else ("community",COMMUNITY_ID)
        if "bradford" in name.lower():scope,subject="model","bv-bradford"
        elif "concord" in name.lower():scope,subject="model","bv-concord-ii"
        c.execute("INSERT OR IGNORE INTO r_document VALUES(?,?,?,?,?,?,?,?,?)",(sha,"local:"+a["sha"],scope,subject,name.split("/")[-1],"original attachment",None,a["sha"],"stored"))
def read(c,sha,d,base_rows,local):
    build(c,sha,d,base_rows,local)
    fs=fields(c); defs={x["key"]:x for x in fs}
    facts={}
    for x in c.execute("SELECT f.*, (SELECT group_concat(source_id,'|') FROM r_fact_source s WHERE s.fact_id=f.id) AS refs FROM r_fact f WHERE version=? ORDER BY id",(sha,)):
        a=dict(x);a["value"]=json.loads(a.pop("value_json"));a["source_ids"]=(a.pop("refs") or "").split("|") if a.get("refs") else []
        facts.setdefault((a["record_id"],a["field_key"]),[]).append(a)
    edits={}
    for x in c.execute("SELECT * FROM r_edits ORDER BY id"):
        a=dict(x);edits[(a["record_id"],a["field_key"])]=a
    docs=[]
    cache={x["url"]:dict(x) for x in c.execute("SELECT * FROM r_media_cache")}
    for x in c.execute("SELECT * FROM r_document WHERE version=?",(sha,)):
        a=dict(x);cached=cache.get(a["url"])
        if isinstance(a.get("state"),str) and a["state"].startswith("model_media_source:"):
            a["source_url"]=a["state"][len("model_media_source:"):]
        elif isinstance(a.get("state"),str) and a["state"].startswith("model_media_recovered:"):
            recovered=a["state"][len("model_media_recovered:"):]
            date,separator,source_url=recovered.partition(":")
            if separator and source_url:a["source_url"]=source_url
            a["state"]="Restored from the "+date+" production catalogue export"
        if cached:a["state"]=cached["status"];a["asset_sha"]=cached["sha"] or a["asset_sha"]
        docs.append(a)
    for x in c.execute("SELECT * FROM r_user_document ORDER BY id"):
        a=dict(x);a["state"]="stored";a["url"]=None;docs.append(a)
    rows=[]
    for record in c.execute("SELECT * FROM r_record WHERE version=? ORDER BY rowid",(sha,)):
        r=json.loads(record["payload"]);rid=r["id"];observed_price=r.get("price")
        r["property_id"]=record["property_id"];r["lot_id"]=record["lot_id"]
        r["field_values"]={};r["field_meta"]={};r["fields_search"]=""
        for f in fs:
            k=f["key"];entries=facts.get((rid,k),[])
            ed=edits.get((rid,k))
            if ed and ed["action"]=="set":
                value=json.loads(ed["value_json"]);meta=dict(status=ed["status"],note=ed["note"],cost=ed["cost"],source_url=ed["source_url"],edited_at=ed["created_at"],manual=True,facts=entries)
            else:
                # Exclude optional variants from conflict detection with standard specs.
                direct=[e for e in entries if e["status"] not in ("optional","model_reference","builder_standard_unverified")]
                preferred=direct or [e for e in entries if e["status"]=="builder_standard_unverified"] or entries
                distinct={j(e["value"]) for e in preferred}
                if not preferred and r["category"]!="Model" and r.get("model_id"):
                    model_facts=facts.get(("model:"+r["model_id"],k),[])
                    if model_facts:
                        meta=dict(status="model_reference_only",note="Model feature only; installation and inclusion in this property are unconfirmed.",facts=model_facts)
                        value=None
                    else:value=None;meta=dict(status="unknown")
                elif len(distinct)>1:value=None;meta=dict(status="conflict",facts=entries,note="Conflicting observations; verify written specification.")
                elif preferred:
                    e=preferred[-1];value=e["value"];meta=dict(status=e["status"],note=e["note"],cost=e["cost"],source_ids=e["source_ids"],facts=entries)
                else:value=None;meta=dict(status="unknown")
            r["field_values"][k]=value
            if meta["status"]!="unknown":r["field_meta"][k]=meta
            if value is not None:r["fields_search"]+=" "+f["label"]+" "+str(value)+" "+meta["status"]
        # UI base fields still follow the effective records; raw evidence remains in payload.
        for key in ("price","area","beds","baths","model","address","home_type","mls","gst","possession"):
            r[key]=r["field_values"].get(key)
        r["observed_price"]=observed_price
        r["garage"]=r["field_values"]["garage_type"];r["garage_spaces"]=r["field_values"]["garage_spaces"];r["lot"]=r["field_values"]["lot_type"]
        r["documents"]=[x for x in docs if (x["scope"]=="record" and x["scope_id"]==rid) or (x["scope"]=="model" and x["scope_id"]==r.get("model_id"))]
        for doc in r["documents"]:
            if doc.get("kind") in ("rendering","showhome_photo","photo","image") and (doc.get("asset_sha") or doc.get("url")):
                r["photo"]="/media/"+doc["asset_sha"] if doc.get("asset_sha") else doc["url"];break
        rows.append(r)
    return dict(rows=rows,fields=fs,community=[json.loads(x[0]) for x in c.execute("SELECT payload FROM r_community_topic ORDER BY id")],documents=docs,relations=dict(properties=c.execute("SELECT COUNT(*) FROM r_property WHERE version=?",(sha,)).fetchone()[0],lots=c.execute("SELECT COUNT(*) FROM r_lot WHERE version=?",(sha,)).fetchone()[0],facts=c.execute("SELECT COUNT(*) FROM r_fact WHERE version=?",(sha,)).fetchone()[0],fields=len(fs),edits=c.execute("SELECT COUNT(*) FROM r_edits").fetchone()[0]))
def edit(c,sha,x):
    rid=x.get("record_id");key=x.get("field");f=c.execute("SELECT type FROM r_field WHERE key=?",(key,)).fetchone()
    if not f or not c.execute("SELECT 1 FROM r_record WHERE version=? AND id=?",(sha,rid)).fetchone():raise ValueError("Unknown record or field")
    if x.get("action")=="reset":
        c.execute("INSERT INTO r_edits(record_id,field_key,value_json,status,created_at,action) VALUES(?,?,?,'unknown',?,'reset')",(rid,key,"null",utc()));return
    v=norm_value(x.get("value"),f[0]);st=x.get("status")
    if st not in ("user_note","verified_quote","advertised","advertised_included","optional","not_included","unknown","reported","best_guess"):raise ValueError("Invalid evidence status")
    note=x.get("note") or "";url=x.get("source_url") or ""
    if not isinstance(note,str) or len(note)>4000 or not isinstance(url,str) or len(url)>2000 or (url and not url.startswith(("https://","http://"))):raise ValueError("Invalid evidence note or URL")
    if st=="verified_quote" and not (note or url):raise ValueError("Describe the written evidence for a verified quote")
    cost=norm_value(x.get("cost"),"money")
    c.execute("INSERT INTO r_edits(record_id,field_key,value_json,status,cost,note,source_url,created_at,action) VALUES(?,?,?,?,?,?,?,?,'set')",(rid,key,j(v),st,cost,note,url,utc()))
