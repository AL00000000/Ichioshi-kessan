"""Yahooファイナンス(米国版)のアナリスト予想を、取れる項目すべて local/consensus/raw/{取得日}.jsonl.gz に貯める(手元だけ)。
予想がある銘柄は毎日、無い銘柄は30日ごとに見直す。1回の上限は引数(既定2600)。途中で止まっても、その日の続きから再開できる。
1行 = {d:取得日, c:コード, r:{項目名: 中身}}。数値は raw だけ残す。"""
import gzip
import json
import sys
import time
from datetime import date
from pathlib import Path

import openpyxl
import requests

OUT = Path(__file__).parent.parent / "local" / "consensus"
(OUT / "raw").mkdir(parents=True, exist_ok=True)
ST = OUT / "state.json"
state = json.loads(ST.read_text(encoding="utf-8")) if ST.exists() else {}  # {code: [最後に見た日, 予想ありか]}
cap = int(sys.argv[1]) if len(sys.argv) > 1 else 2600
today = date.today()
MODULES = ("earningsTrend,earningsHistory,earnings,financialData,recommendationTrend,upgradeDowngradeHistory,"
           "calendarEvents,defaultKeyStatistics,summaryDetail")


def universe():
    ws = openpyxl.load_workbook(OUT.parent / "study" / "margin.xlsx", read_only=True).active
    for r in ws.iter_rows(values_only=True):
        if r[0] and any(m in str(r[2]) for m in ("プライム", "スタンダード", "グロース")):
            yield str(r[0]).strip()[:4]


def due(c):
    if c not in state:
        return 500
    n = (today - date.fromisoformat(state[c][0])).days
    if state[c][1]:
        return 1000 + n if n >= 1 else 0  # 予想がある銘柄を先に
    return n if n >= 30 else 0


def slim(o):
    if isinstance(o, dict):
        if "raw" in o:
            return o["raw"]
        return {k: v for k, v in ((k, slim(v)) for k, v in o.items() if k not in ("maxAge", "fmt", "longFmt")) if v not in (None, {}, [], "")}
    return [slim(i) for i in o] if isinstance(o, list) else o


def has_estimate(r):
    for t in r.get("earningsTrend", {}).get("trend", []):
        if "avg" in t.get("earningsEstimate", {}) or t.get("revenueEstimate", {}).get("avg"):
            return True
    return bool(r.get("financialData", {}).get("targetMeanPrice"))


ses = requests.Session()
ses.headers["User-Agent"] = "Mozilla/5.0"


def crumb():
    ses.get("https://fc.yahoo.com", timeout=30)
    r = ses.get("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=30)
    if r.status_code != 200 or not r.text or len(r.text) > 40:
        raise SystemExit(f"crumb取得失敗 {r.status_code}")
    return r.text


todo = sorted((c for c in dict.fromkeys(universe()) if due(c)), key=lambda c: -due(c))[:cap]
got = bad = run = 0
cr = crumb() if todo else ""
with gzip.open(OUT / "raw" / f"{today}.jsonl.gz", "at", encoding="utf-8") as f:
    for i, c in enumerate(todo):
        time.sleep(1.5)
        try:
            r = ses.get(f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{c}.T", timeout=30, params={"modules": MODULES, "crumb": cr})
        except requests.RequestException:
            r = None
        if r is None or r.status_code not in (200, 404):
            bad, run = bad + 1, run + 1
            if run >= 8:
                print(f"連続失敗で中止 {r.status_code if r is not None else '通信'}", flush=True)
                break
            time.sleep(20 * run)
            if r is not None and r.status_code == 401:
                cr = crumb()
            continue
        run = 0
        res = slim((r.json().get("quoteSummary", {}).get("result") or [{}])[0]) if r.status_code == 200 else {}
        ok = has_estimate(res)
        if ok:
            got += 1
            f.write(json.dumps({"d": str(today), "c": c, "r": res}, ensure_ascii=False, separators=(",", ":")) + "\n")
        state[c] = [str(today), ok]
        if i % 50 == 0:
            f.flush()
            ST.write_text(json.dumps(state), encoding="utf-8")
            print(i, len(todo), "予想あり", got, flush=True)
ST.write_text(json.dumps(state), encoding="utf-8")
print(f"完了 対象{len(todo)} 予想あり{got} 失敗{bad}", flush=True)
if todo and bad > len(todo) * 0.2:
    raise SystemExit(1)
