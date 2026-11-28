"""东方财富：指数 / 商品 / 汇率 / 债券的日 K 线、证券搜索（名称 → 行情代码）、实时报价。"""
from __future__ import annotations

from ..http import FetchError, get_json
from ..model import Bar

KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
SEARCH_URL = "https://searchapi.eastmoney.com/api/suggest/get"
SEARCH_TOKEN = "D43BF722C8E33BDC906FB84D85E326E8"
_HEADERS = {"Referer": "https://quote.eastmoney.com/"}


def kline(secid: str, beg: str = "0") -> tuple[str, list[Bar]]:
    """日 K 线，按日期升序。beg 是起始日 YYYYMMDD（"0" 表示从头开始）。返回 (名称, K 线)。"""
    data = get_json(KLINE_URL, params={
        "secid": secid, "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": 101, "fqt": 1, "beg": beg, "end": "20500101",
    }, headers=_HEADERS)
    d = data.get("data")
    if not d:
        raise FetchError(f"东方财富没有 {secid} 的日 K 线")
    bars = []
    for row in d.get("klines") or []:
        p = row.split(",")
        if len(p) < 9:
            continue
        # 日期,开盘,收盘,最高,最低,成交量,成交额,振幅,涨跌幅,涨跌额,换手率
        bars.append(Bar(p[0], float(p[1]), float(p[3]), float(p[4]), float(p[2]),
                        float(p[5]), float(p[8]) if p[8] else None))
    if not bars:
        raise FetchError(f"东方财富在 {beg} 之后没有 {secid} 的日 K 线")
    return d.get("name") or secid, bars


def search(keyword: str, count: int = 20) -> list[dict]:
    """证券搜索。返回 [{name, code, quote_id, type, market}]，quote_id 可直接当 secid 用。"""
    data = get_json(SEARCH_URL, params={"input": keyword, "type": 14, "token": SEARCH_TOKEN, "count": count})
    out = []
    for item in (data.get("QuotationCodeTable") or {}).get("Data") or []:
        out.append({"name": item.get("Name", ""), "code": item.get("Code", ""),
                    "quote_id": item.get("QuoteID", ""), "type": item.get("SecurityTypeName", ""),
                    "market": item.get("MktNum", "")})
    return out
