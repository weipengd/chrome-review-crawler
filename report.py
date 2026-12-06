"""Generate a static Chinese market dashboard from dated official snapshots."""
import json, html, csv, argparse
from datetime import date,timedelta
from pathlib import Path
from collections import defaultdict,Counter
from html import escape

def analyze(snapshots):
    days=sorted(snapshots)
    if not days: return {"days":[],"growth":{},"new":[],"categories":[],"series":[],"latest":[]}
    last=days[-1]; latest={r["id"]:r for r in snapshots[last]}; first={}
    catalog={}
    for d in days:
        for r in snapshots[d]:
            first.setdefault(r["id"],d);catalog[r["id"]]=r
    growth={}
    for n in (7,30,90):
        baseline=last-timedelta(days=n)
        prev={r["id"]:r for r in snapshots.get(baseline,[])}
        rows=[]
        for key,r in latest.items():
            old=prev.get(key)
            if not old or old.get("users") is None or r.get("users") is None:continue
            change=r["users"]-old["users"]
            pct=round(change/old["users"]*100,2) if old["users"]>0 else None
            rc=r.get("ratings_count");bc=old.get("ratings_count")
            rows.append({"name":r["name"],"id":key,"category":r.get("category") or "未知","users":r["users"],"delta":change,"pct":pct,"ratings_delta":rc-bc if rc is not None and bc is not None else None})
        growth[n]={"baseline":baseline.isoformat(),"matched":len(rows),"by_delta":sorted(rows,key=lambda r:-r["delta"]),"by_pct":sorted([r for r in rows if r["pct"] is not None],key=lambda r:-r["pct"])}
    launches=defaultdict(Counter); discovered=defaultdict(Counter); new=[]
    for key,r in catalog.items():
        cat=r.get("category") or "未知"
        if first[key]!=days[0]: discovered[first[key]][cat]+=1
        published=r.get("published_date")
        try: pd=date.fromisoformat(published) if published else None
        except ValueError: pd=None
        if pd and pd<=last and r.get("published_source")=="official_explicit_field":
            launches[pd][cat]+=1
            new.append({"name":r["name"],"category":cat,"date":pd.isoformat(),"first_seen":first[key].isoformat(),"users":r.get("users")})
    windows={}
    for n in (7,30,90):
        start=last-timedelta(days=n-1)
        a=Counter();b=Counter();delta=Counter();matched=Counter()
        for d,counts in launches.items():
            if start<=d<=last:a.update(counts)
        for d,counts in discovered.items():
            if start<=d<=last:b.update(counts)
        for r in growth[n]["by_delta"]:
            delta[r["category"]]+=r["delta"];matched[r["category"]]+=1
        windows[n]={"launch":dict(a),"discovery":dict(b),"growth":dict(delta),"matched":dict(matched),
                    "launch_days":[[(start+timedelta(days=i)).isoformat(),sum(launches.get(start+timedelta(days=i),{}).values())] for i in range(n)],
                    "discovery_days":[[d.isoformat(),sum(discovered.get(d,{}).values())] for d in days if start<=d<=last and d!=days[0]]}
    # Fixed cohort: only plugins present on every observed date; avoid artificial growth from coverage changes.
    cohort=set.intersection(*(set(r["id"] for r in snapshots[d] if r.get("users") is not None) for d in days))
    series=[]
    for d in days:
        vals={r["id"]:r["users"] for r in snapshots[d] if r["id"] in cohort}
        series.append([d.isoformat(),sum(vals.values()) if cohort else None])
    return {"days":[d.isoformat() for d in days],"growth":growth,"windows":windows,"new":sorted(new,key=lambda r:r["date"],reverse=True),
            "series":series,"cohort":len(cohort),"latest":[dict(r,first_seen=first[r["id"]].isoformat()) for r in latest.values()],
            "verified_launch_count":len(new),"catalog_count":len(catalog)}

def table(headers,rows):
    if not rows:return "<p class='empty'>暂无可验证数据</p>"
    def value(x):return escape(str(x)) if x is not None else "未取得"
    return "<div class='scroll'><table><thead><tr>"+"".join("<th>"+value(h)+"</th>" for h in headers)+"</tr></thead><tbody>"+"".join("<tr>"+"".join("<td>"+value(x)+"</td>" for x in row)+"</tr>" for row in rows)+"</tbody></table></div>"
def bars(rows):
    if not rows:return "<p class='empty'>暂无可验证数据</p>"
    scale=max([abs(v) for _,v in rows]+[1])
    return "".join("<div class='barrow'><span>"+escape(str(k))+"</span><div class='track'><i style='width:"+str(abs(v)/scale*100)+"%;background:"+("#397b6d" if v>=0 else "#b65b55")+"'></i></div><b>"+f"{v:,}"+"</b></div>" for k,v in rows)
