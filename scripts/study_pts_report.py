"""検証の一覧ページ local/study/pts_rizaya.html と CSV を作る(PC内だけ・公開不可)。"""
import json

from study_pts_stats import S, load, stat

d = load()
d = d[d.no.notna() & d.klass.isin(["決算", "修正のみ"])].copy()
for c in ("no", "nh", "nl", "nc", "nval", "nvol", "dc"):
    d[c] = d[c].astype(float)
COL = ["tab", "side", "date", "time", "code", "name", "tai", "base", "dc", "no", "nh", "nl", "nc", "nval", "o", "h", "l", "c",
       "gap", "r1", "r2", "r3", "best", "sure", "g2"]
JP = ["表", "売買", "決算日", "発表時刻", "コード", "銘柄", "貸借", "決算日終値(東証)", "日中PTS最後", "PTS始値(夜間)", "PTS高値(夜間)", "PTS安値(夜間)", "PTS終値(夜間)", "夜間PTS売買代金",
      "翌営業日始値(東証)", "翌営業日高値(東証)", "翌営業日安値(東証)", "翌営業日終値(東証)", "①決算日終値→PTS始値%", "③損益 PTS始値→PTS終値%", "③損益 PTS始値→翌営業日始値%",
      "③損益 PTS始値→翌営業日終値%", "最大の損益 買=PTS安値→翌営業日高値 売=PTS高値→翌営業日安値%", "最悪の損益 買=PTS安値→翌営業日安値 売=PTS高値→翌営業日高値%", "②決算日終値→翌営業日始値%"]


def rows(x, tab, side):
    s = 1 if side == "買" else -1
    y = x.copy()
    for k, c in (("r1", "nc"), ("r2", "o"), ("r3", "c")):
        y[k] = ((y[c] / y.no - 1) * 100 if s == 1 else (1 - y[c] / y.no) * 100).round(6)
    y["best"], y["sure"] = (y["前者買"], y["確実買"]) if s == 1 else (y["前者売"], y["確実売"])
    y["tab"], y["side"], y["gap"], y["tai"] = tab, side if s == 1 else "❗売", y.nogap, y.taishaku.astype(int)
    y["g2"] = (y.o / y.base - 1) * 100
    for c in ("gap", "r1", "r2", "r3", "best", "sure", "g2"):
        y[c] = y[c].round(2)
    for c in ("base", "dc", "o", "h", "l", "c"):
        y[c] = y[c].round(1)
    return y[COL]


import pandas as pd  # noqa: E402

k, r = d[d.klass == "決算"], d[d.klass == "修正のみ"]
B5, S10 = k[k.nogap <= -5], k[(k.nogap >= 10) & k.taishaku]
parts = [rows(B5, "機械的", "買"), rows(S10, "機械的", "売"),
         rows(k[k["前者買"] >= 3], "3%以上", "買"), rows(k[(k["前者売"] >= 3) & k.taishaku], "3%以上", "売"),
         rows(r[r["前者買"] >= 3], "修正のみ", "買"), rows(r[(r["前者売"] >= 3) & r.taishaku], "修正のみ", "売")]
a = pd.concat(parts).sort_values(["date", "best"], ascending=[False, False])
print(a.groupby(["tab", "side"]).size())
a.rename(columns=dict(zip(COL, JP))).to_csv(S / "pts_rizaya.csv", index=False, encoding="utf-8-sig")


def summ(x, side, label):
    y, out = rows(x, "", side), []
    for lab, lo in (("全部", 0), ("夜間PTSの売買代金1000万円以上", 1e7)):
        z = y[y.nval >= lo]
        for c, n in (("r1", "③夜終(PTS始値→PTS終値)"), ("r2", "③始(PTS始値→翌営業日始値)"), ("r3", "③終(PTS始値→翌営業日終値)")):
            s = stat(z[c], z.date)
            out.append(f"<tr><td class=l>{label}<td class=l>{lab}<td class=l>{n}<td>{s['n']:,}<td>{s['平均']:+.2f}%<td>{s['中央']:+.2f}%"
                       f"<td>{s['勝率']}%<td>{s['p3']}%<td>{s['m3']}%")
    return "".join(out)


sm = (summ(k[k.nogap <= -10], "買", "①PTSの騰落率が-10%以下 → PTS始値で買い") + summ(k[(k.nogap > -10) & (k.nogap <= -5)], "買", "①が-10%より上〜-5%以下 → PTS始値で買い")
      + summ(S10, "売", "❗①が+10%以上 → PTS始値で売り(貸借)"))

# 機械的に売買した分の期間別(決算日で分ける)
m = a[a.tab == "機械的"]
raw = d.nogap.reindex(m.index)  # 表示用に丸めた値で分けると境目の銘柄がずれる
PER = [("2026年7月以降", "20260701", "20261231"), ("2026年前半(1〜6月)", "20260101", "20260630"), ("2026年全部", "20260101", "20261231"), ("全期間(2025年6月30日〜)", "0", "9")]
GRP = [("買い 合計(①が-5%以下)", m.side == "買"), ("　①が-10%以下", (m.side == "買") & (raw <= -10)),
       ("　①が-10%より上〜-5%以下", (m.side == "買") & (raw > -10)), ("❗売り(①が+10%以上・貸借)", m.side == "❗売")]
