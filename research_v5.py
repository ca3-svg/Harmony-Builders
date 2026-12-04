"""Public research supplement, observed 2026-12-03. No family correspondence."""
DATE="2026-12-03"
REVISION="2026-12-03-r2"
COMMUNITY_ID="LOC-ROCKY-HARMONY"
SOURCES={
"county":("Rocky View County: Harmony","https://www.rockyview.ca/communities-and-recreation/our-communities/harmony","municipal"),
"plans":("Rocky View County: approved conceptual schemes","https://www.rockyview.ca/build-plan-and-develop/planning/plans-and-policies/approved-conceptual-schemes","municipal"),
"stage6":("Rocky View County: proposed conceptual schemes","https://www.rockyview.ca/node/4255/planning-projects-underway/current-proposed-conceptual-schemes","municipal"),
"hearing":("County hearing December 8, 2026, DC-129","https://www.rockyview.ca/news-events/public-notices/public-hearings/council-meeting-and-public-hearing-december-8-2026","municipal"),
"tax":("County residential property tax rates","https://www.rockyview.ca/services/property-taxes/property-tax-rates","municipal"),
"epcor":("EPCOR Harmony utility rates","https://www.epcor.com/ca/en/ab/other/account/rates/current-and-historical-rates/harmony-water.html","utility"),
"epcor_future":("EPCOR Harmony rate application and bill examples","https://www.epcor.com/ca/en/ab/other/account/rates/how-rates-are-set/rate-applications/harmony-rate-application.html","utility"),
"hoa":("Owners Association of Harmony: obligations","https://harmonyowners.com/about-the-hoa/","association"),
"hoa_form":("Owners Association acknowledgement, April 2025","https://harmonyowners.com/wp-content/uploads/2025/05/OAH-Member-Acknowledgement-Form-Release-Waiver-of-Liability.Apr2025-Fillable.pdf","association"),
"hoa_faq":("Owners Association community FAQ","https://harmonyowners.com/faqs/","association"),
"waste":("Harmony solid waste services","https://harmonyowners.com/solid-waste/","association"),
"community":("Developer community plan","https://liveinharmony.ca/community/community-plan/","developer"),
"amenities":("Developer amenities directory","https://liveinharmony.ca/amenities/","developer"),
"community_faq":("Developer community FAQ","https://liveinharmony.ca/community/frequently-asked-questions/","developer"),
"lots":("Developer live lot map","https://liveinharmony.ca/choose-your-home/lot-availability/","developer"),
"inventory":("Developer quick possession directory","https://liveinharmony.ca/choose-your-home/quick-possessions/","developer"),
"schools":("Rocky View Schools attendance areas","https://www.rockyview.ab.ca/schools/schools-attendance-areas","school board"),
"school_plan":("Rocky View Schools 2027–2030 capital plan, printed p.45","https://www.rockyview.ab.ca/download/551651","school board"),
"school_fees":("Rocky View Schools fees and waivers","https://www.rockyview.ab.ca/schools/registration/fees-waivers","school board"),
"school_bus":("Rocky View Schools transport registration","https://www.rockyview.ab.ca/schools/busing-transportation/registration-fee-payment","school board"),
"school_sites":("Harmony developer school sites","https://liveinharmony.ca/amenities/schools-childcare/","developer"),
"costco":("Alberta major projects: Bingham Crossing Costco","https://majorprojects.alberta.ca/details/Costco-Warehouse-Bingham-Crossing","government"),
"bingham":("Bingham Crossing development","https://binghamcrossing.com/","developer"),
"urgent":("AHS Cochrane urgent care","https://www.albertahealthservices.ca/findhealth/service.aspx?Id=1003853&facilityId=1493","health authority"),
"warranty":("Alberta minimum new home warranty","https://www.alberta.ca/new-home-warranty-overview","government"),
"builder_registry":("Alberta residential builder registry","https://residentialprotection.alberta.ca/public-registry/builder","government"),
"property_registry":("Alberta property warranty registry","https://residentialprotection.alberta.ca/public-registry/Property","government"),
"capone":("Sterling Capone model","https://sterlingcalgary.com/home_model/capone/","builder"),
"sterling":("Sterling Harmony collection","https://sterlingcalgary.com/communities/harmony-springbank/","builder"),
"silverado":("Daytona Silverado II model","https://daytonahomes.ca/greater-calgary/models/the-silverado-ii-harp","builder"),
"silverstone":("Daytona Silverstone model","https://daytonahomes.ca/greater-calgary/models/the-silverstone","builder"),
"silverstone2":("Daytona Silverstone II model","https://daytonahomes.ca/greater-calgary/models/the-silverstone-ii","builder"),
"daytona":("Daytona Harmony community","https://daytonahomes.ca/greater-calgary/communities/harmony","builder"),
"daytona_inventory":("Daytona available homes","https://www.daytonahomes.ca/greater-calgary/move-in-ready","builder"),
"207":("Daytona 207 Harmony Circle","https://www.daytonahomes.ca/greater-calgary/homes/har-043-003","builder"),
"215":("Daytona Silverstone II F inventory","https://www.daytonahomes.ca/greater-calgary/homes/har-043-005","builder"),
"19":("Daytona 19 Gadwall Drive","https://www.daytonahomes.ca/greater-calgary/homes/har-105-016","builder"),
"henry":("Baywest Henry model and options","https://www.baywesthomes.com/new-home/henry/harmony","builder"),
"henry_show":("Baywest Henry showhome","https://www.baywesthomes.com/show-home/henry/harmony","builder"),
"percy":("Baywest Percy model","https://www.baywesthomes.com/new-home/percy","builder"),
"rosalie":("Baywest Rosalie Poplar model","https://www.baywesthomes.com/new-home/rosalie-poplar","builder"),
"broadview":("Broadview Harmony collection","https://www.broadviewhomescalgary.com/communities/harmony/","builder"),
"brentwood":("NuVista Brentwood 135 Perch Bend","https://nuvistahomes.com/quick_possession/135-perch-bend/","builder"),
"genesis":("Genesis Harmony model collection","https://www.genesisbuilds.com/homesbygenesis/harmony/","builder"),
"avi":("Homes by Avi Harmony floor plans","https://www.homesbyavi.com/calgary/search-by-community/harmony/harmony-floor-plans/","builder"),
"avi_current":("Homes by Avi Harmony home finder","https://www.homesbyavi.com/floor-plan/?city=calgary&neighbourhood=harmony","builder"),
"roster":("Official Harmony builder roster","https://liveinharmony.ca/choose-your-home/builders/","developer"),
"taradar":("Taradar custom lakefront offering","https://liveinharmony.ca/builders/taradar-fine-homes/","developer"),
}
def sources():
    return [dict(source_id="v5:"+k,title=t,url=u,kind=kind,observed_at=DATE) for k,(t,u,kind) in SOURCES.items()]