def line(points):
    pts=[(d,v) for d,v in points if v is not None]
    if len(pts)<2:return "<p class='empty'>至少需要两个有效观测点；不补造历史</p>"
    lo=min(v for _,v in pts);hi=max(v for _,v in pts);span=max(hi-lo,1)
    xy=[(36+i*680/(len(pts)-1),155-(v-lo)*125/span) for i,(_,v) in enumerate(pts)]
    coords=" ".join(f"{x:.1f},{y:.1f}" for x,y in xy)
    return f'<svg viewBox="0 0 750 190" role="img" aria-label="趋势图"><path d="M36 25V155H716" fill="none" stroke="#aaa"/><polyline points="{coords}" fill="none" stroke="#397b6d" stroke-width="3"/><text x="36" y="17">{hi:,}</text><text x="36" y="177">{pts[0][0]}</text><text x="716" y="177" text-anchor="end">{pts[-1][0]}</text></svg>'
def render(a):
    style="body{font:15px system-ui,sans-serif;max-width:1200px;margin:30px auto;padding:0 20px;color:#182d34;background:#f7faf9}section{background:white;border:1px solid #dce5e2;padding:20px;margin:16px 0;border-radius:12px}h1,h2,h3{color:#234c46}table{width:100%;border-collapse:collapse;text-align:left}td,th{padding:10px;border-bottom:1px solid #e4ebe9}th{background:#eef3f1}.scroll{overflow:auto}.empty{color:#746e63;background:#faf7ef;padding:12px}.barrow{display:grid;grid-template-columns:minmax(90px,1fr) 2fr 80px;gap:12px;align-items:center;margin:9px 0}.track{height:12px;background:#edf1ef}.track i{display:block;height:100%}svg{width:100%;max-width:750px}small{color:#536b68}"
    out=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Chrome 插件市场雷达</title><style>'+style+'</style><h1>Chrome 插件市场雷达</h1>']
    if not a["days"]:return "".join(out)+"<p>暂无官方数据</p></html>"
    out.append(f"<p>观测日期：{a['days'][-1]} · 历史快照 {len(a['days'])} 天 · 本次 {len(a['latest'])} 款 · 累计 {a['catalog_count']} 款</p><p><small>仅监测公开官方页面的有限样本；不是全市场。展示用户量为取整值。首次发现不等于上架，初次建库不计入新增。没有准确基线则不计算增速。</small></p>")
    out.append("<section><h2>用户增长方向 · 固定样本</h2><p>可比插件数："+str(a["cohort"])+"</p>"+line(a["series"])+"</section>")
    for n in (7,30,90):
        g=a["growth"][n];w=a["windows"][n]
        out.append(f"<section><h2>最近 {n} 天</h2><p>准确基线 {g['baseline']} · 可比插件 {g['matched']} 款</p><h3>展示用户净增 TOP 20</h3>")
        out.append(bars([(r["name"],r["delta"]) for r in g["by_delta"][:20]]))
        out.append("<h3>增速 TOP 20（%）</h3>"+table(["插件","分类","用户数","净增","增速%","评分人数变化"],[[r[k] for k in ("name","category","users","delta","pct","ratings_delta")] for r in g["by_pct"][:20]]))
        out.append("<h3>分类净增对比</h3>"+bars(sorted(w["growth"].items(),key=lambda x:-x[1])))
        out.append("<h3>官方明确上架日期趋势 · 样本</h3>"+(line(w["launch_days"] ) if w["launch"] else "<p class='empty'>本窗口没有核实的上架日期记录；不能解释为零上架。</p>"))
        out.append("<h3>集中上架分类</h3>"+bars(sorted(w["launch"].items(),key=lambda x:-x[1])))
        out.append("<h3>首次发现趋势（不是上架量）</h3>"+line(w["discovery_days"])+"<h3>首次发现分类对比</h3>"+bars(sorted(w["discovery"].items(),key=lambda x:-x[1]))+"</section>")
    out.append("<section><h2>官方明确上架时间</h2>"+table(["插件","分类","上架日期","首次发现","用户数"],[[r[k] for k in ("name","category","date","first_seen","users")] for r in a["new"][:100]])+"</section>")
    out.append("<section><h2>插件基础数据</h2>"+table(["插件","分类","展示用户","评分","评分人数","上架日期","更新时间","首次发现","官方链接"],[[r.get(k) for k in ("name","category","users_display","rating","ratings_display","published_date","updated","first_seen","url")] for r in sorted(a["latest"],key=lambda r:-(r.get("users") or 0))])+"</section></html>")
    return "".join(out)

def main():
    p=argparse.ArgumentParser();p.add_argument("--data",type=Path,default=Path("data"));p.add_argument("--output",type=Path,default=Path("docs"));a=p.parse_args()
    snaps={}
    for f in sorted(a.data.glob("????-??-??.json")):
        doc=json.loads(f.read_text());d=date.fromisoformat(f.stem)
        if doc["source"]=="official_public_pages" and doc["observed_at"][:10]==f.stem:snaps[d]=doc["items"]
    result=analyze(snaps);a.output.mkdir(exist_ok=True,parents=True)
    (a.output/"index.html").write_text(render(result),encoding="utf-8")
    (a.output/"market.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"days":len(result["days"]),"catalog":result.get("catalog_count",0),"verified_launch":result.get("verified_launch_count",0),"matched":{n:g["matched"] for n,g in result["growth"].items()}}))
if __name__=="__main__":main()
