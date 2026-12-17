"""手动抓一轮：python crawl.py [--only pku,thu] [--no-push] [-v]"""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import load_settings  # noqa: E402
from app.crawler import run_crawl  # noqa: E402
from app.store import Store  # noqa: E402


def print_report(run: dict) -> None:
    print(f"\n{'学校':<14}{'状态':<6}{'条目':>5}{'新':>4}{'收录':>5}  备注")
    for r in run["detail"].values():
        print(f"{r['name'][:13]:<14}{'成功' if r['ok'] else '失败':<6}{r['items']:>5}{r['new']:>4}{r['relevant']:>5}  {r['error'][:70]}")
    print(f"\n来源 {run['ok_sources']}/{run['all_sources']} 成功，"
          f"发现新条目 {run['new_count']}，收录 {run['relevant']} 条，用时 {run['seconds']}s"
          + ("（首次导入，不推送）" if run["imported"] else ""))
    for p in run.get("push", []):
        print(f"  推送 {p['channel']}: {'成功' if p['ok'] else '失败 ' + p.get('error', '')}")


def main() -> int:
    ap = argparse.ArgumentParser(description="抓取一轮高校数学学院招生通知")
    ap.add_argument("--only", help="只抓这些源，逗号分隔的 id")
    ap.add_argument("--no-push", action="store_true", help="不推送")
    ap.add_argument("--recheck", action="store_true",
                    help="清空\"已判定为不相关\"的记录并重新判定（调整了分类词表后使用）")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s")
    store = Store()
    if args.recheck:
        print(f"已清空 {store.clear_seen()} 条\"不相关\"记录，将重新判定")
    try:
        run = run_crawl(store=store, settings=load_settings(), push=not args.no_push,
                        only=args.only.split(",") if args.only else None)
    except RuntimeError as e:
        print(e)
        return 1
    print_report(run)
    store.checkpoint()
    return 0 if run["ok_sources"] else 1


if __name__ == "__main__":
    sys.exit(main())
