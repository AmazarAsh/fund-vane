"""基金 → 方向指数 的映射：场外基金没有真实 K 线，用基金跟踪 / 对标的指数代替。"""
from __future__ import annotations

import re

from .sources import eastmoney, fund

_SECID = re.compile(r"^\d+\.[A-Za-z0-9]+$")
# 形如 "沪深300指数收益率*60%"、"中证医药卫生指数收益率×65%"
_BENCHMARK = re.compile(r"([^+＋]+?)指数(?:收益率)?(?:\([^)]*\))?\s*[*×xX]\s*(\d+(?:\.\d+)?)\s*%")
# 业绩比较基准里，只有占比够大的那只指数才代表这只基金的"方向"
MIN_BENCHMARK_WEIGHT = 50.0


def _norm(name: str) -> str:
    """去掉"指数"字样、括号补充和空白，用来比对名称。"""
    return re.sub(r"[（(].*?[)）]|\s|指数", "", name)


def find_index(keyword: str) -> dict | None:
    """把指数名称解析成东方财富行情代码，只认类型为"指数"的结果。

    搜索接口按输入的前缀匹配：带着"指数"两个字去搜，出来的全是名字里有"指数"的基金，
    指数本身反而不在结果里，所以用去掉后缀的名称去搜，再按名称精确匹配。
    """
    key = _norm(keyword)
    if not key:
        return None
    for query in dict.fromkeys((key, keyword.strip())):
        hits = [h for h in eastmoney.search(query)
                if h["type"] == "指数" and _SECID.match(h["quote_id"] or "")]
        exact = [h for h in hits if _norm(h["name"]) == key]
        if exact:
            return {"id": exact[0]["quote_id"], "name": exact[0]["name"]}
        partial = [h for h in hits if key in _norm(h["name"]) or _norm(h["name"]) in key]
        if partial:
            return {"id": partial[0]["quote_id"], "name": partial[0]["name"]}
    return None


def _benchmark_indexes(benchmark: str) -> list[str]:
    """从业绩比较基准里取出指数名称，按权重从大到小；权重不到一半的不算数。"""
    weighted = sorted(((float(w), n.strip(" ：:")) for n, w in _BENCHMARK.findall(benchmark)), reverse=True)
    if weighted:
        return [f"{name}指数" for weight, name in weighted if weight >= MIN_BENCHMARK_WEIGHT]
    return [f"{name.strip()}指数" for name in re.findall(r"([^+＋;；，,]+?)指数", benchmark)]


def resolve_fund_index(code: str, manual: str | None = None, info: dict | None = None) -> dict | None:
    """方向指数：手动指定 > 基金的"跟踪标的" > 业绩比较基准里占比过半的指数。映射不到返回 None。

    返回 {"id": 行情代码, "name": 指数名称, "how": 依据}。
    """
    if manual:
        if _SECID.match(manual):
            return {"id": manual, "name": None, "how": "手动指定"}
        hit = find_index(manual)
        return {**hit, "how": "手动指定"} if hit else None
    if info is None:
        info = fund.profile(code)
    tracked = info.get("跟踪标的") or ""
    # 主动管理型基金的这一栏写的是占位文字"该基金无跟踪标的"
    hit = find_index(tracked) if tracked and "无跟踪标的" not in tracked else None
    if hit:
        return {**hit, "how": "基金跟踪标的"}
    for name in _benchmark_indexes(info.get("业绩比较基准", "")):
        hit = find_index(name)
        if hit:
            return {**hit, "how": "业绩比较基准"}
    return None
