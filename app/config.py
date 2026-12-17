"""配置：config/sources.json（抓哪些站）与 config/settings.json（推送/定时等，含密钥，不入库）。"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"

DEFAULT_SETTINGS = {
    "crawl_times": ["08:30", "18:00"],   # 每天抓取时刻（本地时间）
    "max_age_days": 90,                  # 非首次运行时，新发现但发布已超过这么多天的通知视为旧闻，不收录
    "server": {"host": "0.0.0.0", "port": 8000},
    "push": {
        "serverchan": {"enabled": False, "sendkey": ""},
        "bark": {"enabled": False, "url": "https://api.day.app/"},
        "ntfy": {"enabled": False, "server": "https://ntfy.sh", "topic": ""},
        "webhook": {"enabled": False, "type": "wecom", "url": ""},
        "email": {"enabled": False, "smtp_host": "smtp.qq.com", "smtp_port": 465,
                  "user": "", "password": "", "to": []},
    },
}

# 环境变量可作为配置文件的简易替代
ENV_OVERRIDES = {
    "SERVERCHAN_SENDKEY": ("push", "serverchan", "sendkey"),
    "BARK_URL": ("push", "bark", "url"),
    "NTFY_TOPIC": ("push", "ntfy", "topic"),
    "WEBHOOK_URL": ("push", "webhook", "url"),
    "WEBHOOK_TYPE": ("push", "webhook", "type"),
}


def _deep_merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_settings(path: str | Path | None = None) -> dict:
    p = Path(path) if path else CONFIG_DIR / "settings.json"
    data = {}
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
    s = _deep_merge(DEFAULT_SETTINGS, data)
    for env, keys in ENV_OVERRIDES.items():
        if os.environ.get(env):
            node = s
            for k in keys[:-1]:
                node = node[k]
            node[keys[-1]] = os.environ[env]
            # 只给了密钥就视为启用该渠道
            s["push"][keys[1]]["enabled"] = True
    return s


def load_sources(path: str | Path | None = None) -> list[dict]:
    p = Path(path) if path else CONFIG_DIR / "sources.json"
    if not p.exists():
        raise FileNotFoundError(f"找不到源配置：{p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    return data.get("sources", data) if isinstance(data, dict) else data
