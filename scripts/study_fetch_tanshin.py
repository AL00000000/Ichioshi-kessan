"""検証用: 夜の始値が終値より10%以上安く、翌日の始値か終値で損した件の、当日の短信・修正などの文章を local/study/tanshin/ に貯める。
開示の番号はやのしんTDnet APIから引き、PDFは3秒以上あけて1件ずつ取る(決算説明資料は除く)。"""
import gzip
import json
import re
import time

import pandas as pd
import pymupdf
import requests
from pts_common import HEADERS
from study_pts_stats import S

OUT = S / "tanshin"
OUT.mkdir(exist_ok=True)
k = pd.read_pickle(S / "k.pkl")
g = k[k.nogap <= -10].copy()
g["r"] = g.h / g.no - 1
g = g[(g.o < g.no) | (g.c < g.no) | (g.h < g.no)].sort_values("r")
cache = {}
for n, (ds, c) in enumerate(zip(g.date, g.code)):
    f = OUT / f"{ds}_{c}.json.gz"
    if f.exists():
        continue
    if c not in cache:
        time.sleep(1.5)
        r = requests.get(f"https://webapi.yanoshin.jp/webapi/tdnet/list/{c}.json?limit=300", timeout=90)
        cache[c] = [x["Tdnet"] for x in r.json().get("items", [])] if r.ok else []
    iso, docs = f"{ds[:4]}-{ds[4:6]}-{ds[6:]}", []
    for x in cache[c]:
        t = x["title"]
        if not x["pubdate"].startswith(iso) or re.search("説明資料|説明会|補足|プレゼン|Presentation", t) or not re.search("[ぁ-ヿ一-龥]", t):
            continue
        i = re.search(r"/(\d{15,})\.pdf", x["document_url"])
        if not i:
            continue
        time.sleep(3.1)
        p = requests.get(f"https://tdnet-pdf.kabutan.jp/{ds}/{i[1]}.pdf", headers=HEADERS, timeout=60)
        body = ""
        if p.ok:
            with pymupdf.open(stream=p.content, filetype="pdf") as doc:
                body = "\n".join(pg.get_text() for pg in doc)
        docs.append({"time": x["pubdate"][:16], "title": t, "id": i[1], "text": body, "err": "" if p.ok else p.status_code})
    if docs:
        f.write_bytes(gzip.compress(json.dumps({"docs": docs}, ensure_ascii=False).encode()))
    else:
        print("開示なし", ds, c, len(cache[c]), flush=True)
    if n % 20 == 0:
        print(n, len(g), flush=True)
print("完了", flush=True)
