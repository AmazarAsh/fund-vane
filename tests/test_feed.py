"""博主动态（feed）纯函数的离线单元测试：python -m unittest discover tests -v"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fundreview import config, feed


class TestFeed(unittest.TestCase):
    def test_is_enabled(self):
        self.assertFalse(feed.is_enabled({}))
        self.assertFalse(feed.is_enabled({"feed": {"enabled": True}}))          # 没配博主
        self.assertFalse(feed.is_enabled({"feed": {"enabled": False, "bili_creators": ["1"]}}))
        self.assertTrue(feed.is_enabled({"feed": {"enabled": True, "bili_creators": ["20813884"]}}))
        self.assertTrue(feed.is_enabled({"feed": {"enabled": True, "xhs_creators": ["x"]}}))

    def test_config_passthrough(self):
        # config.load 是白名单式的，feed 段必须被放行（否则看板永远显示未启用）
        original = config.PATH
        try:
            with tempfile.TemporaryDirectory() as tmp:
                config.PATH = Path(tmp) / "watchlist.json"
                config.PATH.write_text('{"feed": {"enabled": true, "bili_creators": ["1"]}}', encoding="utf-8")
                cfg = config.load()
                self.assertEqual(cfg["feed"], {"enabled": True, "bili_creators": ["1"]})
                self.assertTrue(feed.is_enabled(cfg))
        finally:
            config.PATH = original

    def test_load_missing_or_broken(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "no_feed.json"
            with patch.object(feed, "result_path", return_value=missing):
                self.assertIsNone(feed.load({"feed": {}}))          # 没拉过 → None，不报错
            broken = Path(tmp) / "feed.json"
            broken.write_text("not json", encoding="utf-8")
            with patch.object(feed, "result_path", return_value=broken):
                self.assertIsNone(feed.load({"feed": {}}))          # 文件损坏 → None，不报错


if __name__ == "__main__":
    unittest.main()
