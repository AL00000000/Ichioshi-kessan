"""
決算があった掲載銘柄の4本値を docs/data/pts_detail_log.json に記録する。火〜土の 06:25 JST に実行。

銘柄ごとに次の3つを入れる(本人の依頼 2026-12-14「4本足を全部記録」):
  pts      決算当日の夜間PTS(17:00〜翌6:00)          {"o":[値,"MM/DD HH:MM"],"h":..,"l":..,"c":..,"v":出来高}
  nextDay  翌営業日の場中                             {"date":"YYYYMMDD","o":値,"h":値,"l":値,"c":値}
  nextPts  翌営業日の夜間PTS                          pts と同じ形

株探のPTS欄は、17:00に始まる夜間と翌立会日の日中PTSを続けて1本に数える。夜間だけの4本値を取るには
6:00〜8:20に読む必要がある。遅れて動いた日は値ごとの時刻を見て夜間に付いた値だけ残す(残りは欠ける)。
PTSの過去分は株探に残らないので後から埋められない。場中(nextDay)は日足から過去分もすべて埋める。
"""
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from pts_common import HEADERS, JST, fetch_stock_page, get_pts_table  # noqa: E402

DATA_DIR = Path(__file__).parent.parent / "docs" / "data"
CALENDAR_PATH = DATA_DIR / "calendar_data.json"
LOG_PATH = DATA_DIR / "pts_detail_log.json"
SLEEP = 0.8
LABELS = {"始値": "o", "高値": "h", "安値": "l", "現在値": "c", "終値": "c"}


def fetch_daily(code: str) -> dict:
    """日足 {"YYYYMMDD": [始, 高, 安, 終]}(円)。"""
    r = requests.get(f"https://kabutan.jp/stock/read?c={code}&m=1&k=1", headers=HEADERS, timeout=20)
    r.raise_for_status()
    lines = r.text.strip().split("\n")
    head = lines[0].split(",")
    div = 100.0 if len(head) > 1 and head[1] == "0" else 10.0   # 指数は÷100、個別株は÷10
    bars = {}
    for line in lines[1:]:
        p = line.split(",")
        if len(p) >= 5 and len(p[0]) == 8 and p[0].isdigit():
            try:
                bars[p[0]] = [round(float(x) / div, 2) for x in p[1:5]]
            except ValueError:
                continue
    return bars


def night_values(code: str, base: str):
    """基準日(YYYYMMDD)の夜に付いたPTSの値だけを返す。ページが取れなければ None、約定なしは {}。"""
    soup = fetch_stock_page(code)
    if soup is None:
        return None
    b = datetime.strptime(base, "%Y%m%d").date()
    lo, hi = f"{b} 16:59", f"{b + timedelta(days=1)} 06:30"
    out = {}
    for label, x in (get_pts_table(soup) or {}).items():
        at = (x.get("at") or "")[:16].replace("T", " ")
        if label in LABELS and lo <= at <= hi:
            out[LABELS[label]] = [x["price"], f"{at[5:7]}/{at[8:10]} {at[11:]}"]
    return out


def fill_next_day(entry: dict, item: dict, bars: dict, day: str, nxt: str) -> bool:
    bar = bars.get(nxt)
    if not bar:
        return False
    # 日足は株式分割をさかのぼって調整した値。決算当時の株価(referenceClose)の単位に戻す
    ref, adj = item.get("referenceClose"), (bars.get(day) or [None] * 4)[3]
    k = ref / adj if ref and adj and not 0.8 < ref / adj < 1.25 else 1
    o, h, l, c = (round(v * k, 2) for v in bar)
    entry["nextDay"] = {"date": nxt, "o": o, "h": h, "l": l, "c": c}
    if entry.get("nextDayHigh") != h:      # 別の日を読んでいた記録を正す(時刻も当てにならないので消す)
        entry["nextDayHigh"] = h
        entry["nextDayHighTime"] = None
    entry["nextDayClose"] = c
    return True


def main():
    now = datetime.now(JST)
    today = now.strftime("%Y%m%d")
    sessions = sorted(fetch_daily("0000"))          # 日経平均の日足がある日 = 立会日
    nxt_of = dict(zip(sessions, sessions[1:]))
    days = json.loads(CALENDAR_PATH.read_text(encoding="utf-8"))["days"]
    log = json.loads(LOG_PATH.read_text(encoding="utf-8")) if LOG_PATH.exists() else {}

    # ── 夜間PTS。17時以降は次の夜が始まっているので読まない ──
    past = [d for d in sessions if d < today]
    base, prev = past[-1], past[-2]
    if now.hour < 17:
        for day, key in ((base, "pts"), (prev, "nextPts")):
            full = 0
            for item in days.get(day, []):
                v = night_values(item["code"], base)
                time.sleep(SLEEP)
                if v is None:
                    print(f"{item['code']}: ページ取得失敗", file=sys.stderr)
                    continue
                entry = log.setdefault(day, {}).setdefault(item["code"], {"name": item["name"]})
                if len(v) >= len(entry.get(key) or {}):     # 取り直しで値が減るなら前の記録を残す
                    entry[key] = v
                full += all(k in v for k in "ohlc")
            print(f"{day}の決算 {key}: {len(days.get(day, []))}銘柄 / 4本値がそろった {full}", file=sys.stderr)

    # ── 翌営業日の場中。まだ入っていない日をすべて埋める ──
    todo = {}
    for day, items in days.items():
        nxt = nxt_of.get(day)
        if not nxt or nxt >= today:
            continue
        for item in items:
            if (log.get(day, {}).get(item["code"], {}).get("nextDay") or {}).get("date") != nxt:
                todo.setdefault(item["code"], []).append((day, nxt, item))
    ok = ng = 0
    for code, xs in todo.items():
        try:
            bars = fetch_daily(code)
        except (requests.RequestException, IndexError) as e:
            print(f"{code}: 日足の取得失敗 {e}", file=sys.stderr)
            ng += len(xs)
            continue
        finally:
            time.sleep(SLEEP)
        for day, nxt, item in xs:
            entry = log.setdefault(day, {}).setdefault(code, {"name": item["name"]})
            if fill_next_day(entry, item, bars, day, nxt):
                ok += 1
            else:
                ng += 1
    print(f"翌営業日の4本値: {ok}件を記録 / 取れず {ng}件", file=sys.stderr)
    LOG_PATH.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
