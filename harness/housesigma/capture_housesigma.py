#!/usr/bin/env python3
"""Authenticated, sequential, resumable HouseSigma Harmony browser capture.

Never enters credentials, bypasses challenges, or captures masked detail values.
The user signs in in the dedicated browser profile when the source allows it.
"""
from __future__ import annotations
import argparse, hashlib, json, re, sys, time, mimetypes
from pathlib import Path
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
from core import Archive, utcnow, json_dump, canonical_url, normalize_text

BASE="https://housesigma.com/ab/rural-rocky-view-county-real-estate/map/harmony/"
STATUSES={"sold":"sold","delisted":"sale-delisted"}

def page_number(url):
    try:return max(1,int(parse_qs(urlparse(url).query).get('page',['1'])[0]))
    except Exception:return 1

def page_url(url,n):
    u=urlparse(url);q=parse_qs(u.query);q['page']=[str(n)]
    return urlunparse((u.scheme,u.netloc,u.path,u.params,urlencode(q,doseq=True),u.fragment))

def parse_total(text):
    m=re.search(r"There are\s+([\d,]+)\s+(?:homes|properties|listings)",text,re.I)
    return int(m.group(1).replace(',','')) if m else None

def selected_range(page):
    try:
        labels=page.locator('.app-map-filters .dropdown .app-dropdown-item-title').all_inner_texts()
        for label in reversed(labels):
            label=label.strip()
            if re.fullmatch(r"(?:\d+\s*(?:d|m|y|days?|months?|years?)|(?:19|20)\d{2}|all(?:\s+(?:time|history))?|max)",label,re.I):return label
    except Exception:pass
    return ''

def selected_status(page):
    try:return ' '.join(page.locator('.app-map-filters .dropdown.actived .label').all_inner_texts()).strip()
    except Exception:return ''

def listing_links(page):
    return page.locator("a[href*='/home/']").evaluate_all("els=>els.map(a=>({url:a.href,title:(a.innerText||a.getAttribute('aria-label')||'').trim()}))")

def is_blocked(text):
    t=normalize_text(text)
    return ('login required' in t or 'sign in required' in t or 'address display requires sign in' in t or 'join or log in to see' in t or 'captcha' in t or 'verify you are human' in t)

def extract_page(page):
    """Capture source-visible facts and provenance without treating placeholders as values."""
    return page.evaluate("""() => {
      const txt=e=>(e?.innerText||e?.textContent||'').trim();
      const meta=sel=>document.querySelector(sel)?.content||'';
      const title=document.querySelector('h1')?.innerText?.trim()||document.title||'';
      const body=document.body?.innerText||'';
      const jsonld=[];
      for(const s of document.querySelectorAll('script[type="application/ld+json"]')){try{jsonld.push(JSON.parse(s.textContent))}catch{}}
      const facts={};
      for(const row of document.querySelectorAll('tr,dl,.detail-row,[class*=detail-item],[class*=property-info]')){
        const cells=[...row.querySelectorAll('th,td,dt,dd,[class*=label],[class*=value]')].map(txt).filter(Boolean);
        if(cells.length>=2)facts[cells[0].replace(/:$/,'').trim()]=cells.slice(1).join(' ').trim();
      }
      const images=[...document.images].map((im,i)=>({ordinal:i+1,url:im.currentSrc||im.src||im.getAttribute('data-src')||'',alt:im.alt||''})).filter(x=>x.url.startsWith('http'));
      const status=(body.match(/\b(Sold|Terminated|Expired|Suspended|Withdrawn|Inactive|Active|Pending)\b/ig)||[]).slice(0,30);
      const history=[...document.querySelectorAll('table')].map(table=>[...table.querySelectorAll('tr')].map(row=>[...row.querySelectorAll('th,td')].map(txt).filter(Boolean)).filter(row=>row.length));
      return {title,description:meta('meta[name="description"]')||meta('meta[property="og:description"]'),canonical:document.querySelector('link[rel="canonical"]')?.href||location.href,
        og_image:meta('meta[property="og:image"]'),facts,images,status_labels:status,history_tables:history,body_text:body.slice(0,30000),jsonld};
    }""")

