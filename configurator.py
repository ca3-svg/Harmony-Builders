"""Move-in cost configurations. Amounts stored as integer CAD cents; evidence is immutable."""
import json, re, uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import datetime, timezone

STATUSES=("unknown","included","builder","separate","owned","not_required","covered","unavailable")
# Stable item keys allow true side-by-side comparisons. Presets are editable examples, not family gates.
ITEMS=[
("basement_finish","Basement","Basement development package","basement_finished",1),
("basement_bedroom","Basement","Basement bedroom(s)","basement_bedrooms",1),
("basement_bath","Basement","Basement bathroom","",1),
("basement_rec","Basement","Rec room / entertainment area","",1),
("basement_wet_bar","Basement","Wet bar / kitchenette","wet_bar",0),
("basement_entry","Basement","Separate entrance","side_entry",0),
("basement_layout","Basement","Other basement layout / accessibility","accessible_entry",0),
("garage","Structure & lot","Garage size / configuration","garage_spaces",1),
("lot","Structure & lot","Lot premium / backing","lot_premium_cad",0),
("loft","Structure & lot","Loft / additional floor area","loft",0),
("layout","Structure & lot","Other structural / layout changes","office",0),
("kitchen","Kitchen & appliances","Kitchen cabinets, counters, pantry","kitchen_options",1),
("appliances","Kitchen & appliances","Kitchen appliance package","appliances",1),
("laundry","Kitchen & appliances","Washer and dryer","",1),
("flooring","Interior finishes","Flooring / carpet upgrades","flooring",1),
("paint","Interior finishes","Paint / wallpaper / feature walls","",1),
("lighting","Interior finishes","Lighting / electrical fixtures","",1),
("window_coverings","Interior finishes","Blinds / curtains","window_coverings",1),
("furniture","Furniture & decor","Furniture (beds, sofa, dining)","",1),
("rugs","Furniture & decor","Rugs / artwork / accessories","",1),
("air_conditioning","Mechanical & outdoors","Air conditioning","air_conditioning",1),
("mechanical","Mechanical & outdoors","Mechanical / electrical / EV / solar","ev_rough_in_amps",0),
("deck","Mechanical & outdoors","Deck / patio","deck",1),
("landscaping","Mechanical & outdoors","Landscaping","landscaping",1),
("fencing","Mechanical & outdoors","Fencing","fencing",1),
("spa","Mechanical & outdoors","Hot tub / pad / circuit","spa_pad",0),
("legal","Closing & moving","Legal / registration / closing fees","",1),
("hoa_fee","Closing & moving","One-time HOA / amenity fee","",1),
("moving","Closing & moving","Moving / delivery / installation","",1),
("reserve","Closing & moving","Contingency / other one-time costs","",1),
]
def utc():return datetime.now(timezone.utc).isoformat()
def js(x):return json.dumps(x,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def amount(value):
    if value is None or value=="":return None
    if isinstance(value,bool) or not isinstance(value,(str,int,float,Decimal)):raise ValueError("Enter a valid CAD amount")
    try:
        d=Decimal(str(value))
        if not d.is_finite() or d<0 or d>100_000_000 or d!=d.quantize(Decimal(".01")):raise ValueError("Use a non-negative CAD amount, up to two decimal places")
        return int(d*100)
    except InvalidOperation:raise ValueError("Enter a valid CAD amount")
def dollars(cents):return None if cents is None else cents/100
def text(value,limit=3000,required=False):
    if value is None:value=""
    if not isinstance(value,str) or len(value)>limit or (required and not value.strip()):raise ValueError("Invalid text value")
    return value.strip()
def schema(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS c_item(key TEXT PRIMARY KEY,label TEXT NOT NULL,category TEXT NOT NULL,field_key TEXT NOT NULL,preferred INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS c_config(id TEXT PRIMARY KEY, catalogue_sha TEXT NOT NULL REFERENCES catalogues(sha),record_id TEXT NOT NULL,name TEXT NOT NULL,snapshot TEXT NOT NULL,base_cents INTEGER,gst TEXT NOT NULL,gst_cents INTEGER,discount_cents INTEGER NOT NULL DEFAULT 0,credit_cents INTEGER NOT NULL DEFAULT 0,price_note TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS c_line(config_id TEXT NOT NULL REFERENCES c_config(id) ON DELETE CASCADE,item_key TEXT NOT NULL REFERENCES c_item(key),target TEXT NOT NULL,status TEXT NOT NULL,amount_cents INTEGER,covered_by TEXT,credit_eligible INTEGER NOT NULL DEFAULT 0,basis TEXT NOT NULL,note TEXT NOT NULL,PRIMARY KEY(config_id,item_key),FOREIGN KEY(config_id,covered_by) REFERENCES c_line(config_id,item_key) DEFERRABLE INITIALLY DEFERRED);
    CREATE TABLE IF NOT EXISTS c_revision(config_id TEXT NOT NULL REFERENCES c_config(id),version INTEGER NOT NULL,snapshot TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(config_id,version));
    CREATE INDEX IF NOT EXISTS c_config_record ON c_config(record_id);
    """)
    c.executemany("INSERT OR IGNORE INTO c_item VALUES(?,?,?,?,?)",ITEMS)
def item_defs(c):
    return [dict(x) for x in c.execute("SELECT * FROM c_item ORDER BY rowid")]
def candidate(r,sha,sources=None):
    sources=sources or {}
    def refs(ids):
        return [{"title":sources[i].get("title",i),"url":sources[i].get("url"),"date":sources[i].get("date") or sources[i].get("observed_at")} for i in dict.fromkeys(ids or []) if i in sources]
    name=" · ".join(str(v) for v in (r.get("builder"),r.get("model"),r.get("address") or r.get("lot"),r.get("category")) if v)
    hints={}
    for key,_,_,field,_ in ITEMS:
        if not field:continue
        m=r.get("field_meta",{}).get(field,{})
        v=r.get("field_values",{}).get(field)
        if v is not None or m.get("status"):
            hints[key]={"value":v,"status":m.get("status","unknown"),"cost":m.get("cost"),"note":m.get("note") or "", "source_ids":m.get("source_ids",[]),"sources":refs(m.get("source_ids") or [s for f in m.get("facts",[]) for s in f.get("source_ids",[])])}
    direct_refs=refs(r.get("details",{}).get("source_ids") or r.get("source_ids",[]))
    dates=[x["date"] for x in direct_refs if isinstance(x.get("date"),str)]
    effective_price=r.get("price")
    observed_price=r.get("observed_price", effective_price)
    return {"record_id":r["id"],"catalogue_sha":sha,"label":name,"price":effective_price,"observed_price":observed_price,"price_overridden":observed_price != effective_price,"gst":"included" if r.get("gst") is True else "excluded" if r.get("gst") is False else "unknown","price_basis":r.get("price_basis"),"source_url":r.get("link"),"source_ids":r.get("source_ids",[]),"conflict":bool(r.get("conflict")),"hints":hints,"source_price":r.get("details",{}).get("quoted_price_cad"),"category":r["category"],"observed_at":r.get("details",{}).get("observed_at") or (max(dates) if dates else None),"sources":direct_refs}
def calculate(cfg):
    """Only selected, priced lines contribute. Missing/unsuitable features block total."""
    issues=[]; subtotals={"builder":0,"separate":0,"closing":0};eligible=0;estimates=0
    lines={r["item_key"]:r for r in cfg["lines"]}
    base=cfg["base_cents"]
    snap=cfg.get("snapshot",{})
    selected=sum(r["status"]!="not_required" for r in lines.values())
    assumptions=0
    if not selected:issues.append("Choose at least one feature or move-in cost; this is a base-only draft")
    if base is None or base<=0:issues.append("Enter a positive purchase price")
    if not cfg.get("price_note","").strip() and (snap.get("conflict") or snap.get("price_overridden") or (base is not None and base!=amount(snap.get("price"))) or cfg.get("discount_cents") or cfg.get("credit_cents")):
        issues.append("Add a price note for a changed/conflicting price or additional incentive")
    gst=cfg["gst"];gst_extra=cfg["gst_cents"] if gst=="excluded" else 0
    if gst=="unknown":issues.append("Confirm purchase-price GST treatment")
    elif gst=="excluded" and gst_extra is None:issues.append("Enter additional GST on purchase")
    discount=cfg["discount_cents"] or 0
    if discount and (base is None or discount>base):issues.append("Additional discount exceeds or lacks known purchase price")
    for r in lines.values():
        s=r["status"];k=r["item_key"];label=r.get("label",k);cost=r["amount_cents"]
        if s=="unknown":issues.append(label+" — scope/price unknown")
        elif s=="unavailable":issues.append(label+" — required feature unavailable")
        elif s=="included" and not r.get("note","").strip():assumptions+=1
        elif s=="covered":
            parent=lines.get(r.get("covered_by"))
            if not parent or parent["item_key"]==k or parent["status"] not in ("included","builder","separate") or (parent["status"]!="included" and parent["amount_cents"] is None):
                issues.append(label+" — package not resolved")
        elif s in ("builder","separate"):
            if cost is None:issues.append(label+" — enter cost");continue
            bucket="closing" if r.get("category")=="Closing & moving" else s
            subtotals[bucket]+=cost
            if r["basis"]!="quoted" or not r.get("note","").strip():estimates+=1
            if s=="builder" and bucket=="builder" and r["credit_eligible"]:eligible+=cost
    credit=cfg["credit_cents"] or 0
    applied=min(credit,eligible)
    used_discount=discount if base is not None and discount<=base else 0
    known=(base or 0)+(gst_extra or 0)+sum(subtotals.values())-used_discount-applied
    # A known base and taxes are needed before an acquisition subtotal is meaningful.
    purchase=base+(gst_extra or 0)+subtotals["builder"]-used_discount-applied if base is not None and base>0 and gst!="unknown" and (gst!="excluded" or gst_extra is not None) else None
    return {"known_cents":known,"total_cents":None if issues else known,"issues":issues,"builder_cents":subtotals["builder"],"separate_cents":subtotals["separate"],"closing_cents":subtotals["closing"],"purchase_known_cents":purchase,"credit_applied_cents":applied,"unused_credit_cents":credit-applied,"estimate_count":estimates,"assumed_inclusion_count":assumptions,"selected_count":selected}
def load(c,id):
    row=c.execute("SELECT * FROM c_config WHERE id=?",(id,)).fetchone()
    if not row:raise ValueError("Configuration not found")
    cfg=dict(row);cfg["snapshot"]=json.loads(cfg["snapshot"])
    cfg["lines"]=[dict(r) for r in c.execute("SELECT l.*,i.label,i.category,i.field_key FROM c_line l JOIN c_item i ON i.key=l.item_key WHERE config_id=? ORDER BY i.rowid",(id,))]
    cfg["summary"]=calculate(cfg)
    return cfg
def record_revision(c,cfg):
    c.execute("INSERT INTO c_revision VALUES(?,?,?,?)",(cfg["id"],cfg["version"],js(cfg),utc()))
def create(c,snap,name,preset="preferred",copy=None,duplicate=False):
    name=text(name,120,True)
    if preset not in ("preferred","essential","dream","blank"):raise ValueError("Invalid checklist")
    source=load(c,copy) if copy else None
    if duplicate:
        if not source or snap["record_id"]!=source["record_id"]:raise ValueError("Duplicate must use the same house")
        snap=source["snapshot"]
    cfgid=uuid.uuid4().hex;t=utc()
    if duplicate:
        base=source["base_cents"]
    else:
        try: base=amount(snap.get("price"))
        except (ValueError,TypeError): base=None
    gst=source["gst"] if duplicate else snap["gst"]
    note=source["price_note"] if duplicate else ""
    c.execute("INSERT INTO c_config(id,catalogue_sha,record_id,name,snapshot,base_cents,gst,gst_cents,discount_cents,credit_cents,price_note,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (cfgid,snap["catalogue_sha"],snap["record_id"],name,js(snap),base,gst,source["gst_cents"] if duplicate else None,source["discount_cents"] if duplicate else 0,source["credit_cents"] if duplicate else 0,note,t,t))
    prev={r["item_key"]:r for r in source["lines"]} if source else {}
    core={"basement_finish","garage","appliances","laundry","window_coverings","legal","moving","reserve"}
    for i in item_defs(c):
        k=i["key"];p=prev.get(k)
        if duplicate and p:
            vals=(p["target"],p["status"],p["amount_cents"],p["covered_by"],p["credit_eligible"],p["basis"],p["note"])
        else:
            active=(p["status"]!="not_required") if p else (not source and (preset=="dream" or preset=="preferred" and i["preferred"] or preset=="essential" and k in core))
            vals=(p["target"] if p else "", "unknown" if active else "not_required",None,None,0,"unknown","")
        c.execute("INSERT INTO c_line VALUES(?,?,?,?,?,?,?,?,?)",(cfgid,k,*vals))
    cfg=load(c,cfgid);record_revision(c,cfg);return cfg
def save(c,id,x):
    old=load(c,id)
    if old["archived"]:raise ValueError("Archived configurations cannot be edited; duplicate one to reuse it")
    if type(x.get("version")) is not int or x["version"]!=old["version"]:raise RuntimeError("Configuration changed in another window. Reload before saving.")
    name=text(x.get("name"),120,True); base=amount(x.get("base"));gst=x.get("gst")
    if base==0:raise ValueError("Purchase price must be positive or blank if unknown")
    if gst not in ("included","excluded","unknown"):raise ValueError("Choose GST treatment")
    gst_cents=amount(x.get("gst_amount")) if gst=="excluded" else None
    discount=amount(x.get("discount")) or 0;credit=amount(x.get("credit")) or 0
    if discount and (base is None or discount>base):raise ValueError("Additional discount cannot exceed the purchase price")
    supplied=x.get("lines")
    if not isinstance(supplied,list) or len(supplied)>500:raise ValueError("Invalid item list")
    defs={i["key"]:i for i in item_defs(c)}
    if len({r.get("item_key") for r in supplied if isinstance(r,dict)})!=len(supplied) or any(not isinstance(r,dict) or r.get("item_key") not in defs for r in supplied):raise ValueError("Unknown or duplicate checklist item")
    normalized=[]
    for r in supplied:
        k=r["item_key"];s=r.get("status");basis=r.get("basis","unknown")
        if s not in STATUSES or basis not in ("unknown","estimate","quoted"):raise ValueError("Invalid status or price basis")
        cost=amount(r.get("amount")) if s in ("builder","separate") else None
        if s=="builder" and defs[k]["category"]=="Closing & moving":raise ValueError("Use 'Purchase separately' for closing and moving costs")
        covered=r.get("covered_by") if s=="covered" else None
        if covered is not None and (covered not in defs or covered==k):raise ValueError("Invalid package coverage")
        normalized.append((id,k,text(r.get("target"),500),s,cost,covered,int(s=="builder" and r.get("credit_eligible") is True),basis,text(r.get("note"))))
    # Never lose existing rows when client changes its visible filter.
    expected={r["item_key"] for r in old["lines"]}
    if not expected.issubset({r[1] for r in normalized}):raise ValueError("The full checklist must be saved")
    missing=set(defs)-{r[1] for r in normalized}
    normalized.extend((id,k,"","not_required",None,None,0,"unknown","") for k in missing)
    c.execute("UPDATE c_config SET name=?,base_cents=?,gst=?,gst_cents=?,discount_cents=?,credit_cents=?,price_note=?,version=version+1,updated_at=? WHERE id=? AND version=?",(name,base,gst,gst_cents,discount,credit,text(x.get("price_note")),utc(),id,old["version"]))
    c.executemany("INSERT INTO c_line VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(config_id,item_key) DO UPDATE SET target=excluded.target,status=excluded.status,amount_cents=excluded.amount_cents,covered_by=excluded.covered_by,credit_eligible=excluded.credit_eligible,basis=excluded.basis,note=excluded.note",normalized)
    cfg=load(c,id);record_revision(c,cfg);return cfg
def add_item(c,label,category):
    label=text(label,90,True);category=text(category,70,True)
    existing=c.execute("SELECT key FROM c_item WHERE lower(label)=lower(?) AND lower(category)=lower(?)",(label,category)).fetchone()
    if existing:return existing[0]
    if c.execute("SELECT COUNT(*) FROM c_item").fetchone()[0]>=500:raise ValueError("Checklist limit reached")
    key="custom_"+uuid.uuid4().hex
    c.execute("INSERT INTO c_item VALUES(?,?,?,'',0)",(key,label,category));return key
def list_configs(c):
    return [load(c,r["id"]) for r in c.execute("SELECT id FROM c_config WHERE archived=0 ORDER BY updated_at DESC").fetchall()]
def compare_scope(configs):
    def scope(c):return {r["item_key"]:r["target"].strip().casefold() for r in c["lines"] if r["status"]!="not_required"}
    return len(configs)>=2 and bool(scope(configs[0])) and all(scope(c)==scope(configs[0]) for c in configs[1:])
