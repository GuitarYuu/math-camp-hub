"""推送：把新增通知发到手机。渠道在 config/settings.json 的 push 里配置，启用哪个用哪个。

  serverchan  Server酱·Turbo（微信里收）  https://sct.ftqq.com 领 SendKey
  bark        Bark（iOS）                 https://apps.apple.com/app/bark/id1403753865
  ntfy        ntfy（Android/iOS，免注册）  https://ntfy.sh 订阅一个 topic
  webhook     企业微信/钉钉/飞书/Slack 群机器人 或 自定义
  email       SMTP 邮件（QQ/163 等邮箱的授权码）
"""
from __future__ import annotations

import smtplib
from email.message import EmailMessage

import requests

TITLE_PREFIX = "【数学保研营】"


def format_message(items: list[dict], title: str | None = None, site_url: str = "") -> tuple[str, str]:
    """返回 (标题, 正文)。items 为新增通知。"""
    head = title or f"{TITLE_PREFIX}新增 {len(items)} 条招生相关通知"
    lines = []
    for i, n in enumerate(items[:12], 1):
        name = n.get("short") or n.get("school")
        tag = f"[{name}] " if name else ""
        lines.append(f"{i}. {tag}{n['title']}")
        if n.get("deadline"):
            lines.append(f"   截止：{n['deadline']}")
        lines.append(f"   {n['url']}")
    if len(items) > 12:
        lines.append(f"…另有 {len(items) - 12} 条，请打开网站查看")
    lines.append(f"\n网站：{site_url}" if site_url else "\n网站：可查看全部通知、按学校/类别筛选")
    return head[:32], "\n".join(lines)


def _serverchan(cfg: dict, title: str, body: str, link: str) -> None:
    r = requests.post(f"https://sctapi.ftqq.com/{cfg['sendkey'].strip()}.send",
                      data={"title": title, "desp": body.replace("\n", "  \n")}, timeout=15)
    data = r.json() if r.text.startswith("{") else {}
    if data.get("code") != 0:
        raise RuntimeError(f"Server酱返回：{data or r.text[:100]}")


def _bark(cfg: dict, title: str, body: str, link: str) -> None:
    r = requests.post(cfg["url"].rstrip("/"), json={"title": title, "body": body, "url": link}, timeout=15)
    if r.status_code >= 300:
        raise RuntimeError(f"Bark HTTP {r.status_code}: {r.text[:100]}")


def _ntfy(cfg: dict, title: str, body: str, link: str) -> None:
    r = requests.post(f"{cfg.get('server', 'https://ntfy.sh').rstrip('/')}/{cfg['topic'].strip()}",
                      headers={"Title": title, "Click": link, "Tags": "pushpin"},
                      data=body.encode("utf-8"), timeout=15)
    if r.status_code >= 300:
        raise RuntimeError(f"ntfy HTTP {r.status_code}: {r.text[:100]}")


def _webhook(cfg: dict, title: str, body: str, link: str) -> None:
    text = f"{title}\n\n{body}"
    kind = (cfg.get("type") or "generic").lower()
    payload = {
        "wecom": {"msgtype": "text", "text": {"content": text}},
        "dingtalk": {"msgtype": "text", "text": {"content": text}},
        "feishu": {"msg_type": "text", "content": {"text": text}},
        "slack": {"text": text},
    }.get(kind, {"title": title, "body": body, "url": link})
    r = requests.post(cfg["url"], json=payload, timeout=15)
    if r.status_code >= 300:
        raise RuntimeError(f"webhook HTTP {r.status_code}: {r.text[:100]}")


def _email(cfg: dict, title: str, body: str, link: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = title
    msg["From"] = cfg["user"]
    msg["To"] = ", ".join(cfg["to"])
    msg.set_content(body)
    port = int(cfg.get("smtp_port", 465))
    if port == 465:
        with smtplib.SMTP_SSL(cfg["smtp_host"], port, timeout=20) as s:
            s.login(cfg["user"], cfg["password"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(cfg["smtp_host"], port, timeout=20) as s:
            s.starttls()
            s.login(cfg["user"], cfg["password"])
            s.send_message(msg)


_CHANNELS = {"serverchan": _serverchan, "bark": _bark, "ntfy": _ntfy, "webhook": _webhook, "email": _email}


def enabled_channels(settings: dict) -> list[str]:
    return [k for k, c in settings.get("push", {}).items() if c.get("enabled")]


def send_all(settings: dict, items: list[dict], title: str | None = None) -> list[dict]:
    """向所有已启用渠道发送；返回每个渠道的结果，单个渠道失败不影响其他渠道。"""
    if not items and not title:
        return []
    head, body = format_message(items, title, settings.get("site_url", ""))
    link = items[0]["url"] if items else ""
    results = []
    for name, cfg in settings.get("push", {}).items():
        if not cfg.get("enabled") or name not in _CHANNELS:
            continue
        try:
            _CHANNELS[name](cfg, head, body, link)
            results.append({"channel": name, "ok": True})
        except Exception as e:  # 渠道配置错/网络问题都不该影响抓取主流程
            results.append({"channel": name, "ok": False, "error": f"{type(e).__name__}: {e}"[:200]})
    return results


def test_push(settings: dict) -> list[dict]:
    """发送一条测试通知。"""
    dummy = [{"title": "测试：这是一条模拟的夏令营通知", "short": "示例", "url": "https://example.com"}]
    return send_all(settings, dummy, title=f"{TITLE_PREFIX}推送测试")
