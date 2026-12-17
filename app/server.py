"""网站 + JSON API。由 run.py 启动（uvicorn），页面在 app/static/。"""
from __future__ import annotations

import logging
import socket
import threading
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT, load_settings
from .crawler import is_running, run_crawl
from .notify import enabled_channels, test_push
from .scheduler import Scheduler
from .store import Store

log = logging.getLogger("mathhub")
STATIC_DIR = ROOT / "app" / "static"


class StaticNoCache(StaticFiles):
    """静态资源每次都回源校验（ETag 没变就不重传）。

    否则浏览器会按"启发式缓存"在一段时间内沿用旧的 app.js，页面更新后手机上看到的还是旧版。
    """

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


def lan_ip() -> str:
    """本机在局域网里的地址（手机同一 Wi-Fi 下用它访问）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def create_app(store: Store | None = None, settings: dict | None = None,
               with_schedule: bool = True) -> tuple[FastAPI, Scheduler | None]:
    store = store or Store()
    settings = settings or load_settings()
    app = FastAPI(title="数学保研营通知聚合", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticNoCache(directory=STATIC_DIR), name="static")

    def spawn_crawl(reason: str) -> None:
        def _run():
            try:
                run = run_crawl(store=store, settings=settings)
                log.info("抓取完成(%s)：新增 %d，收录 %d，来源 %d/%d", reason, run["new_count"],
                         run["relevant"], run["ok_sources"], run["all_sources"])
            except Exception as e:
                log.error("抓取失败(%s): %s", reason, e)
        threading.Thread(target=_run, daemon=True, name=f"crawl-{reason}").start()

    def last_crawl():
        v = store.meta_get("last_crawl_at")
        try:
            return datetime.fromisoformat(v) if v else None
        except ValueError:
            return None

    scheduler = Scheduler(settings.get("crawl_times") or ["08:30"], spawn_crawl, last_crawl) if with_schedule else None
    app.state.scheduler = scheduler
    app.state.store = store
    app.state.settings = settings

    @app.get("/api/meta")
    def api_meta():
        return {"last_crawl_at": store.meta_get("last_crawl_at"), "running": is_running(),
                "next_crawl_at": scheduler.next_at().isoformat(timespec="minutes") if scheduler and scheduler.next_at() else None,
                "push_channels": enabled_channels(settings),
                "schools": len({s["school"] for s in store.schools()}),
                "notices": store.count(), "counts": store.counts()}

    @app.get("/api/notices")
    def api_notices(category: str | None = None, school: str | None = None, q: str | None = None,
                    days: int | None = Query(None, gt=0), limit: int = Query(300, le=1000), offset: int = 0):
        items = store.notices(category, school, q, days, limit, offset)
        return {"items": items, "total": store.count(category, school), "last_crawl_at": store.meta_get("last_crawl_at"),
                "running": is_running()}

    @app.get("/api/schools")
    def api_schools():
        return {"items": store.schools()}

    @app.get("/api/runs")
    def api_runs():
        return {"runs": store.runs(5), "running": is_running(), "last_crawl_at": store.meta_get("last_crawl_at"),
                "totals": store.counts_by_source(),
                "next_crawl_at": scheduler.next_at().isoformat(timespec="minutes") if scheduler and scheduler.next_at() else None,
                "push_channels": enabled_channels(settings)}

    @app.get("/api/filtered")
    def api_filtered(q: str | None = None, limit: int = Query(100, le=500)):
        return {"items": store.filtered(q, limit)}

    @app.post("/api/crawl")
    def api_crawl():
        if is_running():
            raise HTTPException(409, "已有一轮抓取正在运行")
        spawn_crawl("manual")
        return {"started": True}

    @app.post("/api/push/test")
    def api_push_test():
        if not enabled_channels(settings):
            raise HTTPException(400, "尚未配置推送渠道：请编辑 config/settings.json 的 push 部分")
        return {"results": test_push(settings)}

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/manifest.json")
    def manifest():
        return FileResponse(STATIC_DIR / "manifest.json", media_type="application/manifest+json")

    return app, scheduler
