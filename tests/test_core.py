"""核心纯函数的离线单元测试：python -m unittest discover tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fundreview import indicators, resolve, store
from fundreview.model import Bar, bars_from_points


def bar(d, v, pct=0.0, note=""):
    return Bar(d, v, v, v, v, None, pct, note)


class TestIndicators(unittest.TestCase):
    def test_ma(self):
        self.assertEqual(indicators.ma([1, 2, 3, 4, 5, 6], 3), [None, None, 2.0, 3.0, 4.0, 5.0])
        self.assertEqual(indicators.ma([], 5), [])
        self.assertEqual(indicators.ma([1, 2], 1), [1.0, 2.0])

    def test_ret(self):
        self.assertAlmostEqual(indicators.ret([100, 110], 1), 10)
        self.assertIsNone(indicators.ret([100], 1))

    def test_adjusted_nav_no_dip_on_dividend(self):
        bars = [bar("2024-01-01", 1.0, 0), bar("2024-01-02", 1.1, 10),
                bar("2024-01-03", 1.05, 5, "分红：每份派0.05元"), bar("2024-01-04", 1.05, 0)]
        adj = indicators.adjusted_nav(bars)
        # 分红日复权净值平滑过渡，不出现 -4.5% 的假跳水
        self.assertEqual(len(adj), 4)
        for got, want in zip(adj, [1.0, 1.1, 1.155, 1.155]):
            self.assertAlmostEqual(got, want, places=10)

    def test_adjusted_nav_fallback_when_growth_missing(self):
        adj = indicators.adjusted_nav([bar("2024-01-01", 1.0, 0), bar("2024-01-02", 1.02, None)])
        self.assertEqual(adj, [1.0, 1.02])

    def test_summary_ytd_and_drawdown(self):
        bars = [bar("2025-12-31", 1.10, 0), bar("2026-01-05", 1.21, 10), bar("2026-01-06", 1.089, -10)]
        s = indicators.summary(bars)
        self.assertAlmostEqual(s["ytd"], -1.0)
        self.assertAlmostEqual(s["drawdown"], -10.0)


class TestModel(unittest.TestCase):
    def test_bars_from_points(self):
        bars = bars_from_points([("2026-01-01", 1.0, 1.0, ""), ("2026-01-02", 1.1, 10.0, "")])
        self.assertEqual((bars[0].open, bars[1].open), (1.0, 1.0))
        self.assertEqual((bars[1].high, bars[1].low), (1.1, 1.0))

    def test_relink_uses_prev_close(self):
        bars = [bar("2026-01-01", 1.0), bar("2026-01-02", 1.2)]
        relinked = __import__("fundreview.model", fromlist=["relink"]).relink(bars)
        self.assertEqual((relinked[1].open, relinked[1].close), (1.0, 1.2))


class TestStoreMerge(unittest.TestCase):
    def test_merge_overwrites_and_sorts(self):
        a = [bar("2026-11-24", 1.0), bar("2026-11-25", 1.1)]
        b = [bar("2026-11-25", 1.2), bar("2026-11-26", 1.3)]
        merged = store.merge(a, b)
        self.assertEqual([(x.date, x.close) for x in merged],
                         [("2026-11-24", 1.0), ("2026-11-25", 1.2), ("2026-11-26", 1.3)])


class TestResolve(unittest.TestCase):
    def test_benchmark_picks_majority_index(self):
        cases = {
            "沪深300指数收益率*60%+中债综合指数收益率*40%": ["沪深300指数"],
            "中债综合指数收益率*80%+沪深300指数收益率*20%": ["中债综合指数"],
            "沪深300指数收益率×45%+中证港股通综合指数收益率×35%+中债总指数收益率×20%": [],
        }
        for text, want in cases.items():
            self.assertEqual(resolve._benchmark_indexes(text), want, text)


if __name__ == "__main__":
    unittest.main()
