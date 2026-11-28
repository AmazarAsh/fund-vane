"""把各品种的数据打包成 JSON，套进看板模板，生成一个离线可开的 dashboard.html。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = Path(__file__).with_name("templates") / "dashboard.html"
OUTPUT = ROOT / "dashboard.html"


def write(payload: dict) -> Path:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    # 内嵌进 <script> 时不能出现 </script>，换行 / 分隔符也要转义
    data = data.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    # 占位符用注释形式，免得和脚本里的 window.__DATA__ 撞名被一起替换掉
    html = (TEMPLATE.read_text(encoding="utf-8")
            .replace("/*__DASHBOARD_DATA__*/", data)
            .replace("__GENERATED__", payload["generated_at"]))
    OUTPUT.write_text(html, encoding="utf-8")
    return OUTPUT
