"""Independent review collector using the documented Chrome-Stats MCP API.
No browser scraping, internal RPC, or credential logging.
"""
import argparse
import asyncio
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

EXTENSION_ID = "nkbihfbeogaeaoehlefnkodbefgpgknn"
MCP_URL = "https://chrome-stats.com/api/mcp"
MAX_BYTES = 5_000_000

def validate_id(value):
    if not re.fullmatch(r"[a-p]{32}", value):
        raise ValueError("invalid Chrome extension ID")
    return value

def make_args(schema, target):
    props = schema.get("properties", {})
    key = next((k for k in ("id", "extensionId", "extension_id", "itemId") if k in props), None)
    if not key:
        raise ValueError("provider review tool has no recognized target parameter")
    args = {key: validate_id(target)}
    if "platform" in props:
        args["platform"] = "chrome"
    # Request the first indexed page only; never claim full coverage.
    if "page" in props:
        args["page"] = 1
    if "limit" in props:
        args["limit"] = min(100, props["limit"].get("maximum", 100))
    if set(schema.get("required", [])) - set(args):
        raise ValueError("provider review tool has unsupported required parameters")
    return args

def find_rows(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in ("reviews", "items", "data", "result"):
            if k in obj:
                return find_rows(obj[k])
    raise ValueError("unrecognized response; no data saved")

def first(row, keys):
    for k in keys:
        if k in row and row[k] is not None:
            return row[k]
    return None

def normalize(payload, target):
    result = {}
    for row in find_rows(payload):
        if not isinstance(row, dict):
            raise ValueError("invalid review row")
        rating = first(row, ("rating", "stars", "score"))
        body = first(row, ("comment", "content", "text", "review"))
        date = first(row, ("createTime", "date", "publishedDate", "published_date", "timestamp", "createdAt"))
        if type(rating) is not int or not 1 <= rating <= 5 or not isinstance(body, str) or date is None:
            raise ValueError("missing or unsupported rating, original text, or date")
        # Keep provider date unchanged. No fabricated ISO timestamp.
        rid = first(row, ("reviewId", "review_id", "id", "name"))
        if rid is None:
            rid = "sha256:" + hashlib.sha256(json.dumps([target, rating, body, date], ensure_ascii=False).encode()).hexdigest()
        key = str(rid)
        result[key] = {"review_id": key, "rating": rating, "published_date": date, "content": body}
    return list(result.values())

async def fetch(target, key):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    async with streamablehttp_client(MCP_URL, headers={"x-api-key": key}) as (reader, writer, _):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            tool = next((t for t in tools.tools if t.name == "get_reviews"), None)
            if tool is None:
                raise ValueError("provider get_reviews tool unavailable")
            response = await session.call_tool(tool.name, arguments=make_args(tool.inputSchema, target))
            if response.isError:
                raise ValueError("provider rejected review request")
            obj = getattr(response, "structuredContent", None)
            if obj is None:
                blocks = [c.text for c in response.content if getattr(c, "type", None) == "text"]
                if len(blocks) != 1 or len(blocks[0].encode()) > MAX_BYTES:
                    raise ValueError("unsupported or oversized provider result")
                obj = json.loads(blocks[0])
            if len(json.dumps(obj, ensure_ascii=False).encode()) > MAX_BYTES:
                raise ValueError("provider result exceeds size bound")
            return normalize(obj, target)

def merge_save(path, target, rows):
    if not rows:
        raise ValueError("empty sample; previous data preserved")
    data = {"schema": 1, "source": "chrome-stats", "targets": {}}
    if path.exists():
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("archive exceeds size bound")
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema") != 1 or data.get("source") != "chrome-stats" or not isinstance(data.get("targets"), dict):
            raise ValueError("unexpected archive format")
    old = data["targets"].get(target, {}).get("reviews", [])
    by_id = {r["review_id"]: r for r in old}
    by_id.update({r["review_id"]: r for r in rows})
    data["targets"][target] = {"coverage": "bounded_provider_sample_not_full_or_verified_newest",
                               "last_fetch_utc": datetime.now(timezone.utc).isoformat(),
                               "reviews": list(by_id.values())}
    encoded = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    if len(encoded) > MAX_BYTES:
        raise ValueError("archive exceeds size bound")
    temp = path.with_suffix(".tmp")
    temp.write_bytes(encoded)
    temp.replace(path)
    return len(rows), len(by_id)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--target", default=EXTENSION_ID)
    p.add_argument("--output", type=Path, default=Path("reviews_result.json"))
    args = p.parse_args()
    key = os.environ.get("CHROME_STATS_API_KEY")
    if not key:
        p.error("CHROME_STATS_API_KEY is not configured; no requests made")
    try:
        target = validate_id(args.target)
        rows = asyncio.run(asyncio.wait_for(fetch(target, key), timeout=60))
        count, total = merge_save(args.output, target, rows)
    except Exception as e:
        # No provider response bodies or secrets in logs.
        print("Collection stopped:", type(e).__name__)
        return 2
    print(json.dumps({"source":"chrome-stats","received":count,"stored":total,"coverage":"bounded_provider_sample_not_full_or_verified_newest"}))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