# Category, topic, source, status, finding, next evidence. Plans are not delivery promises.
COMMUNITY=[
("Planning","Master plan","community","Developer plan","140 acres of planned lake area; harbour, school, beach club, future commercial and residential areas shown.","Check each shortlisted lot against municipal plans."),
("Planning","Approved stages 1–5","plans","Approved plan index","County index links the conceptual scheme and five approved neighbourhood plan appendices.","Open relevant stage; inspect land use adjoining shortlisted lot."),
("Planning","Stage 6","stage6","Proposed","Stage 6 neighbourhood plan is listed as proposed, not final.","Check latest council decision before purchase."),
("Planning","DC-129 amendment","hearing","Pending hearing","December 8, 2026 hearing concerns wellness centre, setbacks, widths, home businesses and secondary suites.","Check adopted text and exact parcel rules; no suite eligibility assumed."),
("Planning","Live lot availability","lots","Live map","Developer map supports available, held and sold lots, plus lot-type filtering.","Get legal lot/block/plan, dimensions, restrictions and written release status."),
("Planning","Quick possessions","inventory","Published inventory","Community-wide listings include multiple builders; observations can conflict.","Written current quote and possession date required."),
("Costs","Residential property tax","tax","2026 rate","Total rate 0.0048048 multiplied by assessed value; $4,804.80/year on $1M assessed value.","Check actual assessment and future rates."),
("Costs","Water tariffs","epcor","October 2026 tariff","Single family: $48.67 fixed/month, $2.71/m³ first 25 m³, $4.07/m³ above.","Use actual consumption and confirm 2027 tariff."),
("Costs","Wastewater and stormwater","epcor","October 2026 tariff","Fixed monthly charges $108.75 wastewater and $14.50 stormwater; deferral recovery can apply separately.","Confirm effective bill and temporary recovery."),
("Costs","2027 utility budget","epcor_future","Provider forecast","At 16 m³/month EPCOR estimates $235.98/month remainder of 2026 and $291.44/month in 2027.","Illustrative provider estimate, not a particular household bill."),
("Costs","Water infrastructure capacity","epcor_future","Provider statement","Wastewater capacity is constrained; EPCOR describes infrastructure renewal and expansion.","Confirm approvals, cost recovery and delivery for future phase."),
("Costs","Association annual dues","hoa","Published; verify lot","Association site quotes $130–150/month generally; April 2025 acknowledgement has wider $1,560–2,700 plus GST annual range.","Obtain current lot-specific invoice; do not use narrower range as ceiling."),
("Costs","One-time amenity fee","hoa","Published; verify closing","Association describes $4,000 plus GST special amenity initiation fee.","Confirm purchase contract, resale treatment and whether already paid."),
("Ownership","Mandatory association","hoa","Association statement","Title is encumbered for dues; developer manages association until handover.","Read title, bylaws, reserves, financial statements and handover provisions."),
("Ownership","Warranty protection","warranty","Statutory minimum","One year labour/materials, two years systems, five years envelope, ten years major structure.","For showhome confirm warranty start date and remaining cover."),
("Ownership","Builder licence","builder_registry","Registry","Check exact legal builder entity, licence, class, enforcement history and completed homes.","Do not infer quality from licence alone."),
("Ownership","Property warranty","property_registry","Registry","Address/parcel can be queried for warranty provider and commencement.","Check each shortlisted new home."),
("Ownership","Waste services","waste","Operating service","Association manages solid waste accounts, recycling and organics; service applications available.","Request current fees; not assumed included in HOA."),
("Education","Existing public schools","county","Municipal directory","Elbow Valley K–4, Springbank Middle 5–8, Springbank Community High 9–12.","Confirm address-specific catchment and language program via school board."),
("Education","School catchments","schools","Official directory","School board provides attendance areas and school links.","Confirm eligibility, capacity and transport for purchase year."),
("Education","Future Harmony schools","school_sites","Developer plan","Three planned school sites; first K–8 subject to school-board approval.","Do not assume operating school at possession."),
("Education","Capital plan 2027–2030","school_plan","Board proposal","Priority 6 requests 280 more permanent places at Springbank Middle School. Board concluded a full new Harmony school was not yet needed. Printed page 45.","Plan is a request, not funded opening date; confirm annual revision."),
("Education","School bus fees","school_fees","2026/27 fee","Resident grades 1–12 $415/year; kindergarten $207.50.","Check 2027/28 fee and route."),
("Education","School bus registration","school_bus","Official process","Register in parent portal and receive route approval; service eligibility is not automatic.","Confirm stop location, journey duration and timing."),
("Amenities","Adventure Park","community_faq","Developer reports open phase 1","Skate park, pump track, climbing wall, dog park, seasonal skating and outdoor play.","Phase 2 timing not established."),
("Amenities","Lake and future Beach Club","hoa_faq","Existing lake; planned club","Current lake amenities; planning for permanent Beach Club linked to roughly 1,000 homes.","Check actual access, guest rules and completion status."),
("Amenities","Golf social membership","hoa","Published benefit","Association lists social membership at Mickelson; does not establish unrestricted golf play.","Confirm benefits and extra golf fees."),
("Amenities","Paths, parks and open spaces","amenities","Existing and planned","Developer describes trail and park network, golf, LaunchPad and seasonal recreation.","Inspect actual paths from specific lot; do not score proposed links as open."),
("Amenities","Harbour and wellness","community","Planned","Future waterfront shops, cafes, restaurants and wellness amenities.","Verify permits, tenants, operational dates."),
("Shopping","Costco at Bingham Crossing","costco","Under construction","Provincial project listing: 165,000 sq ft warehouse, schedule 2026–2027.","Opening date not confirmed."),
("Transport","Bingham Crossing road works","bingham","Developer update","Road infrastructure and highway crossing construction underway.","Test YYC commute in peak traffic and winter after road changes."),
("Healthcare","Cochrane urgent care","urgent","Operating service","60 Grande Boulevard, 8am–10pm daily per provider listing; not a full emergency department.","Check emergency escalation, family doctor availability and actual travel."),
("Environment","Springbank Airport","county","Airport nearby","County locates Harmony north and west of Springbank Airport.","Measure noise and overflights at exact lots and varied times; find current NEF map."),
("Environment","Green space and drainage","hoa_faq","Association guidance","Green spaces, wetlands and drainage routes are maintained by different entities depending on turnover.","Confirm restrictions, drainage and maintenance of backing parcels."),
("Employment","Home business and commercial use","hearing","Rule change proposed","Home-based business rules form part of upcoming DC-129 hearing.","Confirm actual permitted uses and commercial lease availability."),
("Safety","Independent safety assessment","county","Evidence gap","County information is a starting point, not evidence that a particular neighbourhood is safe.","Obtain RCMP/community safety data, road crossings, independent resident feedback."),
("Market","Sold price comparables","property_registry","Evidence gap","Warranty register is not a sold-price source; builder asking prices cannot establish resale value.","Obtain verified recent sold comparables and MLS IDs through authorized sources."),
]
def community_items():
    return [dict(id="v5-community-%02d"%i,category=c,topic=t,source_id="v5:"+s,status=st,finding=f,next_check=n,observed_at=DATE,url=SOURCES[s][1]) for i,(c,t,s,st,f,n) in enumerate(COMMUNITY,1)]
