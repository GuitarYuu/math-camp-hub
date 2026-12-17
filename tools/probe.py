"""探测高校院系网站结构：编码、标题、疑似通知列表的链接。"""
import re
import sys
import importlib.util
import warnings

import requests
from bs4 import XMLParsedAsHTMLWarning, BeautifulSoup

warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

NOTICE_PAT = re.compile(r"通知|公告|招生|夏令营|学术营|推免|研究生|消息|新闻")


def fetch(url):
    r = requests.get(url, headers={"User-Agent": UA}, timeout=20, verify=False)
    enc = None
    m = re.search(rb'charset=["\']?([\w-]+)', r.content[:4000], re.I)
    if m:
        enc = m.group(1).decode("ascii", "ignore").lower()
    if not enc:
        enc = r.apparent_encoding
    r.encoding = enc
    return r.status_code, enc, r.text


def probe(url):
    print("=" * 80)
    print("URL:", url)
    try:
        code, enc, html = fetch(url)
    except Exception as e:
        print("  FAILED:", repr(e)[:200])
        return
    soup = BeautifulSoup(html, "lxml")
    print("  status:", code, "encoding:", enc, "len:", len(html),
          "title:", (soup.title.get_text(strip=True) if soup.title else None))
    seen = set()
    n = 0
    for a in soup.find_all("a", href=True):
        text = a.get_text(" ", strip=True)
        href = a["href"]
        if not text or len(text) < 4:
            continue
        if not NOTICE_PAT.search(text):
            continue
        if href in seen:
            continue
        seen.add(href)
        par = a.parent
        ctx = " | ".join(x.strip() for x in par.get_text(" ", strip=True).split("  ") if x.strip())[:140]
        print(f"  - [{text[:50]}] -> {href[:90]}   <parent={par.name} class={par.get('class')}>  ctx={ctx[:110]}")
        n += 1
        if n >= 25:
            break


if __name__ == "__main__":
    for u in sys.argv[1:]:
        probe(u)
