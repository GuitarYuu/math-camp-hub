"""导出静态站点到 dist/：python build_static.py

配合 GitHub Actions / 任何静态托管使用：页面读 dist/data.json，筛选在前端完成。
"""
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from app.config import load_sources  # noqa: E402
from app.store import Store  # noqa: E402


def column_name(lst) -> str:
    return (lst.get("column") or lst["url"]) if isinstance(lst, dict) else str(lst)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    static = ROOT / "app" / "static"
    dist = ROOT / "dist"
    if dist.exists():
        shutil.rmtree(dist)
    (dist / "static").mkdir(parents=True)
    shutil.copy(static / "index.html", dist / "index.html")
    for f in static.iterdir():
        if f.name != "index.html":
            shutil.copy(f, dist / "static" / f.name)
    (dist / ".nojekyll").write_text("", encoding="utf-8")

    store = Store()
    data = {
        "items": store.notices(limit=1000),
        "last_crawl_at": store.meta_get("last_crawl_at"),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "meta": {
            "counts": store.counts(),
            "sources": [{"name": s["name"], "short": s.get("short"), "homepage": s.get("homepage"),
                         "lists": [column_name(lst) for lst in s.get("lists", [])]}
                        for s in load_sources() if s.get("enabled", True)],
        },
    }
    (dist / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"静态站点已导出到 {dist}（{len(data['items'])} 条通知，{len(data['meta']['sources'])} 个来源）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
