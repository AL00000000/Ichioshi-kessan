"""local/consensus/raw の記録から、最新値(latest.json)と予想の推移(hist.json)を更新し、手元のページ local/consensus/page.html を作る。"""
import gzip
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import openpyxl

OUT = Path(__file__).parent.parent / "local" / "consensus"
JST = timezone(timedelta(hours=9))


def jl(n, dflt):
    p = OUT / n
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else dflt


def dump(n, o):
    (OUT / n).write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def day(ts):
    return datetime.fromtimestamp(ts, JST).strftime("%Y-%m-%d") if ts else None


def r2(v, n=2):
    return None if v is None or isinstance(v, str) else round(v, n)


names = {}
for r in openpyxl.load_workbook(OUT.parent / "study" / "margin.xlsx", read_only=True).active.iter_rows(values_only=True):
    if r[0] and r[2]:
        names[str(r[0]).strip()[:4]] = [str(r[1]).replace("（株）", ""), str(r[2])[:2]]
latest, hist = jl("latest.json", {}), jl("hist.json", {})
since = max((x["d"] for x in latest.values()), default="")
for f in sorted((OUT / "raw").glob("*.jsonl.gz")):
    if f.name[:10] < since:
        continue
    with gzip.open(f, "rt", encoding="utf-8") as fh:
        lines = []
        try:
            lines.extend(fh)
        except EOFError:  # 書き込み途中
            pass
    for ln in lines:
        try:
            x = json.loads(ln)
        except json.JSONDecodeError:
            continue
        r, d, c = x["r"], x["d"], x["c"]
        fd, tr = r.get("financialData", {}), {t["period"]: t for t in r.get("earningsTrend", {}).get("trend", [])}
        per = {}
        for p in ("0q", "+1q", "0y", "+1y"):
            t = tr.get(p, {})
            e, v, w, u = (t.get(k, {}) for k in ("earningsEstimate", "revenueEstimate", "epsTrend", "epsRevisions"))
            if "avg" in e or v.get("avg"):
                per[p] = [t.get("endDate"), r2(e.get("avg")), r2(e.get("low")), r2(e.get("high")), e.get("numberOfAnalysts"), r2(e.get("yearAgoEps")),
                          v.get("avg"), v.get("low"), v.get("high"), v.get("numberOfAnalysts"), v.get("yearAgoRevenue"),
                          *[r2(w.get(k)) for k in ("7daysAgo", "30daysAgo", "60daysAgo", "90daysAgo")],
                          u.get("upLast7days"), u.get("upLast30days"), u.get("downLast7Days"), u.get("downLast30days")]
        rep = {q.get("periodEndDate"): q.get("reportedDate") for q in r.get("earnings", {}).get("earningsChart", {}).get("quarterly", [])}
        q4 = [[day(q.get("quarter")), r2(q.get("epsEstimate")), r2(q.get("epsActual")), day(rep.get(q.get("quarter")))]
              for q in r.get("earningsHistory", {}).get("history", []) if q.get("quarter")]
        rc = next((t for t in r.get("recommendationTrend", {}).get("trend", []) if t.get("period") == "0m"), {})
        ed = [day(t) for t in r.get("calendarEvents", {}).get("earnings", {}).get("earningsDate", [])]
        prev = latest.get(c, {})
        done = {q[0]: q for q in prev.get("q", [])}  # 4四半期より前も消さずに残す
        done.update({q[0]: q for q in q4})
        latest[c] = {"d": d, "p": r2(fd.get("currentPrice"), 1), "cap": r.get("summaryDetail", {}).get("marketCap"), "cur": fd.get("financialCurrency"),
                     "per": per, "q": [done[k] for k in sorted(done)], "ed": min((t for t in ed if t >= d), default=None),
                     "t": [fd.get(k) for k in ("targetMeanPrice", "targetLowPrice", "targetHighPrice", "targetMedianPrice", "numberOfAnalystOpinions")],
                     "rc": [rc.get(k, 0) for k in ("strongBuy", "buy", "hold", "sell", "strongSell")], "rm": fd.get("recommendationMean")}
        y0, y1 = per.get("0y", [None] * 19), per.get("+1y", [None] * 19)
        h = hist.setdefault(c, [])
        if not h and y0[1] is not None:  # 最初の1回だけ、Yahooが持つ90日前までの値で埋める
            for k, back in ((14, 90), (13, 60), (12, 30), (11, 7)):
                if y0[k] is not None:
                    h.append([str(date.fromisoformat(d) - timedelta(days=back)), y0[0], y0[k], None, y1[k], None, None])
        row = [d, y0[0], y0[1], y0[4], y1[1], y0[6], r2(fd.get("targetMeanPrice"), 0)]
        if h and h[-1][0] == d:
            h.pop()
        if not h or h[-1][1:] != row[1:]:
            h.append(row)
