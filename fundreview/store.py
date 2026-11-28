"""本地缓存：每个品种一个 CSV，按日期增量合并。历史留在本地，源站改版也不会丢。"""
from __future__ import annotations

import csv
from pathlib import Path

from .model import Bar

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
_COLUMNS = ["date", "open", "high", "low", "close", "volume", "pct", "note"]


def path_for(key: str) -> Path:
    return DATA_DIR / (key.replace(".", "_") + ".csv")


def _num(text: str) -> float | None:
    return float(text) if text else None


def _text(value) -> str:
    return "" if value is None else format(value, ".10g")


def load(key: str) -> list[Bar]:
    path = path_for(key)
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        bars = [Bar(r["date"], _num(r["open"]), _num(r["high"]), _num(r["low"]), _num(r["close"]),
                    _num(r["volume"]), _num(r["pct"]), r.get("note") or "")
                for r in csv.DictReader(f) if r.get("date")]
    return bars


def save(key: str, bars: list[Bar]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = path_for(key)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(_COLUMNS)
        for b in bars:
            writer.writerow([b.date, _text(b.open), _text(b.high), _text(b.low), _text(b.close),
                             _text(b.volume), _text(b.pct), b.note])
    tmp.replace(path)      # 先写临时文件再替换，中断也不会留下半截缓存


def merge(old: list[Bar], new: list[Bar]) -> list[Bar]:
    """按日期合并，new 覆盖同一天的 old，返回按日期升序的新列表。"""
    by_date = {b.date: b for b in old}
    by_date.update({b.date: b for b in new})
    return [by_date[d] for d in sorted(by_date)]
