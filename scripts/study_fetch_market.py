"""検証用の材料集め(私的利用のみ・公開不可、出力は local/ の中だけ)。途中から再開できる。
  day  : 運営元の日中PTS(DAY)を local/pts_day へ。夜間ファイルがある日 = 営業日
  bars : 東証の4本値と株式分割(Yahoo)を local/study/bars へ。株探の日足は約300営業日より前が空なので使わない。
         Yahooは分割調整後の値なので、分割日と比率も残し、使う側で当時の値段に戻す。
"""
import csv
import gzip
import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests
from pts_common import HEADERS
from pts_night_local import LOCAL, RAW

DAY_URL = "https://www.japannext.co.jp/pub_data/fsa_daily_reports/jnx_daily_stock_quotation_DAY_{}.csv"
JST = timezone(timedelta(hours=9))


def day():
    out = LOCAL / "pts_day"
    out.mkdir(exist_ok=True)
    for f in sorted(RAW.glob("NGHT_*.csv.gz")):
        iso = f.name[5:15]
        p = out / f"DAY_{iso}.csv.gz"
        if p.exists():
            continue
        r = requests.get(DAY_URL.format(iso), headers=HEADERS, timeout=30)
        if r.status_code == 200 and r.content.startswith(b"sector,seccode"):
            p.write_bytes(gzip.compress(r.content))
        else:
            print(iso, "無し", r.status_code, flush=True)
        time.sleep(1.5)
    print("完了 日中PTS", len(list(out.glob("*.gz"))), flush=True)


def bars():
    out = LOCAL / "study" / "bars"
    out.mkdir(parents=True, exist_ok=True)
    codes = set()
    for f in RAW.glob("NGHT_*.csv.gz"):
        for r in csv.DictReader(io.StringIO(gzip.decompress(f.read_bytes()).decode("utf-8"))):
            if r["stock_type"] == "Common Stock":
                codes.add(r["seccode"])
    print("銘柄", len(codes), flush=True)
    p1 = int(datetime(2025, 6, 20, tzinfo=JST).timestamp())
    p2 = int(datetime(2026, 12, 12, tzinfo=JST).timestamp())

    def one(c):
        p = out / f"{c}.json"
        if p.exists():
            return None
        for k in range(4):
            try:
                r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{c}.T",
                                 params={"period1": p1, "period2": p2, "interval": "1d", "events": "split"},
                                 headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
                if r.status_code == 404:
                    return f"{c} 404"
                r.raise_for_status()
                x = r.json()["chart"]["result"][0]
                q = x["indicators"]["quote"][0]
                iso = [datetime.fromtimestamp(t, JST).strftime("%Y%m%d") for t in x.get("timestamp", [])]
                b = {d: [q[n][j] for n in ("open", "high", "low", "close", "volume")]
                     for j, d in enumerate(iso) if None not in (q["open"][j], q["high"][j], q["low"][j], q["close"][j])}
                sp = {datetime.fromtimestamp(s["date"], JST).strftime("%Y%m%d"): s["numerator"] / s["denominator"]
                      for s in x.get("events", {}).get("splits", {}).values()}
                p.write_text(json.dumps({"bars": b, "splits": sp}), encoding="utf-8")
                return None
            except (requests.RequestException, KeyError, TypeError, IndexError) as e:
                err = f"{c} 失敗 {type(e).__name__} {str(e)[:100]}"
                time.sleep(5 * (k + 1))
        return err

    ng = 0
    with ThreadPoolExecutor(5) as ex:
        for i, e in enumerate(ex.map(one, sorted(codes))):
            if e:
                ng += 1
                print(e, flush=True)
            if i % 500 == 0:
                print(i, flush=True)
    print("完了 東証", len(list(out.glob("*.json"))), "取れず", ng, flush=True)


if __name__ == "__main__":
    {"day": day, "bars": bars}[sys.argv[1]]()