dump("latest.json", latest)
dump("hist.json", hist)
D = [dict(c=c, n=names.get(c, [c, ""])[0], m=names.get(c, ["", ""])[1], h=hist.get(c, []), **v) for c, v in sorted(latest.items())]
upd = max((x["d"] for x in D), default="")
page = r"""<!DOCTYPE html><html lang=ja><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>コンセンサス</title><style>
body{background:#14161c;color:#e4e6eb;font:13px 'Yu Gothic',sans-serif;padding:16px;margin:0}h2{margin:0 0 4px}p{color:#9aa0ab;margin:4px 0 10px;line-height:1.7}
table{border-collapse:collapse}th,td{border:1px solid #333844;padding:5px 8px;text-align:right;white-space:nowrap}th{background:#21252f;text-align:center}
#t>thead th{position:sticky;top:0;cursor:pointer;z-index:1}#t>tbody>tr.r{cursor:pointer}#t>tbody>tr.r:hover{background:#1d212b}.l{text-align:left}.u{color:#ef5f5f}.d{color:#6ea8ff}small,.g{color:#9aa0ab}
button,input,select{background:#21252f;color:#e4e6eb;border:1px solid #333844;border-radius:6px;padding:7px 11px;margin:0 4px 8px 0;font:inherit;cursor:pointer}button.on{border-color:#e8b23d;color:#e8b23d}a{color:inherit}
.scr{overflow:auto;max-height:85vh}.x{background:#1a1d25;text-align:left;white-space:normal}.x table{margin:4px 0 12px}.x b{display:block;margin-top:6px}</style>
<h2>コンセンサス(アナリスト予想の平均)</h2>
<p>__N__銘柄・__UPD__ 取得。予想は1株利益(EPS)と売上だけで、営業利益・経常利益はない。1人だけの予想も多いので人数を見ること。行を押すと、四半期ごとの予想・過去の予想と実績・予想の推移が開く。</p>
<div id=b></div><select id=k><option value=1>予想人数すべて<option value=2>2人以上<option value=3 selected>3人以上<option value=5>5人以上<option value=10>10人以上</select>
<select id=m><option value="">市場すべて<option value=プラ>プライム<option value=スタ>スタンダード<option value=グロ>グロース</select><input id=q placeholder="銘柄名・コード" size=20><div id=c></div><p id=e></p>
<div class=scr><table id=t><thead></thead><tbody></tbody></table></div><button id=more>さらに200件</button>
<script>(()=>{const D=__DATA__,T="__UPD__",$=i=>document.getElementById(i),pc=(a,b)=>a==null||b==null||b<=0?null:(a/b-1)*100,F=(v,n=1)=>v==null?"":v.toLocaleString("ja-JP",{maximumFractionDigits:n}),
oku=v=>v==null?"":Math.abs(v)>=1e12?(v/1e12).toFixed(2)+"兆":F(v/1e8,0)+"億",P=v=>v==null?"<td>":`<td class=${v>0?"u":v<0?"d":"g"}>${v>0?"+":""}${v.toFixed(1)}%`,ds=s=>s?s.replace(/-/g,"/"):"";
for(const x of D){const y=x.per["0y"]||[],z=x.per["+1y"]||[],L=x.q.filter(q=>q[1]!=null&&q[2]!=null);x.k=Math.max(y[4]||0,y[9]||0,x.t[4]||0);x.f=y[0];x.e0=y[1];x.na=y[4];x.g0=pc(y[1],y[5]);x.r30=pc(y[1],y[12]);x.r90=pc(y[1],y[14]);x.up=y[16];x.dn=y[18];x.s0=y[6];x.e1=z[1];x.g1=pc(z[1],y[1]);
x.pe=y[1]>0&&x.p&&x.cur=="JPY"?x.p/y[1]:null;x.tm=x.t[0];x.gap=pc(x.t[0],x.p);const q=L[L.length-1];x.sp=q&&q[1]>0?(q[2]/q[1]-1)*100:null;x.bt=L.length?L.slice(-4).filter(q=>q[2]>q[1]).length:null;x.bn=Math.min(4,L.length)}
const H=[["コード","c",x=>`<td>${x.c}`],["銘柄","n",x=>`<td class=l><a target=_blank href="https://kabutan.jp/stock/?code=${x.c}">${x.n}</a>`],["次の決算","ed",x=>`<td>${ds(x.ed)}`],["株価","p",x=>`<td>${F(x.p)}`],["今期末","f",x=>`<td>${ds(x.f).slice(0,7)}`],["今期EPS予想","e0",x=>`<td>${F(x.e0)}`],["人数","na",x=>`<td>${x.na||""}`],["前期比","g0",x=>P(x.g0)],["30日前→今","r30",x=>P(x.r30)],["90日前→今","r90",x=>P(x.r90)],["上げた/下げた人(30日)","up",x=>`<td>${x.up||0} / ${x.dn||0}`],["今期売上予想","s0",x=>`<td>${oku(x.s0)}`],["来期EPS予想","e1",x=>`<td>${F(x.e1)}`],["来期の伸び","g1",x=>P(x.g1)],["予想PER","pe",x=>`<td>${x.pe?x.pe.toFixed(1)+"倍":""}`],["目標株価","tm",x=>`<td>${F(x.tm,0)}`],["株価→目標","gap",x=>P(x.gap)],["直近の実績と予想の差","sp",x=>P(x.sp)],["予想超え(直近4回)","bt",x=>`<td>${x.bt==null?"":x.bt+" / "+x.bn}`]];
const B={"すべて":[x=>1,"c",1,""],"予想が上がった":[x=>x.r30>0,"r30",-1,"30日前より今期EPS予想が上がった銘柄。"],"予想が下がった":[x=>x.r30<0,"r30",1,"30日前より今期EPS予想が下がった銘柄。"],"決算が近い":[x=>x.ed&&x.ed>=T,"ed",1,"Yahooが載せている次の決算日の順。日付は会社の発表とずれることがある。"],"予想を超え続けた":[x=>x.bt==4,"sp",-1,"直近4回とも実績が予想を上回った銘柄。"],"予想に届かなかった":[x=>x.sp<0,"sp",1,"直近の四半期のEPSが予想を下回った銘柄。"],"目標株価まで遠い":[x=>x.gap>0,"gap",-1,"目標株価(平均)が株価より高い順。"]};
let tab="すべて",key="c",dir=1,lim=200,open=null;$("b").innerHTML=Object.keys(B).map(k=>`<button data-t="${k}">${k}</button>`).join("");
const det=x=>{const N={"0q":"今の四半期","+1q":"次の四半期","0y":"今期","+1y":"来期"};return `<b>予想の中身</b><div style="overflow:auto"><table><tr><th>期間<th>期末<th>EPS平均<th>最低<th>最高<th>人数<th>前年の実績<th>7日前<th>30日前<th>60日前<th>90日前<th>売上平均<th>最低<th>最高<th>人数<th>前年の売上</tr>${Object.keys(N).filter(p=>x.per[p]).map(p=>{const a=x.per[p];return `<tr><td class=l>${N[p]}<td>${ds(a[0])}<td>${F(a[1])}<td>${F(a[2])}<td>${F(a[3])}<td>${a[4]||""}<td>${F(a[5])}<td>${F(a[11])}<td>${F(a[12])}<td>${F(a[13])}<td>${F(a[14])}<td>${oku(a[6])}<td>${oku(a[7])}<td>${oku(a[8])}<td>${a[9]||""}<td>${oku(a[10])}`}).join("")}</table></div>
<b>過去の四半期：予想と実績(EPS)</b><table><tr><th>四半期末<th>発表日<th>予想<th>実績<th>差</tr>${x.q.slice().reverse().map(q=>`<tr><td>${ds(q[0])}<td>${ds(q[3])}<td>${F(q[1])}<td>${F(q[2])}${P(q[1]>0&&q[2]!=null?(q[2]/q[1]-1)*100:null)}`).join("")}</table>
<b>予想の推移(変わった日だけ)</b><table><tr><th>日付<th>今期末<th>今期EPS<th>人数<th>来期EPS<th>今期売上<th>目標株価</tr>${x.h.slice().reverse().map(h=>`<tr><td>${ds(h[0])}<td>${ds(h[1]).slice(0,7)}<td>${F(h[2])}<td>${h[3]||""}<td>${F(h[4])}<td>${oku(h[5])}<td>${F(h[6],0)}`).join("")}</table>
<b>目標株価と投資判断</b>平均 ${F(x.t[0],0)||"なし"} / 最低 ${F(x.t[1],0)} / 最高 ${F(x.t[2],0)} / 中央値 ${F(x.t[3],0)}(${x.t[4]||0}人)<br>強い買い ${x.rc[0]}・買い ${x.rc[1]}・中立 ${x.rc[2]}・売り ${x.rc[3]}・強い売り ${x.rc[4]}　時価総額 ${oku(x.cap)}円　最終取得 ${ds(x.d)}${x.cur&&x.cur!="JPY"?"　<span class=u>決算の通貨は"+x.cur+"</span>":""}`};
function go(){document.querySelectorAll("#b button").forEach(b=>b.className=b.dataset.t==tab?"on":"");const q=$("q").value.trim().toLowerCase(),f=q.normalize("NFKC"),r=D.filter(x=>(q?(x.n+x.c).normalize("NFKC").toLowerCase().includes(f):x.k>=+$("k").value&&B[tab][0](x))&&(!$("m").value||x.m==$("m").value)).sort((a,b)=>{const p=a[key],s=b[key];return p==null?(s==null?0:1):s==null?-1:(p>s?1:p<s?-1:0)*dir});
$("c").textContent=r.length.toLocaleString()+"銘柄"+(q?"(検索中は人数と絞り込みを無視)":"");$("e").textContent=B[tab][3];document.querySelector("#t>thead").innerHTML="<tr>"+H.map(h=>`<th data-k=${h[1]}>${h[0]}${h[1]==key?dir<0?"▼":"▲":""}`).join("");
document.querySelector("#t>tbody").innerHTML=r.slice(0,lim).map(x=>`<tr class=r data-c=${x.c}>`+H.map(h=>h[2](x)).join("")+(open==x.c?`<tr><td class=x colspan=${H.length}>${det(x)}`:"")).join("");$("more").hidden=r.length<=lim}
$("b").onclick=e=>{const t=e.target.dataset.t;if(t){tab=t;key=B[t][1];dir=B[t][2];lim=200;open=null;go()}};document.querySelector("#t>thead").onclick=e=>{const k=e.target.dataset.k;if(k){dir=k==key?-dir:k=="c"||k=="n"||k=="ed"?1:-1;key=k;go()}};
document.querySelector("#t>tbody").onclick=e=>{const r=e.target.closest("tr.r");if(r&&!e.target.closest("a,button,.smemo-dot,[class*=smemo]")){open=open==r.dataset.c?null:r.dataset.c;go()}};["k","m","q"].forEach(i=>$(i).oninput=()=>{lim=200;go()});$("more").onclick=()=>{lim+=200;go()};go()})()</script></html>"""
(OUT / "page.html").write_text(page.replace("__DATA__", json.dumps(D, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")).replace("__N__", f"{len(D):,}").replace("__UPD__", upd), encoding="utf-8")
print("銘柄", len(D), "最終", upd, "ページ", (OUT / "page.html").stat().st_size // 1024, "KB")
