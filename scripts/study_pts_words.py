"""検証用: 決算の一発目の見出し(株探)を型に分け、夜の始値で買った後の損益と突き合わせる。
既出かどうかは、同じ銘柄の過去の見出し(直前の修正・期初の予想・前の四半期)と、
Yahooの四半期EPS予想と実績で見る。結果は local/study にだけ書く(数字は公開しない)。"""
import html
import json
import re

import pandas as pd
from study_pts_stats import S


def way(t):
    """見出しの一区切りの方向: 1=良い -1=悪い 0=不明"""
    m = re.search(r"黒字浮上|黒字転換|黒字|赤字縮小|赤字拡大|赤字転落|一転赤字|赤字|増収|減収|増益|減益|倍増|増で|減で|％増|％減", t)
    if not m:
        return 0
    return 1 if re.match("黒字|赤字縮小|増|倍増|％増", m[0]) else -1


def kind(t):
    """見出しの型(どれか1つ)"""
    if "上方修正" in t:
        return "上方修正"
    if "下方修正" in t:
        return "下方修正"
    if re.search(r"今期(経常|最終|業績|税引き前|営業|利益|売上)|今期.*(へ|非開示)", t):
        if "非開示" in t:
            return "本決算・今期予想なし"
        w = way(re.split(r"今期(?!配当|は\d+円|も\d+円)", t, maxsplit=1)[-1])
        return {1: "本決算・今期は増益予想", -1: "本決算・今期は減益予想", 0: "その他"}[w]
    if re.search("着地|超過|月期|前期|上期|下期", t):
        for p, n in (("赤字転落|一転赤字", "赤字転落"), ("赤字拡大", "赤字拡大"), ("赤字縮小", "赤字縮小"), ("黒字", "黒字浮上")):
            if re.search(p, t.split("・")[0]):
                return "四半期・" + n
        return {1: "四半期・増益", -1: "四半期・減益", 0: "その他"}[way(t)]
    return "その他"


def pct(t):
    """見出しの最初の増減率(%)。2.5倍増益 → 150"""
    m = re.search(r"([\d.]+)(％|倍)", t)
    return None if not m else float(m[1]) if m[2] == "％" else (float(m[1]) - 1) * 100


def load():
    d = pd.read_pickle(S / "k.pkl").reset_index(drop=True)
    d["date"] = d.date.astype(str)
    new = {}
    for c in d.code.unique():
        new[c] = json.loads((S / "news" / f"{c}.json").read_text(encoding="utf-8"))
    R = []
    for r in d.itertuples():
        D = f"{r.date[:4]}-{r.date[4:6]}-{r.date[6:]}"
        a = sorted(new[r.code])
        t = [x for x in a if x[0][:10] == D]
        old = [x for x in a if x[0][:10] < D]
        if not t:
            R.append({})
            continue
        h = re.split("、", t[0][2], maxsplit=1)[-1]
        # 前の本決算か修正で示された今期の方向(なければ None)
        g = next((x[2] for x in reversed(old) if re.search("今期|通期も", x[2])), "")
        lim = (pd.Timestamp(D) - pd.Timedelta(days=75)).strftime("%Y-%m-%d")
        rev = [x for x in old if x[0][:10] >= lim and "修正" in x[2] and re.search("[上下]方修正", x[2])]
        pre = [x[2] for x in old if kind(re.split("、", x[2], maxsplit=1)[-1]).startswith("四半期")]
        R.append({"見出し": h, "型": kind(h), "率": pct(h), "前予想": re.split("、", g, maxsplit=1)[-1], "直前修正": rev[-1][2] if rev else "",
                  "直前修正日": rev[-1][0][:10] if rev else "", "前四半期": pre[-1] if pre else ""})
    d = pd.concat([d, pd.DataFrame(R)], axis=1)
    px = ["base", "dc", "no", "o", "c"]
    d[px] = d[px].round(1)  # make_findings.py と同じ丸め
    pc = lambda a, b: ((a / b - 1) * 100).round(6)  # noqa: E731
    d["r1"], d["gg"], d["A"], d["B"] = pc(d.no, d.base), pc(d.no, d.dc).where(d.time < "16:30"), pc(d.o, d.no), pc(d.c, d.no)
    tail = lambda t: re.split("、", t, maxsplit=1)[-1]  # noqa: E731
    d["会社予想の向き"] = d.前予想.fillna("").map(lambda t: way(re.split("今期(?!配当)", t, maxsplit=1)[-1]))
    d["前四半期の向き"] = d.前四半期.fillna("").map(lambda t: way(tail(t)))
    d["直前の修正"] = d.直前修正.fillna("").map(lambda t: 1 if "上方修正" in t else -1 if "下方修正" in t else 0)
    d["材料"] = d.見出し.fillna("").str.contains("上方修正|最高益|増配|増額|初配当|復配")
    d["増益着地"] = d.型.isin(["四半期・増益", "四半期・黒字浮上"])
    j = json.loads((S.parent / "consensus" / "latest.json").read_text(encoding="utf-8"))

    def beat(r):
        for q in j.get(r.code, {}).get("q", []):
            if q[3] and None not in q[1:3] and abs((pd.Timestamp(q[3]) - pd.Timestamp(r.date)).days) <= 1:
                return "上回った" if q[2] > q[1] else "下回った(同じを含む)"
        return ""
    d["市場予想"] = [beat(r) for r in d.itertuples()]
    return d


