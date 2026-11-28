"""统一的 HTTP 请求入口：浏览器 UA、超时、重试、限速、熔断。"""
from __future__ import annotations

import json
import threading
import time
from urllib.parse import urlsplit

import requests

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
TIMEOUT = 15
RETRIES = 2
MIN_INTERVAL = 0.4
# 东方财富的 K 线接口限流很严：短时间内请求十来次就会直接断开连接，而且一封就是半小时以上，所以对它单独放慢
HOST_INTERVALS = {"push2his.eastmoney.com": 4.0}
REFUSAL_BACKOFF = (3, 10)       # 连接被对方断开时的重试间隔（秒）
BLOCK_MINUTES = 15              # 同一主机重试后仍被拒绝，多久之内不再访问它

_CAUSES = {
    "ConnectionResetError": "连接被重置", "ConnectionRefusedError": "连接被拒绝",
    "ReadTimeoutError": "读取超时", "ConnectTimeoutError": "连接超时",
    "NameResolutionError": "域名解析失败", "ProxyError": "代理不可用",
    "RemoteDisconnected": "对方断开了连接", "SSLError": "证书或加密握手失败",
}

_lock = threading.Lock()
_next_at = 0.0
_next_at_host: dict[str, float] = {}
_blocked_until: dict[str, float] = {}


class FetchError(RuntimeError):
    """请求失败：网络错误、超时，或响应不是预期的数据。

    refused=True 表示是数据源主动拒绝（连接被断开，通常是限流），不是数据本身有问题。
    """

    def __init__(self, message: str, refused: bool = False):
        super().__init__(message)
        self.refused = refused


def _pace(host: str) -> None:
    """保证同一主机两次请求之间至少隔 HOST_INTERVALS 规定的时间。"""
    global _next_at
    with _lock:
        now = time.monotonic()
        wait = max(0.0, _next_at - now, _next_at_host.get(host, 0.0) - now)
        _next_at = max(_next_at, now) + MIN_INTERVAL
        _next_at_host[host] = max(_next_at_host.get(host, 0.0), now) + HOST_INTERVALS.get(host, 0.0)
    if wait:
        time.sleep(wait)


def _brief(exc: Exception) -> str:
    """把 requests 的长报错压成几个字。"""
    text = " ".join(str(exc).split())
    for name, hint in _CAUSES.items():
        if name in text:
            return hint
    if "timed out" in text:
        return "连接超时"
    return text if len(text) <= 100 else text[:100] + "…"


def _decode(resp, encoding: str | None) -> str:
    if encoding:
        return resp.content.decode(encoding, errors="replace")
    # requests 对没写 charset 的 text/* 响应默认按 ISO-8859-1 解码，中文会乱码，这时自己试
    if resp.encoding and resp.encoding.lower() != "iso-8859-1":
        return resp.text
    for enc in ("utf-8-sig", "gbk"):
        try:
            return resp.content.decode(enc)
        except UnicodeDecodeError:
            pass
    return resp.content.decode("utf-8", errors="replace")


def get(url, *, params=None, headers=None, encoding=None, timeout=TIMEOUT, proxies=None,
        retries: int = RETRIES) -> str:
    """GET 并返回解码后的文本。失败抛 FetchError。retries 指定失败后重试几次。"""
    hdrs = {"User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
    if headers:
        hdrs.update(headers)
    host = urlsplit(url).hostname or ""
    error = ""
    refused = False
    for attempt in range(retries + 1):
        if time.monotonic() < _blocked_until.get(host, 0.0):
            raise FetchError(f"{host} 刚才拒绝了请求，本次运行不再访问它", refused=True)
        _pace(host)
        try:
            resp = requests.get(url, params=params, headers=hdrs, timeout=timeout, proxies=proxies)
        except requests.RequestException as e:
            error = f"{type(e).__name__}: {e}"
            refused = isinstance(e, (requests.ConnectionError, requests.Timeout))
        else:
            if resp.status_code == 200:
                return _decode(resp, encoding)
            error = f"HTTP {resp.status_code}"
            refused = resp.status_code in (429, 503)
            if resp.status_code < 500 and resp.status_code != 429:
                break  # 普通的 4xx 重试也不会变好
        if attempt < retries:
            time.sleep(REFUSAL_BACKOFF[min(attempt, len(REFUSAL_BACKOFF) - 1)] if refused else 0.6 * (attempt + 1))
    if refused:
        # 重试后还是连不上。超时多半是网络不通；被对方断开则多半是限流。熔断一段时间，别继续请求把封禁拖得更久
        _blocked_until[host] = time.monotonic() + BLOCK_MINUTES * 60
        brief = _brief(error)
        if "超时" in brief:
            raise FetchError(f"连不上 {host}（{brief}）", refused=True)
        raise FetchError(f"{host} 拒绝了请求（{brief}，通常是请求过于频繁）", refused=True)
    raise FetchError(error)


def get_json(url, **kw) -> dict:
    text = get(url, **kw)
    try:
        return json.loads(text)
    except ValueError:
        raise FetchError(f"响应不是 JSON：{text[:80]!r}") from None
