"""Yahooファイナンス(米国版)からアナリスト予想の平均を少しずつ取り、local/consensus/ に日付つきで貯める(手元だけ・公開しない)。
予想がある銘柄は5日ごと、無い銘柄は30日ごとに見直す。1回の上限は引数(既定600)。
1行 = {d:取得日, c:コード, y:{期間:[期末,EPS予想,人数,売上予想,7日前,30日前,60日前,90日前]}, h:[[四半期末,EPS予想,EPS実績]], t:[目標株価,人数], cur:通貨}"""
import json
import sys
import time
from datetime import date
from pathlib import Path

import openpyxl
import requests

OUT = Path(__file__).parent.parent / "local" / "consensus"
OUT.mkdir(parents=True, exist_ok=True)
ST = OUT / "state.json"
state = json.loads(ST.read_text(encoding="utf-8")) if ST.exists() else {}  # {code: [最後に見た日, 予想ありか]}
cap = int(sys.argv[1]) if len(sys.argv) > 1 else 600
today = date.today()


def universe():
    ws = openpyxl.load_workbook(OUT.parent / "study" / "margin.xlsx", read_only=True).active
    for r in ws.iter_rows(values_only=True):
        if r[0] and any(m in str(r[2]) for m in ("プライム", "スタンダード", "グロース")):
            yield str(r[0]).strip()[:4]


def due(c):
    if c not in state:
        return 999
    n = (today - date.fromisoformat(state[c][0])).days
    return n if n >= (5 if state[c][1] else 30) else 0


ses = requests.Session()
ses.headers["User-Agent"] = "Mozilla/5.0"


def crumb():
    ses.get("https://fc.yahoo.com", timeout=30)
    r = ses.get("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=30)
    if r.status_code != 200 or not r.text or len(r.text) > 40:
        raise SystemExit(f"crumb取得失敗 {r.status_code}")
    return r.text


raw = lambda o, k: (o.get(k) or {}).get("raw")  # noqa: E731
todo = sorted((c for c in dict.fromkeys(universe()) if due(c)), key=lambda c: -due(c))[:cap]
cr, got, bad, run = crumb(), 0, 0, 0
with (OUT / f"{today:%Y-%m}.jsonl").open("a", encoding="utf-8") as f:
    for i, c in enumerate(todo):
        time.sleep(1.5)
        try:
            r = ses.get(f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{c}.T", timeout=30,
                        params={"modules": "earningsTrend,earningsHistory,financialData", "crumb": cr})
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
        res = (r.json().get("quoteSummary", {}).get("result") or [{}])[0] if r.status_code == 200 else {}
        y = {}
        for t in res.get("earningsTrend", {}).get("trend", []):
            e, v, p = t.get("earningsEstimate") or {}, t.get("revenueEstimate") or {}, t.get("epsTrend") or {}
            if t.get("period") in ("0q", "+1q", "0y", "+1y") and (raw(e, "avg") is not None or raw(v, "avg")):
                y[t["period"]] = [t.get("endDate"), raw(e, "avg"), raw(e, "numberOfAnalysts"), raw(v, "avg")] + [raw(p, k) for k in ("7daysAgo", "30daysAgo", "60daysAgo", "90daysAgo")]
        h = [[(q.get("quarter") or {}).get("fmt"), raw(q, "epsEstimate"), raw(q, "epsActual")] for q in res.get("earningsHistory", {}).get("history", [])]
        fd = res.get("financialData", {})
        if y or any(q[1] is not None for q in h):
            got += 1
            f.write(json.dumps({"d": str(today), "c": c, "y": y, "h": h, "t": [raw(fd, "targetMeanPrice"), raw(fd, "numberOfAnalystOpinions")],
                                "cur": fd.get("financialCurrency")}, ensure_ascii=False) + "\n")
            f.flush()
        state[c] = [str(today), bool(y)]
        if i % 50 == 0:
            ST.write_text(json.dumps(state), encoding="utf-8")
            print(i, len(todo), "予想あり", got, flush=True)
ST.write_text(json.dumps(state), encoding="utf-8")
print(f"完了 対象{len(todo)} 予想あり{got} 失敗{bad}", flush=True)
if todo and bad > len(todo) * 0.2:
    raise SystemExit(1)
