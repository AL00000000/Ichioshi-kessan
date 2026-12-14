"""検証用: 決算の夜に買った各件の材料を local/study に貯める。途中から再開できる。
1 株探の決算ニュース見出し(銘柄ごと・過去分込み) → news/{コード}.json
2 翌営業日の材料ニュース見出しと「前日に動いた銘柄」の本文 → zairyo/{日付}.json
3 3パターンのどれかが±5%以上の件の当日の開示PDFの文章 → kaiji/{日付}_{コード}.json.gz
株探の robots.txt(Crawl-delay: 3)に合わせ、同じホストへは1件ずつ3秒以上あける。"""
import gzip
import json
import queue
import re
import sys
import threading
import time
from html import unescape

import pymupdf
import requests
from pts_common import HEADERS
from study_pts_stats import S, load

B = "https://kabutan.jp"
last = {}


def get(u, binary=False):
    host = u.split("/")[2]
    for k in range(5):
        time.sleep(max(0, last.get(host, 0) + 3.1 - time.time()))
        try:
            r = requests.get(u, headers=HEADERS, timeout=60)
            last[host] = time.time()
            if r.status_code == 200:
                return r.content if binary else r.text
            if r.status_code == 404:
                return None
        except requests.RequestException:
            last[host] = time.time()
        time.sleep(30 * (k + 1))
    raise RuntimeError(u)


def text(h):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def save(f, o):
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")


d = load()
d = d[(d.klass == "決算") & d.no.notna()].copy()
P = ["夜始→夜終", "夜始→翌始", "夜始→翌終"]
d["mn"], d["mx"] = d[P].min(axis=1), d[P].max(axis=1)

codes = sorted(set(d.code))
for i, c in enumerate(codes):
    f = S / "news" / f"{c}.json"
    if not f.exists():
        t = get(f"{B}/stock/news?code={c}&nmode=2") or ""
        save(f, [[a[:16], b, unescape(x)] for a, b, x in re.findall(r'datetime="([^"]+)"(?:(?!</tr>|datetime=).)*?b=(k\d+)"[^>]*>([^<]*)', t, re.S)])
    if i % 200 == 0:
        print("見出し", i, len(codes), flush=True)
(S / "stage1.done").touch()

big = d.groupby("next").size()
for nx in big[big >= 15].index:
    f = S / "zairyo" / f"{nx}.json"
    if f.exists():
        continue
    rows, n, end = [], 1, 1
    while n <= end:
        t = get(f"{B}/news/marketnews/?category=2&date={nx}&page={n}") or ""
        end = max([end] + [int(x) for x in re.findall(r"[?&;]page=(\d+)", t)])
        m = re.search(r"<table[^>]*s_news_list.*?</table>", t, re.S)
        for tr in re.findall(r"<tr.*?</tr>", m[0] if m else "", re.S):
            a, b = re.search(r'datetime="([^"]+)"', tr), re.search(r'b=(n\d+)[^>]*>(.*?)</a>', tr, re.S)
            if a and b and "米国株" not in b[2]:
                rows.append([a[1][:16], re.findall(r'data-code="(\w+)"', tr), b[1], text(b[2]), ""])
        n += 1
    for r in rows:
        if "前日に動いた銘柄" in r[3]:
            m = re.search(r"<article.*?</article>", get(f"{B}/news/marketnews/?b={r[2]}") or "", re.S)
            r[4] = text(m[0]) if m else ""
    save(f, rows)
    print("材料", nx, end, "p", len(rows), flush=True)
(S / "stage2.done").touch()

q, OUT = queue.Queue(), S / "kaiji"


def pdfs():
    while (job := q.get()) is not None:
        f, docs = job
        try:
            for x in docs:
                raw = get(f"https://tdnet-{x['pdf'].replace('pdf/', 'pdf.kabutan.jp/')}.pdf", True)
                if not raw:
                    x["err"] = "404"
                    continue
                try:
                    with pymupdf.open(stream=raw, filetype="pdf") as doc:
                        x["text"] = "\n".join(pg.get_text() for pg in doc)
                except Exception as e:  # noqa: BLE001
                    x["err"] = repr(e)
            f.write_bytes(gzip.compress(json.dumps({"docs": docs}, ensure_ascii=False).encode()))
        except Exception as e:  # noqa: BLE001
            print("失敗", f.name, e, flush=True)


th = threading.Thread(target=pdfs)
th.start()
w = d[(d.mn <= -5) | (d.mx >= 5)].copy()
w["amp"] = w[["mn", "mx"]].abs().max(axis=1)
w = w.sort_values("amp", ascending=False)
for i, (ds, c) in enumerate(zip(w.date, w.code)):
    f = OUT / f"{ds}_{c}.json.gz"
    if f.exists():
        continue
    iso = f"{ds[:4]}-{ds[4:6]}-{ds[6:]}"
    docs = []
    for t, p, x in re.findall(r'datetime="([^"]+)"[^>]*>[^<]*</time>(?:(?!</tr>).)*?disclosures/(pdf/\d+/\d+)/"[^>]*>([^<]*)',
                              get(f"{B}/stock/news?code={c}&date={ds}") or "", re.S):
        if t.startswith(iso) and re.search("[ぁ-ヿ一-龥]", unescape(x)):
            docs.append({"time": t[:16], "title": unescape(x), "pdf": p, "text": "", "err": ""})
    q.put((f, docs))
    if i % 200 == 0:
        print("開示", i, len(w), "待ち", q.qsize(), flush=True)
q.put(None)
th.join()
(S / "stage3.done").touch()
print("完了", flush=True)
