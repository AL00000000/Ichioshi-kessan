"""検証用: 2025-06-30以降の決算短信・業績修正等の開示日時(株探の開示一覧「決算」)を local/study に貯める。途中から再開できる。"""
import json
import re
import sys
import time
from datetime import date, timedelta
from html import unescape

import requests
from pts_common import HEADERS
from pts_night_local import LOCAL

S = LOCAL / "study"
S.mkdir(parents=True, exist_ok=True)
EV = S / "events.json"
ev = json.loads(EV.read_text(encoding="utf-8")) if EV.exists() else {}


def page(d, n):
    for k in range(4):
        try:
            r = requests.get(f"https://kabutan.jp/disclosures/?kubun=kgh&date={d}&page={n}", headers=HEADERS, timeout=30)
            if r.status_code == 200:
                return r.text
        except requests.RequestException:
            pass
        time.sleep(5 * (k + 1))
    raise SystemExit(f"{d} p{n} 取得失敗")


d, end = date(2025, 6, 27), date(2026, 12, 11)
while d <= end:
    ds = d.strftime("%Y%m%d")
    if d.weekday() < 5 and ds not in ev:
        rows, n, last = [], 1, 1
        while n <= last:
            t = page(ds, n)
            last = max([last] + [int(x) for x in re.findall(r"page=(\d+)", t)])
            for tr in re.findall(r"<tr>.*?</tr>", t, re.S):
                m = re.search(r'/stock/\?code=(\w+)".*?<th scope="row"[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>'
                              r'.*?target="pdf">(.*?)<.*?datetime="([^"]+)"', tr, re.S)
                if m and not re.search("訂正|Correction", m[5]) and ("短信" in m[5] or "業績修正" in m[4]):
                    rows.append([m[1], unescape(m[2]), m[3], m[6][:16], unescape(m[5]), "決算" if "短信" in m[5] else "修正"])
            n += 1
            time.sleep(0.7)
        ev[ds] = rows
        EV.write_text(json.dumps(ev, ensure_ascii=False), encoding="utf-8")
        print(ds, last, "p", len(rows), flush=True)
    d += timedelta(days=1)
print("完了 決算", sum(map(len, ev.values())), flush=True)
