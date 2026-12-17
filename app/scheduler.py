"""定时调度：每天在设定时刻抓一轮；服务启动后若数据太旧也先抓一次。"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta

log = logging.getLogger("mathhub")


def parse_times(times: list[str]) -> list[tuple[int, int]]:
    out = []
    for t in times:
        try:
            h, m = t.strip().split(":")
            out.append((int(h), int(m)))
        except (ValueError, AttributeError):
            log.warning("忽略无效的抓取时刻 %r", t)
    return sorted(set(out))


def next_run_at(times: list[tuple[int, int]], now: datetime | None = None) -> datetime | None:
    """下一次抓取的本地时间。"""
    if not times:
        return None
    now = now or datetime.now()
    cands = [now.replace(hour=h, minute=m, second=0, microsecond=0) for h, m in times]
    cands = [c if c > now else c + timedelta(days=1) for c in cands]
    return min(cands)


class Scheduler(threading.Thread):
    def __init__(self, times: list[str], fn, get_last=None, *, startup_delay: float = 15,
                 stale_after_hours: float = 20):
        """fn(reason) 执行抓取；get_last() 返回上次抓取完成的 datetime 或 None。"""
        super().__init__(daemon=True, name="mathhub-scheduler")
        self.times = parse_times(times)
        self.fn = fn
        self.get_last = get_last or (lambda: None)
        self.startup_delay = startup_delay
        self.stale_after = timedelta(hours=stale_after_hours)
        self.stop_event = threading.Event()

    def next_at(self) -> datetime | None:
        return next_run_at(self.times)

    def _safe(self, reason: str) -> None:
        try:
            self.fn(reason)
        except Exception as e:  # 调度线程里绝不能抛出
            log.error("定时抓取失败(%s): %s", reason, e)

    def run(self) -> None:
        if self.stop_event.wait(self.startup_delay):
            return
        if not self.times:
            return
        last = self.get_last()
        if last is None or datetime.now() - last > self.stale_after:
            log.info("数据较旧或为空，启动后先抓一轮")
            self._safe("startup")
        while not self.stop_event.is_set():
            nxt = self.next_at()
            if nxt is None:
                return
            if self.stop_event.wait(max(1.0, (nxt - datetime.now()).total_seconds())):
                return
            self._safe("scheduled")
            self.stop_event.wait(90)   # 防止同一时刻被重复触发

    def stop(self) -> None:
        self.stop_event.set()
