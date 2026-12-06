"""Independent browser collector, based on Gemini's Python/Playwright design."""
import argparse
import asyncio
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

EXTENSION_ID = "hmdcmlfkchdmnmnmheododdhjedfccka"
ORIGIN = "https://chromewebstore.google.com"
AGENT = "IndependentReviewCollector/0.1"
MAX_BYTES = 5_000_000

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

def parse_date(value):
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except (TypeError, ValueError):
            pass
    raise ValueError("unrecognized review date")

def normalize(rows, target, stars=(1, 2)):
    result = {}
    for row in rows:
        rating, content, date = row["rating"], row["content"], row["published_date"]
        if type(rating) is not int or not 1 <= rating <= 5 or not isinstance(content, str) or not content.strip():
            raise ValueError("review lacks exact text or rating")
        iso = parse_date(date)
        if rating not in stars:
            continue
        rid = row.get("review_id") or hashlib.sha256(json.dumps([target, rating, date, content], ensure_ascii=False).encode()).hexdigest()
        result[rid] = {"review_id": rid, "rating": rating, "published_date": date,
                       "date_iso": iso, "content": content}
    return list(result.values())

async def read_cards(page):
    # Unlike the original snippet, do not save truncated network packets or guess
    # review text from a card's entire innerText. Unknown layouts fail closed.
    return await page.evaluate("""() => {
        const output = [];
        for (const card of document.querySelectorAll('article, [role="listitem"], [data-review-id]')) {
            const star = card.querySelector('[aria-label*="out of 5 stars"]');
            if (!star) continue;
            const m = star.getAttribute('aria-label').match(/([1-5])\\s+out of\\s+5 stars/i);
            const body = card.querySelector('[data-review-text], [itemprop="reviewBody"]');
            const date = card.querySelector('time, [itemprop="datePublished"], [data-review-date]');
            output.push({rating: m ? Number(m[1]) : null,
                content: body ? body.textContent : null,
                published_date: date ? (date.getAttribute('datetime') || date.textContent.trim()) : null,
                review_id: card.getAttribute('data-review-id')});
        }
        return output;
    }""")

def merge_save(path, target, rows, coverage):
    if not rows:
        raise ValueError("empty review result; previous file preserved")
    data = {"schema": 2, "source": "independent_browser", "targets": {}}
    if path.exists():
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("archive too large")
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema") != 2 or data.get("source") != "independent_browser":
            raise ValueError("incompatible archive; previous file preserved")
    old = data["targets"].get(target, {}).get("reviews", [])
    unique = {r["review_id"]: r for r in old}
    unique.update({r["review_id"]: r for r in rows})
    data["targets"][target] = {"coverage": coverage, "last_fetch_utc": datetime.now(timezone.utc).isoformat(),
                               "reviews": list(unique.values())}
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError("archive too large")
    temp = path.with_suffix(".tmp")
    temp.write_bytes(raw)
    temp.replace(path)
    return len(unique)

