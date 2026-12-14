"""
決算銘柄の夜間PTSの4本値を、PTS運営元(ジャパンネクスト証券)の日次相場情報から作る。火〜土 07:40 JST。

取得元: https://www.japannext.co.jp/ja/regulatory_reports の NGHT(夜間・全銘柄・毎朝7:30頃に公表)。
日付 = その夜が始まった日。少なくとも 2025-06-30 まで遡れる(2026-12-14 確認)。約定が無い銘柄は行が無い。

★このデータと出力は local/ に置き、公開リポジトリやサイトに載せない(.gitignore 済み)。
  運営元の利用規約が、私的使用の保存・分析は認め、第三者への配信・配布・複製は禁じているため。

出力: local/kessan_pts.csv(Excel用) と local/kessan_pts.html(見る用)
"""
import csv
import gzip
import html
import io
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from fetch_ohlc import fetch_daily  # noqa: E402
from pts_common import HEADERS, JST  # noqa: E402

ROOT = Path(__file__).parent.parent
LOCAL = ROOT / "local"
RAW = LOCAL / "pts_night"
URL = "https://www.japannext.co.jp/pub_data/fsa_daily_reports/jnx_daily_stock_quotation_NGHT_{}.csv"


def load_night(day: str):
    """その夜の {code: (始,高,安,終,出来高)}。まだ公表されていなければ None。"""
    iso = f"{day[:4]}-{day[4:6]}-{day[6:]}"
    path = RAW / f"NGHT_{iso}.csv.gz"
    if path.exists():
        text = gzip.decompress(path.read_bytes()).decode("utf-8")
    else:
        r = requests.get(URL.format(iso), headers=HEADERS, timeout=30)
        time.sleep(1.5)
        if r.status_code != 200 or not r.content.startswith(b"sector,seccode"):
            print(f"{iso}: 夜間データなし (HTTP {r.status_code})", file=sys.stderr)
            return None
        text = r.content.decode("utf-8")
        path.write_bytes(gzip.compress(r.content))
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        try:
            out[row["seccode"]] = tuple(round(float(row[k]), 1) for k in ("open", "high", "low", "close")) \
                + (int(float(row["trading_volume"])),)
        except ValueError:
            continue
    return out


def split_factor(price, ref):
    """基準値は後の株式分割で調整されるがPTSは当時の値段のまま。2倍以上ずれていれば分割とみなし倍率を返す。"""
    if not price or not ref:
        return 1
    r = price / ref
    return round(r) if r > 1.8 else (1 / round(ref / price) if r < 0.55 else 1)


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    today = datetime.now(JST).strftime("%Y%m%d")
    sessions = sorted(fetch_daily("0000"))
    nxt_of = dict(zip(sessions, sessions[1:]))
    days = json.loads((ROOT / "docs/data/calendar_data.json").read_text(encoding="utf-8"))["days"]
    log = json.loads((ROOT / "docs/data/pts_detail_log.json").read_text(encoding="utf-8"))
    nights, rows = {}, []

    def night(day):
        if not day or day >= today:
            return None
        if day not in nights:
            nights[day] = load_night(day)
        return nights[day]

    for day in sorted(days, reverse=True):
        if day >= today or day not in nxt_of and day != sessions[-1]:
            continue
        nxt = nxt_of.get(day)
        for it in days[day]:
            code, ref = it["code"], it.get("referenceClose")
            row = {"決算日": day, "コード": code, "銘柄": it["name"], "発表時刻": it["time"].split("\n")[0], "決算日の終値": ref}
            nd = log.get(day, {}).get(code, {}).get("nextDay")
            for label, src in (("当夜PTS", night(day)),
                               ("翌日場中", {code: (nd["o"], nd["h"], nd["l"], nd["c"])} if nd else None),
                               ("翌夜PTS", night(nxt))):
                v = (src or {}).get(code)
                row[f"{label}状態"] = "" if v else ("約定なし" if src is not None else "未取得")
                k = split_factor(v[0], ref) if v else 1
                for i, n in enumerate(("始値", "高値", "安値", "終値")):
                    row[f"{label}{n}"] = v[i] if v else None
                    row[f"{label}{n}%"] = round((v[i] / k / ref - 1) * 100, 2) if v and ref else None
                if "PTS" in label:
                    row[f"{label}出来高"] = v[4] if v else None
            rows.append(row)

    with open(LOCAL / "kessan_pts.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    def cell(r, label, n):
        p, v = r[f"{label}{n}%"], r[f"{label}{n}"]
        if v is None:
            return f"<td class=n>{r[label + '状態'] if n == '始値' else ''}</td>"
        if p is None:
            return f"<td>{v:,}円</td>"
        return f"<td class={'u' if p > 0 else 'd' if p < 0 else 'z'} title='{v:,}円'>{p:+.1f}%</td>"

    blocks = ("当夜PTS", "翌日場中", "翌夜PTS")
    names = ("始値", "高値", "安値", "終値")
    body = "".join(
        f"<tr><td>{r['決算日'][:4]}/{r['決算日'][4:6]}/{r['決算日'][6:]}</td><td class=l>{html.escape(r['銘柄'])} <small>{r['コード']}</small></td>"
        f"<td>{html.escape(r['発表時刻'])}</td>" + "".join(cell(r, b, n) for b in blocks for n in names) + "</tr>" for r in rows)
    (LOCAL / "kessan_pts.html").write_text(
        "<!DOCTYPE html><html lang=ja><meta charset=utf-8><title>決算銘柄のPTS4本値</title><style>"
        "body{background:#14161c;color:#e4e6eb;font:13px 'Yu Gothic',sans-serif;padding:16px}table{border-collapse:collapse}"
        "th,td{border:1px solid #333844;padding:4px 8px;text-align:right;white-space:nowrap}th{background:#21252f;text-align:center}"
        "thead{position:sticky;top:0}.l{text-align:left}.u{color:#ef5f5f}.d{color:#6ea8ff}.n,small{color:#9aa0ab}"
        "input{background:#21252f;color:#e4e6eb;border:1px solid #333844;padding:6px;margin:8px 0}</style>"
        "<h2>決算銘柄のPTS4本値</h2><div>決算日の終値からの騰落率。カーソルを合わせると値段。PTSは17:00〜翌6:00。"
        "このページはPC内だけのもの(取得元の規約により公開不可)</div>"
        "<input id=q placeholder='銘柄名・コード・日付で絞り込み'><table><thead><tr><th rowspan=2>決算日<th rowspan=2>銘柄<th rowspan=2>発表"
        + "".join(f"<th colspan=4>{b}" for b in ("決算当夜のPTS", "翌営業日の場中", "翌営業日の夜のPTS"))
        + "</tr><tr>" + "".join(f"<th>{n}" for _ in blocks for n in names) + f"</tr></thead><tbody>{body}</tbody></table>"
        "<script>q.oninput=()=>document.querySelectorAll('tbody tr').forEach(t=>t.hidden=!t.textContent.includes(q.value))</script></html>",
        encoding="utf-8")
    done = sum(r["当夜PTS始値"] is not None for r in rows)
    print(f"決算 {len(rows)}件 / 当夜PTSあり {done} / 約定なし {sum(r['当夜PTS状態'] == '約定なし' for r in rows)}"
          f" / 未取得 {sum(r['当夜PTS状態'] == '未取得' for r in rows)} / 翌夜PTSあり {sum(r['翌夜PTS始値'] is not None for r in rows)}", file=sys.stderr)


if __name__ == "__main__":
    main()