pt = ""
for g, mask in GRP:
    for i, (pn, lo, hi) in enumerate(PER):
        z = m[mask & (m.date >= lo) & (m.date <= hi)]
        pt += f"<tr><td class=l>{g}<td class=l>{pn}<td>{len(z):,}" + "".join(f"<td>{z[c].mean():+.2f}%<td>{z[c].median():+.2f}%" for c in ("r1", "r2", "r3"))
        print(g, "|", pn, "|", len(z), z.date.min(), z.date.max(), [f"{z[c].mean():+.2f}/{z[c].median():+.2f}" for c in ("r1", "r2", "r3")])
for side in ("買", "❗売"):
    z = m[(m.side == side) & (m.nval >= 1e7)]
    for pn, lo, hi in PER:
        w = z[(z.date >= lo) & (z.date <= hi)]
        print("1000万円以上", side, pn, len(w), [f"{w[c].mean():+.2f}/{w[c].median():+.2f}" for c in ("r1", "r2", "r3")])
data = json.dumps(a.astype(object).where(a.notna(), None).values.tolist(), ensure_ascii=False, separators=(",", ":"))
page = """<!DOCTYPE html><html lang=ja><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>決算の夜のPTSと翌日の東証</title><style>
body{background:#14161c;color:#e4e6eb;font:13px 'Yu Gothic',sans-serif;padding:16px;margin:0}h2{margin:0 0 6px}p{color:#9aa0ab;margin:4px 0 10px;line-height:1.7}
table{border-collapse:collapse;margin-bottom:14px}th,td{border:1px solid #333844;padding:4px 7px;text-align:right;white-space:nowrap}th{background:#21252f;text-align:center}
#t th{position:sticky;top:0;cursor:pointer}.l{text-align:left}.u{color:#ef5f5f}.d{color:#6ea8ff}small{color:#9aa0ab}
.scr{overflow:auto;max-width:100%}.big{max-height:85vh}.box{background:#1a1d25;border:1px solid #333844;border-radius:8px;padding:10px 16px;margin-bottom:14px;line-height:1.8;max-width:1000px}.box ul{margin:2px 0 8px;padding-left:20px}
button,input,select{background:#21252f;color:#e4e6eb;border:1px solid #333844;padding:6px 10px;margin:0 4px 8px 0;font:inherit}button.on{border-color:#e8b23d;color:#e8b23d}a{color:inherit}
</style><h2>決算の夜のPTSと翌日の東証</h2>
<p>2025/6/30〜2026/12/10の決算。取得元の規約により、自分で見るためだけのページ(人に渡さない)。<br>
❗売 = 夜間PTSは信用取引ができないため、決算前に現物買いと信用売りを同じ株数で持つ「事前両建て」が必要。貸借は2026年12月1日時点。</p>
__FIND__
<h2>5. ①PTSの騰落率で機械的に売買した場合の③損益</h2><p>買いの損益は「PTS始値で買い、決済の値段で売る」。❗売りの損益は「PTS始値で売り、決済の値段で買い戻す」で、値下がりするとプラス。どちらも利益がプラス。1回ごとの③の%を件数で割ったものが平均。</p>
<div class=scr><table><tr><th>条件(①＝決算日終値→PTS始値)<th>範囲<th>③損益の区間<th>件数<th>③の平均<th>③の中央値<th>③が0%より上の割合<th>③が+3%以上の割合<th>③が-3%以下の割合</tr>__SUM__</table></div>
<b>期間別(決算日で分けた)</b><div class=scr><table><tr><th rowspan=2>売買の条件(①＝決算日終値→PTS始値)<th rowspan=2>期間<th rowspan=2>件数<th colspan=2>③夜終の損益(PTS始値→PTS終値)<th colspan=2>③始の損益(PTS始値→翌営業日始値)<th colspan=2>③終の損益(PTS始値→翌営業日終値)</tr><tr><th>平均<th>中央値<th>平均<th>中央値<th>平均<th>中央値</tr>__PER__</table></div>
<h2>6. 1件ずつの一覧</h2>
<div id=tabs><button data-t=機械的>機械的に売買した全件(負けも含む)</button><button data-t=3%以上>最大の損益が+3%以上だった全件(後から見た最大)</button><button data-t=修正のみ>業績修正だけの発表(最大の損益が+3%以上)</button></div>
<select id=sd><option value="">買いと売り<option>買<option>❗売</select>
<select id=vl><option value=0>夜間PTSの売買代金すべて<option value=1000000>100万円以上<option value=10000000>1000万円以上<option value=100000000>1億円以上</select>
<label><input type=checkbox id=sr>最悪の損益が+3%以上</label> <input id=q placeholder="銘柄名・コード・日付(20261110など)" size=30>
<div id=n></div><p id=ex></p><div class="scr big"><table id=t><thead></thead><tbody></tbody></table></div><button id=more>さらに300件</button>
<script>const D=__DATA__,H=[["決算日",2],["発表",3],["銘柄",5],["売買",1],["決算日終値<br>(東証)",7],["日中PTS<br>最後",8],["PTS始値<br>(夜間)",9],["PTS高値<br>(夜間)",10],["PTS安値<br>(夜間)",11],["PTS終値<br>(夜間)",12],["夜間PTS<br>売買代金",13],["翌営業日<br>始値(東証)",14],["翌営業日<br>高値(東証)",15],["翌営業日<br>安値(東証)",16],["翌営業日<br>終値(東証)",17],["①PTSの騰落率<br>決算日終値→PTS始値",18],["②始 翌営業日の騰落率<br>決算日終値→翌営業日始値",24],["③夜終 損益<br>PTS始値→PTS終値",19],["③始 損益<br>PTS始値→翌営業日始値",20],["③終 損益<br>PTS始値→翌営業日終値",21],["最大の損益<br>買:PTS安値→翌営業日高値<br>売:PTS高値→翌営業日安値",22],["最悪の損益<br>買:PTS安値→翌営業日安値<br>売:PTS高値→翌営業日高値",23]];
let tab="機械的",key=2,dir=-1,lim=300;const $=i=>document.getElementById(i),F=v=>v==null?"":v.toLocaleString("ja-JP"),yen=v=>v>=1e8?(v/1e8).toFixed(1)+"億円":Math.round(v/1e4).toLocaleString()+"万円";
const E={"機械的":"①PTSの騰落率(決算日終値→PTS始値)が-5%以下なら買い、+10%以上なら❗売り、とした全件。","3%以上":"「最大の損益」が+3%以上の件。買い＝PTS安値で買い翌営業日の高値で売る、❗売り＝PTS高値で売り翌営業日の安値で買い戻す。後から見た最大なので、実際にこの値段で取れるわけではない。","修正のみ":"15:30〜17:00に業績修正だけが出たもの。「最大の損益」が+3%以上の件だけ。"};
function go(){document.querySelectorAll("#tabs button").forEach(b=>b.className=b.dataset.t==tab?"on":"");$("ex").textContent=E[tab]+" ③と最大・最悪の損益は、❗売りでは値下がりするとプラス。①と②は売買に関係なく、値上がりがプラス。「最悪の損益」は、買いならPTS安値で買って翌営業日の安値で売った場合、❗売りならPTS高値で売って翌営業日の高値で買い戻した場合。";
const q=$("q").value.trim(),r=D.filter(x=>x[0]==tab&&(!$("sd").value||x[1]==$("sd").value)&&x[13]>=+$("vl").value&&(!$("sr").checked||x[23]>=3)&&(!q||(x[2]+x[4]+x[5]).includes(q))).sort((a,b)=>{const p=a[key],s=b[key];return p===s?0:p==null?1:s==null?-1:(p>s?1:-1)*dir});
$("n").textContent=r.length.toLocaleString()+"件";document.querySelector("#t thead").innerHTML="<tr>"+H.map(h=>`<th data-k=${h[1]}>${h[0]}${h[1]==key?(dir<0?"▼":"▲"):""}`).join("");
document.querySelector("#t tbody").innerHTML=r.slice(0,lim).map(x=>"<tr>"+H.map(([,i])=>i==2?`<td>${x[2].slice(0,4)}/${x[2].slice(4,6)}/${x[2].slice(6)}`:i==5?`<td class=l><a target=_blank href="https://kabutan.jp/stock/?code=${x[4]}">${x[5]}</a> <small>${x[4]}</small>`:i==13?`<td>${yen(x[13])}`:i>=18?(x[i]==null?"<td>":`<td class=${x[i]>0?"u":"d"}>${x[i]>0?"+":""}${x[i].toFixed(1)}%`):`<td>${F(x[i])}`).join("")).join("");$("more").hidden=r.length<=lim}
$("tabs").onclick=e=>{if(e.target.dataset.t){tab=e.target.dataset.t;lim=300;go()}};document.querySelector("#t thead").onclick=e=>{const k=+e.target.dataset.k;if(k){dir=k==key?-dir:-1;key=k;go()}};
["sd","vl","sr","q"].forEach(i=>$(i).oninput=()=>{lim=300;go()});$("more").onclick=()=>{lim+=300;go()};go()</script></html>"""
(S / "pts_rizaya.html").write_text(page.replace("__FIND__", (S / "findings.html").read_text(encoding="utf-8")).replace("__SUM__", sm).replace("__PER__", pt).replace("__DATA__", data.replace("</", "<\\/")), encoding="utf-8")
