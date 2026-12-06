"""Collect public official listing metadata only. No reviews or third-party services."""
import argparse, asyncio, json, re, hashlib
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urljoin
from urllib.request import Request, build_opener, HTTPRedirectHandler
ORIGIN = "https://chromewebstore.google.com"
AGENT = "IndependentMarketMonitor/1.0"
ID = re.compile(r"[a-p]{32}")
class Blocked(RuntimeError):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def validate_id(target):
    if not re.fullmatch(r"[a-p]{32}", target):
        raise ValueError("invalid extension ID")
    return target

def policy_allows(policy, url):
    """Conservative policy check: deny matching applicable rules; unknown policy fails closed."""
    u = urlsplit(url)
    if u.scheme != "https" or u.netloc != "chromewebstore.google.com":
        return False
    applicable = False
    group_seen = False
    saw_wildcard = False
    rules_seen = False
    path = u.path + ("?" + u.query if u.query else "")
    for raw in policy.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        k, sep, v = line.partition(":")
        if not sep:
            raise Blocked("unrecognized robots policy")
        k, v = k.strip().lower(), v.strip()
        if k == "user-agent":
            if rules_seen:
                applicable = False
                rules_seen = False
            group_seen = True
            if v == "*":
                saw_wildcard = True
                applicable = True
            elif v.lower() in AGENT.lower():
                applicable = True
        elif k in ("allow", "disallow"):
            if not group_seen:
                raise Blocked("unrecognized robots group")
            rules_seen = True
            if applicable and k == "disallow" and v:
                end = v.endswith("$")
                expr = v[:-1] if end else v
                pattern = "^" + ".*".join(re.escape(part) for part in expr.split("*")) + ("$" if end else "")
                if re.search(pattern, path):
                    return False
    if not saw_wildcard:
        raise Blocked("robots default group missing")
    return True

def read_policy():
    try:
        req = Request(ORIGIN + "/robots.txt", headers={"User-Agent": AGENT})
        with build_opener(NoRedirect()).open(req, timeout=15) as resp:
            raw = resp.read(65537)
            if resp.status != 200 or not raw or len(raw) > 65536:
                raise Blocked("invalid policy response")
            return raw.decode("utf-8")
    except Exception as exc:
        raise Blocked("robots policy unavailable") from exc


def count_value(s):
    if s is None: return None
    m = re.fullmatch(r"([\d,]+(?:\.\d+)?)\s*([KMB])?", s.strip(), re.I)
    if not m: return None
    from decimal import Decimal
    return int(Decimal(m[1].replace(",","")) * {None:1,"K":1000,"M":1000000,"B":1000000000}[m[2].upper() if m[2] else None])

def detail_link(url):
    u=urlsplit(urljoin(ORIGIN,url))
    if u.scheme!="https" or u.netloc!="chromewebstore.google.com": return None
    p=u.path.strip("/").split("/")
    if len(p) not in (2,3) or p[0]!="detail" or not ID.fullmatch(p[-1]): return None
    return p[-1], ORIGIN+"/"+"/".join(p)

def extract_meta(title, body, url, structured=None):
    def field(label):
        m=re.search(r"(?m)^\s*"+re.escape(label)+r"\s*\n\s*([^\n]+)",body)
        return m[1].strip() if m else None
    def find(pattern):
        m=re.search(pattern,body,re.I|re.M)
        return m[1] if m else None
    rating=find(r"^\s*([0-5]\.\d)\s*(?:out of 5)?\s*$")
    if rating is None: rating=find(r"Average rating ([0-5]\.\d) out of 5")
    users=find(r"([\d,]+(?:\.\d+)?\s*[KMB]?)\s+users\b")
    ratings=find(r"([\d,]+(?:\.\d+)?\s*[KMB]?)\s+ratings?\b")
    structured=structured or {}
    category=structured.get("category") or field("Category")
    published=structured.get("published") or field("Published") or field("Release date")
    if published:
        try:
            published=datetime.fromisoformat(published.replace("Z","+00:00")).date().isoformat()
        except ValueError:
            try: published=datetime.strptime(published,"%B %d, %Y").date().isoformat()
            except ValueError: published=None
    return {"id":detail_link(url)[0],"name":title.strip(),"url":detail_link(url)[1],
      "users_display":users,"users":count_value(users),"rating":float(rating) if rating else None,
      "ratings_display":ratings,"ratings_count":count_value(ratings),"category":category,
      "published_date":published,"published_source":"official_explicit_field" if published else None,
      "updated":field("Updated"),"version":field("Version")}

