"""存储：SQLite（WAL 模式）。抓取进程与网站进程可同时读写。"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urldefrag, urlsplit, urlunsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS notices (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    url        TEXT NOT NULL UNIQUE,
    title      TEXT NOT NULL,
    school     TEXT NOT NULL,
    short      TEXT,
    source_id  TEXT,
    column     TEXT,
    category   TEXT,
    stage      TEXT,
    pub_date   TEXT,
    deadline   TEXT,
    first_seen TEXT NOT NULL,
    imported   INTEGER NOT NULL DEFAULT 0,
    score      REAL,
    reason     TEXT,
    summary    TEXT
);
CREATE INDEX IF NOT EXISTS idx_notices_pub ON notices(pub_date);
CREATE TABLE IF NOT EXISTS seen (
    url        TEXT PRIMARY KEY,
    title      TEXT,
    source_id  TEXT,
    reason     TEXT,
    checked_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at  TEXT,
    finished_at TEXT,
    new_count   INTEGER,
    relevant    INTEGER,
    ok_sources  INTEGER,
    all_sources INTEGER,
    imported    INTEGER DEFAULT 0,
    detail      TEXT
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""

TRACKING_PARAMS = {"from", "isappinstalled", "utm_source", "utm_medium", "utm_campaign", "share_token"}


def norm_url(url: str) -> str:
    """去重键：去掉 #fragment、www. 前缀和跟踪参数。"""
    url = urldefrag(url.strip())[0]
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    netloc = host + (f":{p.port}" if p.port and p.port not in (80, 443) else "")
    query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                       if k.lower() not in TRACKING_PARAMS])
    return urlunsplit((p.scheme.lower(), netloc, p.path, query, ""))


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "notices.db"


class Store:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else DEFAULT_DB
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        with self.conn() as c:
            c.executescript(SCHEMA)

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = c
        return c

    # ---------- 去重 ----------
    def known_urls(self, urls: list[str]) -> set[str]:
        out: set[str] = set()
        c = self.conn()
        for i in range(0, len(urls), 500):
            chunk = urls[i:i + 500]
            q = f"SELECT url FROM notices WHERE url IN ({','.join('?' * len(chunk))}) " \
                f"UNION SELECT url FROM seen WHERE url IN ({','.join('?' * len(chunk))})"
            out.update(r[0] for r in c.execute(q, chunk + chunk))
        return out

    def is_initial(self) -> bool:
        c = self.conn()
        return c.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0

    # ---------- 写入 ----------
    def add_notice(self, n: dict) -> bool:
        with self.conn() as c:
            cur = c.execute(
                "INSERT OR IGNORE INTO notices(url,title,school,short,source_id,column,category,stage,pub_date,"
                "deadline,first_seen,imported,score,reason,summary) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (n["url"], n["title"], n["school"], n.get("short"), n.get("source_id"), n.get("column"),
                 n.get("category"), n.get("stage"), n.get("pub_date"), n.get("deadline"),
                 n.get("first_seen") or now_iso(), int(bool(n.get("imported"))), n.get("score"),
                 n.get("reason"), n.get("summary")))
            return cur.rowcount > 0

    def add_seen(self, url: str, title: str, source_id: str, reason: str) -> None:
        with self.conn() as c:
            c.execute("INSERT OR IGNORE INTO seen(url,title,source_id,reason,checked_at) VALUES(?,?,?,?,?)",
                      (url, title, source_id, reason, now_iso()))

    def clear_seen(self) -> int:
        """清空"已判定为不相关"的记录，让它们下次抓取时重新判定（调整了分类词表后用）。"""
        with self.conn() as c:
            return c.execute("DELETE FROM seen").rowcount

    def record_run(self, r: dict) -> int:
        with self.conn() as c:
            cur = c.execute(
                "INSERT INTO runs(started_at,finished_at,new_count,relevant,ok_sources,all_sources,imported,detail)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (r["started_at"], r["finished_at"], r.get("new_count", 0), r.get("relevant", 0),
                 r.get("ok_sources", 0), r.get("all_sources", 0), int(bool(r.get("imported"))),
                 json.dumps(r.get("detail", {}), ensure_ascii=False)))
            return cur.lastrowid

    def meta_get(self, k: str, default=None):
        row = self.conn().execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return row[0] if row else default

    def meta_set(self, k: str, v: str) -> None:
        with self.conn() as c:
            c.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))

    # ---------- 查询 ----------
    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        d = dict(r)
        try:
            seen = datetime.fromisoformat(d["first_seen"])
            d["fresh"] = not d["imported"] and datetime.now() - seen < timedelta(hours=72)
        except (ValueError, TypeError):
            d["fresh"] = False
        return d

    def notices(self, category: str | None = None, school: str | None = None, q: str | None = None,
                days: int | None = None, limit: int = 300, offset: int = 0) -> list[dict]:
        cond, args = ["1=1"], []
        if category:
            cond.append("category = ?")
            args.append(category)
        if school:
            cond.append("school = ?")
            args.append(school)
        if q:
            cond.append("(title LIKE ? OR summary LIKE ?)")
            args += [f"%{q}%", f"%{q}%"]
        if days:
            cond.append("(pub_date IS NULL OR pub_date >= ?)")
            args.append((datetime.now() - timedelta(days=days)).date().isoformat())
        sql = (f"SELECT * FROM notices WHERE {' AND '.join(cond)} "
               "ORDER BY COALESCE(pub_date, '') DESC, first_seen DESC LIMIT ? OFFSET ?")
        return [self._row(r) for r in self.conn().execute(sql, args + [limit, offset])]

    def count(self, category: str | None = None, school: str | None = None) -> int:
        cond, args = ["1=1"], []
        if category:
            cond.append("category = ?")
            args.append(category)
        if school:
            cond.append("school = ?")
            args.append(school)
        return self.conn().execute(f"SELECT COUNT(*) FROM notices WHERE {' AND '.join(cond)}", args).fetchone()[0]

    def counts(self) -> dict:
        """各分类的收录数；"" 键为总数。"""
        d = {r["category"]: r["n"] for r in self.conn().execute(
            "SELECT category, COUNT(*) AS n FROM notices GROUP BY category")}
        d[""] = sum(d.values())
        return d

    def counts_by_source(self) -> dict:
        """各来源累计收录数：{source_id: n}。"""
        return {r["source_id"]: r["n"] for r in self.conn().execute(
            "SELECT source_id, COUNT(*) AS n FROM notices GROUP BY source_id")}

    def schools(self) -> list[dict]:
        rows = self.conn().execute(
            "SELECT school, MAX(short) AS short, COUNT(*) AS n, MAX(pub_date) AS latest "
            "FROM notices GROUP BY school ORDER BY n DESC, latest DESC")
        return [dict(r) for r in rows]

    def filtered(self, q: str | None = None, limit: int = 200) -> list[dict]:
        sql = "SELECT * FROM seen"
        args: list = []
        if q:
            sql += " WHERE title LIKE ?"
            args.append(f"%{q}%")
        sql += " ORDER BY checked_at DESC LIMIT ?"
        return [dict(r) for r in self.conn().execute(sql, args + [limit])]

    def runs(self, limit: int = 5) -> list[dict]:
        out = []
        for r in self.conn().execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)):
            d = dict(r)
            try:
                d["detail"] = json.loads(d["detail"] or "{}")
            except ValueError:
                d["detail"] = {}
            out.append(d)
        return out

    def checkpoint(self) -> None:
        """把 WAL 合并进主库文件（提交到 git 前调用，避免只提交了半截数据）。"""
        try:
            self.conn().execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass


