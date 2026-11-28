"""蛋卷基金（雪球旗下）的指数估值接口：PE / PB 及其历史分位、股息率。

一次请求返回全部覆盖指数的当日估值，日期级数据（美股收盘后、A股当晚更新）。
"""
from __future__ import annotations

from ..http import FetchError, get_json

URL = "https://danjuanfunds.com/djapi/index_eva/dj"
HEADERS = {"Referer": "https://danjuanfunds.com/"}


def fetch_valuations() -> dict[str, dict]:
    """全部指数的估值。百分位已从 0~1 小数换算成 0~100。"""
    data = get_json(URL, headers=HEADERS).get("data") or {}
    out = {}
    for it in data.get("items") or []:
        out[it.get("index_code") or ""] = {
            "name": it.get("name") or "",
            "pe": float(it.get("pe") or 0),
            "pe_pct": float(it.get("pe_percentile") or 0) * 100,
            "pb": float(it.get("pb") or 0),
            "pb_pct": float(it.get("pb_percentile") or 0) * 100,
            "yield_pct": float(it.get("yeild") or 0) * 100,     # 股息率，百分数
            "pb_flag": bool(it.get("pb_flag")),                 # 蛋卷自己的选择：该指数用 PB 估值
            "date": str(it.get("date") or ""),
        }
    if not out:
        raise FetchError("蛋卷估值接口没有返回数据")
    return out


def code_for(secid: str) -> list[str]:
    """我们的行情代码 → 蛋卷的指数代码候选（按顺序尝试）。映射不上的返回空列表。"""
    if "." not in secid:
        return []
    market, code = secid.split(".", 1)
    if market == "0":
        return ["SZ" + code]
    if market == "1":
        return ["SH" + code]
    if market == "124":
        return ["HK" + code]
    if market == "100":
        # 全球指数：蛋卷只覆盖少数几个，且叫法不同
        alias = {"NDX100": ["NDX"], "SPX": ["SP500"], "HSI": ["HKHSI"], "HSCEI": ["HKHSCEI"],
                 "HSTECH": ["HKHSTECH"], "GDAXI": ["GDAXI"]}
        return alias.get(code, [])
    return []
