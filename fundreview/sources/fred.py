"""FRED（圣路易斯联储）的日度序列。大陆网络一般直连不通，需要在配置里设 proxy。"""
from __future__ import annotations

import csv
import io

from ..http import FetchError, get
from ..model import Bar

_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def series(series_id: str, start: str, proxies: dict | None = None) -> list[Bar]:
    """序列从 start（YYYY-MM-DD）起的每日值，按日期升序。FRED 只有收盘值，开高低收相同。"""
    # 只试一次、超时短一点：没配代理的大陆网络连不上它，没必要每次都重试、干等
    text = get(_URL, params={"id": series_id, "cosd": start}, timeout=10, proxies=proxies, retries=0)
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        raise FetchError("FRED 返回的内容不是数据表")
    bars = []
    for row in rows[1:]:
        try:
            value = float(row[1])
        except (IndexError, ValueError):
            continue          # "." 或空值表示当天没有数据
        bars.append(Bar(row[0], value, value, value, value))
    if not bars:
        raise FetchError(f"FRED 序列 {series_id} 在 {start} 之后没有数据")
    return bars