# Facts tied to a model, specific listing observation, or identified purchase configuration.
# Values of optional features describe model capability; never proof of installation.
FEATURE_TEXT=r"""
model:st-capone|garage_type|"front_attached"|advertised|capone
model:st-capone|main_floor_sqft|983|advertised|capone
model:st-capone|upper_floor_sqft|1340|advertised|capone
model:st-capone|basement_area_sqft|610|optional|capone
model:st-capone|executive_kitchen|true|optional|capone
model:st-capone|spice_kitchen|true|optional|capone
model:st-capone|balcony|true|optional|capone
model:st-capone|fourth_bedroom|true|optional|capone
model:st-capone|suite_possible|true|optional|capone|Only subject to community, parcel and municipal approval; no approved suite established.
model:dy-silverado-ii|garage_type|"front_attached"|advertised|silverado|Model page says attached; Harmony front-drive collection; verify exact lot and garage geometry.
model:dy-silverstone-ii|garage_type|"detached"|advertised|silverstone2
model:dy-silverstone-ii|office|true|advertised|silverstone2
model:dy-silverstone-ii|main_floor_laundry|true|advertised|silverstone2
model:dy-silverstone-ii|bonus_room|true|advertised|silverstone2
model:dy-silverstone-ii|pantry|true|advertised|silverstone2
model:dy-silverstone-ii|fireplace|true|advertised|silverstone2
model:dy-silverstone-ii|spice_kitchen|true|optional|silverstone2
model:dy-silverstone-ii|side_entry|true|optional|silverstone2
model:dy-silverstone-ii|basement_finished|true|optional|silverstone2|Development available, not standard inclusion.
model:dy-silverstone|garage_type|"detached"|advertised|silverstone
model:dy-silverstone|office|true|advertised|silverstone
model:dy-silverstone|main_floor_laundry|true|advertised|silverstone
model:dy-silverstone|bonus_room|true|advertised|silverstone
model:dy-silverstone|pantry|true|advertised|silverstone
model:dy-silverstone|spice_kitchen|true|optional|silverstone
model:dy-silverstone|side_entry|true|optional|silverstone
model:dy-silverstone|basement_finished|true|optional|silverstone
model:dy-colorado|home_style|"Bungalow"|advertised|daytona
model:dy-silverado|area|2356|advertised|daytona
model:dy-silverado|beds|4|advertised|daytona
model:bw-henry|main_floor_sqft|1196|advertised|henry
model:bw-henry|upper_floor_sqft|1303|advertised|henry
model:bw-henry|loft|true|optional|henry
model:bw-henry|loft_sqft|459|optional|henry
model:bw-henry|basement_finished|true|optional|henry
model:bw-henry|basement_options|"1 bedroom + rec room 840 sqft; 2 bedrooms + rec room 1000 sqft"|optional|henry
model:bw-henry|garage_widening|true|optional|henry
model:bw-henry|garage_spaces|3|optional|henry|Three-car elevation shown; lot and configuration approval needed, not base garage count.
model:bw-henry|butlers_pantry|true|optional|henry
model:bw-henry|spice_kitchen|true|optional|henry
model:bw-henry|kitchen_options|"Upgraded island; expanded kitchen"|optional|henry
model:bw-percy|garage_type|"front_attached"|advertised|percy
model:bw-percy|garage_spaces|2|advertised|percy
model:bw-percy|bonus_room|true|advertised|percy
model:bw-percy|pantry|true|advertised|percy
model:bw-percy|garage_widening|true|optional|percy|Main and upper wider garage options must be used together.
model:bw-percy|office|true|optional|percy
model:bw-percy|fourth_bedroom|true|optional|percy
model:bw-percy|spice_kitchen|true|optional|percy
model:bw-percy|butlers_pantry|true|optional|percy
model:bw-percy|basement_finished|true|optional|percy
model:bw-percy|basement_options|"1 bedroom + rec room 768 sqft; 2 bedrooms + rec room 763 sqft"|optional|percy
model:bw-rosalie|garage_type|"front_attached"|advertised|rosalie
model:bw-rosalie|garage_spaces|2|advertised|rosalie
model:bw-rosalie|office|true|advertised|rosalie
model:bw-rosalie|bonus_room|true|advertised|rosalie
model:bw-rosalie|garage_widening|true|optional|rosalie|Wider garage main and upper options must be paired.
model:bw-rosalie|spice_kitchen|true|optional|rosalie
model:bw-rosalie|butlers_pantry|true|optional|rosalie
model:bw-rosalie|basement_finished|true|optional|rosalie
model:bw-rosalie|basement_options|"819 or 961 sqft; 838 or 1018 sqft with qualifying pantry, spice kitchen or mudroom option"|optional|rosalie
model:avi-leonard|main_ceiling_ft|9|advertised|avi|Laned collection specification, contract verify.
model:avi-alexis|main_ceiling_ft|9|advertised|avi|Laned collection specification, contract verify.
model:avi-gregory|main_ceiling_ft|9|advertised|avi|Laned collection specification, contract verify.
model:avi-douglas|main_ceiling_ft|9|advertised|avi|Laned collection specification, contract verify.
listing:web-inv-001|basement_finished|true|advertised_included|sterling
listing:web-inv-001|basement_area_sqft|640|advertised_included|sterling|Additional to advertised 2316 sqft showhome area.
listing:web-inv-001|basement_bedrooms|1|advertised_included|sterling
listing:web-inv-007|garage_type|"front_attached"|advertised|daytona|Showhome identity 710 Sailfin Drive; sale scope unconfirmed.
listing:web-inv-008|garage_type|"detached"|advertised_included|207
listing:web-inv-008|office|true|advertised_included|207
listing:web-inv-008|basement_ceiling_ft|9|advertised_included|207|Published foundation height, not finished ceiling.
listing:web-inv-008|fireplace|true|advertised_included|207
listing:web-inv-008|deck|true|advertised_included|207
listing:web-inv-008|pantry|true|advertised_included|207
listing:web-inv-009|garage_spaces|3|advertised_included|215|Builder listing; conflicting developer count elsewhere.
listing:web-inv-009|garage_type|"detached"|advertised_included|215
listing:web-inv-009|basement_finished|true|advertised_included|215
listing:web-inv-009|office|true|advertised_included|215
listing:web-inv-015|garage_type|"detached"|advertised_included|daytona_inventory
listing:web-inv-015|garage_spaces|3|advertised_included|daytona_inventory
listing:web-inv-015|fireplace|true|advertised_included|daytona_inventory
listing:web-inv-014|garage_type|"detached"|advertised_included|daytona_inventory
listing:web-inv-014|garage_spaces|3|advertised_included|daytona_inventory
listing:web-inv-014|open_to_below|true|advertised_included|daytona_inventory
listing:web-inv-014|office|true|advertised_included|daytona_inventory
listing:web-inv-030|basement_area_sqft|1008|advertised_included|henry_show
listing:web-inv-030|main_floor_sqft|1196|advertised_included|henry_show
listing:web-inv-030|upper_floor_sqft|1345|advertised_included|henry_show
listing:web-inv-037|garage_included|true|advertised_included|broadview
listing:web-inv-038|garage_included|true|advertised_included|broadview|Builder page labels sold; no purchase availability inferred.
listing:web-inv-040|garage_included|true|advertised_included|broadview
listing:v5-daytona-19-gadwall|garage_type|"detached"|advertised_included|19
listing:v5-daytona-19-gadwall|garage_spaces|3|advertised_included|19
listing:v5-daytona-19-gadwall|office|true|advertised_included|19
listing:v5-daytona-19-gadwall|deck|true|advertised_included|19
listing:v5-daytona-19-gadwall|fireplace|true|advertised_included|19
"""
import json
def feature_facts():
    for line in FEATURE_TEXT.strip().splitlines():
        rid,field,value,status,source,*notes=line.split("|")
        yield dict(record_id=rid,field=field,value=json.loads(value),status=status,source_id="v5:"+source,note=notes[0] if notes else "",cost=None,observed_at=DATE)
