"""本地服务模式：静态看板 + 管理接口。

看板页面（http://127.0.0.1:端口/dashboard.html）上的"＋分类 / 删分类 / ＋指数 / 移除 / ↑↓"
按钮通过这里的 POST 接口修改 watchlist.json、拉取新指数的历史，并立即重新生成看板；
页面随后自动刷新。只监听本机，别的机器访问不到。
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import webbrowser

from . import app, config, render, store
from .http import FetchError

CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
                 ".csv": "text/csv", ".md": "text/markdown; charset=utf-8"}


def _dj():
    """蛋卷估值（每次重建页面时取一次，失败就出没有估值条的版本）。"""
    try:
        from .sources import danjuan
        return danjuan.fetch_valuations()
    except Exception:
        return None


def _rebuild() -> None:
    """用本地缓存 + 最新蛋卷估值重建看板页面。"""
    render.write(app.offline_payload(config.load(), _dj()))


# 同一时间只允许一次在线更新（后台自动更新和页面⟳共用这把锁）
UPDATE_LOCK = threading.Lock()


def _background_update() -> None:
    """启动后自动在后台刷新一次全部数据（基金/指数/博主动态），完成即重建看板。"""
    if not UPDATE_LOCK.acquire(blocking=False):
        return
    try:
        print("正在后台刷新数据（基金/指数/博主动态），完成后页面会自动更新…")
        app.cmd_update(full=False, offline=False, open_browser=False)
        print("后台数据刷新完成")
    except Exception as e:                       # 后台更新失败不影响看板使用
        print(f"后台数据刷新失败：{e}")
    finally:
        UPDATE_LOCK.release()


def _dashboard_mtime() -> float:
    try:
        return (store.ROOT / "dashboard.html").stat().st_mtime
    except OSError:
        return 0.0


class _Handler(BaseHTTPRequestHandler):
    server_version = "FundReview/1.0"

    def log_message(self, fmt, *args):      # 安静模式：不往控制台刷访问日志
        pass

    def _send(self, code: int, body, ctype: str = "application/json; charset=utf-8") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if ctype.startswith("text/html"):
            self.send_header("Cache-Control", "no-store")   # 看板每次增删后都会重新生成，别让浏览器用旧页
        self.end_headers()
        self.wfile.write(data)

    def _static(self, path: str) -> Path | None:
        rel = path.lstrip("/") or "dashboard.html"
        target = (store.ROOT / rel).resolve()
        if not target.is_relative_to(store.ROOT.resolve()) or not target.is_file():
            return None
        return target

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/data":
            return self._send(200, app.offline_payload(config.load(), _dj()))
        if path == "/api/version":
            # 页面每隔一会儿对一次看板文件的修改时间，变了就自动刷新自己
            return self._send(200, {"version": _dashboard_mtime()})
        target = self._static(path)
        if target:
            ctype = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
            return self._send(200, target.read_bytes(), ctype)
        return self._send(404, {"ok": False, "message": "not found"})

    def do_POST(self):
        path = urlsplit(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._send(400, {"ok": False, "message": "请求体不是 JSON"})
        try:
            cfg = config.load()
            if path == "/api/group/add":
                ok, msg = app.group_add(cfg, str(body.get("name") or ""))
            elif path == "/api/group/delete":
                ok, msg = app.group_delete(cfg, str(body.get("name") or ""))
            elif path == "/api/index/add":
                ok, msg, candidates = app.index_add(cfg, str(body.get("keyword") or ""),
                                                    body.get("group"), body.get("valuation"),
                                                    body.get("style"), body.get("name"))
                if candidates:
                    return self._send(200, {"ok": False, "message": msg, "candidates": candidates})
            elif path == "/api/index/remove":
                ok, msg = app.index_remove(cfg, str(body.get("id") or body.get("keyword") or ""))
            elif path == "/api/index/move":
                ok, msg = app.index_move(cfg, str(body.get("id") or ""), str(body.get("direction") or "up"))
            elif path == "/api/index/reorder":
                ok, msg = app.index_reorder(cfg, str(body.get("group") or ""), body.get("ids") or [])
            elif path == "/api/index/group":
                ok, msg = app.index_set_group(cfg, str(body.get("id") or ""), str(body.get("group") or ""))
            elif path == "/api/fund/add":
                ok, msg, candidates, _entry = app.fund_add(cfg, str(body.get("keyword") or ""), body.get("index"))
                if candidates:
                    return self._send(200, {"ok": False, "message": msg, "candidates": candidates})
            elif path == "/api/fund/remove":
                ok, msg = app.fund_remove(cfg, str(body.get("code") or body.get("keyword") or ""))
            elif path == "/api/update":
                if not UPDATE_LOCK.acquire(blocking=False):
                    return self._send(200, {"ok": False, "message": "已有一次更新在进行中（可能是启动时的自动刷新），等它完成后页面会自动更新"})
                try:
                    app.cmd_update(full=bool(body.get("full")), offline=False, open_browser=False)
                finally:
                    UPDATE_LOCK.release()
                return self._send(200, {"ok": True, "message": "已更新并重新生成看板"})
            else:
                return self._send(404, {"ok": False, "message": "not found"})
        except FetchError as e:
            return self._send(200, {"ok": False, "message": str(e)})
        if ok:
            _rebuild()
        return self._send(200, {"ok": ok, "message": msg})


def serve(port: int | None = None) -> int:
    port = port or 8765
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    except OSError:
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        httpd = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    _rebuild()                               # 启动时先用缓存重建一次页面，秒开
    url = f"http://127.0.0.1:{port}/dashboard.html"
    print(f"服务已启动：{url}（Ctrl+C 停止）")
    print("页面上的分类/指数增删、排序按钮会直接修改 watchlist.json 并重新生成看板")
    threading.Thread(target=_background_update, daemon=True).start()   # 后台自动刷新一次数据
    webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    return 0
