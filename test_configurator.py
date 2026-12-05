import os,unittest,tempfile,json,sqlite3
os.environ["HARMONY_TEST"]="1"
from app import create_app
from configurator import amount, calculate, compare_scope
class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cfg={"TESTING":True,"APP_PASSWORD":"test-password","SECRET_KEY":"test-key","SESSION_COOKIE_SECURE":False,"DATA_DIR":self.tmp.name}
        self.app=create_app(self.cfg);self.client=self.app.test_client()
    def tearDown(self):self.tmp.cleanup()
    def login(self):
        self.client.post("/login",data={"password":"test-password","display_name":"Shaun"})
        with self.client.session_transaction() as s:self.h={"X-CSRF-Token":s["csrf"]}
    def create(self,rid="quote:st-capone-level",preset="blank",**kw):
        a=self.client.post("/api/configurations",json=dict(record_id=rid,name="Test home",preset=preset,**kw),headers=self.h)
        self.assertEqual(a.status_code,201,a.data[:400]);return a.json["configuration"]
    def payload(self,c):
        return dict(version=c["version"],name=c["name"],base="850000",gst="included",gst_amount=None,discount="0",credit="0",price_note="Illustrative test price and incentives; not included previously",lines=[dict(item_key=r["item_key"],target=r["target"],status=r["status"],amount=None,covered_by=r["covered_by"],credit_eligible=False,basis="unknown",note=r["note"]) for r in c["lines"]])
    def test_auth_and_csrf(self):
        self.assertEqual(self.client.get("/api/configurations").status_code,401)
        self.assertEqual(self.client.get("/configure").status_code,302)
        self.login()
        self.assertEqual(self.client.post("/api/configurations",json={}).status_code,403)
        self.assertEqual(self.client.get("/configure").status_code,200)
    def test_no_false_complete(self):
        self.login();c=self.create(preset="preferred")
        self.assertIsNone(c["summary"]["total_cents"]);self.assertGreater(len(c["summary"]["issues"]),10)
        self.assertEqual(c["base_cents"],83300000)
        self.assertTrue(any(r["item_key"]=="basement_finish" and r["status"]=="unknown" for r in c["lines"]))
    def test_money_package_credit_gst_and_persistence(self):
        self.login();c=self.create();p=self.payload(c)
        p.update(gst="excluded",gst_amount="42500",discount="5000",credit="30000")
        lines={r["item_key"]:r for r in p["lines"]}
        lines["basement_finish"].update(status="builder",amount="55000.25",basis="quoted",note="Test written scope",credit_eligible=True)
        lines["basement_bath"].update(status="covered",covered_by="basement_finish")
        lines["laundry"].update(status="separate",amount="2500.50",basis="estimate")
        lines["furniture"].update(status="owned")
        lines["legal"].update(status="separate",amount="1500",basis="quoted",note="Test quote")
        a=self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h)
        self.assertEqual(a.status_code,200,a.data[:500]);s=a.json["configuration"]["summary"]
        self.assertEqual(s["total_cents"],91650075)
        self.assertEqual(s["credit_applied_cents"],3000000)
        self.assertEqual(s["estimate_count"],1)
        self.assertEqual(self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h).status_code,409)
        self.assertEqual(self.client.get("/api/configurations").json["configurations"][0]["summary"],s)
        with create_app(self.cfg).test_client() as client:
            client.post("/login",data={"password":"test-password","display_name":"Shaun"})
            self.assertEqual(client.get("/api/configurations").json["configurations"][0]["summary"],s)
    def test_unknown_and_unavailable_and_package_cycle(self):
        self.login();c=self.create();p=self.payload(c);p["gst"]="unknown"
        lines={r["item_key"]:r for r in p["lines"]}
        lines["basement_finish"].update(status="covered",covered_by="basement_bath")
        lines["basement_bath"].update(status="covered",covered_by="basement_finish")
        lines["garage"].update(status="unavailable")
        a=self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h)
        self.assertEqual(a.status_code,200,a.data[:400]);s=a.json["configuration"]["summary"]
        self.assertIsNone(s["total_cents"]);self.assertEqual(len(s["issues"]),4)
    def test_copy_resets_costs_and_preserves_scope(self):
        self.login();c=self.create();p=self.payload(c)
        r=next(x for x in p["lines"] if x["item_key"]=="basement_finish");r.update(status="builder",amount="55000",target="2 bedrooms and full bath",basis="quoted")
        a=self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h).json["configuration"]
        b=self.create("quote:dy-silverado-ii-base",copy=c["id"])
        line=next(x for x in b["lines"] if x["item_key"]=="basement_finish")
        self.assertEqual(line["target"],"2 bedrooms and full bath");self.assertEqual(line["status"],"unknown");self.assertIsNone(line["amount_cents"]);self.assertTrue(compare_scope([a,b]))
        d=self.create(copy=c["id"],duplicate=True)
        self.assertEqual(d["summary"],a["summary"])
    def test_invalid_amount_and_custom_item(self):
        for x in ("NaN","Infinity","-1","0.001",True):
            with self.assertRaises(ValueError):amount(x)
        self.login();c=self.create();a=self.client.post("/api/configuration-items",json={"label":"Workshop bench","category":"Structure & lot"},headers=self.h)
        self.assertEqual(a.status_code,200);key=a.json["key"]
        p=self.payload(c);p["lines"].append(dict(item_key=key,target="",status="separate",amount="1500",basis="estimate",note=""))
        r=self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h)
        self.assertEqual(r.status_code,200,r.data[:400]);self.assertTrue(any(x["item_key"]==key for x in r.json["configuration"]["lines"]))
        self.assertEqual(self.client.get("/export/configurations").status_code,200)
    def test_no_unused_credit_as_cash(self):
        self.login();c=self.create();p=self.payload(c);p["credit"]="30000"
        line=next(x for x in p["lines"] if x["item_key"]=="basement_finish");line.update(status="builder",amount="10000",credit_eligible=True,basis="estimate")
        a=self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h).json["configuration"]
        self.assertEqual(a["summary"]["credit_applied_cents"],1000000)
        self.assertEqual(a["summary"]["unused_credit_cents"],2000000)
        self.assertEqual(a["summary"]["total_cents"],85000000)

    def test_base_only_and_incentive_provenance(self):
        self.login();c=self.create()
        self.assertIsNone(c["summary"]["total_cents"])
        self.assertIn("base-only draft"," ".join(c["summary"]["issues"]))
        p=self.payload(c);p["price_note"]="";p["credit"]="30000"
        r=next(x for x in p["lines"] if x["item_key"]=="basement_finish")
        r.update(status="builder",amount="55000",basis="quoted",credit_eligible=True)
        a=self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h)
        self.assertEqual(a.status_code,200,a.data[:400]);s=a.json["configuration"]["summary"]
        self.assertIsNone(s["total_cents"])
        self.assertEqual(s["estimate_count"],1)
        self.assertIn("price note"," ".join(s["issues"]))
        p["version"]=a.json["configuration"]["version"];p["base"]="0"
        self.assertEqual(self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h).status_code,400)
    def test_archived_immutable(self):
        self.login();c=self.create()
        a=self.client.post("/api/configurations/"+c["id"]+"/archive",json={"version":c["version"]},headers=self.h)
        self.assertEqual(a.status_code,200);p=self.payload(c);p["version"]+=1
        self.assertEqual(self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h).status_code,400)
        self.assertFalse(self.client.get("/api/configurations").json["configurations"])
    def test_inclusion_is_not_verified_without_note(self):
        self.login();c=self.create();p=self.payload(c)
        line=next(x for x in p["lines"] if x["item_key"]=="furniture");line.update(status="included")
        a=self.client.post("/api/configurations/"+c["id"],json=p,headers=self.h)
        self.assertEqual(a.status_code,200);self.assertEqual(a.json["configuration"]["summary"]["assumed_inclusion_count"],1)