def new_listings():
    return [
        dict(inventory_id="v5-daytona-19-gadwall",builder_id="daytona",model_id="dy-silverstone-ii",address="19 Gadwall Drive",asking_price_cad=852900,area_sqft=2188,bedrooms=3,bathrooms=2.5,gst_included=True,home_type="detached",possession_raw="March 2027",status_raw="published builder listing; verify",price_type="published GST included; observation",listing_url=SOURCES["19"][1],features=["Triple garage","Main floor den","Rear deck","Fireplace"],source_ids=["v5:19"],observed_at=DATE),
        dict(inventory_id="v5-daytona-207-b",builder_id="daytona",model_id="dy-silverstone-ii",address="207 Harmony Circle",asking_price_cad=838900,area_sqft=2181,bedrooms=3,bathrooms=2.5,gst_included=True,home_type="detached",possession_raw="September 2026 (older snapshot)",status_raw="conflicting website snapshot",price_type="published GST included; observation",listing_url=SOURCES["207"][1],source_ids=["v5:207"],observed_at=DATE),
        dict(inventory_id="v5-daytona-215-b",builder_id="daytona",model_id="dy-silverstone-ii",address="215 Harmony Circle",asking_price_cad=869900,area_sqft=2188,bedrooms=3,bathrooms=2.5,gst_included=True,home_type="detached",possession_raw="November 2026 (older snapshot)",status_raw="conflicting website snapshot",price_type="published GST included; observation",listing_url=SOURCES["215"][1],source_ids=["v5:215"],observed_at=DATE)
    ]
