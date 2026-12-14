"""決算発表の当日夜のPTSと翌営業日の東証を比べる検証(私的利用のみ・公開不可。出力は local/study の中だけ)。

本人が決めた条件(2026-12-14):
  - 夜は決算当日の夜だけ。上場全銘柄(ETF・REITは除く)。買いが主、売りは貸借銘柄だけ別表(事前両建てが必要)
  - 決算発表だけを主にする。取引時間中の発表は無視。業績修正だけの発表は 15:30〜17:00 のものを別枠
材料は study_fetch_kessan.py / study_fetch_market.py が local/ に貯めたもの。
"""
import csv
import glob
import gzip
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

LOCAL = Path(__file__).parent.parent / "local"
S = LOCAL / "study"


def load_pts(kind, sub):
    """{日付: {code: (始,高,安,終,出来高,売買代金)}} 普通株だけ。"""
    out = {}
    for f in sorted(glob.glob(str(LOCAL / sub / f"{kind}_*.csv.gz"))):
        d = Path(f).name[len(kind) + 1:len(kind) + 11].replace("-", "")
        rows = {}
        for r in csv.DictReader(io.StringIO(gzip.open(f, "rt", encoding="utf-8").read())):
            if r["stock_type"] != "Common Stock":
                continue
            try:
                rows[r["seccode"]] = tuple(float(r[k]) for k in
                                           ("open", "high", "low", "close", "trading_volume", "trading_value"))
            except ValueError:
                continue
        out[d] = rows
    return out


def build():
    night, dayp = load_pts("NGHT", "pts_night"), load_pts("DAY", "pts_day")
    sess = sorted(night)
    nxt = dict(zip(sess, sess[1:]))
    margin = pd.read_excel(S / "margin.xlsx", header=1, dtype=str)
    margin.columns = ["code", "name", "market", "kubun"]
    info = margin.set_index("code")
    bars = {Path(f).stem: json.loads(Path(f).read_text(encoding="utf-8")) for f in glob.glob(str(S / "bars" / "*.json"))}

    # 分割調整済みの値を当時の単位に戻す倍率。Yahooの分割記録には実際の値段と合わないものがある(しまむら等)ので、
    # 分割日で区切った期間ごとに、日中PTSの終値との比の中央値に一番近い倍率を採る
    segs, odd = {}, []
    for c, b in bars.items():
        sp = sorted(b["splits"].items())
        edges = [x for x, _ in sp] + ["99999999"]
        cum = [float(np.prod([v for x, v in sp if x >= e])) if e != "99999999" else 1.0 for e in edges]
        cands = sorted(set([1.0] + cum))
        lo, seg = "0", []
        for e, dflt in zip(edges, cum):
            rs = [dayp[d][c][3] / b["bars"][d][3] for d in b["bars"]
                  if lo <= d < e and c in dayp.get(d, {}) and b["bars"][d][3] > 0]
            k = dflt
            if rs:
                m = float(np.median(rs))
                k = min(cands, key=lambda x: abs(np.log(m / x)))
                if abs(np.log(m / k)) > .1:
                    k = None
                    odd.append((c, lo, e, round(m, 4)))
                elif abs(np.log(k / dflt)) > .1:
                    odd.append((c, lo, e, f"{dflt:g}→{k:g}"))
            seg.append((e, k))
            lo = e
        segs[c] = seg
    print("分割記録と実際の値段が合わなかった期間", len(odd), odd, file=sys.stderr)

    def factor(c, d):
        return next(k for e, k in segs[c] if d < e)

    # 発表を (日, 銘柄) ごとに1つへまとめる
    ev = {}
    for d, rows in json.loads((S / "events.json").read_text(encoding="utf-8")).items():
        for code, name, mkt, at, title, kind in rows:
            e = ev.setdefault((at[:10].replace("-", ""), code), {"name": name, "決算": [], "修正": []})
            e[kind].append((at[11:16], title))

    def klass(e):
        if e["決算"]:
            t, title = min(e["決算"])
            if t < "15:30":
                return "場中決算", t, title
            return ("決算" if t < "17:00" else "決算17時以降"), t, title
        t, title = min(e["修正"])
        return ("修正のみ" if "15:30" <= t < "17:00" else "対象外修正"), t, title

    out, skipped = [], {}
    for d in sess:
        n = nxt.get(d)
        if n is None:
            continue
        codes = set(night[d]) | {c for (x, c) in ev if x == d}
        for c in codes:
            b = bars.get(c)
            e = ev.get((d, c))
            k, t, title = klass(e) if e else ("決算なし", "", "")
            if k in ("場中決算", "対象外修正"):
                continue
            if not b or d not in b["bars"] or n not in b["bars"]:
                if e:
                    skipped[k] = skipped.get(k, 0) + 1
                continue
            # Yahooは分割調整後。夜間PTSは「翌営業日の単位」(権利落ち後の値段で取引される)に揃える
            fn, fd = factor(c, n), factor(c, d)
            if fn is None or fd is None:
                continue
            o, h, l, cl, _ = b["bars"][n]
            base = b["bars"][d][3] * fn
            p = night[d].get(c)
            q = dayp.get(d, {}).get(c)
            out.append(dict(
                date=d, next=n, code=c, name=info["name"].get(c) or (e or {}).get("name", ""), klass=k, time=t, title=title,
                market=info["market"].get(c, ""), taishaku=info["kubun"].get(c) == "貸借銘柄",
                base=base, no=p and p[0], nh=p and p[1], nl=p and p[2], nc=p and p[3], nvol=p and p[4], nval=p and p[5],
                dc=q[3] * fn / fd if q else None,
                o=o * fn, h=h * fn, l=l * fn, c=cl * fn, split=bool(fn != fd)))
    df = pd.DataFrame(out)
    print("決算・修正で東証株価が無く除いた数", skipped, file=sys.stderr)
    df.to_pickle(S / "rows.pkl")
    return df


if __name__ == "__main__":
    df = build()
    print(df.klass.value_counts())
    print("夜間約定あり\n", df[df.no.notna()].klass.value_counts())
    r = df.no / df.base
    print("夜間始値が終値から35%超ずれる行", int(((r > 1.35) | (r < .65)).sum()))
    print(df[(r > 1.35) | (r < .65)][["date", "code", "name", "klass", "base", "no", "o"]].head(40).to_string())
