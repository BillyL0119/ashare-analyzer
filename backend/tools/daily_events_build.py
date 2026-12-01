"""
Build the news page's 今日大事 now (the backend also does it by itself after every US close):

    cd backend && BFS_NO_WARMUP=1 /root/ashare-venv/bin/python tools/daily_events_build.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(os.path.join(BACKEND, ".env"))

from services import daily_events as D  # noqa: E402


def main():
    data = D.build()
    if not data:
        print("nothing built (another build running, or no market data)")
        return 1
    print(f"built {data['date']} from the {data['source']} version")
    for e in data["events"]:
        pic = e.get("picture") or {}
        print(f"- [{e['kind']}{' ' + e['ticker'] if e.get('ticker') else ''}] {e['zh']['title']} | {e['en']['title']}")
        print(f"    picture {pic.get('lg')}  credit {json.dumps(pic.get('credit'), ensure_ascii=False)[:120]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
