"""探测列表页：python tools/probe_list.py <url> [...]  —— 打印通用解析器提取到的条目。"""
import json
import sys

sys.path.insert(0, __file__.rsplit("\\tools", 1)[0] if "\\" in __file__ else __file__.rsplit("/tools", 1)[0])

from app.fetch import Fetcher  # noqa: E402
from app.extract import extract_list, parse_article  # noqa: E402


def probe(url: str, selector: str | None = None):
    r = Fetcher().get(url)
    print("=" * 90)
    print("URL:", url)
    if not r.ok:
        print("  FAILED status=", r.status, "error=", r.error, "len=", len(r.text))
        return
    print(f"  ok status={r.status} enc={r.encoding} len={len(r.text)}")
    items = extract_list(r.text, r.final_url or url, selector)
    print(f"  items={len(items)}")
    for it in items[:8]:
        print(f"   - [{it['date']}] {it['title'][:60]}  ->  {it['url'][:100]}")
    if "--article" in sys.argv and items:
        art = parse_article(Fetcher().get(items[0]["url"]).text, items[0]["url"])
        print("  article:", json.dumps(art, ensure_ascii=False)[:600])


if __name__ == "__main__":
    for u in [a for a in sys.argv[1:] if not a.startswith("--")]:
        probe(u)
