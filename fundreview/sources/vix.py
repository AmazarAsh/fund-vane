"""VIX 恐慌指数的数据源。

- CNN：不用代理就能拿到，但只有近一年（见 cnn.py）。默认用它，本地缓存会逐日累积出更长的历史。
- FRED：历史更长，但大陆网络直连不通，需要代理；配置了 proxy 时优先用它。

东方财富没有这个品种；CBOE 的公开 CSV 已关闭；新浪 / 腾讯 / 雪球已不再提供。拿不到真实数据时就显示
"暂无数据"，不用别的数据在本地估算。
"""
from __future__ import annotations

from ..model import Bar
from . import fred

FRED_SERIES = "VIXCLS"


def fetch_fred(start: str, proxies: dict | None = None) -> list[Bar]:
    """FRED 上的 VIX 每日收盘价，从 start（YYYY-MM-DD）起。连不上时抛 FetchError。"""
    return fred.series(FRED_SERIES, start, proxies)
