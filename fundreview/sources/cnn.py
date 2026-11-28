"""CNN 财经的"恐惧与贪婪指数"数据接口。

同一个接口给出恐惧与贪婪指数、它的 7 个分项，以及近一年每个交易日的历史。其中 market_volatility_vix
分项的数值就是 VIX 指数本身的收盘价——东方财富没有这个品种，这里是目前唯一不用代理就能拿到的
真实 VIX 数据（只有近一年，更早的历史靠本地缓存逐日累积）。

必须带 Referer: https://edition.cnn.com/，否则返回 418 "I'm a teapot. You're a bot."。
"""
from __future__ import annotations

import datetime as dt

from ..http import FetchError, get_json
from ..model import Bar

_URL = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
_HEADERS = {"Referer": "https://edition.cnn.com/", "Origin": "https://edition.cnn.com"}
_VIX, _FEAR_GREED = "market_volatility_vix", "fear_and_greed_historical"
RATINGS = {"extreme fear": "极度恐惧", "fear": "恐惧", "neutral": "中性", "greed": "贪婪", "extreme greed": "极度贪婪"}
_BEIJING = dt.timezone(dt.timedelta(hours=8))


def fetch_all() -> tuple[list[Bar], list[Bar], dict]:
    """一次请求拿到三样：(VIX 收盘价, 恐惧与贪婪指数历史, 恐惧与贪婪指数的当前读数)。

    日期取时间戳的 UTC 日期：和 CNN 自己图上的日期一致，也和东方财富标注美股交易日的方式一致
    （用它同一接口里的标普 500 分项和东方财富的收盘价逐位核对过）。
    """
    data = get_json(_URL, headers=_HEADERS)
    if not isinstance(data.get(_VIX), dict) or not isinstance(data.get("fear_and_greed"), dict):
        raise FetchError("CNN 返回的内容里没有 VIX / 恐惧贪婪数据")
    return _bars(data[_VIX]), _bars(data[_FEAR_GREED]), _fear_info(data["fear_and_greed"])


def _bars(section: dict) -> list[Bar]:
    """分项历史 → K 线。同一天出现两个点时（收盘后又追加了一个）用后一个。Bar.note 存当天的分档。"""
    by_date = {}
    for point in section.get("data") or []:
        date = dt.datetime.fromtimestamp(point["x"] / 1000, dt.timezone.utc).date().isoformat()
        if isinstance(point.get("y"), (int, float)):
            by_date[date] = Bar(date, point["y"], point["y"], point["y"], point["y"], None, None,
                                str(point.get("rating") or ""))
    if not by_date:
        raise FetchError("CNN 的历史数据是空的")
    return [by_date[d] for d in sorted(by_date)]


def _fear_info(latest: dict) -> dict:
    """当前读数，以及与前一日 / 一周 / 一月 / 一年前相比的变化（按读数的点数计）。"""
    score = latest.get("score")

    def change(ref):
        return None if score is None or ref is None else round(score - ref, 1)

    updated = ""
    try:
        updated = dt.datetime.fromisoformat(latest["timestamp"]).astimezone(_BEIJING).strftime("%m-%d %H:%M")
    except (KeyError, TypeError, ValueError):
        pass
    return {
        "score": score,
        "rating": RATINGS.get(latest.get("rating"), latest.get("rating") or ""),
        "updated": updated,
        "changes": {label: change(latest.get(ref)) for label, ref in
                    (("前一日", "previous_close"), ("一周", "previous_1_week"),
                     ("一月", "previous_1_month"), ("一年", "previous_1_year"))},
    }
