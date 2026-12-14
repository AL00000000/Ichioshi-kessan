"""検証用: 開示PDFの本文の言葉・一緒に出た開示・翌日の題名を、夜の始値で買った後の損益と突き合わせる。
study_pts_words.py の後に実行し、章を local/study/docs.html に書く(数字は公開しない)。"""
import glob
import gzip
import json
import re
import unicodedata

import pandas as pd
from study_pts_words import S, line, table

NF = lambda s: re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))  # noqa: E731
P3 = ["夜始→夜終", "夜始→翌始", "夜始→翌終"]
WORD = {"EBITDA": "EBITDA", "EBITDAが前年より増えた・改善した": "EBITDA[^。]{0,60}?(?:前年|前期|前連結)[^。]{0,25}?(?:増|改善)", "増収増益": "増収増益|増収・増益",
        "過去最高・最高益": "過去最高|最高益", "順調・堅調に推移": "(?:順調|堅調)に(?:推移|進捗)", "上方修正": "上方修正", "人件費が増えた": "人件費[^。]{0,15}増",
        "一時的・一過性": "一過性|一時的", "業績予想に変更なし": r"(?:予想|見通し)[^。]{0,60}(?:変更(?:は)?(?:あり|ござい)ません|据え置|変更しておりません|変更はない)"}
DOC = {"自社株買い": "自己株式.{0,6}取得に係る事項|自己株式の取得(?!状況|結果|終了)", "増配・配当予想の修正": "配当予想の(?:修正|変更)|配当.*(?:増配|修正)",
       "会社の買収・子会社化": "子会社化|株式.{0,6}取得(?!.*自己)|買収", "業績予想の修正": "業績予想.*修正|予想の修正", "株主優待の新設・変更": "優待.*(?:新設|導入|拡充|変更|制度|実施)",
       "中期経営計画": "中期経営計画", "新株予約権・増資": "新株予約権|第三者割当|新株式"}
BAD = ["四半期・減益", "四半期・赤字拡大", "四半期・赤字転落", "下方修正", "本決算・今期は減益予想"]
GOOD = ["四半期・増益", "四半期・黒字浮上", "上方修正", "本決算・今期は増益予想"]


def load():
    d = pd.read_pickle(S / "w.pkl")
    R = {}
    for r in d.itertuples():
        f = S / "kaiji" / f"{r.date}_{r.code}.json.gz"
        if f.exists():
            j = json.loads(gzip.decompress(f.read_bytes()))["docs"]
            t = NF("\n".join(x["text"] for x in j))
            if len(t) >= 1000:
                R[r.Index] = {"題": " / ".join(x["title"] for x in j), **{k: bool(re.search(p, t)) for k, p in WORD.items()}}
    return d, d.join(pd.DataFrame.from_dict(R, orient="index"), how="inner")


