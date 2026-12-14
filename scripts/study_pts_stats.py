"""study_pts_kessan.py が作った rows.pkl を集計する。手数料0円。出力は標準出力(集計の確認用)。"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

S = Path(__file__).parent.parent / "local" / "study"
# 買い手の損益率(%)。名前 → (買値の列, 売値の列)
TR = {"夜始→夜終": ("no", "nc"), "夜始→翌始": ("no", "o"), "夜始→翌終": ("no", "c"),
      "夜終→翌始": ("nc", "o"), "夜終→翌終": ("nc", "c"),
      "日中PTS→夜始": ("dc", "no"), "日中PTS→翌始": ("dc", "o"), "日中PTS→翌終": ("dc", "c")}
MOVE = [-np.inf, -10, -5, -3, 0, 3, 5, 10, np.inf]
VAL = [0, 1e6, 1e7, 1e8, np.inf]


def load():
    d = pd.read_pickle(S / "rows.pkl")
    px = ["base", "dc", "no", "nh", "nl", "nc", "o", "h", "l", "c"]
    d[px] = d[px].astype(float).round(1)     # 株価の小数のごみ(5323.999878など)を0.1円単位にそろえる
    for n, (a, b) in TR.items():
        d[n] = (d[b].astype(float) / d[a].astype(float) - 1) * 100
    d["nogap"] = (d.no.astype(float) / d.base - 1) * 100     # 夜始値が東証終値から何%動いたか
    d["dcgap"] = (d.dc.astype(float) / d.base - 1) * 100
    d["前者買"] = (d.h / d.nl.astype(float) - 1) * 100         # 夜の安値で買い、翌日の高値で売る
    d["確実買"] = (d.l / d.nl.astype(float) - 1) * 100         # 夜の安値で買い、翌日の安値で売っても
    d["前者売"] = (1 - d.l / d.nh.astype(float)) * 100         # 夜の高値で売り、翌日の安値で買い戻す
    d["確実売"] = (1 - d.h / d.nh.astype(float)) * 100
    c = list(TR) + ["nogap", "dcgap", "前者買", "確実買", "前者売", "確実売"]
    d[c] = d[c].round(6)     # 小数の誤差で「ちょうど-10%」などが境目からこぼれるのを防ぐ
    return d


def stat(x, date):
    """件数・平均・中央値・勝率・+3%以上・-3%以下・t値(同じ日はひとまとめにした日別平均で計算)"""
    ok = x.notna()
    x, date = x[ok], date[ok]
    if len(x) == 0:
        return dict(n=0)
    dm = x.groupby(date).agg(["sum", "count"])
    m = x.mean()
    u = dm["sum"] - m * dm["count"]
    se = np.sqrt((u ** 2).sum()) / len(x)
    return dict(n=len(x), 平均=round(m, 2), 中央=round(x.median(), 2), 勝率=round((x > 0).mean() * 100, 1),
                p3=round((x >= 3).mean() * 100, 1), m3=round((x <= -3).mean() * 100, 1), t=round(m / se, 1) if se else 0)


def table(d, trades, by=None, label=""):
    half = sorted(d.date.unique())
    mid = half[len(half) // 2]
    rows = []
    for t in trades:
        for g, x in ([("全体", d)] if by is None else d.groupby(by, observed=True)):
            r = dict(売買=t, 区分=g, **stat(x[t], x.date))
            r["前半平均"] = round(x[x.date < mid][t].mean(), 2)
            r["後半平均"] = round(x[x.date >= mid][t].mean(), 2)
            rows.append(r)
    print(f"\n## {label} (前後半の境目 {mid})")
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    d = load()
    k = d[(d.klass == "決算") & d.no.notna()].copy()
    ctrl = d[(d.klass == "決算なし")]
    print("決算(15:30〜17:00発表)", (d.klass == "決算").sum(), "うち夜間約定", len(k), k.date.min(), k.date.max())
    table(k, list(TR), label="決算 全体")
    table(ctrl, list(TR), label="対照群: 決算の無い銘柄の夜")
    k["動き"] = pd.cut(k.nogap, MOVE, right=False)
    k["代金"] = pd.cut(k.nval, VAL, right=False, labels=["100万円未満", "100万-1000万", "1000万-1億", "1億以上"])
    for t in ("夜始→夜終", "夜始→翌始", "夜始→翌終"):
        table(k, [t], "動き", "夜始値が終値から何%動いていたか別")
    table(k, ["夜始→夜終", "夜始→翌始", "夜始→翌終"], "代金", "夜の売買代金別")
    # 日中PTS(〜16:30)は、発表が16:30より前で、終値から1%以上動いているもの=発表後の値段とみられるものに限る
    q = k[(k.time < "16:30") & k.dcgap.abs().ge(1)].copy()
    q["日中動き"] = pd.cut(q.dcgap, MOVE, right=False)
    table(q, ["日中PTS→夜始", "日中PTS→翌始", "日中PTS→翌終"], "日中動き", "日中PTSの最後が終値から何%動いていたか別")
    for name in ("決算17時以降", "修正のみ"):
        x = d[(d.klass == name) & d.no.notna()]
        table(x, ["夜始→夜終", "夜始→翌始", "夜始→翌終"], label=name)
    print("\n## 前者: 後から見た最大")
    for name, x in (("決算", k), ("修正のみ", d[(d.klass == "修正のみ") & d.no.notna()]), ("決算なし", ctrl)):
        print(name, len(x), {c: round((x[c] >= 3).mean() * 100, 1) for c in ("前者買", "確実買", "前者売", "確実売")})
    # 待ち伏せの指値: 夜、終値からX%下に買い指値。夜の始値がそれより下なら始値で約定とする
    print("\n## 待ち伏せの指値(買い: 終値からX%下 / 売り: X%上・貸借のみ)")
    out = []
    for name, x0 in (("決算", k), ("決算なし", ctrl)):
        for X in (3, 5, 8, 10, 15, 20):
            for side in ("買", "売"):
                x = x0 if side == "買" else x0[x0.taishaku]
                lim = x.base * (1 - X / 100 if side == "買" else 1 + X / 100)
                hit = x.nl.astype(float) <= lim if side == "買" else x.nh.astype(float) >= lim
                # 始値がすでに指値を越えていた夜(=悪材料で寄った)と、夜中に触れた夜を分ける
                gap = x.no.astype(float) <= lim if side == "買" else x.no.astype(float) >= lim
                for kind, sel in (("夜中に触れた", hit & ~gap), ("始値で越えていた", gap)):
                    y = x[sel]
                    px = lim[sel] if kind == "夜中に触れた" else y.no.astype(float)
                    for ex, col in (("翌始", "o"), ("翌終", "c")):
                        ret = (y[col] / px - 1) * 100 if side == "買" else (1 - y[col] / px) * 100
                        out.append(dict(対象=name, 売買=side, X=X, 約定=kind, 決済=ex, **stat(ret, y.date)))
    pd.set_option("display.max_rows", 500)
    print(pd.DataFrame(out).to_string(index=False))
