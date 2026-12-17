"""抓取流水线：列表页 → 去重 → 相关性判断（必要时抓正文）→ 入库 → 推送。"""
from __future__ import annotations

import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import date

from .classifier import has_admission_keyword, rule_classify, resolve_gray
from .config import load_settings, load_sources
from .extract import extract_embedded_json, extract_list, extract_markdown_table, parse_article
from .fetch import Fetcher
from .notify import send_all
from .store import Store, clean_summary, norm_url, now_iso

log = logging.getLogger("mathhub")

MAX_NEW_PER_SOURCE = 60       # 单源单次最多处理的新条目数，防止栏目改版时突发
IMPORT_ARTICLE_DAYS = 150     # 导入历史数据时，发布超过这么多天的旧通知不再抓正文（省时省流量）
WORKERS = 6

_crawl_lock = threading.Lock()

_UNIV = re.compile(r"^([\u4e00-\u9fa5]{2,14}?(?:大学|学院|研究院|研究所))")
# 末尾的 "系(?![汉字])"：避免把"数学与系统科学研究院"截成"数学与系"
_DEPT = re.compile(r"^(?:数学|数理|数统|统计|概率|计算|数据|金融)[\u4e00-\u9fa5]{0,8}?"
                   r"(?:研究院|研究所|学院|学系|学部|中心|基地|实验班|系(?![\u4e00-\u9fa5]))")


@dataclass
class SourceResult:
    id: str = ""
    name: str = ""
    ok: bool = False
    lists_ok: int = 0
    lists_fail: int = 0
    items: int = 0
    new: int = 0
    relevant: int = 0
    error: str = ""
    seconds: float = 0.0


def derive_school(title: str, aliases: dict) -> tuple[str, str]:
    """从"2026年XX大学数学学院…"这类聚合站标题里取学校名，返回 (school, short)。

    aliases 是各校官网源的名字表 {学院名: (学院名, 简称)}，能对上就沿用官方源的叫法和简称。
    """
    t = re.sub(r"^\s*20\d{2}\s*年?\s*", "", title)
    m = _UNIV.match(t)
    if not m:
        return "", ""
    univ = m.group(1)
    d = _DEPT.match(t[m.end():])
    school = univ + d.group(0) if d else univ
    if school in aliases:
        return aliases[school]
    for name, hit in aliases.items():
        if name.startswith(univ):
            return school, hit[1]
    return school, re.sub(r"(大学|学院|研究院|研究所)$", "", univ)[:4]


def crawl_source(src: dict, store: Store, *, initial: bool, max_age_days: int,
                 aliases: dict) -> tuple[SourceResult, list[dict]]:
    """抓一个源。返回 (结果统计, 新收录的通知列表)。"""
    res = SourceResult(id=src["id"], name=src["name"])
    t0 = time.time()
    fetcher = Fetcher()
    items: list[dict] = []
    seen: set[str] = set()
    title_rx = re.compile(src["title_must_match"]) if src.get("title_must_match") else None
    for lst in src.get("lists", []):
        url = lst["url"] if isinstance(lst, dict) else lst
        r = fetcher.get(url, src.get("encoding"))
        if not r.ok:
            # optional 的列表（如明年才会建的汇总仓库）抓不到不算失败
            if not (isinstance(lst, dict) and lst.get("optional")):
                res.lists_fail += 1
                res.error = res.error or f"{url} → HTTP {r.status or '-'} {r.error}"[:200]
            continue
        res.lists_ok += 1
        try:
            if isinstance(lst, dict) and lst.get("type") == "markdown":
                found = extract_markdown_table(r.text)
            elif isinstance(lst, dict) and lst.get("type") == "embedded_json":
                found = extract_embedded_json(r.text, lst.get("var") or "dataList")
            else:
                selector = (lst.get("selector") if isinstance(lst, dict) else None) or src.get("list_selector")
                found = extract_list(r.text, r.final_url or url, selector)
        except Exception as e:
            res.error = res.error or f"{url} → 解析失败 {type(e).__name__}: {e}"[:200]
            continue
        for it in found:
            if src.get("link_must_match") and not re.search(src["link_must_match"], it["url"]):
                continue
            if src.get("link_must_not_match") and re.search(src["link_must_not_match"], it["url"]):
                continue
            if title_rx and not title_rx.search(it["title"]):
                continue
            it["column"] = (lst.get("column") if isinstance(lst, dict) else "") or ""
            it["norm"] = norm_url(it["url"])
            if it["norm"] in seen:
                continue
            seen.add(it["norm"])
            items.append(it)
    res.items = len(items)
    res.ok = res.lists_ok > 0
    if not items:
        res.seconds = round(time.time() - t0, 1)
        return res, []

    known = store.known_urls([it["norm"] for it in items])
    fresh = [it for it in items if it["norm"] not in known]
    res.new = len(fresh)
    today = date.today()
    new_notices: list[dict] = []
    # 日常运行限制单源单次处理量（防止栏目改版时突发）；导入历史数据时放宽，争取一轮导完
    cap = MAX_NEW_PER_SOURCE if not initial else 400
    for it in fresh[:cap]:
        v = rule_classify(it["title"])
        pub, art = it["date"], None
        need_article = v.gray or v.relevant
        if v.relevant and initial and pub and (today - date.fromisoformat(pub)).days > IMPORT_ARTICLE_DAYS:
            need_article = False
        if need_article:
            page = fetcher.get(it["url"], src.get("encoding"))
            if page.ok:
                try:
                    art = parse_article(page.text, it["url"])
                except Exception as e:  # 个别页面结构怪异不影响整源
                    log.warning("正文解析失败 %s: %s", it["url"], e)
                pub = pub or (art or {}).get("pub_date")
            if v.gray and art:
                v = resolve_gray(v, it["title"], art["text"])
            elif v.gray:  # 正文没抓到：只看标题，命中过招生类词的倾向收录
                v.relevant = v.score >= 2 and has_admission_keyword(it["title"])
                v.gray, v.reason = False, "标题倾向招生（正文未抓到）" if v.relevant else "标题无招生词，正文未抓到"

        if not v.relevant:
            store.add_seen(it["norm"], it["title"], src["id"], v.reason)
            continue
        age = None
        if pub:
            try:
                age = (today - date.fromisoformat(pub)).days
            except ValueError:
                pub = None
        if not initial and max_age_days and age is not None and age > max_age_days:
            store.add_seen(it["norm"], it["title"], src["id"], f"发布已 {age} 天，不算新增")
            continue
        if src.get("school_from_title"):
            school, short = derive_school(it["title"], aliases)
        else:
            school, short = it.get("school") or src["name"], src.get("short")
        n = {"url": it["norm"], "title": it["title"], "school": school or src["name"], "short": short,
             "source_id": src["id"], "column": it.get("column"), "category": v.category, "stage": v.stage,
             "pub_date": pub, "imported": initial,
             # 列表里给的截止日期（汇总表整理过的）比从正文猜的可靠，优先用
             "deadline": it.get("deadline") or (art["deadline"] if art else None),
             "score": v.score, "reason": v.reason,
             # 摘要优先用正文；正文抓不到时用列表里自带的（南大等内嵌 JSON 列表带 summary 字段）
             "summary": clean_summary(art["text"], it["title"]) if art and art["text"] else clean_summary(it.get("summary", ""))}
        if store.add_notice(n):
            new_notices.append(n)
    res.relevant = len(new_notices)
    res.seconds = round(time.time() - t0, 1)
    return res, new_notices


