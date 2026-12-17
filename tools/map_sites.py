"""自动测绘：python tools/map_sites.py <batch>    (batch = A/B/C/D)

对每个学校首页找出"通知/公告/招生/研究生"类栏目链接，用通用解析器试提取；
栏目页提取不到内容就再下钻一层。结果写入 tools/probe/map_<batch>.json。
"""
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.extract import extract_list  # noqa: E402
from app.fetch import Fetcher  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402

NAV = re.compile(r"通知|公告|招生|研究生|夏令营|研招|学术营|动态|信息")
SCORE = [(re.compile(r"通知公告|重要公告|公告通知"), 5), (re.compile(r"研究生招生|招生信息|招生就业|研招|夏令营"), 5),
         (re.compile(r"研究生"), 3), (re.compile(r"通知|公告"), 2), (re.compile(r"招生"), 2)]
tls = threading.local()


def fetcher():
    if not hasattr(tls, "f"):
        tls.f = Fetcher(timeout=20, retries=1)
    return tls.f


def nav_links(url, html):
    soup = BeautifulSoup(html, "lxml")
    out = {}
    for a in soup.find_all("a", href=True):
        text = re.sub(r"\s+", "", a.get_text())
        if not text or len(text) > 14 or not NAV.search(text) or "搜索" in text:
            continue
        full = urljoin(url, a["href"].strip())
        if not full.startswith("http") or full.rstrip("/") == url.rstrip("/"):
            continue
        score = next((s for rx, s in SCORE if rx.search(text)), 1)
        if full not in out or score > out[full][1]:
            out[full] = (text, score)
    return sorted(out.items(), key=lambda kv: -kv[1][1])


def probe_page(url):
    r = fetcher().get(url)
    if not r.ok:
        return url, None, r.status, r.error, []
    return url, r.text, r.status, "", extract_list(r.text, r.final_url or url)


def map_site(site):
    id_, name, home = site
    report = {"id": id_, "name": name, "homepage": home, "lists": [], "error": ""}
    try:
        r = fetcher().get(home)
    except Exception as e:
        report["error"] = f"{type(e).__name__}: {e}"[:150]
        return report
    if not r.ok:
        report["error"] = f"HTTP {r.status} {r.error}"[:150]
        return report
    home_items = extract_list(r.text, r.final_url or home)
    cands = [(t, u) for u, (t, s) in nav_links(r.final_url or home, r.text)][:7]
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(probe_page, [u for _, u in cands]))
    # 下钻：提取不到内容的栏目页里再找一层子栏目
    more = []
    for (text, url), (_, html, status, err, items) in zip(cands, results):
        if html and len(items) < 3:
            for u2, (t2, _s) in nav_links(url, html)[:3]:
                more.append((f"{text}>{t2}", u2))
    with ThreadPoolExecutor(6) as ex:
        results2 = list(ex.map(probe_page, [u for _, u in more])) if more else []

    def add(text, url, res):
        _, html, status, err, items = res
        report["lists"].append({"column": text, "url": url, "status": status, "error": err[:120],
                                "encoding": "", "count": len(items),
                                "sample": [{"title": it["title"][:60], "url": it["url"], "date": it["date"]} for it in items[:3]],
                                "len": len(html) if html else 0})
    for (text, url), res in zip(cands, results):
        add(text, url, res)
    for (text, url), res in zip(more, results2):
        add(text, url, res)
    report["home_items"] = len(home_items)
    return report


BATCHES = {
    "A": [("pku", "北京大学数学科学学院", "https://www.math.pku.edu.cn/"),
          ("thu", "清华大学数学科学系", "https://math.tsinghua.edu.cn/"),
          ("bnu", "北京师范大学数学科学学院", "https://math.bnu.edu.cn/"),
          ("ruc", "中国人民大学数学学院", "http://math.ruc.edu.cn/"),
          ("buaa", "北京航空航天大学数学科学学院", "https://math.buaa.edu.cn/"),
          ("bit", "北京理工大学数学与统计学院", "https://math.bit.edu.cn/"),
          ("nankai", "南开大学数学科学学院", "https://math.nankai.edu.cn/"),
          ("amss", "中国科学院数学与系统科学研究院", "https://www.amss.cas.cn/")],
    "B": [("fudan", "复旦大学数学科学学院", "https://math.fudan.edu.cn/"),
          ("sjtu", "上海交通大学数学科学学院", "https://math.sjtu.edu.cn/"),
          ("tongji", "同济大学数学科学学院", "https://math.tongji.edu.cn/"),
          ("ecnu", "华东师范大学数学科学学院", "https://math.ecnu.edu.cn/"),
          ("zju", "浙江大学数学科学学院", "http://www.math.zju.edu.cn/"),
          ("nju", "南京大学数学学院", "https://math.nju.edu.cn/"),
          ("ustc", "中国科学技术大学数学科学学院", "https://math.ustc.edu.cn/"),
          ("sdu", "山东大学数学学院", "https://www.math.sdu.edu.cn/")],
    "C": [("sysu", "中山大学数学学院", "https://math.sysu.edu.cn/"),
          ("whu", "武汉大学数学与统计学院", "https://maths.whu.edu.cn/"),
          ("hust", "华中科技大学数学与统计学院", "https://maths.hust.edu.cn/"),
          ("xmu", "厦门大学数学科学学院", "https://math.xmu.edu.cn/"),
          ("scu", "四川大学数学学院", "https://math.scu.edu.cn/"),
          ("sustech", "南方科技大学数学系", "https://math.sustech.edu.cn/"),
          ("seu", "东南大学数学学院", "https://math.seu.edu.cn/"),
          ("tju", "天津大学数学学院", "https://math.tju.edu.cn/")],
    "D": [("xjtu", "西安交通大学数学与统计学院", "https://math.xjtu.edu.cn/"),
          ("hit", "哈尔滨工业大学数学学院", "https://math.hit.edu.cn/"),
          ("jlu", "吉林大学数学学院", "https://math.jlu.edu.cn/"),
          ("dlut", "大连理工大学数学科学学院", "https://math.dlut.edu.cn/"),
          ("nwpu", "西北工业大学数学与统计学院", "https://math.nwpu.edu.cn/"),
          ("lzu", "兰州大学数学与统计学院", "https://math.lzu.edu.cn/"),
          ("bicmr", "北京大学北京国际数学研究中心", "https://bicmr.pku.edu.cn/"),
          ("nankai2", "南开大学数学科学学院(备用)", "https://math.nankai.edu.cn/")],
}


def main():
    batch = sys.argv[1]
    only = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None
    sites = [s for s in BATCHES[batch] if not only or s[0] in only]
    with ThreadPoolExecutor(4) as ex:
        reports = list(ex.map(map_site, sites))
    (ROOT / "tools" / "probe").mkdir(exist_ok=True)
    (ROOT / "tools" / "probe" / f"map_{batch}.json").write_text(
        json.dumps(reports, ensure_ascii=False, indent=1), encoding="utf-8")
    for rep in reports:
        print(f"\n## {rep['id']} {rep['name']}  {rep['error'] or 'ok'}")
        for l in rep["lists"]:
            flag = "" if l["count"] >= 3 else "  <<"
            err = f" ERR {l['status']} {l['error'][:60]}" if l["error"] else ""
            print(f"  [{l['count']:>3}] {l['column'][:14]} {l['url'][:95]}{err}{flag}")
            for s in l["sample"][:2]:
                print(f"         {s['date']} {s['title'][:46]}")


if __name__ == "__main__":
    main()
