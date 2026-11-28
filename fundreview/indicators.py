"""指标计算：均线、区间涨跌、回撤、复权净值。数据量很小，纯 Python 就够，不依赖 pandas。"""
from __future__ import annotations

import datetime as dt

from .model import Bar


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def ma(values, n: int) -> list[float | None]:
    """n 日均线，与 values 下标对齐；不足 n 个的位置是 None。"""
    out: list[float | None] = [None] * len(values)
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        if i >= n - 1:
            out[i] = total / n
    return out


def ret(values, n: int) -> float | None:
    """近 n 个交易日的涨跌幅 %。"""
    if len(values) <= n or not values[-1 - n]:
        return None
    return (values[-1] / values[-1 - n] - 1) * 100


def adjusted_nav(bars: list[Bar]) -> list[float]:
    """复权净值：以首日净值为基准，把每日增长率连乘，分红、拆分日不会出现假跳水。"""
    if not bars:
        return []
    out = [bars[0].close]
    for prev, cur in zip(bars, bars[1:]):
        growth = 1 + cur.pct / 100 if cur.pct else None
        ratio = cur.close / prev.close
        # 没有增长率，或增长率是 0 但净值确实变了且当天没有分红拆分 → 数据源漏填，改用净值之比
        if growth is None or (growth == 1 and abs(ratio - 1) > 1e-9 and not cur.note):
            growth = ratio
        out.append(out[-1] * growth)
    return out


def summary(bars: list[Bar], values: list[float] | None = None) -> dict:
    """卡片上的一组统计值。values 是用来计算的序列（基金传复权净值），不传则用收盘价。"""
    if not bars:
        return {}
    vals = values if values is not None else [b.close for b in bars]
    last = bars[-1]
    dates = [b.date for b in bars]

    ytd = None
    last_year = f"{int(last.date[:4]) - 1}-12-31"
    for date, value in zip(reversed(dates), reversed(vals)):
        if date <= last_year:                 # 去年最后一个交易日
            ytd = (vals[-1] / value - 1) * 100
            break

    high = None
    year_ago = (dt.date.fromisoformat(last.date) - dt.timedelta(days=365)).isoformat()
    for date, value in zip(reversed(dates), reversed(vals)):
        if date < year_ago:
            break
        high = value if high is None else max(high, value)

    m20, m60 = ma(vals, 20), ma(vals, 60)
    return {
        "last": last.close,
        "pct_1d": _round(ret(vals, 1)),
        "pct_5d": _round(ret(vals, 5)),
        "pct_20d": _round(ret(vals, 20)),
        "pct_60d": _round(ret(vals, 60)),
        "ytd": _round(ytd),
        "drawdown": _round((vals[-1] / high - 1) * 100) if high else None,
        "vs_ma20": _round((vals[-1] / m20[-1] - 1) * 100) if m20[-1] else None,
        "vs_ma60": _round((vals[-1] / m60[-1] - 1) * 100) if m60[-1] else None,
    }