if __name__ == "__main__":
    d, x = load()
    H = ["条件", "件数", "Aの平均", "Aの中央値", "Aが損", "Bの平均", "Bの中央値", "Bが損", "Bが-5%以下"]
    o = [f"<h2>開示分析1. 開示本文の言葉</h2><p>3パターンのどれかが±5%以上動いた決算のうち、当日の開示の文章が取れた{len(x):,}件を機械で調べた(人が全部読んだものではない)。"
         "大きく動いた決算だけなので、平均は全決算の平均より大きく出る。数字は、その言葉が開示に入っていた割合。</p>"]
    G = [("Bが-10%以下", x[x.B <= -10]), ("Bが-10%〜-5%", x[(x.B > -10) & (x.B <= -5)]), ("Bが+5%〜+10%", x[(x.B >= 5) & (x.B < 10)]), ("Bが+10%以上", x[x.B >= 10])]
    o.append(table(["開示に入っていた言葉"] + [f"{n}({len(g):,}件)" for n, g in G], [[k] + [f"{g[k].mean() * 100:.0f}%" for _, g in G] for k in WORD]))
    o.append("<p><b>①が+5%以上だった決算だけで比べたもの</b></p>")
    u = x[x.r1 >= 5]
    o.append(table(H, [line(f"{k}・{n}", u[m]) for k in WORD if k != "人件費が増えた" for n, m in (("あり", u[k]), ("なし", ~u[k]))]))
    o.append("<h2>開示分析2. 決算と一緒に出た開示</h2><p>対象は開示分析1と同じ。開示の題名で分けた。</p>")
    for n, u in (("①が+5%以上", x[x.r1 >= 5]), ("①が-5%以下", x[x.r1 <= -5])):
        R = [line("全体", u)] + [line(k, g) for k, p in DOC.items() if len(g := u[u.題.str.contains(p)]) >= 20]
        o.append(f"<p><b>{n}</b>(20件以上の種類だけ)</p>" + table(H, R))
    o.append("<p>株主優待の決算は損が大きいが、①の大きさ・株価・売買代金・市場をそろえると、ほかの決算との差は消えた。優待だから下がるのではなく、PTSで上がりすぎていたことで説明がつく。"
             "自社株買いは、そろえても差が残った。</p>")
    o.append("<h2>開示分析3. 夜の始値で買って利益が大きかった決算</h2><p>見出しが取れた全決算。「悪い見出し」は減益・赤字拡大・赤字転落・下方修正・今期減益予想、「良い見出し」は増益・黒字浮上・上方修正・今期増益予想。</p>")
    a = d[d.見出し.notna()]
    R = []
    for p in P3:
        for n, g in (("+5%〜+10%", a[(a[p] >= 5) & (a[p] < 10)]), ("+10%以上", a[a[p] >= 10])):
            R.append([f"{p}が{n}", f"{len(g):,}"] + [f"{m.mean() * 100:.0f}%" for m in (g.r1 <= -5, (g.r1 > -5) & (g.r1 < 5), g.r1 >= 5, g.型.isin(BAD), g.型.isin(GOOD))])
    R.append(["全決算", f"{len(a):,}"] + [f"{m.mean() * 100:.0f}%" for m in (a.r1 <= -5, (a.r1 > -5) & (a.r1 < 5), a.r1 >= 5, a.型.isin(BAD), a.型.isin(GOOD))])
    o.append(table(["利益", "件数", "①が-5%以下", "①が-5%〜+5%", "①が+5%以上", "悪い見出し", "良い見出し"], R))
    o.append("<p><b>①の下げ幅と見出しの良し悪し</b></p>")
    o.append(table(H, [line(f"①が{n}・{k}", g[g.型.isin(T)]) for n, g in (("-10%以下", a[a.r1 <= -10]), ("-10%〜-5%", a[(a.r1 > -10) & (a.r1 <= -5)]), ("-5%〜0%", a[(a.r1 > -5) & (a.r1 < 0)]))
                       for k, T in (("悪い見出し", BAD), ("良い見出し", GOOD))]))
    u = x[x.r1 <= -5]
    k = "業績予想に変更なし"
    o.append("<p><b>①が-5%以下で、開示に「業績予想に変更なし」とあったか</b>(対象は開示分析1と同じ)</p>" + table(H, [line("あり", u[u[k]]), line("なし", u[~u[k]])]))
    Z = {f[-13:-5]: json.load(open(f, encoding="utf-8")) for f in glob.glob(str(S / "zairyo" / "*.json"))}
    nm = lambda s: re.sub(r"[・　]|株式会社|\(株\)|ホールディングス?|グループ|HD", "", NF(s)).upper()  # noqa: E731
    T = {}
    for r in a[a.next.astype(str).isin(Z)].itertuples():
        n = nm(r.name)
        if len(n) >= 3:
            T[r.Index] = " / ".join(t for _, t in Z[str(r.next)] if nm(t).startswith(n if len(n) <= 6 else n[:5]))
    q = a.loc[list(T)].assign(題=pd.Series(T))
    q = q[q.題 != ""]
    o.append(f"<h2>開示分析4. 翌営業日のニュースの題名</h2><p>決算が15件以上あった日の翌営業日({len(Z)}日)の株探の材料ニュースから、社名が題名の頭にある{len(q):,}件。"
             "本文は有料会員限定なので題名だけ。値動きを見た後に書かれた題名も多く、買う前の判断には使えない。</p>")
    o.append(table(H, [line(n, q[q.題.str.contains(p)]) for n, p in (("「下回る・下振れ・未達」", "下回る|下振れ|未達"), ("「物足りない・出尽くし・織り込み」", "物足りな|出尽くし|織り込み"),
                                                                        ("「市場予想・コンセンサス」", "コンセンサス|市場予想|市場想定"))]))
    (S / "docs.html").write_text("\n".join(o), encoding="utf-8")
    print(re.sub("<[^>]+>", "", re.sub("<t[dh][^>]*>", " | ", re.sub("<tr>", "\n", "\n".join(o)))))
