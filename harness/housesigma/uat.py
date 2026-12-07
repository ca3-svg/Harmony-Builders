#!/usr/bin/env python3
"""Automated regression/UAT for HouseSigma archive parsing, recovery, and UI capture."""
from __future__ import annotations
import json, tempfile, unittest
from pathlib import Path
from core import Archive, parse_money, parse_sqft, normalized_status, calculated_prices, canonical_url
from capture_housesigma import extract_page, is_blocked, parse_total, selected_range, selected_status
from import_archive import import_one, initialise_app_db
from playwright.sync_api import sync_playwright

RUNTIME_DIR=Path(__file__).resolve().parent/'runtime'

class ParserUAT(unittest.TestCase):
    def test_money_and_masked_values(self):
        self.assertEqual(parse_money('$1,250,000'),125000000)
        self.assertEqual(parse_money('$1.2M'),120000000)
        self.assertIsNone(parse_money('(Sign-in required)'))
        self.assertIsNone(parse_money('********'))
    def test_status_keeps_delisted_distinct(self):
        self.assertEqual(normalized_status('Sold'), 'sold')
        for label in ('Terminated','Expired','Suspended','Withdrawn','De-listed'):
            self.assertEqual(normalized_status(label),'delisted')
        self.assertEqual(normalized_status('unknown'),'unknown')
    def test_price_per_sqft_separates_sale_and_ask(self):
        values=calculated_prices({'facts':{'living_area_sqft':'2,000 sq ft','area_basis':'above grade'},'prices':{'final_asking_price':'$900,000','sold_price':'$875,000'}})
        self.assertEqual(values['asking_price_per_sqft_cad'],450)
        self.assertEqual(values['sold_price_per_sqft_cad'],437.5)
        self.assertEqual(values['inputs']['area_sqft'],2000)
        self.assertIsNone(calculated_prices({'facts':{'living_area_sqft':'unknown'},'prices':{'sold_price':'$500,000'}})['sold_price_per_sqft_cad'])
    def test_source_url_allowlist(self):
        self.assertTrue(canonical_url('https://housesigma.com/ab/foo/home/abc/'))
        self.assertEqual(canonical_url('https://other.example/home/abc/'),'')
    def test_page_total_and_login_gate(self):
        self.assertEqual(parse_total('There are 17 homes for sale in Harmony, Rural Rocky View County.'),17)
        self.assertTrue(is_blocked('Login Required (Sign-in required)'))
        self.assertFalse(is_blocked('Sold for $875,000'))

    def test_browser_filter_state_is_read_from_visible_controls(self):
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True);page=b.new_page()
            page.set_content("<div class='app-map-filters'><div class='dropdown actived'><div class='label'>Sold</div><div class='app-dropdown-item-title'>1y</div></div></div>")
            self.assertEqual(selected_status(page),'Sold');self.assertEqual(selected_range(page),'1y');b.close()

