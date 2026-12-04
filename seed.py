"""Source-derived starter index; full research package is imported privately through UI."""
from pathlib import Path
ROOT=Path(__file__).resolve().parent
BUILDERS=[
("sterling","Sterling Homes","https://sterlingcalgary.com/communities/harmony-springbank/"),
("daytona","Daytona Homes","https://daytonahomes.ca/greater-calgary/explore-our-models?community=harmony"),
("broadview","Broadview Homes","https://www.broadviewhomescalgary.com/communities/harmony/"),
("baywest","Baywest Homes","https://www.baywesthomes.com/communities/harmony/"),
("nuvista","NuVista Homes","https://nuvistahomes.com/community/harmony/"),
("genesis","Genesis Builders","https://www.genesisbuilds.com/homesbygenesis/harmony/"),
("avi","Homes by Avi","https://www.homesbyavi.com/communities/harmony/"),
("streetside","StreetSide Developments","https://www.streetsidecalgary.com/home-finder/"),
("taradar","Taradar Fine Homes","https://liveinharmony.ca/builders/taradar-fine-homes/")]
def read(n):
    return [l.split("|") for l in (ROOT/n).read_text().splitlines() if l.strip()]
def n(v):return float(v) if "." in v else int(v) if v else None
def s(v):return v or None
def catalogue():
    src=[{"source_id":"starter:roster","title":"Harmony builder roster","url":"https://liveinharmony.ca/choose-your-home/builders/","observed_at":"2026-12-03"},{"source_id":"starter:inventory","title":"Harmony quick possessions, Dec 3 2026 snapshot","url":"https://liveinharmony.ca/choose-your-home/quick-possessions/","observed_at":"2026-12-03"},{"source_id":"starter:quotes","title":"User-supplied builder emails and Dec 2 transcripts; import full v4 for exact provenance","observed_at":"2026-12-03"}]
    builders=[{"builder_id":i,"builder":name,"community_page":url,"source_ids":["starter:roster","starter:"+i]} for i,name,url in BUILDERS]
    src += [{"source_id":"starter:"+i,"title":name+" Harmony website","url":url,"observed_at":"2026-12-03"} for i,name,url in BUILDERS]
    models=[];snapshots=[]
    for i,b,name,area,beds,baths,garage,spaces,url in read("seed_models.txt"):
        models.append(dict(model_id=i,builder_id=b,name=name,area_sqft=n(area),bedrooms=n(beds),garage_type=s(garage),garage_spaces=n(spaces),model_url=s(url),source_ids=["starter:"+b]))
        snapshots.append(dict(snapshot_id="web-model:"+i,model_id=i,builder_id=b,published_model_name=name,area_sqft=n(area),beds=n(beds),baths=n(baths),garage_type=s(garage),model_url=s(url),source_ids=["starter:"+b],observed_at="2026-12-03",qualification="Starter v4 index; verify area basis and configuration in full catalogue"))
    quotes=[]
    for i,m,b,name,address,lot,calc,price,basis,area,pos,gst in read("seed_quotes.txt"):
        quotes.append(dict(option_id=i,model_id=s(m),builder_id=b,model=name,address=s(address),lot_type=s(lot),calculated_start_cad=n(calc),quoted_price_cad=n(price),price_status=basis,size_sqft=n(area),estimated_possession=s(pos),gst_included=True if gst=="True" else False if gst=="False" else None,source_ids=["starter:quotes"],all_in_move_in_price_cad=None))
    inventory=[]
    for i,b,m,address,price,area,beds,baths,pos,typ,url in read("seed_inventory.txt"):
        inventory.append(dict(inventory_id="web-inv-"+i,builder_id=b,model_id=s(m),address=address,asking_price_cad=n(price),area_sqft=n(area),bedrooms=n(beds),bathrooms=n(baths),possession_raw=s(pos),home_type=s(typ),listing_url=s(url),price_type="historical published observation; confirm",observed_at="2026-12-03",source_ids=["starter:inventory","starter:"+b]))
    assets=[]
    for i,b,m,kind,title,url in read("seed_assets.txt"):
        assets.append(dict(asset_id=i,builder_id=s(b),model_id=s(m),kind=kind,title=title,url=url,download_status="external link only",observed_at="2026-12-03"))
    return {"format":"Harmony property catalogue starter index","schema_version":"v4-starter-index","as_of":"2026-12-03","currency":"CAD","community_id":"LOC-ROCKY-HARMONY","builders":builders,"models":models,"purchase_options":quotes,"web_inventory_observations":inventory,"web_model_snapshots":snapshots,"web_asset_manifest":assets,"sources":src,"open_questions":[{"question":"Import the complete v4 JSON or research ZIP for exact source-level evidence, transcripts, private emails and original assets."},{"question":"Confirm lot, availability, price, GST, upgrade scope and possession before making a decision."}]}
