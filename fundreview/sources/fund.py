"""天天基金（东方财富）：场外基金的净值、档案、搜索。"""
from __future__ import annotations

import datetime as dt
import json
import re

from ..http import FetchError, get
from ..model import Bar, bars_from_points

_HISTORY_URL = "https://fund.eastmoney.com/pingzhongdata/{code}.js"
_RECENT_URL = "https://api.fund.eastmoney.com/f10/lsjz"
_PROFILE_URL = "https://fundf10.eastmoney.com/jbgk_{code}.html"
_SEARCH_URL = "https://fundsuggest.eastmoney.com/FundSearch/api/FundSearchAPI.ashx"
# 不带这个 Referer，lsjz 接口会返回 ErrCode -999
_HEADERS = {"Referer": "http://fundf10.eastmoney.com/"}
_BEIJING = dt.timezone(dt.timedelta(hours=8))
_TAG = re.compile(r"<[^>]+>")


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def clean_note(text) -> str:
    """分红 / 拆分说明。

    全量文件里的文字不带具体数字（原文就是"每份基金份额折算份"、"每10份派现金元"），
    这种只保留类型；带具体金额的原样保留。
    """
    text = _TAG.sub("", str(text or "")).strip()
    if text and not re.search(r"\d+\.\d+", text):
        return text.split("：")[0].split(":")[0].strip()
    return text


def nav_history(code: str) -> tuple[str, list[Bar]]:
    """成立以来的全部净值，一次请求拿到。返回 (基金名称, K 线)，按日期升序。"""
    text = get(_HISTORY_URL.format(code=code))
    name = re.search(r'fS_name\s*=\s*"([^"]*)"', text)
    trend = re.search(r"Data_netWorthTrend\s*=\s*(\[.*?\])", text)
    if not name or not trend:
        raise FetchError(f"天天基金没有代码 {code} 的净值数据")
    points = []
    for item in json.loads(trend.group(1)):
        # x 是北京时间当天 0 点的时间戳（毫秒）
        date = dt.datetime.fromtimestamp(item["x"] / 1000, _BEIJING).strftime("%Y-%m-%d")
        points.append((date, float(item["y"]), _number(item.get("equityReturn")), clean_note(item.get("unitMoney"))))
    return name.group(1), bars_from_points(points)


def nav_recent(code: str, size: int = 20) -> list[Bar]:
    """最近 size 个净值记录，用于每日增量。接口按日期倒序返回，这里转成升序。"""
    data = json.loads(get(_RECENT_URL, params={"fundCode": code, "pageIndex": 1, "pageSize": size},
                          headers=_HEADERS))
    if data.get("ErrCode") != 0:
        raise FetchError(f"净值接口返回 ErrCode={data.get('ErrCode')}")
    rows = (data.get("Data") or {}).get("LSJZList") or []
    points = []
    for row in rows:
        nav = _number(row.get("DWJZ"))
        if nav:
            points.append((row["FSRQ"], nav, _number(row.get("JZZZL")), clean_note(row.get("FHSP"))))
    if not points:
        raise FetchError(f"没有拿到基金 {code} 的净值")
    return bars_from_points(sorted(points))


def profile(code: str) -> dict:
    """基金档案页上的键值对：基金全称、基金类型、跟踪标的、业绩比较基准……"""
    html = get(_PROFILE_URL.format(code=code)).replace("\r", "").replace("\n", "")
    info = {}
    # 这个页面的 HTML 不规范：有的 <td> 没闭合就接下一个 <th>，所以值遇到 <th 就要停
    for label, value in re.findall(r"<th[^>]*>([^<]*)</th>\s*<td[^>]*>((?:(?!<th).)*?)</td>", html):
        info[re.sub(r"\s+", "", label)] = _TAG.sub("", value).replace("&nbsp;", " ").strip()
    return info


def search_fund(keyword: str) -> list[dict]:
    """按名称 / 代码 / 拼音首字母搜基金。返回 [{code, name, type}]。"""
    data = json.loads(get(_SEARCH_URL, params={"m": 1, "key": keyword}))
    hits = []
    for item in data.get("Datas") or []:
        base = item.get("FundBaseInfo") or {}      # 股票、指数之类的结果没有这一节
        if base.get("FCODE"):
            hits.append({"code": base["FCODE"], "name": base.get("SHORTNAME") or _TAG.sub("", item.get("NAME") or ""),
                         "type": base.get("FTYPE") or ""})
    return hits