def clean_summary(text: str, title: str = "", limit: int = 160) -> str:
    """正文摘要：去掉开头的面包屑和重复的标题，取前 limit 字；剩余太短就返回空串。"""
    t = re.sub(r"\s+", " ", text or "").strip()
    # 面包屑："页面标题 当前位置： 首页 > 研究生教育 > 招生工作 > 正文"（前面可能还带着整段网页标题）
    m = re.match(r"^.{0,160}?当前(?:所在)?位置[^正]{0,200}?正文[:：]?\s*", t)
    if m:
        t = t[m.end():]
    # 文章页顶部的元信息行："发布人：张三 发表时间：2026-06-10 点击： 12 次"
    t = re.sub(r"^(?:发布人|作者|编辑|审核|审核人)[:：][^发编]{0,14}(?:发表时间|发布时间|发布日期)[:：]\s*"
               r"20\d{2}[-/.年]\d{1,2}[-/.月]\d{1,2}日?(?:\s*\d{0,2}:?\d{0,2})?\s*(?:点击[:：]?\s*\d*\s*次?)?\s*", "", t)
    core = re.sub(r"^\s*20\d{2}\s*年?\s*", "", title or "").strip()
    # 正文常把标题重复一两遍（标题栏 + 首段），逐次剥掉
    for _ in range(2):
        if len(core) < 8:
            break
        pos = t.find(core[:40])
        if not 0 <= pos <= 40:
            break
        t = t[pos + len(core):].lstrip(" -–—|·•:：,，。;；、")
    # 开头是一串没有标点的短词（"人才培养 本科生培养 硕士研究生培养 …"）：那是导航菜单，不是摘要
    head = t[:50]
    segs = head.split(" ")
    if sum(1 for x in segs if 1 <= len(x) <= 8) >= 5 and not re.search(r"[，。；：、！？,.;:!?]", head):
        return ""
    return t[:limit] if len(t) >= 20 else ""