def response_capture(response, buffer):
    try:
        if response.status>=400:return
        ctype=response.headers.get('content-type','').lower()
        if 'json' not in ctype:return
        url=response.url
        host=urlparse(url).hostname or ''
        if not host.endswith('housesigma.com'):return
        path=urlparse(url).path
        allowed=('/bkv2/api/search/mapsearchv2/mapfilter','/bkv2/api/search/mapsearchv3/list','/bkv2/api/search/mapsearchv3/listing','/bkv2/api/search/mapsearchv3/feature','/bkv2/api/listing/info/detail_v2')
        if path not in allowed:return
        body=response.json()
        raw=json_dump(body)
        if len(raw.encode()) <= 2_000_000:
            buffer.append({"url":url,"status":response.status,"content_type":ctype,"payload":body})
    except Exception:pass

def expand_gallery(page):
    """Open the ordinary listing gallery and walk its next-photo control when present."""
    try:
        page.get_by_text(re.compile(r"see all\s+\d+\s+(photos|pictures)",re.I)).first.click(timeout=1500)
        page.wait_for_timeout(500)
    except Exception:pass
    expected=page.evaluate("""() => {const t=document.body?.innerText||'';const m=t.match(/see all\\s+(\\d+)\\s+(?:photos|pictures)/i)||t.match(/of\\s+(\\d+)\\s+(?:photos|pictures)/i);return m?Number(m[1]):null}""")
    images=[];seen=set()
    for _ in range(100):
        batch=page.evaluate("""() => [...document.images].map(im=>({url:im.currentSrc||im.src||im.getAttribute('data-src')||'',alt:im.alt||''})).filter(x=>x.url.startsWith('https://')&&new URL(x.url).hostname.endsWith('housesigma.com')&&new URL(x.url).pathname.includes('/file/'))""")
        for im in batch:
            if im['url'] not in seen:
                seen.add(im['url']);images.append({"ordinal":len(images)+1,"url":im['url'],"alt":im['alt']})
        next_button=page.locator("button[aria-label*='next' i],button[title*='next' i],[role=button][aria-label*='next' i]").first
        if not next_button.count() or not next_button.is_visible():break
        before=len(seen)
        try:next_button.click(timeout=1000);page.wait_for_timeout(250)
        except Exception:break
        if len(seen)==before and not page.evaluate("document.querySelector('[aria-label*=next i]')?.disabled === false"):break
    complete=(expected is not None and len(images)>=expected) if expected is not None else None
    return images,{"expected_photo_count":expected,"captured_photo_count":len(images),"photo_gallery_complete":complete,
                   "photo_gallery_note":"Gallery completeness is unknown unless the source exposes a total and all photos were enumerated."}