class ArchiveUAT(unittest.TestCase):
    def test_progress_is_durable_resumable_and_reconciled(self):
        with tempfile.TemporaryDirectory() as d:
            a=Archive(Path(d)/'a.sqlite');rid=a.create_run({'period':'fixture'});pid=a.add_partition(rid,'sold','all test dates','https://housesigma.com/test')
            k=a.queue_listing(pid,'https://housesigma.com/ab/test/home/abc/',1,'Sold')
            a.save_page(pid,1,'https://housesigma.com/test?page=1',1,'',[k]);a.update_partition_counts(pid,1,1)
            self.assertFalse(a.reconcile(pid)['complete'])
            a.close();a=Archive(Path(d)/'a.sqlite')
            self.assertEqual(a.conn.execute('select state from listings where listing_key=?',(k,)).fetchone()['state'],'queued')
            a.save_capture(k,{'title':'Fixture property','facts':{'Living area':'2,000 sq ft'},'prices':{'sold_price':'$800,000'}})
            self.assertTrue(a.reconcile(pid)['complete']);a.close()
    def test_incomplete_page_counts_never_pass(self):
        with tempfile.TemporaryDirectory() as d:
            a=Archive(Path(d)/'a.sqlite');rid=a.create_run({});pid=a.add_partition(rid,'delisted','90d','https://housesigma.com/test')
            a.update_partition_counts(pid,4,1);self.assertFalse(a.reconcile(pid)['complete']);a.close()

    def test_sign_in_retry_does_not_unblock_source_denials(self):
        with tempfile.TemporaryDirectory() as d:
            a=Archive(Path(d)/'a.sqlite');rid=a.create_run({});pid=a.add_partition(rid,'sold','90d','https://housesigma.com/test')
            signin=a.queue_listing(pid,'https://housesigma.com/ab/test/home/one/',1,'Sold')
            denied=a.queue_listing(pid,'https://housesigma.com/ab/test/home/two/',1,'Sold')
            a.fail(signin,'Sign-in required to view details.',blocked=True);a.fail(denied,'Source returned HTTP 403',blocked=True)
            self.assertEqual(a.retry_auth_blocked(rid),1)
            states={r['source_url'].rsplit('/',2)[-2]:r['state'] for r in a.conn.execute('SELECT source_url,state FROM listings')}
            self.assertEqual(states['one'],'queued');self.assertEqual(states['two'],'blocked');a.close()

    def test_valid_capture_imports_idempotently_to_munzil_schema(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'harmony.sqlite';stage=Path(d)/'archive.sqlite';a=Archive(stage)
            rid=a.create_run({});pid=a.add_partition(rid,'sold','fixture all dates','https://housesigma.com/test')
            key=a.queue_listing(pid,'https://housesigma.com/ab/example/home/record123/',1,'Sold')
            image=Path(d)/'front.jpg';image_bytes=b'\xff\xd8\xfffixture-image';image.write_bytes(image_bytes)
            import hashlib
            payload={'title':'1062 Harmony Parade, Rural Rocky View County','source_url':'https://housesigma.com/ab/example/home/record123/',
                     'captured_at':'2026-12-07T00:00:00+00:00','status_labels':['Sold'],
                     'facts':{'Address':'1062 Harmony Parade','MLS Number':'A123456','Sold Price':'$800,000','Living Area':'2,000 sq ft','City':'Rural Rocky View County'},
                     'prices':{'sold_price':'$800,000'},'images':[{'ordinal':1,'url':'https://cache-w1.housesigma.com/file/front.jpg','alt':'Exterior','local_path':str(image),'sha256':hashlib.sha256(image_bytes).hexdigest(),'content_type':'image/jpeg'}],
                     'calculations':{'sold_price_per_sqft_cad':400}}
            a.save_capture(key,payload,payload['images']);a.save_page(pid,1,'https://housesigma.com/test',1,'',[key]);a.update_partition_counts(pid,1,1);self.assertTrue(a.reconcile(pid)['complete'])
            initialise_app_db(db)
            c=sqlite3.connect(db);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('ATTACH DATABASE ? AS hs',(str(stage),));c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM hs.listings WHERE listing_key=?',(key,)).fetchone()
            one=import_one(c,row,'UAT');two=import_one(c,row,'UAT');c.commit()
            self.assertEqual(one['state'],'imported');self.assertEqual(two['state'],'imported')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM listing_campaigns').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM listing_observations').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM listing_events').fetchone()[0],1)
            snap=json.loads(c.execute('SELECT source_snapshot_json FROM listing_campaigns').fetchone()[0])
            self.assertEqual(snap['housesigma_archive']['capture']['images'][0]['alt'],'Exterior')
            self.assertEqual(snap['exa_import']['photos'][0]['url'].split('/')[1],'purchase-media')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM assets').fetchone()[0],1)
            c.close();a.close()

class BrowserUAT(unittest.TestCase):
    def test_detail_extraction_at_desktop_and_mobile(self):
        html='''<h1>1062 Harmony Parade</h1><meta name="description" content="Fixture listing">
        <table><tr><th>MLS Number</th><td>A123456</td></tr><tr><th>Sold Price</th><td>$800,000</td></tr><tr><th>Living Area</th><td>2,000 sq ft</td></tr></table>
        <img src="https://housesigma.com/media/front.jpg" alt="Front exterior"><p>Sold</p>'''
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            for width in (1280,390):
                page=browser.new_page(viewport={'width':width,'height':900});page.set_content(html)
                data=extract_page(page)
                self.assertIn('1062 Harmony Parade',data['title']);self.assertEqual(data['facts']['MLS Number'],'A123456')
                self.assertEqual(data['images'][0]['alt'],'Front exterior');self.assertEqual(page.evaluate('document.documentElement.scrollWidth <= innerWidth'),True)
                page.screenshot(path=str(RUNTIME_DIR/f'uat-{width}.png'),full_page=True)
                page.close()
            browser.close()

if __name__=='__main__':
    import os
    RUNTIME_DIR.mkdir(parents=True,exist_ok=True)
    unittest.main(verbosity=2)
