"""Bounded, public-source asset capture. Never follows user-supplied URLs."""
import hashlib,io,os,sqlite3,urllib.request,urllib.error,urllib.parse,datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
MAX=16*1024*1024
def file_type(data):
    if data.startswith(b"%PDF-"):return "application/pdf",".pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):return "image/png",".png"
    if data.startswith(b"\xff\xd8\xff"):return "image/jpeg",".jpg"
    if data[:4]==b"RIFF" and data[8:12]==b"WEBP":return "image/webp",".webp"
    return "application/octet-stream",".bin"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def stamp():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def fetch_one(item):
    url=item["url"]
    try:
        # URLs come only from reviewed source code, not HTTP request or imported data.
        if urllib.parse.urlsplit(url).scheme!="https":return url,None,"not HTTPS"
        opener=urllib.request.build_opener(NoRedirect)
        req=urllib.request.Request(url,headers={"User-Agent":"HarmonyProperty/1.0 (private document reference)","Accept":"application/pdf,image/png,image/jpeg,image/webp,*/*;q=0.2"})
        with opener.open(req,timeout=5) as res:
            if int(res.headers.get("Content-Length","0"))>MAX:return url,None,"too large; use original link"
            data=res.read(MAX+1)
        if len(data)>MAX:return url,None,"too large; use original link"
        mime,ext=file_type(data)
        if mime=="application/octet-stream":return url,None,"unsupported format; use original link"
        return url,data,"stored"
    except urllib.error.HTTPError as e:return url,None,"HTTP "+str(e.code)+"; use original link"
    except Exception as e:return url,None,type(e).__name__+"; use original link"
def main():
    # Ensure the application initialized its schema on the mounted volume.
    import app
    from seed import catalogue
    from research_v5 import community_documents
    root=Path(os.environ.get("DATA_DIR",str(Path(__file__).parent/"data")))
    c=sqlite3.connect(root/"harmony.sqlite",timeout=20)
    c.execute("PRAGMA foreign_keys=ON")
    known=catalogue()["web_asset_manifest"]+community_documents()
    work=[];seen=set()
    for x in known:
        url=x.get("url")
        if not url or url in seen or x.get("kind") in ("floorplan_svg","community_page"):continue
        seen.add(url)
        if c.execute("SELECT 1 FROM r_media_cache WHERE url=?",(url,)).fetchone():continue
        work.append(x)
    # Sequential batch of small worker pool; startup command has a separate wall clock limit.
    with ThreadPoolExecutor(max_workers=4) as pool:
        for url,data,status in pool.map(fetch_one,work[:24]):
            sha=None
            if data:
                sha=hashlib.sha256(data).hexdigest();_,ext=file_type(data)
                name=urllib.parse.unquote(urllib.parse.urlsplit(url).path.split("/")[-1])[:180] or ("document"+ext)
                c.execute("INSERT OR IGNORE INTO assets VALUES(?,?,?)",(sha,name,data))
            c.execute("INSERT OR REPLACE INTO r_media_cache VALUES(?,?,?,?)",(url,sha,status,stamp()))
            c.commit()
    print("Reviewed public asset cache:",c.execute("SELECT status,COUNT(*) FROM r_media_cache GROUP BY status").fetchall(),flush=True)
    c.close()
if __name__=="__main__":main()
