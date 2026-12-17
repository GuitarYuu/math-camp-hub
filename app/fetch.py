"""HTTP 抓取：统一 UA、超时重试、编码识别。"""
from __future__ import annotations

import re
import time
import warnings
from dataclasses import dataclass, field

import requests
from urllib3.exceptions import InsecureRequestWarning

warnings.simplefilter("ignore", InsecureRequestWarning)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

_CHARSET_META = re.compile(rb'charset\s*=\s*["\']?\s*([\w-]+)', re.I)
# gb18030 是 gb2312/gbk 的超集，统一用它解码避免生僻字报错
_GB_ALIAS = {"gb2312", "gbk", "gb_2312-80", "gbk18030", "gb-2312"}


@dataclass
class FetchResult:
    url: str
    status: int
    text: str = ""
    encoding: str = ""
    error: str = ""
    elapsed: float = 0.0
    final_url: str = ""
    headers: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and bool(self.text) and not self.error


def _decode(content: bytes, header_enc: str | None, hint: str | None) -> tuple[str, str]:
    """按 配置提示 > HTTP 头 > meta charset 的优先级解码；都没声明就依次试 utf-8 / gb18030。"""
    cands: list[str] = []
    for enc in (hint, header_enc, _CHARSET_META.search(content[:6000]).group(1).decode("ascii", "ignore")
                if _CHARSET_META.search(content[:6000]) else None):
        if not enc:
            continue
        enc = enc.strip().lower()
        if enc in _GB_ALIAS:
            enc = "gb18030"
        if enc not in cands:
            cands.append(enc)
    if not cands:
        cands = ["utf-8", "gb18030"]
    for enc in cands:
        try:
            return content.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    # 严格解码失败（老站点常见：声明的编码里有少量坏字节）：宽松解码，取坏字节最少的编码，
    # 而不是换成自动探测的结果（探测会把 GBK 误判成西里尔文）
    best: tuple[str, str, int] | None = None
    for enc in cands:
        try:
            text = content.decode(enc, errors="replace")
        except LookupError:
            continue
        bad = text.count("\ufffd")
        if best is None or bad < best[2]:
            best = (text, enc, bad)
    if best:
        return best[0], best[1]
    return content.decode("utf-8", errors="replace"), "utf-8"


class Fetcher:
    def __init__(self, timeout: float = 20, retries: int = 1, delay: float = 0.5):
        self.timeout = timeout
        self.retries = retries
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            "Connection": "keep-alive",
        })

    def get(self, url: str, encoding_hint: str | None = None) -> FetchResult:
        res = FetchResult(url=url, status=0)
        last_err = ""
        for attempt in range(self.retries + 1):
            t0 = time.time()
            try:
                r = self.session.get(url, timeout=self.timeout, verify=False, allow_redirects=True)
                res.status = r.status_code
                res.final_url = r.url
                res.elapsed = time.time() - t0
                if r.content[:1024].lstrip()[:5] == b"%PDF-":
                    res.error = "链接指向 PDF 文件，不是网页"   # 有的通知直接挂 PDF；按"正文未抓到"处理
                    return res
                ctype = r.headers.get("content-type", "")
                header_enc = None
                if "charset=" in ctype:
                    header_enc = ctype.split("charset=")[-1].strip('" ;')
                res.text, res.encoding = _decode(r.content, header_enc, encoding_hint)
                return res
            except requests.RequestException as e:
                last_err = f"{type(e).__name__}: {e}"
                res.elapsed = time.time() - t0
                if attempt < self.retries:
                    time.sleep(self.delay * (attempt + 1))
        res.error = last_err
        return res
