"""自选配置 watchlist.json 的读写。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "watchlist.json"

# VIX、FG 是逻辑代码：来自 CNN（见 sources/cnn.py），配了 proxy 时 VIX 优先用历史更长的 FRED。
# 其余 id 就是东方财富的行情代码（secid）。美元指数现货没有公开日线源，用美股 ETF UUP（107.UUP，跟踪美元指数）代替。
# style 为 line 的画折线，不写则画 K 线。
DEFAULT: dict = {
    "proxy": None,          # 形如 "http://127.0.0.1:7890"，只用于连 FRED 取更长的 VIX 历史（CNN 不需要代理）
    "groups": [],           # 分类名清单（可包含还没有指数的空分类；顺序即看板上的先后）
    "ma": [5, 10, 20, 60],
    "funds": [],
    "indices": [
        {"id": "VIX", "name": "VIX 恐慌指数", "group": "恐慌指数", "style": "line"},
        {"id": "FG", "name": "恐惧与贪婪指数", "group": "恐慌指数", "style": "line"},
        {"id": "100.NDX", "name": "纳斯达克(综合)", "group": "美股"},
        {"id": "100.SPX", "name": "标普500", "group": "美股"},
        {"id": "100.DJIA", "name": "道琼斯", "group": "美股"},
        {"id": "1.000300", "name": "沪深300", "group": "A股"},
        {"id": "0.399006", "name": "创业板指", "group": "A股"},
        {"id": "100.HSI", "name": "恒生指数", "group": "港股"},
        {"id": "124.HSTECH", "name": "恒生科技", "group": "港股"},
        {"id": "133.USDCNH", "name": "离岸人民币", "group": "汇率与利率", "style": "line"},
        {"id": "107.UUP", "name": "美元指数(UUP)", "group": "汇率与利率"},
        {"id": "171.US10Y", "name": "美债10Y", "group": "汇率与利率", "style": "line"},
        {"id": "101.GC00Y", "name": "COMEX黄金", "group": "大宗商品"},
        {"id": "102.CL00Y", "name": "WTI原油", "group": "大宗商品"},
    ],
}


def load() -> dict:
    if not PATH.exists():
        return {**DEFAULT, "funds": [], "indices": [dict(i) for i in DEFAULT["indices"]]}
    cfg = json.loads(PATH.read_text(encoding="utf-8"))
    return {
        "proxy": cfg.get("proxy"),
        "groups": cfg.get("groups") or [],
        "ma": cfg.get("ma") or DEFAULT["ma"],
        "funds": cfg.get("funds") or [],
        "indices": cfg.get("indices") or [dict(i) for i in DEFAULT["indices"]],
        "feed": cfg.get("feed") or {},      # 博主动态：MediaCrawler 拉取配置（见 fundreview/feed.py）
    }


def save(cfg: dict) -> None:
    PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