# Current independent research, kept as separate observations, not overwriting raw catalogue.
def augment(d):
    out={k:list(v) if isinstance(v,list) else v for k,v in d.items()}
    for key,ident,extra in (("sources","source_id",sources()),("web_inventory_observations","inventory_id",new_listings()),("web_asset_manifest","asset_id",community_documents())):
        have={x[ident] for x in out.get(key,[])}
        out.setdefault(key,[]).extend(x for x in extra if x[ident] not in have)
    return out

def community_documents():
    return [
        dict(asset_id="v5-doc-school-plan",title="RVS 2027–2030 Capital Plan (printed p.45)",kind="community_document",url=SOURCES["school_plan"][1],source_ids=["v5:school_plan"],download_status="linked"),
        dict(asset_id="v5-doc-hoa",title="OAH acknowledgement (April 2025)",kind="community_document",url=SOURCES["hoa_form"][1],source_ids=["v5:hoa_form"],download_status="linked"),
        dict(asset_id="v5-doc-county-map",title="Rocky View County Harmony parcel map (November 2026)",kind="community_document",url="https://www.rockyview.ca/Portals/0/Files/Maps/Communities/Harmony-Map.pdf",source_ids=["v5:county"],download_status="linked"),
        dict(asset_id="v5-doc-approved-plans",title="Approved neighbourhood plans 1–5 — source index",kind="community_page",url=SOURCES["plans"][1],source_ids=["v5:plans"],download_status="linked"),
        dict(asset_id="v5-doc-proposed-plans",title="Proposed Stage 6 plan — source index",kind="community_page",url=SOURCES["stage6"][1],source_ids=["v5:stage6"],download_status="linked"),
        dict(asset_id="v5-doc-lot-map",title="Live lot availability map",kind="community_page",url=SOURCES["lots"][1],source_ids=["v5:lots"],download_status="linked")
    ]
