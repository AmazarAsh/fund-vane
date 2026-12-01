"""博主动态：调用 MediaCrawler 拉取关注博主近两日的小红书笔记 / B站视频。

MediaCrawler 是独立项目（自带 .venv 与 Playwright 登录态），本模块只负责：
把 watchlist.json 的博主列表写成请求 JSON → subprocess 调它的
`--type feed` 命令 → 读它写回的 data/feed.json 交给看板渲染。
MediaCrawler 没装好、没登录或超时都只返回明确错误，不用别的数据冒充。
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from . import store

FEED_TIMEOUT = 900      # 秒。首次运行要人工扫码登录，给足时间
_EXE = "python.exe" if os.name == "nt" else "python"


def feed_cfg(cfg: dict) -> dict:
    return cfg.get("feed") or {}


def is_enabled(cfg: dict) -> bool:
    """启用且至少配了一个博主才工作。"""
    f = feed_cfg(cfg)
    return bool(f.get("enabled") and (f.get("xhs_creators") or f.get("bili_creators")))


def result_path() -> Path:
    return store.DATA_DIR / "feed.json"


def _crawler_python(home: Path) -> str | None:
    """MediaCrawler 自己的 python（它目录下的 .venv）；没有则返回 None，改用 uv run。"""
    venv = home / ".venv" / ("Scripts" if os.name == "nt" else "bin") / _EXE
    return str(venv) if venv.is_file() else None


def _write_request(cfg: dict, platform: str) -> Path:
    """把博主列表、天数、输出路径写成 MediaCrawler 的请求 JSON。"""
    f = feed_cfg(cfg)
    req = {
        "days": int(f.get("days") or 3),
        "creators": f.get(f"{platform}_creators") or [],
        "output": str(result_path()),
    }
    path = Path(tempfile.gettempdir()) / f"fundvane_feed_{platform}.json"
    path.write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
    return path


def fetch(cfg: dict, platform: str) -> tuple[bool, str]:
    """调 MediaCrawler 拉一个平台的动态，结果由它写进 data/feed.json。"""
    home = Path(feed_cfg(cfg).get("crawler_home") or "")
    if not (home / "main.py").is_file():
        return False, f"找不到 MediaCrawler：watchlist.json 的 feed.crawler_home 现在是 {home}"
    py = _crawler_python(home)
    prefix = [py, "-X", "utf8"] if py else ["uv", "run"]
    cmd = prefix + ["main.py", "--platform", platform, "--type", "feed",
                    "--feed_request", str(_write_request(cfg, platform))]
    if feed_cfg(cfg).get("headless", True):            # 默认无窗口后台拉取；扫码登录那次在 watchlist 里临时关掉
        cmd += ["--headless", "true"]
    try:
        proc = subprocess.run(cmd, cwd=str(home), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=FEED_TIMEOUT)
    except FileNotFoundError:
        return False, "MediaCrawler 没有 .venv，系统也没有 uv，跑不了它"
    except subprocess.TimeoutExpired:
        return False, "超时：可能卡在扫码登录（首次要人工扫一次），或网络不通"
    if proc.returncode != 0:
        tail = ((proc.stderr or "") + (proc.stdout or ""))[-300:]
        return False, f"退出码 {proc.returncode}：{tail}"
    return True, "ok"


def refresh(cfg: dict) -> tuple[bool, str]:
    """依次拉取配置了博主的平台。全 OK 返回 True；单平台失败不挡另一个。"""
    labels = {"bili": "B站", "xhs": "小红书"}
    lines: list[str] = []
    ok_all = True
    for platform in ("bili", "xhs"):
        if not feed_cfg(cfg).get(f"{platform}_creators"):
            continue
        ok, msg = fetch(cfg, platform)
        ok_all = ok_all and ok
        lines.append(("" if ok else f"{labels[platform]}失败：") + (labels[platform] + "完成" if ok else msg))
    return ok_all, "；".join(lines)


def load(cfg: dict) -> dict | None:
    """读最近一次拉取的结果（不联网）。没拉过或文件损坏返回 None。"""
    try:
        return json.loads(result_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
