"""导出页面里的导航类链接（文字短、像栏目名），用于找通知栏目页：python tools/nav_dump.py <url> [...]"""
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.fetch import Fetcher  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402


def dump(url):
    r = Fetcher(timeout=20, retries=1).get(url)
    print(f"\n## {url}  status={r.status} enc={r.encoding} len={len(r.text)} final={r.final_url[:60]} {r.error[:80]}")
    if not r.ok:
        return
    soup = BeautifulSoup(r.text, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    seen, out = set(), []
    for a in soup.find_all("a", href=True):
        text = re.sub(r"\s+", "", a.get_text())
        href = a["href"].strip()
        if not text or len(text) > 10 or not href or href.startswith(("#", "javascript")):
            continue
        if re.search(r"20\d{2}|\.pdf|\.doc", text):
            continue
        full = urljoin(r.final_url or url, href)
        if full in seen or full.rstrip("/") == (r.final_url or url).rstrip("/"):
            continue
        seen.add(full)
        out.append(f"[{text[:10]}] {full[:80]}")
    for line in out[:int(sys.argv[sys.argv.index("-n") + 1]) if "-n" in sys.argv else 34]:
        print("  " + line)


if __name__ == "__main__":
    for u in [a for a in sys.argv[1:] if a.startswith("http")]:
        dump(u)