def archive_photo_bytes(context, images, output_dir):
    output_dir=Path(output_dir);output_dir.mkdir(parents=True,exist_ok=True)
    for photo in images:
        host=(urlparse(photo['url']).hostname or '').lower()
        if not (host=='housesigma.com' or host.endswith('.housesigma.com')):
            photo['archive_status']='not_downloaded_host_not_allowed';continue
        try:
            response=context.request.get(photo['url'],timeout=30000,max_redirects=0)
            if response.status!=200:
                photo['archive_status']=f'http_{response.status}';continue
            content_type=response.headers.get('content-type','').split(';')[0].lower()
            if content_type not in ('image/jpeg','image/png','image/webp'):
                photo['archive_status']='unsupported_image_type';continue
            data=response.body()
            if not data or len(data)>20*1024*1024:
                photo['archive_status']='empty_or_over_20mb';continue
            sha=hashlib.sha256(data).hexdigest();ext=mimetypes.guess_extension(content_type) or '.img';path=output_dir/f'{sha}{ext}'
            if not path.exists():path.write_bytes(data)
            photo.update({'sha256':sha,'content_type':content_type,'local_path':str(path),'archive_status':'archived'})
        except Exception as ex:photo['archive_status']='download_error:'+str(ex)[:160]
        time.sleep(.25)
    return images

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--archive',default='harness/housesigma/runtime/archive.sqlite')
    ap.add_argument('--status',choices=['sold','delisted','both'],default='both')
    ap.add_argument('--run-id',help='Resume a prior run. Without this, starts a new run.')
    ap.add_argument('--headless',action='store_true',help='Use only with an already signed-in profile.')
    ap.add_argument('--max-pages',type=int,default=0,help='Development cap; capped runs cannot pass reconciliation.')
    ap.add_argument('--pause-seconds',type=float,default=1.5)
    ap.add_argument('--range-label',default='source default; inspect and record exact visible date filter')
    ap.add_argument('--sold-url',default='')
    ap.add_argument('--delisted-url',default='')
    ap.add_argument('--ack-authorized-use',action='store_true',help='Acknowledge the user-attested personal-use scope recorded in authorization.json.')
    ap.add_argument('--retry-auth-blocked',action='store_true',help='Retry only records previously blocked because sign-in was required; never retries HTTP denial/challenge/rate limits.')
    args=ap.parse_args()
    if not args.ack_authorized_use:
        ap.error('Live collection requires --ack-authorized-use; the attestation is recorded in authorization.json.')
    archive=Archive(args.archive)
    if args.run_id: rid=args.run_id
    else: rid=archive.create_run({"community":"Harmony, Alberta","statuses":args.status,"range_label":args.range_label,"pause_seconds":args.pause_seconds})
    if args.retry_auth_blocked:
        print(f"Re-queued {archive.retry_auth_blocked(rid)} sign-in-blocked records; access-denied and challenge records remain blocked.")
    targets=['sold','delisted'] if args.status=='both' else [args.status]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=args.headless)
        context=browser.new_context(viewport={"width":1440,"height":1050},locale='en-CA')
        page=context.new_page()
        network=[];page.on('response',lambda res:response_capture(res,network))
        try:
            for status in targets:
                url=(args.sold_url if status=='sold' else args.delisted_url) or BASE+'?'+urlencode({'status':STATUSES[status]})
                page.goto(url,wait_until='domcontentloaded',timeout=90000);page.wait_for_timeout(2000)
                body=page.locator('body').inner_text()
                range_label=args.range_label
                if not args.headless:
                    if is_blocked(body):print('Sign in through the normal HouseSigma interface; the session exists only in memory for this run.')
                    print(f"Set/confirm the {status} date range in the open browser, then press Enter here. Include the exact range displayed in the label; source totals and filters will be recorded.")
                    entered=input('Displayed range label (blank = read it from the page): ').strip()
                    observed=selected_range(page)
                    range_label=observed or entered or args.range_label
                    # Prefer the actual rendered UI label; a typed label cannot claim an unselected period.
                    if observed and entered and normalize_text(observed)!=normalize_text(entered):
                        print(f"Range note: UI shows '{observed}', not '{entered}'; recording the visible UI value.")
                url=page.url
                observed_status=normalize_text(selected_status(page))
                expected_status='sold' if status=='sold' else 'de listed'
                if observed_status and expected_status not in observed_status:
                    partition=archive.add_partition(rid,status,range_label,url)
                    archive.conn.execute("UPDATE partitions SET coverage_note=? WHERE partition_id=?",(f"Visible status control '{observed_status}' did not match requested '{status}'; no records captured.",partition));archive.conn.commit()
                    print(f"Status mismatch for {status}: visible control says {observed_status}; stopping this partition.")
                    continue
                partition=archive.add_partition(rid,status,range_label,url)
                current=page_url(url,1);seen_pages=set();page_idx=0;source_total=None;page_size=None;first_page_loaded=True
                while current and current not in seen_pages:
                    if args.max_pages and page_idx>=args.max_pages:break
                    page_idx+=1;seen_pages.add(current)
                    if first_page_loaded:response=None
                    else:response=page.goto(current,wait_until='domcontentloaded',timeout=90000)
                    first_page_loaded=False;page.wait_for_timeout(3500)
                    if response and response.status in (401,403,429):
                        archive.conn.execute("UPDATE partitions SET coverage_note=? WHERE partition_id=?",(f"Blocked by source HTTP {response.status}; stopped without retrying around restriction.",partition));archive.conn.commit();break
                    body=page.locator('body').inner_text(timeout=20000)
                    if any(x in normalize_text(body) for x in ('captcha','verify you are human','too many requests')):
                        archive.conn.execute("UPDATE partitions SET coverage_note='Source challenge/rate limit encountered; halted.' WHERE partition_id=?",(partition,));archive.conn.commit();break
                    if re.search(r"\b90d\b",body,re.I) and not re.search(r"\ball\b|\b\d+\s*(?:years?|months?)\b",range_label,re.I):
                        archive.conn.execute("UPDATE partitions SET coverage_note='Source UI showed a 90d window; this is not all-history coverage.' WHERE partition_id=?",(partition,));archive.conn.commit()
                    total=parse_total(body)
                    if source_total is None:source_total=total
                    links=listing_links(page);valid_links=[];page_urls=set()
                    for link in links:
                        canonical=canonical_url(link.get('url',''))
                        if canonical and canonical not in page_urls:
                            page_urls.add(canonical);valid_links.append(link)
                    page_size=page_size or len(valid_links) or None
                    raw_status='sold' if status=='sold' else 'de-listed'
                    result_keys=[]
                    for item in valid_links:
                        k=archive.queue_listing(partition,item['url'],page_idx,raw_status)
                        if k:result_keys.append(k)
                    next_candidates=page.locator("a[href*='page='],button[aria-label*='Next'],a[aria-label*='Next']").evaluate_all("els=>els.map(e=>({href:e.href||'',text:(e.innerText||e.getAttribute('aria-label')||'').trim(),disabled:e.disabled||e.getAttribute('aria-disabled')==='true'}))")
                    next_url=''
                    for x in next_candidates:
                        if x['disabled']:continue
                        pn=page_number(x['href']) if x['href'] else 0
                        if pn>page_idx:next_url=x['href'];break
                    if not next_url and total is not None and len(seen_pages)*len(valid_links)<total and valid_links:
                        next_url=page_url(current,page_idx+1)
                    archive.save_page(partition,page_idx,current,len(result_keys),next_url,result_keys,network)
                    network.clear()
                    if not next_url:break
                    current=next_url
                    time.sleep(max(1.0,args.pause_seconds))
                pages_expected=((source_total+page_size-1)//page_size) if source_total is not None and page_size else None
                archive.update_partition_counts(partition,source_total,pages_expected)
                if source_total is None:
                    archive.conn.execute("UPDATE partitions SET coverage_note=coverage_note||' Could not read an authoritative total from source page.' WHERE partition_id=?",(partition,));archive.conn.commit()
                if args.max_pages:
                    archive.conn.execute("UPDATE partitions SET coverage_note=coverage_note||' Development page cap applied; coverage incomplete.' WHERE partition_id=?",(partition,));archive.conn.commit()
                # Details are queued durably before opening; one sequential detail visit at a time.
                records=archive.conn.execute("SELECT listing_key,source_url,state FROM listings WHERE partition_id=? AND state IN ('queued','retryable_error') ORDER BY page_number,listing_key",(partition,)).fetchall()
                for row in records:
                    archive.capture_started(row['listing_key'])
                    try:
                        network.clear()
                        detail_response=page.goto(row['source_url'],wait_until='domcontentloaded',timeout=90000)
                        page.wait_for_timeout(1500)
                        if detail_response and detail_response.status in (401,403,429):
                            archive.fail(row['listing_key'],f"Source returned HTTP {detail_response.status}",blocked=True);continue
                        detail_text=page.locator('body').inner_text(timeout=20000)
                        if is_blocked(detail_text):
                            archive.fail(row['listing_key'],"Authenticated details are unavailable or the page explicitly requires sign-in. Sign in through the source's normal UI and resume.",blocked=True);continue
                        captured=extract_page(page)
                        if is_blocked(captured.get('body_text','')):
                            archive.fail(row['listing_key'],"Source detail fields are masked/login-gated.",blocked=True);continue
                        captured['images'],captured['photo_gallery']=expand_gallery(page)
                        captured['images']=archive_photo_bytes(context,captured['images'],Path(args.archive).parent/'photos')
                        captured.update({"source":"HouseSigma","source_url":row['source_url'],"captured_at":utcnow(),"partition_status":status,"partition_date_label":range_label,"network_json_responses":network[-100:]})
                        archive.save_capture(row['listing_key'],captured,captured.get('images',[]))
                        network.clear();time.sleep(max(1.0,args.pause_seconds))
                    except Exception as ex:archive.fail(row['listing_key'],repr(ex))
                result=archive.reconcile(partition)
                print(json.dumps({"partition":partition,"status":status,"reconciliation":result},indent=2))
            report=archive.report(rid)
            archive.conn.execute("UPDATE runs SET status=?,completed_at=?,report_json=?,error=? WHERE run_id=?",("succeeded" if report['all_partitions_reconciled'] else "incomplete",utcnow(),json_dump(report),"" if report['all_partitions_reconciled'] else "One or more partitions are not fully reconciled.",rid));archive.conn.commit()
            print(json.dumps(archive.report(rid),indent=2))
            if not report['all_partitions_reconciled']:return 2
        except KeyboardInterrupt:
            archive.conn.execute("UPDATE runs SET status='paused',error='Interrupted by operator; resume with --run-id.' WHERE run_id=?",(rid,));archive.conn.commit();print(f"Paused. Resume with --run-id {rid}");return 130
        finally:context.close();browser.close();archive.close()
    return 0
if __name__=='__main__':sys.exit(main())