def is_running() -> bool:
    return _crawl_lock.locked()


def run_crawl(*, store: Store | None = None, sources: list[dict] | None = None, settings: dict | None = None,
              push: bool = True, only: list[str] | None = None, workers: int = WORKERS) -> dict:
    """跑一轮全量抓取。同一进程内同时只允许一轮。"""
    if not _crawl_lock.acquire(blocking=False):
        raise RuntimeError("已有一轮抓取正在运行")
    try:
        store = store or Store()
        settings = settings or load_settings()
        sources = sources if sources is not None else load_sources()
        srcs = [s for s in sources if s.get("enabled", True) and (not only or s["id"] in only)]
        # 首轮运行、或某个源第一次被抓到，都算"导入历史数据"：全部收录但不推送
        initial = not store.meta_get("import_done")
        first_time = {s["id"] for s in srcs if not store.meta_get(f"imported:{s['id']}")}
        aliases = {s["name"]: (s["name"], s.get("short") or s["name"]) for s in sources
                   if not s.get("school_from_title")}
        started, t0 = now_iso(), time.time()
        results: list[SourceResult] = []
        new_notices: list[dict] = []
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(crawl_source, s, store, initial=initial or s["id"] in first_time,
                              max_age_days=int(settings.get("max_age_days", 90)), aliases=aliases): s for s in srcs}
            for f in as_completed(futs):
                s = futs[f]
                try:
                    res, news = f.result()
                except Exception as e:  # 单源异常不能拖垮整轮
                    res, news = SourceResult(id=s["id"], name=s["name"], error=f"{type(e).__name__}: {e}"[:200]), []
                results.append(res)
                new_notices.extend(news)
                log.info("[抓取] %s ok=%s items=%d new=%d relevant=%d %s", res.name, res.ok, res.items,
                         res.new, res.relevant, res.error)
        order = {s["id"]: i for i, s in enumerate(srcs)}
        results.sort(key=lambda r: order.get(r.id, 999))
        run = {"started_at": started, "finished_at": now_iso(),
               "seconds": round(time.time() - t0, 1),
               "new_count": sum(r.new for r in results), "relevant": len(new_notices),
               "ok_sources": sum(r.ok for r in results), "all_sources": len(srcs), "imported": initial,
               "detail": {r.id: asdict(r) for r in results}}
        store.record_run(run)
        for r in results:
            # 条目太多、这一轮没处理完的源先不算"导入完成"，下一轮继续按导入处理（不推送）
            if r.ok and r.new <= MAX_NEW_PER_SOURCE:
                store.meta_set(f"imported:{r.id}", started)
        if run["ok_sources"]:
            store.meta_set("import_done", started)
        store.meta_set("last_crawl_at", run["finished_at"])
        to_push = [n for n in new_notices if not n["imported"]]
        if push and to_push:
            to_push.sort(key=lambda n: n.get("pub_date") or "", reverse=True)
            run["push"] = send_all(settings, to_push)
        else:
            run["push"] = []
        return run
    finally:
        _crawl_lock.release()
