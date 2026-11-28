"""各数据源统一输出的 K 线结构。"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional


@dataclass(slots=True)
class Bar:
    """一个交易日的一根 K 线。

    场外基金只有每日净值，没有盘中高低价：close 是当日净值，open 是前一日净值，
    高低价取两者中的大 / 小值——这样的"K 线"只表达当天是涨是跌。
    """

    date: str                    # YYYY-MM-DD
    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = None
    pct: Optional[float] = None  # 当日涨跌幅 %
    note: str = ""               # 基金分红 / 拆分说明等


def bars_from_points(points) -> list[Bar]:
    """把 (日期, 净值, 日涨跌幅, 说明) 序列转成 K 线。points 需按日期升序。"""
    bars = []
    for i, (date, close, pct, note) in enumerate(points):
        prev = points[i - 1][1] if i else close
        bars.append(Bar(date, prev, max(prev, close), min(prev, close), close, None, pct, note))
    return bars


def relink(bars: list[Bar]) -> list[Bar]:
    """用相邻收盘价重新推导开高低（增量合并后，前一日可能变了）。"""
    return [
        replace(
            b,
            open=bars[i - 1].close if i else b.close,
            high=max(bars[i - 1].close, b.close) if i else b.close,
            low=min(bars[i - 1].close, b.close) if i else b.close,
        )
        for i, b in enumerate(bars)
    ]
