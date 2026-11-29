"""命令实现：探测数据源、维护自选、增量更新并生成看板。"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
import unicodedata
import webbrowser
from dataclasses import dataclass

from . import config, feed, indicators, render, resolve, store
from .http import FetchError
from .model import Bar, relink
from .sources import cnn, danjuan, eastmoney, fund, vix

_BEIJING = dt.timezone(dt.timedelta(hours=8))
KLINE_YEARS = 5                 # 第一次拉多少年的日 K（够算年线、看 3 年区间；拉得越多越容易触发限流）
STATUS_FILE = store.DATA_DIR / "status.json"
VIX_FRED_RETRY_HOURS = 12       # FRED 连不上后，隔多久再试一次（只在配置了 proxy 时才会去连 FRED）
KLINE_COOLDOWN_MINUTES = 60     # 东方财富 K 线接口拒绝请求后，多久之内不再去请求它（实测封禁超过半小时）
MAX_FULL_PER_RUN = 8            # 单次运行最多给几个品种拉全量历史，其余下次运行接着拉——一次拉太多会被限流
REFETCH_MINUTES = 120           # 刚更新过的品种，这么久之内不重复请求（连续运行 update 不会反复轰同一个接口）
DEFERRED = "全量历史还没拉"      # 本次运行没轮到拉全量历史的提示语里含的关键字
STATUS_TEXT = {"ok": "已更新", "stale": "用缓存", "error": "无数据"}


@dataclass
class Result:
    """一个品种这次更新的结果。

    status：ok 刚更新 / stale 更新失败用缓存 / error 没有数据。
    """

    bars: list[Bar]
    status: str = "ok"
    message: str = ""
    source: str = ""
    info: dict | None = None       # 恐惧与贪婪指数的当前读数、更新时间、与之前相比的变化


# ---------------------------------------------------------------- 更新逻辑

def _now() -> str:
    return dt.datetime.now(_BEIJING).isoformat(timespec="seconds")


def _years_ago(years: int) -> dt.date:
    today = dt.datetime.now(_BEIJING).date()
    try:
        return today.replace(year=today.year - years)
    except ValueError:           # 2 月 29 日
        return today.replace(year=today.year - years, day=28)


def _short(error) -> str:
    """报错压成一行。网络错误在 http 层已经翻译成了几个字，这里只负责截断。"""
    text = " ".join(str(error).split())
    return text if len(text) <= 120 else text[:120] + "…"


def _days_between(a: str, b: str) -> int:
    return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days)


def _refresh(key: str, fetch, full: bool = False, fund_series: bool = False) -> Result:
    """通用的增量更新。fetch(start) 的 start 为 None 表示全量，否则是缓存的最后一天（含）——
    把最后一天也重取一遍，盘中跑出来的半根 K 线下次就会被覆盖掉。"""
    cached = store.load(key)
    start = None if full or not cached else cached[-1].date
    try:
        fresh = fetch(start)
    except FetchError as e:
        refused = getattr(e, "refused", False)
        if cached:
            return Result(cached, "stale", f"更新失败，显示缓存至 {cached[-1].date}：{_short(e)}")
        return Result([], "error", f"获取失败：{_short(e)}" + ("。其它已有缓存的品种不受影响" if refused else ""))
    if not fresh:
        return Result(cached, "stale" if cached else "error", "数据源没有返回数据")
    bars = fresh if start is None else store.merge(cached, fresh)
    if fund_series:
        bars = relink(bars)
    store.save(key, bars)
    return Result(bars, "ok")


def _kline_fetcher(secid: str, budget: list):
    """budget 是单元素列表：本次运行还剩几个"拉全量历史"的名额。"""
    def fetch(start: str | None) -> list[Bar]:
        _guard_kline_host()
        if start is None:
            if budget[0] <= 0:
                raise FetchError(f"{DEFERRED}：单次运行最多给 {MAX_FULL_PER_RUN} 个品种拉全量历史（免得被限流），"
                                 "再运行一次 update 就会拉这一个")
            budget[0] -= 1
        beg = _years_ago(KLINE_YEARS).strftime("%Y%m%d") if start is None else start.replace("-", "")
        try:
            bars = eastmoney.kline(secid, beg)[1]
        except FetchError as e:
            budget[0] += 1
            if e.refused:
                _remember_refusal()
            raise
        _remember_fetched(secid)
        return bars
    return fetch


def _remember_fetched(secid: str) -> None:
    fetched = dict(_read_status().get("fetched") or {})
    fetched[secid] = _now()
    _write_status(fetched=fetched)


def _fetched_recently(secid: str) -> bool:
    stamp = (_read_status().get("fetched") or {}).get(secid)
    return bool(stamp and _hours_since(stamp) * 60 < REFETCH_MINUTES)


def _guard_kline_host() -> None:
    """K 线接口刚拒绝过请求时，冷却期内不再去请求它——继续请求只会把封禁拖得更久。"""
    until = _read_status().get("kline_blocked_until")
    if until and _hours_since(until) < 0:
        left = max(1, round(-_hours_since(until) * 60))
        raise FetchError(f"东方财富 K 线接口刚才连不上或拒绝了请求，约 {left} 分钟内不再尝试；到时重新运行即可补上",
                         refused=True)


def _remember_refusal() -> None:
    blocked_until = dt.datetime.now(_BEIJING) + dt.timedelta(minutes=KLINE_COOLDOWN_MINUTES)
    _write_status(kline_blocked_until=blocked_until.isoformat(timespec="seconds"))


def _fund_fetcher(code: str):
    def fetch(start: str | None) -> list[Bar]:
        if start is None:
            return fund.nav_history(code)[1]
        recent = fund.nav_recent(code)
        # lsjz 一次只给最近 20 条；太久没更新中间会缺天数，这时退回全量
        if _days_between(start, recent[0].date) > 10:
            return fund.nav_history(code)[1]
        return recent
    return fetch


def _read_status() -> dict:
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_status(**entries) -> None:
    status = _read_status()
    status.update(entries)
    store.DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")


def _fred_vix(proxy: str | None, force: bool = False) -> list[Bar]:
    """FRED 上的 VIX 收盘价，连不上抛 FetchError。只在配置了 proxy 时才会调用。

    连不上要白等一次超时，所以记下失败结果：代理设置没变、且不到 VIX_FRED_RETRY_HOURS 就不再重试。
    """
    last = _read_status().get("vix_fred", {})
    if (not force and last.get("ok") is False and last.get("proxy") == proxy
            and _hours_since(last.get("checked_at", "")) < VIX_FRED_RETRY_HOURS):
        raise FetchError(last.get("error") or "上次连接失败")
    proxies = {"http": proxy, "https": proxy} if proxy else None
    try:
        bars = vix.fetch_fred(_years_ago(KLINE_YEARS).isoformat(), proxies)
    except FetchError as e:
        _write_status(vix_fred={"ok": False, "proxy": proxy, "checked_at": _now(), "error": _short(e)})
        raise
    _write_status(vix_fred={"ok": True, "proxy": proxy, "checked_at": _now()})
    return bars


def _hours_since(stamp: str) -> float:
    try:
        return (dt.datetime.now(_BEIJING) - dt.datetime.fromisoformat(stamp)).total_seconds() / 3600
    except ValueError:
        return float("inf")


def _keep_vix(cached: list[Bar], fresh: list[Bar], source: str) -> Result:
    bars = store.merge(cached, fresh) if cached else fresh      # 合并着存，历史一年比一年长
    store.save("VIX", bars)
    return Result(bars, "ok", source=source)


def _update_vix(proxy: str | None, full: bool = False, cnn_fetch=None) -> Result:
    """VIX 的真实收盘价。配了代理先用 FRED（历史更长），不行再退到 CNN；没配代理直接用 CNN。"""
    cached = store.load("VIX")
    errors = []
    if proxy:
        try:
            return _keep_vix(cached, _fred_vix(proxy, force=full), "FRED VIXCLS 收盘价")
        except FetchError as e:
            errors.append(f"FRED：{_short(e)}")
    try:
        bars = cnn_fetch()[0] if cnn_fetch else cnn.fetch_all()[0]
    except FetchError as e:
        errors.append(f"CNN：{_short(e)}")
    else:
        return _keep_vix(cached, bars, "CNN：近一年收盘价，更早的靠本地缓存逐日累积")
    if cached:
        return Result(cached, "stale", f"更新失败，显示缓存至 {cached[-1].date}：" + "；".join(errors), "VIX 收盘价")
    return Result([], "error", "暂无数据：" + "；".join(errors))


def _update_fear_greed(cnn_fetch) -> Result:
    """CNN 恐惧与贪婪指数：0（极度恐惧）~ 100（极度贪婪），近一年的每日读数。"""
    cached = store.load("FG")
    try:
        _, fresh, info = cnn_fetch()
    except FetchError as e:
        if cached:
            return Result(cached, "stale", f"更新失败，显示缓存至 {cached[-1].date}：{_short(e)}")
        return Result([], "error", f"获取失败：{_short(e)}")
    bars = store.merge(cached, fresh) if cached else fresh
    store.save("FG", bars)
    return Result(bars, "ok", source="CNN Fear & Greed Index，近一年的每日读数，美股收盘后更新", info=info)


# ---------------------------------------------------------------- update

def _cached(key: str, source: str = "") -> Result:
    """离线模式：只读本地缓存。"""
    bars = store.load(key)
    if bars:
        return Result(bars, "stale", "", source)     # 文字由页头全局离线横幅统一说明
    return Result([], "error", "离线模式，本地没有这项数据的缓存")


def cmd_update(*, full: bool = False, offline: bool = False, open_browser: bool = True) -> int:
    cfg = config.load()
    proxy = cfg.get("proxy")
    if proxy and not re.match(r"^(https?|socks[45]h?)://", proxy):
        print(f"watchlist.json 里的 proxy 格式不对：{proxy!r}，应形如 http://127.0.0.1:7890")
        return 2

    results: dict[str, Result] = {}
    loaded: dict[str, Result] = {}      # 行情代码 → 结果；参考指标和基金的方向指数共用，同一代码只请求一次
    budget = [MAX_FULL_PER_RUN]         # 本次运行还剩几个"拉全量历史"的名额

    def secid_result(secid: str) -> Result:
        if secid in loaded:
            return loaded[secid]
        cached = store.load(secid)
        if offline:
            loaded[secid] = _cached(secid)
        elif not full and cached and _fetched_recently(secid):
            loaded[secid] = Result(cached, "ok")                  # 刚更新过，不重复请求
        else:
            loaded[secid] = _refresh(secid, _kline_fetcher(secid, budget), full)
        return loaded[secid]

    # CNN 的一个接口同时给出 VIX 和恐惧与贪婪指数；蛋卷给出指数估值——都一次运行只请求一次，失败也只报一次
    cnn_cache: dict = {}

    def cnn_fetch():
        if "data" not in cnn_cache:
            try:
                cnn_cache["data"] = cnn.fetch_all()
            except FetchError as e:
                cnn_cache["data"] = FetchError(_short(e))
        data = cnn_cache["data"]
        if isinstance(data, FetchError):
            raise data
        return data

    dj_cache: dict = {}

    def dj_valuations() -> dict | None:
        if "v" not in dj_cache:
            if offline:
                dj_cache["v"] = _load_dj_snapshot()       # 离线也用最近一次在线拉到的估值快照，估值条不消失
            else:
                try:
                    dj_cache["v"] = danjuan.fetch_valuations()
                    _save_dj_snapshot(dj_cache["v"])      # 存快照，离线重建时估值条不消失
                except FetchError:
                    dj_cache["v"] = None
        return dj_cache["v"]

    # 先更新基金：净值走的是天天基金的接口，不受 K 线接口限流的影响；方向指数也排在参考指标前面拉
    funds = []
    for entry in cfg["funds"]:
        code = entry["code"]
        key = f"fund.{code}"
        result = _cached(key) if offline else _refresh(key, _fund_fetcher(code), full, fund_series=True)
        index_result = secid_result(entry["index"]["id"]) if entry.get("index") else None
        funds.append(_fund_payload(entry, result, index_result, dj_valuations))

    for item in cfg["indices"]:
        key = item["id"]
        if key == "VIX":
            continue                   # 放到最后：没配代理、只能等 CNN 时可能要等一次超时，别拖住其它品种
        if offline:
            results[key] = _cached(key)
        elif key == "FG":
            results[key] = _update_fear_greed(cnn_fetch)
        else:
            results[key] = secid_result(key)
    if any(item["id"] == "VIX" for item in cfg["indices"]):
        results["VIX"] = _cached("VIX", "VIX 收盘价") if offline else _update_vix(proxy, full, cnn_fetch)

    ndx_result = secid_result("100.NDX100")             # 纳指100：只算右侧信号，不生成看板卡片
    usd_result = results.get("107.UUP") or secid_result("107.UUP")

    payload = {
        "generated_at": dt.datetime.now(_BEIJING).strftime("%Y-%m-%d %H:%M"),
        "ma": cfg["ma"],
        "groups": cfg.get("groups") or [],
        "offline": offline,
        "indices": [_index_payload(item, results[item["id"]], dj_valuations)
                    for item in cfg["indices"] if item["id"] in results],
        "funds": funds,
        "signals": _signals_payload(results.get("VIX"), ndx_result, usd_result),
        "feed_enabled": feed.is_enabled(cfg),
        "feed": _feed_payload(cfg, offline),
    }
    output = render.write(payload)
    _print_update_report(payload, offline)
    print(f"\n看板已生成：{output}")
    if open_browser:
        webbrowser.open(output.as_uri())
    # 参考指标缺数据只在做完的看板上提示；基金净值拿不到才算这次更新失败
    return 1 if any(f["status"] == "error" for f in payload["funds"]) else 0


def _ohlc(bars: list[Bar]) -> dict:
    return {"dates": [b.date for b in bars], "o": [b.open for b in bars], "h": [b.high for b in bars],
            "l": [b.low for b in bars], "c": [b.close for b in bars], "v": [b.volume for b in bars]}


_GAUGES = {"VIX": "vix", "FG": "fg"}       # 需要分档着色的指标


def _valuation_payload(name: str, secid: str, override: str | None, dj) -> dict | None:
    """蛋卷估值 → 白卡上的估值分位条。按指数类型选指标：红利类用股息率、科创类用市净率，其余用市盈率。"""
    vals = dj() if callable(dj) else dj
    if not vals:
        return None
    rec = None
    for code in danjuan.code_for(secid):
        rec = vals.get(code)
        if rec:
            break
    if not rec:
        return None
    if override in ("pe", "pb", "dv"):
        metric = override
    elif re.search("红利|股息|低波", name or ""):
        metric = "dv"                    # 蛋卷没有股息率分位，分位由本地逐日累积（见 _dv_percentile）
    elif re.search("科创|双创|北证", name or ""):
        metric = "pb"                    # 科创板公司盈利不稳定，市净率更能反映估值
    else:
        metric = "pb" if rec["pb_flag"] else "pe"
    if metric == "dv":
        return {"metric": "dv", "label": "股息率", "unit": "%", "value": round(rec["yield_pct"], 2),
                "pct": _dv_percentile(secid, rec)}
    if metric == "pb":
        value, pct, label = rec["pb"], rec["pb_pct"], "市净率"
    else:
        value, pct, label = rec["pe"], rec["pe_pct"], "市盈率"
    if value <= 0 or pct <= 0:           # 0 表示蛋卷没有这项数据
        return None
    return {"metric": metric, "label": label, "unit": "倍", "value": round(value, 2), "pct": round(pct, 1)}


def _dv_percentile(secid: str, rec: dict) -> float | None:
    """股息率的分位要自己攒：每天记一笔，攒满 60 天后按“股息率不低于今天的天数”计分位（越高越低估）。"""
    codes = danjuan.code_for(secid)
    key = "dv." + (codes[0] if codes else secid.replace(".", "_"))
    today = dt.datetime.now(_BEIJING).date().isoformat()
    bars = store.load(key)
    if not any(b.date == today for b in bars):
        y = rec["yield_pct"]
        bars = store.merge(bars, [Bar(today, y, y, y, y)])
        store.save(key, bars)
    if len(bars) < 60:
        return None
    last = bars[-1].close
    return round(sum(1 for b in bars if b.close >= last) / len(bars) * 100, 1)


def _index_payload(item: dict, result: Result, dj) -> dict:
    return {"id": item["id"], "name": item.get("name") or item["id"], "group": item.get("group", ""),
            "style": item.get("style", "kline"), "gauge": _GAUGES.get(item["id"]),
            "status": result.status, "message": result.message, "source": result.source,
            "stats": indicators.summary(result.bars), "info": result.info,
            "ratings": [b.note for b in result.bars],
            "valuation": _valuation_payload(item.get("name") or item["id"], item["id"],
                                            item.get("valuation"), dj),
            **_ohlc(result.bars)}


def _fund_payload(entry: dict, result: Result, index_result: Result | None, dj) -> dict:
    bars = result.bars
    adjusted = indicators.adjusted_nav(bars)
    closes = [b.close for b in result.bars]
    trend200 = None
    if len(closes) >= 200:
        ma200 = indicators.ma(closes, 200)[-1]
        trend200 = {"above": closes[-1] > ma200, "ma200": round(ma200, 1), "close": closes[-1]}
    data = {
        "code": entry["code"], "name": entry.get("name") or entry["code"], "type": entry.get("type", ""),
        "status": result.status, "message": result.message,
        "stats": indicators.summary(bars, adjusted), "trend200": trend200,
        "dates": [b.date for b in bars], "nav": [b.close for b in bars],
        "adj": [round(v, 6) for v in adjusted], "pct": [b.pct for b in bars],
        "notes": {b.date: fund.clean_note(b.note) for b in bars if b.note},
        "index": None,
    }
    ref = entry.get("index")
    if ref:
        data["index"] = {"name": ref.get("name") or ref["id"], "how": ref.get("how", ""),
                         "status": index_result.status, "message": index_result.message,
                         "valuation": _valuation_payload(ref.get("name") or ref["id"], ref["id"],
                                                         entry.get("valuation"), dj),
                         **_ohlc(index_result.bars)}
    return data


def _dj_snapshot_path():
    return store.DATA_DIR / "dj.json"


def _save_dj_snapshot(vals: dict) -> None:
    try:
        store.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _dj_snapshot_path().write_text(json.dumps(vals, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _load_dj_snapshot() -> dict | None:
    try:
        return json.loads(_dj_snapshot_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def offline_payload(cfg: dict, dj) -> dict:
    """不联网，用本地缓存组装看板数据（本地服务模式重建页面用）。

    dj 是蛋卷估值字典或 None；None 时回退到最近一次在线拉取的快照，估值条不消失。"""
    if not dj:
        dj = _load_dj_snapshot()
    results = {}
    for item in cfg["indices"]:
        key = item["id"]
        results[key] = _cached(key, "VIX 收盘价" if key == "VIX" else "")
    funds = []
    for entry in cfg["funds"]:
        result = _cached(f"fund.{entry['code']}")
        index_result = _cached(entry["index"]["id"]) if entry.get("index") else None
        funds.append(_fund_payload(entry, result, index_result, dj))
    return {
        "generated_at": dt.datetime.now(_BEIJING).strftime("%Y-%m-%d %H:%M"),
        "ma": cfg["ma"],
        "groups": cfg.get("groups") or [],
        "offline": True,
        "indices": [_index_payload(item, results[item["id"]], dj) for item in cfg["indices"]],
        "funds": funds,
        "signals": _signals_payload(results.get("VIX"), _cached("100.NDX100"), _cached("107.UUP")),
        "feed_enabled": feed.is_enabled(cfg),
        "feed": feed.load(cfg) if feed.is_enabled(cfg) else None,
    }


def _feed_payload(cfg: dict, offline: bool) -> dict | None:
    """博主动态：在线时现场拉取（写 data/feed.json），离线时用上次缓存。失败不挡看板。"""
    if not feed.is_enabled(cfg):
        return None
    if not offline:
        ok, msg = feed.refresh(cfg)
        if not ok:
            print(f"博主动态拉取失败：{msg}（看板仍会显示上次拉到的内容）")
    return feed.load(cfg)


def cmd_feed() -> int:
    """单独刷新博主动态并重建看板（基金/指数数据用本地缓存，不重新请求行情）。"""
    cfg = config.load()
    if not feed.is_enabled(cfg):
        print("watchlist.json 还没有配置博主动态：加一段 feed（enabled + xhs_creators/bili_creators）")
        return 1
    ok, msg = feed.refresh(cfg)
    print(msg or "博主动态已刷新")
    output = render.write(offline_payload(cfg, None))
    print(f"看板已生成：{output}")
    return 0 if ok else 1


def cmd_serve(port: int | None = None) -> int:
    """本地服务模式：看板页面上可以直接增删分类/指数、排序。"""
    from . import server
    return server.serve(port)


def _trend_state(bars: list[Bar]) -> dict | None:
    """200 日均线趋势：现价与均线的相对位置。不足 200 个交易日时给不出。"""
    closes = [b.close for b in bars]
    if len(closes) < 200:
        return None
    ma200 = indicators.ma(closes, 200)[-1]
    return {"close": closes[-1], "ma200": round(ma200, 1), "date": bars[-1].date,
            "above": closes[-1] > ma200}


def _signals_payload(vix: Result | None, ndx: Result | None, usd: Result | None) -> dict:
    """右侧信号栏：VIX 恐慌条 + 纳指100 / 美元指数 的 200 日均线趋势。"""
    out = {}
    if vix and vix.bars:
        closes = [b.close for b in vix.bars]
        last = closes[-1]
        # 历史分位：过去一年里有多少天的收盘比现在低
        out["vix"] = {"value": last, "date": vix.bars[-1].date,
                      "hist_min": min(closes), "hist_max": max(closes),
                      "pct_rank": round(sum(1 for c in closes if c <= last) / len(closes) * 100)}
    for key, result in (("ndx100", ndx), ("usd", usd)):
        state = _trend_state(result.bars) if result else None
        if state:
            out[key] = state
    return out


# ---------------------------------------------------------------- 输出

def _pad(text: str, width: int) -> str:
    """按终端显示宽度补空格（中文等全角字符占 2 格）。"""
    shown = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
    return text + " " * max(0, width - shown)


def _print_update_report(payload: dict, offline: bool = False) -> None:
    for title, rows in (("参考指标", payload["indices"]), ("我的基金", payload["funds"])):
        if not rows:
            continue
        print(f"\n{title}")
        for row in rows:
            stats = row["stats"]
            if row.get("info"):          # 恐惧与贪婪指数是 0~100 的读数，变化按点数报，不按百分比
                points = (row["info"].get("changes") or {}).get("前一日")
                change = "—" if points is None else f"{points:+.1f}"
            else:
                change = f"{stats['pct_1d']:+.2f}%" if stats.get("pct_1d") is not None else "—"
            last = "—" if not stats else (f"{stats['last']:.1f}" if row.get("info") else f"{stats['last']:g}")
            print("  " + _pad(row["name"], 36) + _pad(STATUS_TEXT[row["status"]], 7)
                  + _pad(row["dates"][-1] if row["dates"] else "—", 12) + _pad(last, 11) + change)

    # 离线模式下"用缓存"是预期状态，只报真正没有数据的；基金的方向指数没取到也要报
    statuses = ("error",) if offline else ("stale", "error")
    problems = [(row["name"], row["message"]) for row in payload["indices"] + payload["funds"]
                if row["status"] in statuses]
    problems += [(f"{row['name']} 的参考指数 {row['index']['name']}", row["index"]["message"])
                 for row in payload["funds"] if row.get("index") and row["index"]["status"] in statuses]
    if offline:
        print("\n离线模式：所有数据来自本地缓存，没有联网更新。")
    if problems:
        print("需要注意：" if offline else "\n需要注意：")
        for name, message in problems:
            print(f"  {name}：{message}")
    deferred = sum(1 for _, message in problems if DEFERRED in message)
    if deferred:
        print(f"\n还有 {deferred} 个品种的全量历史没拉：再运行一次 update 会接着拉（单次最多拉 {MAX_FULL_PER_RUN} 个）。")


# ---------------------------------------------------------------- probe

def cmd_probe() -> int:
    """从本机逐个实测数据源。"""
    rows = []

    def check(name: str, use: str, action) -> None:
        started = time.time()
        try:
            detail = action()
        except FetchError as e:
            rows.append((name, use, False, _short(e), time.time() - started))
        except Exception as e:          # 解析出错之类：报告出来，别让后面的检查也跑不了
            rows.append((name, use, False, f"{type(e).__name__}: {e}", time.time() - started))
        else:
            rows.append((name, use, True, detail, time.time() - started))

    def kline_sample() -> str:
        name, bars = eastmoney.kline("100.NDX", _years_ago(1).strftime("%Y%m%d"))
        return f"{name}：{len(bars)} 根日K，最新 {bars[-1].date} 收 {bars[-1].close:g}"

    def uup_sample() -> str:
        name, bars = eastmoney.kline("107.UUP", _years_ago(1).strftime("%Y%m%d"))
        return f"{name}：{len(bars)} 根日K，最新 {bars[-1].date} 收 {bars[-1].close:g}"

    def recent_sample() -> str:
        bars = fund.nav_recent("161725", 5)
        return f"招商中证白酒：{len(bars)} 条，最新 {bars[-1].date} 净值 {bars[-1].close}"

    def history_sample() -> str:
        name, bars = fund.nav_history("161725")
        return f"{name}：{len(bars)} 条，{bars[0].date} 至 {bars[-1].date}"

    def profile_sample() -> str:
        info = fund.profile("161725")
        if not info.get("基金全称"):
            raise FetchError("档案页里没有基金信息")
        return f"{info.get('基金类型') or '类型未知'}，跟踪标的：{info.get('跟踪标的') or '—'}"

    def fund_search_sample() -> str:
        hits = fund.search_fund("005827")
        return f"“005827” → {hits[0]['name']}" if hits else "没有搜到 005827"

    def index_sample() -> str:
        hit = resolve.find_index("中证白酒")
        if not hit:
            raise FetchError("没有解析出“中证白酒”")
        return f"“中证白酒” → {hit['name']}（{hit['id']}）"

    def cnn_sample() -> str:
        vix_bars, _, info = cnn.fetch_all()
        return (f"VIX：{len(vix_bars)} 条，最新 {vix_bars[-1].date} 收 {vix_bars[-1].close:g}；"
                f"恐惧与贪婪 {info['score']:.0f}（{info['rating']}）")

    def fred_sample() -> str:
        # 走 _fred_vix 而不是直接请求：把结果记进 status.json，紧接着的 update 不用再白等一次超时
        proxy = config.load().get("proxy")
        bars = _fred_vix(proxy, force=True)
        return f"VIXCLS：{len(bars)} 条，最新 {bars[-1].date} 收 {bars[-1].close:g}（经代理 {proxy}）"

    check("东方财富 日K线", "指数 / 商品 / 汇率 / 债券", kline_sample)
    check("东方财富 证券搜索", "指数名称 → 行情代码", index_sample)
    check("东方财富 美股ETF", "美元指数 UUP", uup_sample)
    check("天天基金 净值增量", "基金每日净值", recent_sample)
    check("天天基金 净值全量", "基金历史净值", history_sample)
    check("天天基金 基金档案", "基金 → 跟踪指数", profile_sample)
    check("天天基金 基金搜索", "按名称找基金", fund_search_sample)
    check("CNN 财经", "VIX 收盘价 + 恐惧与贪婪指数", cnn_sample)
    if config.load().get("proxy"):
        check("FRED", "更长的 VIX 历史（经代理）", fred_sample)

    print(_pad("数据源", 20) + _pad("用途", 30) + _pad("结果", 8) + _pad("耗时", 8) + "说明")
    for name, use, ok, detail, seconds in rows:
        print(_pad(name, 20) + _pad(use, 30) + _pad("可用" if ok else "不可用", 8) + _pad(f"{seconds:.1f}s", 8) + detail)

    cnn_ok = next(row[2] for row in rows if row[0] == "CNN 财经")
    print("\nVIX " + ("可用：来自 CNN，近一年的每日收盘价。" if cnn_ok
                     else "不可用：看板上会显示“暂无数据”，不会用别的数据替代。"))
    return 0 if all(row[2] for row in rows) else 1


# ---------------------------------------------------------------- 自选管理

def cmd_search(keyword: str) -> int:
    hits = fund.search_fund(keyword)
    if not hits:
        print(f"没有找到和“{keyword}”相关的基金")
        return 1
    print(f"和“{keyword}”相关的基金（用代码添加：python review.py add <代码>）：")
    for hit in hits[:15]:
        print("  " + _pad(hit["code"], 9) + _pad(hit["name"], 34) + hit["type"])
    return 0


def fund_add(cfg: dict, keyword: str, index: str | None = None) -> tuple[bool, str, list, dict | None]:
    """加入基金：识别名称/代码，映射方向指数，净值与方向指数历史立即入缓存。

    返回 (ok, 提示, 候选列表, 新条目)。候选列表非空表示匹配到多只，需用代码指定。
    """
    keyword = keyword.strip()
    if not re.fullmatch(r"\d{6}", keyword):
        hits = fund.search_fund(keyword)
        if len(hits) == 1:
            keyword = hits[0]["code"]
        elif hits:
            return False, f"“{keyword}”匹配到多只基金，请用代码指定", hits, None
        else:
            return False, f"没有找到基金“{keyword}”", [], None
    if any(f["code"] == keyword for f in cfg["funds"]):
        return False, f"{keyword} 已经在自选里了", [], None
    try:
        name, bars = fund.nav_history(keyword)
    except FetchError as e:
        return False, f"没有找到基金 {keyword}：{_short(e)}", [], None
    store.save(f"fund.{keyword}", bars)              # 历史立即入缓存，看板马上有数据
    try:
        info = fund.profile(keyword)
    except FetchError:
        info = {}
    ref = resolve.resolve_fund_index(keyword, index, info)
    if ref:
        try:
            _, ibars = eastmoney.kline(ref["id"], _years_ago(KLINE_YEARS).strftime("%Y%m%d"))
            store.save(ref["id"], ibars)
        except FetchError:
            pass                                     # 方向指数拉取失败不阻塞添加，下次 update 再补
    entry = {"code": keyword, "name": name, "type": info.get("基金类型", ""), "index": ref}
    cfg["funds"].append(entry)
    config.save(cfg)
    msg = f"已添加 {name}（{keyword}）" + (f"，{entry['type']}" if entry["type"] else "")
    if ref:
        msg += f"；方向指数：{ref['name'] or ref['id']}（{ref['how']}）"
    else:
        msg += "；未自动找到方向指数，可 review.py set-index 手动指定"
    return True, msg, [], entry


def cmd_add(keyword: str, index: str | None = None) -> int:
    ok, msg, candidates, _ = fund_add(config.load(), keyword, index)
    if candidates:
        print("匹配到多只基金，请用代码添加：")
        for h in candidates[:10]:
            print("  " + _pad(h["code"], 9) + h["name"] + " " + h.get("type", ""))
        return 1
    print(msg)
    return 0 if ok else 1


def _find_fund(cfg: dict, code: str) -> dict | None:
    return next((f for f in cfg["funds"] if f["code"] == code), None)


def fund_remove(cfg: dict, code: str) -> tuple[bool, str]:
    entry = _find_fund(cfg, code)
    if not entry:
        return False, f"自选里没有 {code}"
    cfg["funds"].remove(entry)
    config.save(cfg)
    return True, f"已移除 {entry.get('name') or code}（{code}）"


def cmd_remove(code: str) -> int:
    ok, msg = fund_remove(config.load(), code)
    print(msg)
    return 0 if ok else 1


def cmd_set_index(code: str, value: str) -> int:
    """手动指定（或用 none 清除）基金的方向指数。value 可以是指数名称或行情代码。"""
    cfg = config.load()
    entry = _find_fund(cfg, code)
    if not entry:
        print(f"自选里没有 {code}")
        return 1
    if value.lower() in ("none", "无", "-"):
        entry["index"] = None
    else:
        ref = resolve.resolve_fund_index(code, manual=value)
        if not ref:
            print(f"没有解析出“{value}”对应的指数。可以换一种叫法，或直接给行情代码（如 1.000300）。")
            return 1
        entry["index"] = ref
    config.save(cfg)
    ref = entry["index"]
    print(f"{entry.get('name') or code} 的方向指数：" + (f"{ref['name'] or ref['id']}" if ref else "无"))
    return 0


def _find_index_item(cfg: dict, keyword: str) -> dict | None:
    """按行情代码或名称找参考指标项。"""
    kw = keyword.strip().lower()
    return next((i for i in cfg["indices"]
                 if i["id"].lower() == kw or i.get("name", "").lower() == kw), None)


def group_add(cfg: dict, name: str) -> tuple[bool, str]:
    """新增分类。命令行和网页服务共用这套增删改逻辑。"""
    name = (name or "").strip()
    if not name:
        return False, "分类名不能为空"
    existing = {i.get("group") or "其它" for i in cfg["indices"]} | set(cfg.get("groups") or [])
    if name in existing:
        return False, f"分类“{name}”已经存在"
    cfg.setdefault("groups", []).append(name)
    config.save(cfg)
    return True, f"已新增分类“{name}”（当前为空）"


def cmd_add_group(name: str) -> int:
    ok, msg = group_add(config.load(), name)
    print(msg + ("" if not ok or "当前为空" not in msg else
                 f"。放入指数：python review.py add-index 指数名或代码 --group {name.strip()}"))
    return 0 if ok else 1


def group_delete(cfg: dict, name: str) -> tuple[bool, str]:
    name = (name or "").strip()
    members = [i for i in cfg["indices"] if (i.get("group") or "其它") == name]
    if name not in (cfg.get("groups") or []) and not members:
        return False, f"分类“{name}”不存在"
    for i in members:
        i["group"] = "其它"
    cfg["groups"] = [g for g in (cfg.get("groups") or []) if g != name]
    config.save(cfg)
    return True, f"已删除分类“{name}”" + (f"，类内 {len(members)} 个指数移到了“其它”" if members else "")


def cmd_del_group(name: str) -> int:
    ok, msg = group_delete(config.load(), name)
    print(msg)
    return 0 if ok else 1


def index_add(cfg: dict, keyword: str, group: str | None = None, valuation: str | None = None,
              style: str | None = None, name: str | None = None) -> tuple[bool, str, list]:
    """把指数加入参考指标：解析行情代码、拉历史并立即写入缓存，让看板马上有数据。

    匹配到多个指数时返回 (False, 提示, 候选列表)。
    """
    hits = [h for h in eastmoney.search(keyword)
            if h["type"] == "指数" and re.match(r"^\d+\.[A-Za-z0-9]+$", h.get("quote_id") or "")]
    exact = [h for h in hits if keyword.strip().lower() in (h["code"].lower(), h["name"].lower())]
    if exact:
        chosen = exact[0]
    elif len(hits) == 1:
        chosen = hits[0]
    elif hits:
        return False, f"“{keyword}”匹配到多个指数，请换更精确的名称或直接用行情代码", hits
    else:
        return False, f"没有找到指数“{keyword}”", []
    qid = chosen["quote_id"]
    if any(i["id"] == qid for i in cfg["indices"]):
        return False, f"{chosen['name']}（{qid}）已经在参考指标里了", []
    try:
        official, bars = eastmoney.kline(qid, _years_ago(KLINE_YEARS).strftime("%Y%m%d"))
    except FetchError as e:
        return False, f"该指数取不到行情，没有添加：{_short(e)}", []
    store.save(qid, bars)                # 立即写入缓存：看板重生成时这张卡就有数据
    group = (group or "其它").strip()
    groups = cfg.setdefault("groups", [])
    if group not in groups:
        groups.append(group)
    item = {"id": qid, "name": name or chosen["name"] or official, "group": group}
    if style:
        item["style"] = style
    if valuation:
        item["valuation"] = valuation
    cfg["indices"].append(item)
    config.save(cfg)
    return True, f"已添加 {item['name']}（{qid}）→ 分类“{group}”", []


def cmd_add_index(keyword: str, group: str | None, valuation: str | None,
                  style: str | None, name: str | None) -> int:
    ok, msg, candidates = index_add(config.load(), keyword, group, valuation, style, name)
    if candidates:
        print(msg)
        for h in candidates[:10]:
            print("  " + _pad(h["name"], 22) + h["quote_id"])
        return 1
    print(msg)
    return 0 if ok else 1


def index_remove(cfg: dict, keyword: str) -> tuple[bool, str]:
    item = _find_index_item(cfg, keyword)
    if not item:
        return False, f"参考指标里没有“{keyword}”"
    cfg["indices"].remove(item)
    config.save(cfg)
    return True, f"已移除 {item.get('name') or item['id']}（{item['id']}）"


def cmd_remove_index(keyword: str) -> int:
    ok, msg = index_remove(config.load(), keyword)
    print(msg)
    return 0 if ok else 1


def index_move(cfg: dict, keyword: str, direction: str) -> tuple[bool, str]:
    """指数在分类内上移 / 下移一位（即翻页顺序）。"""
    item = _find_index_item(cfg, keyword)
    if not item:
        return False, f"参考指标里没有“{keyword}”"
    group = item.get("group") or "其它"
    same = [i for i, x in enumerate(cfg["indices"]) if (x.get("group") or "其它") == group]
    pos = same.index(cfg["indices"].index(item))
    j = pos - 1 if direction == "up" else pos + 1
    if j < 0:
        return False, "已经在该分类的第一个了"
    if j >= len(same):
        return False, "已经在该分类的最后一个了"
    a, b = same[pos], same[j]
    other = cfg["indices"][b]              # 先记下相邻的成员，再交换
    cfg["indices"][a], cfg["indices"][b] = cfg["indices"][b], cfg["indices"][a]
    config.save(cfg)
    return True, f"已{'上移' if direction == 'up' else '下移'}：{item.get('name') or item['id']}，与 {other.get('name') or other['id']} 交换了位置"


def cmd_move_index(keyword: str, direction: str) -> int:
    ok, msg = index_move(config.load(), keyword, direction)
    print(msg)
    return 0 if ok else 1


def index_set_group(cfg: dict, target: str, group: str) -> tuple[bool, str]:
    """把指数移到指定分类。分类不存在时自动创建。"""
    item = _find_index_item(cfg, target)
    if not item:
        return False, f"参考指标里没有“{target}”。用 list 可以查看已有的行情代码和名称"
    before = item.get("group") or "其它"
    item["group"] = group
    groups = cfg.setdefault("groups", [])
    if group not in groups:
        groups.append(group)
    config.save(cfg)
    return True, f"{item.get('name') or item['id']}：{before} → {group}"


def index_reorder(cfg: dict, group: str, ids: list) -> tuple[bool, str]:
    """按给定顺序重排某分类内的指数（网页拖动排序用）。"""
    members = [x for x in cfg["indices"] if (x.get("group") or "其它") == group]
    want = [str(i) for i in ids]
    if sorted(want) != sorted(x["id"] for x in members):
        return False, "顺序数据与该分类的成员不一致，请刷新页面后重试"
    by_id = {x["id"]: x for x in members}
    positions = [i for i, x in enumerate(cfg["indices"]) if (x.get("group") or "其它") == group]
    for k, pos in enumerate(positions):
        cfg["indices"][pos] = by_id[want[k]]
    config.save(cfg)
    return True, f"已调整“{group}”内顺序"


def cmd_set_group(target: str, group: str) -> int:
    ok, msg = index_set_group(config.load(), target, group)
    print(msg)
    if ok:
        print("下次运行 update 后看板按新分类显示。分类在标签栏上的先后，取决于它在配置里第一次出现的顺序")
    return 0 if ok else 1


def cmd_list() -> int:
    cfg = config.load()
    print("我的基金")
    for entry in cfg["funds"]:
        ref = entry.get("index")
        target = f"→ {ref['name'] or ref['id']}（{ref['how']}）" if ref else "→ 未映射指数"
        print("  " + _pad(entry["code"], 9) + _pad(entry.get("name", ""), 36) + target)
    if not cfg["funds"]:
        print("  （空）用 python review.py add <代码或名称> 添加")
    print("参考指标（按分类；add-group/del-group 管分类，add-index/remove-index 管成员，move-index 排序）")
    groups_list = list(cfg.get("groups") or [])
    for item in cfg["indices"]:
        g = item.get("group") or "其它"
        if g not in groups_list:
            groups_list.append(g)
    for group in groups_list:
        members = [i for i in cfg["indices"] if (i.get("group") or "其它") == group]
        print("  " + group + f"（{len(members)} 个）")
        for item in members:
            print("      " + _pad(item["id"], 13) + item.get("name", ""))
        if not members:
            print("      （空）")
    if cfg.get("proxy"):
        print(f"代理：{cfg['proxy']}（用于取更长的 VIX 历史）")
    return 0