def select_ordered_low_reviews(rows, limit=100, sort_by="lowest_rating"):
    """Preserve source order. Never claim a sorted result by silently reordering it."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("invalid limit")
    if sort_by not in ("lowest_rating", "newest"):
        raise ValueError("invalid ranking")
    unique = {}
    for row in rows:
        rid = row["review_id"]
        if rid in unique and unique[rid] != row:
            raise ValueError("conflicting duplicate review")
        unique[rid] = row
    ordered = list(unique.values())
    field = "date_iso" if sort_by == "newest" else "rating"
    if any((a[field] < b[field] if sort_by == "newest" else a[field] > b[field])
           for a, b in zip(ordered, ordered[1:])):
        raise ValueError("source ordering not verified")
    low = [r for r in ordered if r["rating"] in (1, 2)]
    return low[:limit]


async def browser_check(target, policy, review_mode=False, limit=100, sort_by='lowest_rating'):
    if type(limit) is not int or not 1 <= limit <= 100 or sort_by not in ('lowest_rating', 'newest'):
        raise ValueError('invalid collection options')
    from playwright.async_api import async_playwright
    detail = f"{ORIGIN}/detail/{target}?hl=en"
    review_url = f"{ORIGIN}/detail/{target}/reviews?hl=en"
    allowed = policy_allows(policy, review_url)
    if review_mode and not allowed:
        raise Blocked("official robots policy disallows review path; no review requests made")
    url = review_url if review_mode else detail
    if not policy_allows(policy, url):
        raise Blocked("target path restricted")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            context = await browser.new_context(locale="en-US", user_agent=AGENT)
            page = await context.new_page()
            page.set_default_timeout(12000)
            async def guard(route):
                req = route.request
                u = urlsplit(req.url)
                if req.is_navigation_request():
                    if not policy_allows(policy, req.url):
                        return await route.abort()
                # Do not intercept or deliberately use undocumented backend RPC.
                if u.hostname == "chromewebstore.google.com" and "batchexecute" in u.path:
                    return await route.abort()
                await route.continue_()
            await page.route("**/*", guard)
            response = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            if not response or response.status != 200 or not policy_allows(policy, page.url):
                raise Blocked("navigation failed or access restricted")
            if target not in urlsplit(page.url).path:
                raise Blocked("unexpected destination")
            if not review_mode:
                heading = await page.locator("h1").first.inner_text(timeout=12000)
                if not heading.strip():
                    raise ValueError("product title missing")
                print(json.dumps({"state":"metadata_received","title":heading,"http_status":response.status,
                                  "review_path_allowed":allowed,"reviews_collected":0}, ensure_ascii=False))
                return []
            # Only use explicit UI sort, never assume a click means sorting succeeded.
            sort_label = "Most recent" if sort_by == "newest" else "Lowest rating"
            recent = page.locator("select").filter(has=page.locator("option", has_text=sort_label))
            if await recent.count() != 1:
                raise ValueError("requested sort not verifiable")
            await recent.select_option(label=sort_label)
            if await recent.locator("option:checked").inner_text() != sort_label:
                raise ValueError("sort not verified")
            all_languages = page.locator("select").filter(has=page.locator("option", has_text="All languages"))
            if await all_languages.count() != 1:
                raise ValueError("original language setting not verifiable")
            await all_languages.select_option(label="All languages")
            if await all_languages.locator("option:checked").inner_text() != "All languages":
                raise ValueError("language selection not verified")
            seen = {}
            for i in range(8):
                batch = normalize(await read_cards(page), target, (1, 2, 3, 4, 5))
                if not batch:
                    raise ValueError("no verifiable review cards")
                for row in batch:
                    rid = row["review_id"]
                    if rid in seen and seen[rid] != row:
                        raise ValueError("review changed during pagination")
                    seen[rid] = row
                low = select_ordered_low_reviews(seen.values(), limit, sort_by)
                if len(low) == limit:
                    return low
                load = page.get_by_role("button", name=re.compile(r"^(Load more|More reviews)$", re.I))
                if await load.count() != 1 or not await load.is_visible():
                    break
                await load.click()
                await asyncio.sleep(3)
            raise ValueError("requested review count not reached; no archive update")
        finally:
            await browser.close()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target", default=EXTENSION_ID)
    p.add_argument("--reviews", action="store_true")
    p.add_argument("--limit", type=int, choices=range(1, 101), default=100, metavar="1..100")
    p.add_argument("--sort", choices=("lowest_rating", "newest"), default="lowest_rating")
    p.add_argument("--confirmed-source-permission", action="store_true")
    p.add_argument("--output", type=Path, default=Path("reviews_result.json"))
    args = p.parse_args()
    try:
        target = validate_id(args.target)
        policy = read_policy()
        review_url = f"{ORIGIN}/detail/{target}/reviews?hl=en"
        allowed = policy_allows(policy, review_url)
        print(json.dumps({"state":"policy_checked","review_path_allowed":allowed,"reviews_collected":0}))
        if args.reviews:
            if not allowed:
                raise Blocked("official review path disallowed; zero review requests")
            if not args.confirmed_source_permission:
                raise Blocked("source reuse permission not confirmed")
        rows = asyncio.run(asyncio.wait_for(browser_check(target, policy, args.reviews, args.limit, args.sort), timeout=100))
        if args.reviews:
            total = merge_save(args.output, target, rows, f"bounded_{args.limit}_{args.sort}_low_ratings")
            print(json.dumps({"state":"reviews_received","reviews_collected":len(rows),"total":total}))
        return 0
    except Blocked as exc:
        print(json.dumps({"state":"blocked","reason":str(exc),"reviews_collected":0}))
        return 2
    except Exception as exc:
        print(json.dumps({"state":"failed","error_type":type(exc).__name__,"reviews_collected":0}))
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
