"""
docs/data/index.json に最終更新日(JST)を書き込む。

株ログ(kabulog)のタブが「最終更新日」のツールチップを出すために読むファイル。
calendar_data.json は186KBあり日付だけのために読ませるには重いので、
日付だけを書いた軽いファイルを別に用意している。
各定時タスクの最後に呼ぶ。
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT_PATH = Path(__file__).parent.parent / "docs" / "data" / "index.json"
JST = timezone(timedelta(hours=9))


def main():
    today = datetime.now(JST).date().isoformat()
    OUT_PATH.write_text(
        json.dumps({"updated": today}, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"stamped {today} -> {OUT_PATH}", file=sys.stderr)


if __name__ == "__main__":
    main()
