"""启动网站（含每日定时抓取）：python run.py [--port 8000] [--host 0.0.0.0] [--no-schedule]"""
import argparse
import logging
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.scheduler import next_run_at, parse_times  # noqa: E402
from app.server import create_app, lan_ip  # noqa: E402


def host_addresses(host: str, port: int) -> list[str]:
    ips = {"127.0.0.1"}
    if host in ("0.0.0.0", "::"):
        ips.add(lan_ip())
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ips.add(info[4][0])
        except OSError:
            pass
    return [f"http://{ip}:{port}/" for ip in sorted(ips)]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="数学保研营通知聚合网站")
    ap.add_argument("--host", help="监听地址，默认取 settings.json 的 server.host")
    ap.add_argument("--port", type=int, help="端口，默认取 settings.json 的 server.port")
    ap.add_argument("--no-schedule", action="store_true", help="不在网站进程里定时抓取（已用系统计划任务时用）")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    settings = load_settings()
    host = args.host or settings["server"]["host"]
    port = args.port or settings["server"]["port"]

    app, scheduler = create_app(settings=settings, with_schedule=not args.no_schedule)
    if scheduler:
        scheduler.start()
    print(f"数学保研营 · 通知聚合已启动")
    for u in host_addresses(host, port):
        print(f"  本机/手机（同一 Wi-Fi）打开：{u}")
    if scheduler:
        times = parse_times(settings.get("crawl_times") or [])
        if times:
            nxt = next_run_at(times)
            print(f"  每天自动抓取：{'、'.join(f'{h:02d}:{m:02d}' for h, m in times)}；下次 {nxt:%m-%d %H:%M}")
        else:
            print("  每天自动抓取：未设置时刻")
    else:
        print("  定时抓取：已关闭（由系统计划任务负责）")
    print("  按 Ctrl+C 停止\n")
    uvicorn.run(app, host=host, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
