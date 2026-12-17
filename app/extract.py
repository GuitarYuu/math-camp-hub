"""HTML 解析：通用列表页提取（自动识别"带日期的链接行"）与文章页信息提取。"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from urllib.parse import urljoin, urldefrag

from bs4 import BeautifulSoup

FULL_DATE = re.compile(r"(20\d{2})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?")
SHORT_DATE = re.compile(r"(?<![\d.])(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?(?![\d.])")
NON_ARTICLE = re.compile(r"(^|/)(index|list|default|main|home)\d*\.(html?|shtml|jsp|asp|aspx|php)(\?|$)", re.I)
CONTENT_HINT = re.compile(r"(content|article|news|detail|body|main|text|zoom|wz|xxnr|show)", re.I)


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


def _mk_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _parse_full(text: str) -> date | None:
    for m in FULL_DATE.finditer(text):
        y, mo, dy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if _mk_date(y, mo, dy):
            return _mk_date(y, mo, dy)
    return None


def _parse_short(extra: str) -> date | None:
    """列表里只显示 "12-17" 的短日期：默认当年，若晚于今天超过 2 天则视为去年。"""
    m = SHORT_DATE.search(extra)
    if not m:
        return None
    today = date.today()
    d = _mk_date(today.year, int(m.group(1)), int(m.group(2)))
    if d and (d - today).days > 2:
        d = _mk_date(today.year - 1, int(m.group(1)), int(m.group(2)))
    return d


# 拆开的日期："02 2026-07 标题"（日 在前、年-月 在后），浙大/天大等站这么排
DAYFIRST = re.compile(r"(?<![\d.])(\d{1,2})\s+(20\d{2})\s*[-/.年]\s*(\d{1,2})(?![\d.])")


def _parse_dayfirst(text: str) -> date | None:
    m = DAYFIRST.search(text)
    return _mk_date(int(m.group(2)), int(m.group(3)), int(m.group(1))) if m else None


def first_date(text: str) -> date | None:
    return _parse_full(text) or _parse_dayfirst(text)


def clean_title(text: str, title_attr: str | None = None) -> str:
    """去掉标题里的日期和首尾装饰符；被截断(…)或混入摘要文字时优先用 title 属性里的全文。"""
    if title_attr and (re.search(r"(\.{3}|…{1,2}|>>+)\s*$", text) or len(text) > len(title_attr) + 12):
        return _norm(title_attr)
    t = FULL_DATE.sub(" ", text)
    # 日期被拆成 "17 2026.09" 这类碎片时也去掉
    t = DAYFIRST.sub(" ", t)
    t = re.sub(r"^20\d{2}\s*[./-]\s*\d{1,2}\s*[./-]?\s*\d{0,2}(?=\D)", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—|·•»>,，。;；::\u3000")
    return t


def is_article_link(href: str) -> bool:
    h = href.strip()
    if not h or h.startswith(("#", "javascript:", "mailto:", "tel:", "ftp:")):
        return False
    return not NON_ARTICLE.search(h.split("?")[0])


def extract_list(html: str, base_url: str, selector: str | None = None,
                 min_title_len: int = 6) -> list[dict]:
    """从列表页提取 [{title,url,date,row_text}]。

    无 selector 时走通用算法：找出所有"文字够长的链接"，向上找最近的、
    自身文本含日期且只包含这一个候选链接的祖先作为"行"，再按行的父容器分组，
    保留行数 >= 2 的组（即真正的列表）。
    """
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    scope = soup.select_one(selector) if selector else None
    if selector and scope is None:
        return []
    roots = [scope] if scope is not None else [soup]

    items: list[dict] = []
    for root in roots:
        cands = [a for a in root.find_all("a", href=True)
                 if is_article_link(a["href"]) and len(_norm(a.get_text(" ", strip=True))) >= min_title_len]
        cand_set = set(map(id, cands))
        rows = []
        for a in cands:
            a_text = _norm(a.get_text(" ", strip=True))
            d = first_date(a_text)
            # 行 = 往上找第一个"除本链接外还带日期文本"的祖先；碰到含多个不同链接的容器就停
            node = a
            for _ in range(6):
                node = node.parent
                if node is None or getattr(node, "name", None) in ("body", "html", "[document]", None):
                    break
                # 同一行里标题和摘要各有一个 <a> 指向同一地址，算同一个条目
                links = {urljoin(base_url, x["href"]) for x in node.find_all("a", href=True) if id(x) in cand_set}
                if d:
                    rows.append((a.parent or a, a, a_text, d))
                    break
                extra = _norm(node.get_text(" ", strip=True).replace(a_text, " "))
                d = first_date(extra)
                if d and len(links) == 1:
                    rows.append((node, a, a_text, d))
                    break
                if len(links) > 1:
                    break
                d = _parse_short(extra) if len(extra) <= 12 else None
                if d:
                    rows.append((node, a, a_text, d))
                    break

        groups: dict[tuple, list] = defaultdict(list)
        for row, a, text, d in rows:
            par = row.parent
            sig = (par.name, " ".join(par.get("class") or []), par.get("id") or "")
            groups[sig].append((row, a, text, d))
        keep = [g for g in groups.values() if len(g) >= 2] or list(groups.values())
        seen = set()
        for g in keep:
            for row, a, text, d in g:
                url = urldefrag(urljoin(base_url, a["href"].strip()))[0]
                if url in seen:
                    continue
                seen.add(url)
                title = clean_title(text, a.get("title"))
                if len(title) < min_title_len:
                    continue
                items.append({"title": title, "url": url, "date": d.isoformat(), "row_text": _norm(row.get_text(" ", strip=True))[:200]})
    items.sort(key=lambda x: x["date"], reverse=True)
    return items


# ---------- Markdown 汇总表（awesome-summer-camp 等仓库） ----------

MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def extract_markdown_table(text: str) -> list[dict]:
    """解析 "| 截止时间 | 学校 | [标题](链接) |" 形式的表格。

    返回条目带 deadline（第一列，去掉 ~~删除线~~）和 school，没有发布日期(date=None)。
    """
    items: list[dict] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        link = next(((i, m) for i, c in enumerate(cells) if (m := MD_LINK.search(c))), None)
        if not link:
            continue
        idx, m = link
        title, url = _norm(m.group(1)), m.group(2)
        if url in seen or not title or "标题" in title:
            continue
        seen.add(url)
        dl = next((d for d in (_parse_full(c.replace("~~", "")) for c in cells) if d), None)
        prev = cells[idx - 1] if idx >= 1 else ""
        school = prev if prev and prev != "暂无" and not FULL_DATE.search(prev) else ""
        items.append({"title": title, "url": url, "date": None,
                      "deadline": dl.isoformat() if dl else None, "school": school})
    return items


# ---------- 页面内嵌 JSON 列表（JS 渲染站点把数据直接写在 HTML 里） ----------

DATE_KEYS = ("daytime", "publishdate", "publish_date", "pubdate", "releasetime", "date", "publishTime", "createTime")


def _obj_date(obj: dict) -> str | None:
    for k in DATE_KEYS:
        v = obj.get(k)
        if v in (None, ""):
            continue
        s = str(v)
        if re.fullmatch(r"\d{12,13}", s):  # 毫秒/秒时间戳
            return datetime.fromtimestamp(int(s) / (1000 if len(s) == 13 else 1)).date().isoformat()
        d = _parse_full(s)
        if d:
            return d.isoformat()
    return None


def extract_embedded_json(text: str, var: str = "dataList") -> list[dict]:
    """提取 `var <var>=[...]` 里的数组。元素若是 {"infolist":[...]} 这样的分页结构会自动展开。

    每条取 title / url / 日期（daytime 等常见字段名）。
    """
    m = re.search(r"\bvar\s+" + re.escape(var) + r"\s*=\s*(\[)", text)
    if not m:
        return []
    start = m.end() - 1
    depth, end = 0, -1
    for i in range(start, len(text)):
        c = text[i]
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end < 0:
        return []
    try:
        data = json.loads(text[start:end])
    except ValueError:
        return []
    rows: list = []
    for el in data if isinstance(data, list) else [data]:
        if isinstance(el, dict):
            nested = [v for v in el.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
            rows.extend(nested[0] if nested else [el])
    items, seen = [], set()
    for r in rows:
        if not isinstance(r, dict) or not r.get("title") or not r.get("url"):
            continue
        url = r["url"] if str(r["url"]).startswith("http") else r["url"]
        if url in seen:
            continue
        seen.add(url)
        d = _obj_date(r)
        summary = _norm(re.sub(r"<[^>]+>", "", str(r.get("summary") or "")))
        items.append({"title": _norm(str(r["title"])), "url": url, "date": d, "summary": summary})
    return items


# ---------- 文章页 ----------

META_DATE_KEYS = ("pubdate", "publishdate", "publish_date", "article:published_time",
                  "date", "creation_date", "dc.date")


def parse_article(html: str, url: str) -> dict:
    """提取文章页的发布日期、正文文本、报名截止日期。"""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    pub: date | None = None
    for m in soup.find_all("meta"):
        key = (m.get("property") or m.get("name") or m.get("itemprop") or "").lower()
        if key in META_DATE_KEYS and m.get("content"):
            pub = _parse_full(m["content"])
            if pub:
                break
    text = _norm(soup.get_text(" ", strip=True))
    if pub is None:
        m = re.search(r"(?:发布时间|发布日期|发表时间|发布于|时间|日期)\s*[:：]?\s*(20\d{2}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2})", text)
        pub = _parse_full(m.group(1)) if m else None

    body = _main_text(soup)
    # 开头就是导航（"更多""登录""当前位置"…）：抓到的是整页文本而不是正文
    starts_with_nav = re.search(r"^.{0,30}?(更多|登录|网站地图|当前位置|首页\s*[>»])", body)
    # 没有一句完整的话（带。！？；）：要么很短（只有标题行）、要么带着页脚标志 —— 同样不算正文
    no_sentence = not re.search(r"[。！？；]", body) and (len(body) < 300 or re.search(r"登录|Copyright|版权所有|地址[:：]", body))
    if body and (starts_with_nav or no_sentence):
        body = ""
    if pub is None and body:
        pub = _parse_full(body[:400])
    deadline = _find_deadline(body or text, pub)
    return {"pub_date": pub.isoformat() if pub else None,
            "text": body[:6000],
            "deadline": deadline.isoformat() if deadline else None}


STRIP_TAGS = ["script", "style", "noscript", "nav", "header", "footer", "iframe", "form"]
STRIP_HINT = re.compile(r"(nav|menu|header|footer|crumb|breadcrumb|sidebar|side_?bar|copyright|"
                        r"logo|banner|toolbar|share|comment|friendlink)", re.I)


def _main_text(soup: BeautifulSoup) -> str:
    """正文：先去掉导航/页脚等噪声块，再取 class/id 像"正文"的最长块；都不像就取整页文本。"""
    for tag in soup(STRIP_TAGS):
        tag.decompose()
    for el in soup.find_all(True):
        if getattr(el, "decomposed", False) or el.name in ("body", "html"):
            continue
        cls = " ".join(el.get("class") or []) + " " + (el.get("id") or "")
        if cls.strip() and STRIP_HINT.search(cls):
            el.decompose()
    best, best_len = "", 0
    for el in soup.find_all(["div", "td", "article", "section"]):
        cls = " ".join(el.get("class") or []) + " " + (el.get("id") or "")
        if not CONTENT_HINT.search(cls):
            continue
        t = _norm(el.get_text(" ", strip=True))
        if len(t) > 300:
            t = re.split(r"(上一篇|版权所有|Copyright)", t)[0]
        if len(t) > best_len:
            best, best_len = t, len(t)
    if best_len >= 80:
        return best
    return _norm(soup.get_text(" ", strip=True))


def _slot(g: tuple, i: int) -> tuple:
    """每 6 个捕获组是一个日期槽：中文写法占前 3 组，数字写法占后 3 组。"""
    return (g[i], g[i + 1], g[i + 2]) if g[i + 1] is not None else (g[i + 3], g[i + 4], g[i + 5])


def _find_deadline(text: str, pub: date | None) -> date | None:
    """从正文找报名截止日期，支持 "6月15日"/"2027-06-15" 两种写法；缺年份时按发布日期推。"""
    # 外层必须包 (?:...)：否则 "A|B" 的 "或" 会作用到整条模式上
    d = (r"(?:(?:(20\d{2})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*日"
         r"|(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2}))")
    patterns = [
        rf"(?:报名|申请|投递|申报)(?:截止|结束)(?:时间|日期)?\s*[:：为至]?\s*{d}",
        rf"(?:截止日期|截止时间|截止)\s*[:：为]?\s*{d}",
        rf"{d}\s*(?:\d{{1,2}}\s*[:：]\s*\d{{2}})?\s*(?:前)?\s*(?:截止|结束|前报名|前提交|前完成)",
        rf"(?:报名|申请)(?:时间|日期)\s*[:：]?\s*{d}?\s*(?:起|—|-|~|至|到)\s*(?:至)?\s*{d}",
    ]
    for i, pat in enumerate(patterns):
        m = re.search(pat, text[:3000])
        if not m:
            continue
        # 带 "至/到" 的区间取后一个日期
        y, mo, dy = _slot(m.groups(), 6 if i == 3 else 0)
        if y:
            return _mk_date(int(y), int(mo), int(dy))
        if not pub:
            return None
        cand = _mk_date(pub.year, int(mo), int(dy))
        return cand.replace(year=pub.year + 1) if cand and cand < pub else cand
    return None