async def collect(config,policy,budget):
    from playwright.async_api import async_playwright
    discovered={}
    for url in config["seeds"]:
        link=detail_link(url)
        if link: discovered[link[0]]=link[1]
    errors=[]; results=[]; discovery={}
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True)
        try:
            ctx=await browser.new_context(locale="en-US",user_agent=AGENT)
            page=await ctx.new_page()
            async def guard(route):
                req=route.request; u=urlsplit(req.url)
                if req.is_navigation_request() and not policy_allows(policy,req.url): return await route.abort()
                if u.hostname=="chromewebstore.google.com" and "batchexecute" in u.path: return await route.abort()
                await route.continue_()
            await page.route("**/*",guard)
            async def visit(url):
                if not policy_allows(policy,url): raise Blocked("path not allowed")
                resp=await page.goto(url,wait_until="domcontentloaded",timeout=20000)
                if not resp or resp.status!=200 or not policy_allows(policy,page.url): raise Blocked("page unavailable")
                if "/unsupported" in page.url: raise Blocked("unsupported page")
                await asyncio.sleep(1)
            for source in config["discovery_pages"]:
                try:
                    await visit(source)
                    hrefs=await page.locator("a[href]").evaluate_all("(nodes)=>nodes.map(n=>n.href)")
                    links=dict(x for href in hrefs if (x:=detail_link(href)))
                    for key,url in links.items(): discovered.setdefault(key,url)
                    discovery[source]=len(links)
                except Exception as exc: errors.append({"url":source,"error":type(exc).__name__})
                await asyncio.sleep(1)
            # Stable watchlist first, then fresh discoveries. Cap requests; do not claim full coverage.
            for target,url in list(discovered.items())[:budget]:
                try:
                    await visit(url)
                    if not detail_link(page.url) or detail_link(page.url)[0]!=target: raise Blocked("wrong listing")
                    title=await page.locator("h1").first.inner_text(timeout=10000)
                    body=await page.locator("body").inner_text(timeout=10000)
                    # Use only labeled public fields; never infer release date from Updated.
                    fields=await page.evaluate("""() => {
                      let category=null,published=null;
                      for(const el of document.querySelectorAll('script[type="application/ld+json"]')){
                        try {const d=JSON.parse(el.textContent);for(const x of (Array.isArray(d)?d:[d])){
                          if(['SoftwareApplication','WebApplication','MobileApplication'].includes(x['@type'])){
                            if(typeof x.applicationCategory==='string') category=x.applicationCategory;
                            if(typeof x.datePublished==='string') published=x.datePublished;
                          }
                        }}catch(e){}
                      }
                      if(!category){
                        const main=document.querySelector('main')||document;
                        const a=Array.from(main.querySelectorAll('a[href*="/category/"]')).filter(n=>n.textContent.trim()&& !['Extensions','Themes','Discover'].includes(n.textContent.trim()));
                        if(a.length===1)category=a[0].textContent.trim();
                      }
                      return {category,published};
                    }""")
                    row=extract_meta(title,body,page.url,fields)
                    if not row["name"] or row["users"] is None: raise ValueError("required listing fields missing")
                    results.append(row)
                except Exception as exc: errors.append({"url":url,"error":type(exc).__name__})
                await asyncio.sleep(1)
        finally: await browser.close()
    return {"observed_at":datetime.now(timezone.utc).isoformat(),"source":"official_public_pages",
       "coverage":"bounded_watchlist_and_featured_collections","discovered_count":len(discovered),
       "discovery":discovery,"attempted":min(budget,len(discovered)),"errors":errors,"items":results}

def main():
    p=argparse.ArgumentParser();p.add_argument("--budget",type=int,default=40,choices=range(1,101),metavar="1..100")
    p.add_argument("--config",type=Path,default=Path("watchlist.json"));p.add_argument("--output",type=Path,default=Path("data"));a=p.parse_args()
    config=json.loads(a.config.read_text()); snap=asyncio.run(collect(config,read_policy(),a.budget))
    if not snap["items"]: raise SystemExit("No valid official metadata; previous snapshots untouched")
    a.output.mkdir(parents=True,exist_ok=True)
    path=a.output/(snap["observed_at"][:10]+".json")
    # Keep one observation per UTC day; merge successful same-day observations.
    if path.exists():
        old=json.loads(path.read_text()); merged={r["id"]:r for r in old["items"]}
        for row in snap["items"]: merged[row["id"]]=row
        snap["items"]=list(merged.values())
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(snap,ensure_ascii=False,indent=2),encoding="utf-8");tmp.replace(path)
    print(json.dumps({"snapshot":str(path),"collected":len(snap["items"]),"discovered":snap["discovered_count"],"errors":len(snap["errors"]),"discovery":snap["discovery"]},ensure_ascii=False))
if __name__=="__main__": main()
