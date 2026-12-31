"""
平日18:16に実行。株探の夜間PTSランキング(下落→上昇)から、18時ごろの全銘柄のPTS価格と出来高を保存する。
ランキングは15分遅れなので、18:16に取ると18:01ごろの値になる。行ごとに「何時現在」か(asof)を残す。
保存先は local/pts18/YYYY-MM-DD.csv (gitの対象外。PTSのデータは公開しない)。
  --test        時刻を問わず取得し、保存先の test.csv に保存する
  --at 17:10    18時ではなくこの時刻の値を残す(17:25に実行する。保存先は local/pts1710/)。
                2026-12-20 本人の依頼「17時10分に買っていたら」を確かめるために追加
"""
import csv
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parent))
from pts_common import HEADERS, jst_today  # noqa: E402

LOCAL = Path(__file__).parent.parent / "local"
URL = "https://kabutan.jp/warning/pts_night_price_{}?market=0&capitalization=-1&dispmode=normal&stc=&stm=0&page={}"
WAIT = 3.2  # robots.txt の Crawl-delay: 3
AT = "18:00"  # 1ページ目が AT の5分前〜30分後の値でなければ残さない


def window(at):
    h, m = map(int, at.split(":"))
    f = lambda x: f"{x // 60:02d}:{x % 60:02d}"  # noqa: E731
    return f(h * 60 + m - 5), f(h * 60 + m + 30)


def num(s):
    s = s.replace(",", "").replace("%", "").replace("+", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def fetch(kind, page):
    for i in range(3):
        try:
            r = requests.get(URL.format(kind, page), headers=HEADERS, timeout=20)
            r.raise_for_status()
            return BeautifulSoup(r.content, "html.parser")
        except requests.RequestException as e:
            print(f"{kind} {page}ページ目 失敗: {e}", file=sys.stderr)
            time.sleep(15)
    raise RuntimeError(f"{kind} {page}ページ目を取得できない")


def parse(soup):
    """(何日の, 何時現在, 全銘柄数, 行のリスト)"""
    text = re.sub(r"\s+", " ", soup.get_text(" "))
    m = re.search(r"(\d{4})年(\d{2})月(\d{2})日 (\d{2}:\d{2})現在 ([\d,]+)銘柄", text)
    if not m:
        raise RuntimeError("「現在」の表示が見つからない(ページの形が変わった可能性)")
    rows = []
    table = soup.find("table", class_="stock_table")
    for tr in table.find_all("tr") if table else []:
        td, th = tr.find_all("td"), tr.find("th", scope="row")
        if not th or len(td) < 9:
            continue
        # コード 市場 概要 チャート 東証終値 PTS 差 % 出来高
        rows.append([td[0].get_text(strip=True), th.get_text(strip=True), td[1].get_text(strip=True),
                     num(td[4].get_text()), num(td[5].get_text()), num(td[7].get_text()), num(td[8].get_text())])
    return "-".join(m.group(1, 2, 3)), m.group(4), int(m.group(5).replace(",", "")), rows


def main():
    test = "--test" in sys.argv
    at = sys.argv[sys.argv.index("--at") + 1] if "--at" in sys.argv else AT
    FROM, TO = window(at)
    OUT = LOCAL / ("pts18" if at == AT else "pts" + at.replace(":", ""))
    today = jst_today().isoformat()
    got = {}
    for kind in ("decrease", "increase"):
        page, total = 1, None
        while True:
            day, asof, total, rows = parse(fetch(kind, page))
            if not test:
                if day != today:
                    print(f"表示が{day}の値のため保存しない(休場日など)")
                    return 0
                if asof < "08:00":  # 夜間の終わり(06:00ごろ)のまま止まっている=今日はPTSが動いていない(2026-12-31)
                    print(f"表示が{asof}現在のまま動いていないため保存しない(休場日など)")
                    return 0
                if kind == "decrease" and page == 1 and not FROM <= asof <= TO:
                    print(f"{asof}現在の値で{at}から離れているため保存しない", file=sys.stderr)
                    return 1
            for r in rows:
                got.setdefault(r[0], [day, asof, *r])  # 取得中に順位が動いて重なった分は先の値を残す
            time.sleep(WAIT)
            if not rows or page * 15 >= total:
                break
            page += 1
        print(f"{kind}: {total}銘柄 {page}ページ {asof}現在まで")
    bad = sum(None in r[5:] for r in got.values())
    if not got or bad > len(got) * 0.05:
        raise RuntimeError(f"数字を読めない行が多い {bad}/{len(got)}")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / ("test.csv" if test else f"{today}.csv")
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "asof", "code", "name", "market", "tse_close", "pts", "pct", "volume"])
        w.writerows(got.values())
    print(f"保存 {len(got)}銘柄 (-5%以下 {sum((r[7] or 0) <= -5 for r in got.values())}) {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
