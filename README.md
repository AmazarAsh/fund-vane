# FundVane · 基金每日复盘看板

> 本地可交互看板：场外基金净值、参考指数 K 线、VIX / 恐惧贪婪 / 指数估值分位、200 日线趋势信号。
> A local dashboard for reviewing your fund watchlist, with VIX / fear & greed gauges, index valuation percentiles and 200-DMA trend signals.

一条命令拉数据，在浏览器里看的本地看板：

- **我的基金**：场外基金的净值走势 + 均线（5/10/20/60/120/250 日可勾选），以及每只基金对应方向指数的真实 K 线
- **参考指标**：VIX 恐慌指数、恐惧与贪婪指数、美股三大指数、沪深300 / 创业板指 / 恒生指数 / 恒生科技、离岸人民币、COMEX 黄金、WTI 原油等
- **博主动态**（第二个 sheet）：借助 [MediaCrawler](https://github.com/NanmiCoder/MediaCrawler) 拉取你关注的小红书博主、B站UP主最近几天的笔记/视频，带摘要和原文链接（见下方「博主动态」章节）

生成的 `dashboard.html` 是单个文件，图表库放在本地，**不联网也能打开**。

## 快速开始

```
双击 serve.cmd                   = 启动本地服务并自动打开看板（页面上可直接管理，见下文）
                                   启动后会自动在后台刷新一次全部数据，完成后打开的页面会自动更新为最新
review.cmd update                = 只刷新全部数据（页面上点 ⟳ 也一样）
review.cmd feed                  = 只刷新博主动态
review.cmd add 161725            把基金加入自选（也可以直接给名称，会列出候选）
review.cmd list                  查看自选
```

环境已经装好（项目自带的 `.venv`）。换电脑或克隆本仓库后，从零开始：

```
git clone https://github.com/AmazarAsh/fund-vane.git
cd fund-vane
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt   # macOS/Linux: .venv/bin/pip
copy watchlist.example.json watchlist.json      # macOS/Linux: cp
python review.py update                         # 首次需运行两三次拉齐历史（见下方限流说明）
review.cmd serve                                # Windows 便捷入口；macOS/Linux: python review.py serve
```

`review.cmd` 是 Windows 便捷入口；macOS / Linux 直接用 `python review.py <命令>`，功能完全一致。

## 命令

| 命令 | 作用 |
|---|---|
| `review.cmd` 或 `review.cmd update` | 拉数据、生成看板并打开 |
| `review.cmd update --no-open` | 只生成，不打开浏览器 |
| `review.cmd update --offline` | **不联网**，只用本地缓存重新生成看板 |
| `review.cmd update --full` | 放弃增量，全量重拉（一次最多拉 8 个品种，见"限流"一节） |
| `review.cmd search 关键词` | 按名称、代码或拼音首字母搜基金 |
| `review.cmd add 代码或名称` | 加入自选，自动识别类型并映射方向指数；`--index 名称` 可手动指定 |
| `review.cmd remove 代码` | 移出 |
| `review.cmd set-index 代码 指数名或代码` | 手动指定 / 覆盖方向指数；写 `none` 清除 |
| `review.cmd set-group 100.HSI 港股` | 给参考指标改分类（分类名自己定，看板上按它分组） |
| `review.cmd add-group 医药` | 新增一个分类（可以为空） |
| `review.cmd del-group 医药` | 删除分类（类内指数自动移到"其它"，不丢数据） |
| `review.cmd add-index 红利低波 --group 医药` | 把指数加入参考指标（自动解析行情代码；可选 `--style line`、`--valuation pe/pb/dv`、`--name 自定义名`） |
| `review.cmd remove-index 100.HSI` | 从参考指标移除指数 |
| `review.cmd move-index 100.HSI up` | 指数在分类内上移 / 下移一位（`up` / `down`） |
| `review.cmd serve` | **本地服务模式**：在看板页面上直接新增/删除分类和指数、排序、一键更新（详见下文） |
| `review.cmd probe` | 从本机逐个实测数据源，排障时用 |

## 看板怎么用

每张图上方是一排控件：

- **区间**：1月 / 3月 / 6月 / 1年 / 3年 / 全部
- **日K / 周K**：周 K 由日 K 合成
- **MA5 … MA250**：勾选要显示的均线
- **滚轮**缩放，**按住拖动**平移，底部滑块选区间，鼠标悬停看数值
- 基金卡片多两组：**走势 / K线**、**复权净值 / 单位净值**；基金图和它下方的参考指数图区间联动
- **分类**：参考指标按配置里的 `group` 分类（名字自己起），一行两个分类、每类一次显示一张，用类名右侧的 ‹ › 箭头切换；**拖动类名**可调整分类先后，记在浏览器里，下次打开保持
- **放大**：卡片右上角"放大"弹出一个浮在页面上的窗口（背景模糊），← / → 翻看上一张 / 下一张，Esc 或点窗口外关闭；地址 `#分类名/指标名` 可直接打开某张
- **叠加 VIX**：除恐慌指数自己的两张图外，每张图都能勾选 VIX，把同期的恐慌指数画在右侧独立刻度上（VIX 没有读数的日期沿用最近收盘）
- **估值分位条**：每个有估值数据的指数卡片下有一条"当前值 + 四段分位进度条 + 分位标记"（数据来自蛋卷基金）。指标按指数类型自动选择：红利/股息/低波类用**股息率**，科创/双创/北证类用**市净率**，其余用**市盈率**（蛋卷自己标记了该用哪个的优先按它标）；也可在 watchlist.json 里给该项加 `"valuation": "pe" / "pb" / "dv"` 手动指定。分位四档：**≤20% 低估（绿）、20-50% 合理偏低（浅绿）、50-80% 合理偏高（黄）、≥80% 高估（红）**。股息率的分位蛋卷没有提供，由本地逐日累积（股息率越高越低估），攒满 60 天后显示，之前显示"分位累积中"
- **右侧信号栏**：市场信号速读——VIX 恐慌条（沸腾/正常/恐慌三段，红→绿过渡，指针标记当前值；按反向读法：高恐慌=潜在风险已释放、低沸腾=市场过热宜止盈）、纳指100 收在 200 日均线上方与否（多头趋势判断）、美元指数收在 200 日均线下方与否（美元强弱的资金面含义），每项下有一行说明小字；窄窗口时信号栏自动移到页面顶部横排

红涨绿跌。顶部"数据截至"标明每个市场最新数据的日期。

**关于基金的"K线"**：场外基金每天只公布一个净值，没有盘中高低价，所以不存在真正的 K 线。基金图里的"K线"是由日涨跌推导的简化蜡烛（开 = 前一日净值），只表达当天涨还是跌；想看真正的 K 线，看旁边的"参考指数"。

## 数据来源与现状

| 数据 | 来源 | 状态 |
|---|---|---|
| 场外基金净值（全量 + 增量）、档案、搜索 | 天天基金 | 可用 |
| 指数 / 商品 / 汇率 / 美债收益率的日 K 线 | 东方财富 | 可用，但有限流（见下） |
| VIX 恐慌指数 | CNN 财经 | 可用，不用代理。只有近一年，本地缓存会逐日累积 |
| 恐惧与贪婪指数 | CNN 财经 | 可用，近一年的每日读数（0 极度恐惧 ~ 100 极度贪婪） |
| 指数估值（市盈率 / 市净率 / 股息率及历史分位） | 蛋卷基金（雪球旗下） | 可用，覆盖 A股 / 港股主要指数、纳指100 和标普500；无覆盖的品种（商品、汇率、VIX 等）不显示估值条 |
| 美元指数(UUP) | 东方财富（美股行情） | 可用。美元指数现货没有公开日线数据源，用跟踪它的美股 ETF **UUP** 代替：走势与美元指数一致，数值是 ETF 价格而非指数点数 |
| 美元指数实时价 | 腾讯财经（whUSDX） | 可用但看板未使用：腾讯外汇只有实时报价、没有日 K 历史 |

**关于 VIX 的来源**：东方财富没有这个品种；CBOE 的公开 CSV 已关闭；新浪、腾讯、雪球已不再提供；investing.com 对脚本直接返回 403。现在用的是 CNN 恐惧与贪婪指数接口里的 `market_volatility_vix` 分项，数值就是 VIX 每个交易日的收盘价。日期口径用它同一接口里的标普 500 分项和东方财富的收盘价逐位核对过，一致；VIX 数值本身没有第二个独立来源可以逐位比对。配了代理时会优先用 FRED（历史更长），连不上再退回 CNN。

恐惧与贪婪指数和 VIX 不是一回事：VIX 是期权市场隐含的波动率，恐惧与贪婪是 CNN 用 7 个指标（动量、涨跌家数、看跌看涨期权比、波动率、垃圾债需求、避险需求等）合成的情绪读数。

**基金 → 方向指数的映射**：优先用基金档案里的"跟踪标的"；指数基金、ETF 联接、QDII 都能自动对上。主动管理型基金没有跟踪标的，只有当业绩比较基准里某只指数占比过半时才映射，否则留空，可以用 `set-index` 手动指定。

## 页面上直接管理

看板上的管理按钮**始终显示**（每个分类标题右侧的 排序 / ＋指数 / 删分类、卡片右上角的 移除、信号栏顶部的 ⟳ 更新数据、"参考指标"旁的 ＋ 分类）：

- **双击 `serve.cmd`**（或运行 `review.cmd serve`）：启动本地服务并自动打开看板——所有操作**直接生效**——改 watchlist.json、拉新指数历史、即时重建看板
- 弹出的黑色窗口就是服务本身：保持开着；不用了关掉窗口（或 Ctrl+C）即停止

各按钮功能：

- **＋ 分类**（"参考指标"标题旁）：新增一个分类
- **＋指数 / 排序 / 删分类**（每个分类标题右侧）：＋指数往该分类加入指数（输入名称或行情代码，自动解析并拉取历史）；**排序**打开拖动排序浮窗，每行右侧的 ≡ 是拖动手柄，拖完松手即保存；删分类是两段式确认（类内指数自动移到"其它"）
- **移除**（每张卡片右上角）：从参考指标移除该指数（两段式确认）
- **⟳ 更新数据**（信号栏顶部）：一键在线更新全部数据，完成后页面自动刷新；serve 启动时也会自动在后台刷新一次，页面每 45 秒对一次版本、有新数据自动刷新自己

服务只监听本机（127.0.0.1），别的机器访问不到。

## 东方财富的限流（重要）

东方财富的 K 线接口对请求频率很敏感：**短时间内连续请求十来次就会直接断开连接，并且一封就是半小时以上**。被拒时已有的缓存不受影响，看板照常生成，只是缺的品种会显示"更新失败，显示缓存至某日"。

工具做了几层保护：

- 对这个接口每次请求间隔 4 秒
- 两小时内更新过的品种不再重复请求，连续运行 `update` 不会反复轰它
- **单次运行最多给 8 个品种拉全量历史**，其余的提示"再运行一次 update 会接着拉"
- 一旦被拒，1 小时内不再请求这个接口（避免越请求封得越久）

所以**第一次使用需要运行两三次 `update`** 才能把所有品种的历史拉齐。如果提示被拒了，等一小时左右再运行就行；期间想看看板，用 `update --offline`。

## 配置 watchlist.json

```json
{
  "proxy": null,
  "ma": [5, 10, 20, 60],
  "funds": [
    { "code": "161725", "name": "招商中证白酒指数(LOF)A", "type": "指数型-股票",
      "index": { "id": "0.399997", "name": "中证白酒", "how": "基金跟踪标的" } }
  ],
  "indices": [
    { "id": "100.NDX", "name": "纳斯达克(综合)", "group": "美股" },
    { "id": "133.USDCNH", "name": "离岸人民币", "group": "汇率与利率", "style": "line" }
  ]
}
```

- `proxy`：形如 `"http://127.0.0.1:7890"`，只用于连 FRED 取更长的 VIX 历史（CNN 不需要代理）
- `ma`：看板上默认勾选的均线
- `funds[]`：用 `add` / `remove` / `set-index` 维护，一般不用手改
- `indices[]`：`id` 是东方财富的行情代码，可以在 [quote.eastmoney.com](https://quote.eastmoney.com/center/gridlist.html#global_indices) 上查；`group` 是看板上的分类名（自己起，改分类也可以用 `set-group` 命令）；`style` 写 `"line"` 画折线，不写画 K 线
- `feed`：博主动态的配置，见下节

## 博主动态（小红书 / B站）

看板顶部的第二个 sheet。借助 [MediaCrawler](https://github.com/NanmiCoder/MediaCrawler)（需单独 clone **包含 feed 模式的版本**，本项目只通过命令行调用它，两者依赖互不干扰）拉取你关注博主最近几天的笔记/视频，**按日期分栏**、大图卡片展示；点开原文自动记**已读**（图上的已读标签可手动切换），徽章和日期头实时显示未读数，列表保留最近三个有动态的日期。

配置 watchlist.json：

```json
"feed": {
  "enabled": true,
  "crawler_home": "D:/path/to/MediaCrawler",
  "days": 3,
  "xhs_creators": ["https://www.xiaohongshu.com/user/profile/5f58bd99xxxx?xsec_token=ABxxxx&xsec_source=pc_user"],
  "bili_creators": ["https://space.bilibili.com/20813884", "20813884"]
}
```

- `crawler_home`：你本地 MediaCrawler 仓库的**绝对路径**（本项目通过命令行调用它）

- **B站博主**：space 主页链接或纯 UID 数字都行
- **小红书博主**：必须用浏览器打开博主主页后**复制完整地址**——链接里的 `xsec_token` 是它的通行证。**token 有时效**，过期后看板上会提示对应博主拉取失败。刷新办法二选一：在 MediaCrawler 目录里重跑发现工具，按名字自动找链接并核对昵称——
  `.venv/Scripts/python.exe -X utf8 tools/xhs_find_creators.py 博主名1 博主名2 ...`
  或手动在浏览器里打开博主主页复制地址更新配置
- `days`：往前看几个**自然日**（含今天，默认 3；days=3 就是今天/昨天/前天整天，不会随当前时刻把白天发的内容挤出窗口）

准备与拉取：

```
# 一次性准备 MediaCrawler（它自己的 Python 3.11+ 环境）：
cd <你的 MediaCrawler 目录>
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
.venv\Scripts\playwright install chromium

review.cmd feed    # 拉取并重建看板；也可以直接点页面右上角 ⟳ 更新数据
```

**拉取默认无窗口后台运行**，不打扰你。**首次拉取（或更换账号 / 登录态失效）需要扫码**：此时在 watchlist.json 的 feed 段临时加 `"headless": false` 跑一次（会弹浏览器显示二维码），扫完把这项删掉即可恢复后台模式；登录态保存在 MediaCrawler 的 `browser_data/` 里（换小红书账号就删 `browser_data/xhs_user_data_dir`，B站同理删 `bili_user_data_dir`）。MediaCrawler 默认用 Playwright 自带 Chromium，若你的机器安全策略拦它（如 Windows 智能应用控制），把它的 `config/base_config.py` 里 `BROWSER_CHANNEL` 设为 `"msedge"` 改用系统 Edge。拉取失败时看板会如实提示原因，不会用旧数据或别的数据冒充。

## 已知限制

- QDII 基金的净值晚一天公布；美股、黄金、原油的数据要到北京时间次日早晨才更新
- 数据来自公开接口，可能延迟或出错，仅供个人复盘参考，不构成投资建议
- 公开接口随时可能调整。某个源失效时，看板上对应的卡片会明确显示"暂无数据"或"显示缓存至某日"，不会用别的数据冒充

## 免责声明与数据来源

本项目仅为个人复盘工具：所有数据来自公开接口（东方财富、天天基金、蛋卷基金、CNN、腾讯财经、FRED），可能延迟、缺失或出错；页面内容不构成任何投资建议，使用本项目的一切后果自负。感谢各数据源的公开接口。

## 许可证

[MIT](LICENSE)，版权人 AmazarAsh。

## 目录结构

```
serve.cmd                  启动本地服务（双击即用，页面上直接管理）
review.cmd / review.py     命令行入口（update / add / serve 等，见上表）
watchlist.json             自选配置
fundreview/
  http.py                  请求：限速、重试、被拒后熔断
  sources/                 数据源：eastmoney.py、fund.py、cnn.py、danjuan.py、fred.py、vix.py
  server.py                本地服务模式（页面上直接增删/排序/更新）
  store.py                 本地缓存（data/ 下每个品种一个 CSV）
  indicators.py            均线、区间涨跌、回撤、复权净值
  resolve.py               基金 → 方向指数 的映射
  render.py + templates/   生成 dashboard.html
static/echarts.min.js      图表库（ECharts 5.6.0，已校验与 npm 官方一致）
tests/                     单元测试：python -m unittest discover tests -v
data/                      缓存，可以随时删掉重新拉
dashboard.html             生成的看板
```