def table(head, rows):
    return "<div class=scr><table><tr>" + "".join(f"<th>{h}" for h in head) + "".join(
        "<tr>" + "".join(f"<td{' class=l' if i == 0 or (isinstance(c, str) and not re.match(r'^[-+0-9]', c)) else ''}>{c}" for i, c in enumerate(r)) for r in rows) + "</table></div>"


def line(n, g):
    return [n, f"{len(g):,}", f"{g.A.mean():+.2f}%", f"{g.A.median():+.2f}%", f"{(g.A < 0).mean() * 100:.0f}%",
            f"{g.B.mean():+.2f}%", f"{g.B.median():+.2f}%", f"{(g.B < 0).mean() * 100:.0f}%", f"{(g.B <= -5).mean() * 100:.0f}%"]


if __name__ == "__main__":
    d = load()
    d.to_pickle(S / "w.pkl")
    d = d[d.見出し.notna()]
    H = ["条件", "件数", "Aの平均", "Aの中央値", "Aが損", "Bの平均", "Bの中央値", "Bが損", "Bが-5%以下"]
    o = ["<h2>見出し分析1. 決算の見出し(一発目のニュース)で分けたAとB</h2><p>株探が決算の発表と同時に出す見出しで分けた。対象は見出しが取れた"
         f"{len(d):,}件。①=決算日終値→PTS始値、A=PTS始値→翌営業日の東証の始値、B=PTS始値→翌営業日の東証の終値。"
         "「新しい良い材料」は、見出しに上方修正・最高益・増配(配当の増額、初配当、復配を含む)のどれかがあるもの。</p>"]
    R = []
    for lo in (5, 10):
        g = d[d.r1 >= lo]
        for n, m in (("新しい良い材料あり", g.材料), ("新しい良い材料なし", ~g.材料)):
            R.append(line(f"①が+{lo}%以上・{n}", g[m]))
    g = d[(d.r1 >= 10) & (d.gg > 5)]
    R += [line(f"①が+10%以上、「日中PTS最後→PTS始値」が+5%より上・{n}", g[m]) for n, m in (("新しい良い材料あり", g.材料), ("新しい良い材料なし", ~g.材料))]
    o.append(table(H, R))
    o.append("<p><b>①が+5%以上の決算を、見出しの種類で分けたもの</b>(20件以上の種類だけ)</p>")
    g = d[d.r1 >= 5]
    o.append(table(H, [line(k, x) for k, x in sorted(g.groupby("型"), key=lambda z: -len(z[1])) if len(x) >= 20]))
    o.append("<h2>見出し分析2. 増益は、すでに出ていた情報だったか</h2><p>四半期の利益が「増益」か「黒字浮上」で、①が0%より上だった決算。事前の情報は、同じ銘柄の過去の見出しで調べた。"
             "市場予想は1株利益で、Yahooに直近4回分の記録がある銘柄だけ(増益以外の決算も含む)。</p>")
    p = d[d.r1 > 0]
    u = p[p.増益着地]
    o.append(table(H, [line("決算の前75日以内に上方修正が出ていた", u[u.直前の修正 == 1]), line("出ていなかった", u[u.直前の修正 != 1]),
                       line("前の四半期の決算も良かった", u[u.前四半期の向き == 1]), line("前の四半期の決算は悪かった", u[u.前四半期の向き == -1]),
                       line("会社の今期予想も増益・黒字", u[u.会社予想の向き == 1]), line("会社の今期予想は減益・赤字", u[u.会社予想の向き == -1]),
                       line("市場予想を上回った", p[p.市場予想 == "上回った"]), line("市場予想を下回った(同じを含む)", p[p.市場予想.str.startswith("下")])]))
    w = d[d.r1 >= 10].sort_values("B").head(40)
    o.append("<p><b>①が+10%以上で、Bの損が大きかった40件の見出し</b></p>")
    o.append(table(["銘柄", "決算日", "①", "A", "B", "当日の見出し", "その前に出ていた今期の予想"],
                   [[f"{r.code} {html.escape(r.name.replace('（株）', ''))}", f"{r.date[:4]}/{r.date[4:6]}/{r.date[6:]}", f"{r.r1:+.1f}%", f"{r.A:+.1f}%", f"{r.B:+.1f}%", html.escape(r.見出し), html.escape(r.前予想 or "見つからず")] for r in w.rename(columns={}).itertuples()]))
    (S / "words.html").write_text("\n".join(o), encoding="utf-8")
    t = re.sub("<tr>", "\n", "\n".join(o[:-1]))
    print(re.sub("<[^>]+>", "", re.sub("<t[dh][^>]*>", " | ", t)))
