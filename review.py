"""命令行入口。所有命令见 --help；不带参数时默认执行 update。"""
import argparse
import sys

from fundreview import __version__, app


def main(argv=None) -> int:
    # Windows 控制台编码里没有的字符（个别符号、生僻字）不至于让整个程序崩掉
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(prog="review.py", description="基金每日复盘看板")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command")

    update = commands.add_parser("update", help="拉取数据并生成看板（不带参数时的默认命令）")
    update.add_argument("--no-open", action="store_true", help="只生成看板，不用浏览器打开")
    update.add_argument("--full", action="store_true", help="放弃增量，所有数据全量重拉")
    update.add_argument("--offline", action="store_true", help="不联网，只用本地缓存重新生成看板")
    update.set_defaults(action=lambda a: app.cmd_update(full=a.full, offline=a.offline, open_browser=not a.no_open))

    commands.add_parser("probe", help="从本机逐个实测数据源").set_defaults(action=lambda a: app.cmd_probe())

    search = commands.add_parser("search", help="按名称、代码或拼音首字母搜基金")
    search.add_argument("keyword")
    search.set_defaults(action=lambda a: app.cmd_search(a.keyword))

    add = commands.add_parser("add", help="把基金加入自选，自动识别类型并映射方向指数")
    add.add_argument("fund", help="6 位基金代码；也可以直接给名称，会列出候选")
    add.add_argument("--index", help="手动指定方向指数（名称或行情代码）")
    add.set_defaults(action=lambda a: app.cmd_add(a.fund, a.index))

    remove = commands.add_parser("remove", help="从自选移除基金")
    remove.add_argument("code")
    remove.set_defaults(action=lambda a: app.cmd_remove(a.code))

    set_index = commands.add_parser("set-index", help="手动指定基金的方向指数；写 none 表示清除")
    set_index.add_argument("code")
    set_index.add_argument("index")
    set_index.set_defaults(action=lambda a: app.cmd_set_index(a.code, a.index))

    set_group = commands.add_parser("set-group", help="给参考指标改分类（分类名自己定，看板上按分类做成标签页）")
    set_group.add_argument("target", help="参考指标的行情代码或名称，如 100.HSI 或 恒生指数")
    set_group.add_argument("group", help="分类名，如 港股")
    set_group.set_defaults(action=lambda a: app.cmd_set_group(a.target, a.group))

    add_group = commands.add_parser("add-group", help="新增一个分类（可以为空）")
    add_group.add_argument("name", help="分类名")
    add_group.set_defaults(action=lambda a: app.cmd_add_group(a.name))

    del_group = commands.add_parser("del-group", help="删除分类（类内指数移到“其它”，不会丢数据）")
    del_group.add_argument("name", help="分类名")
    del_group.set_defaults(action=lambda a: app.cmd_del_group(a.name))

    add_index = commands.add_parser("add-index", help="把指数加入参考指标（自动解析行情代码）")
    add_index.add_argument("keyword", help="指数名称或行情代码，如 红利低波 / 100.HSI")
    add_index.add_argument("--group", help="分类（默认 其它）")
    add_index.add_argument("--name", help="自定义显示名称")
    add_index.add_argument("--style", choices=["kline", "line"], help="K线 或 折线（默认 K线）")
    add_index.add_argument("--valuation", choices=["pe", "pb", "dv"], help="指定估值指标（默认自动）")
    add_index.set_defaults(action=lambda a: app.cmd_add_index(a.keyword, a.group, a.valuation, a.style, a.name))

    remove_index = commands.add_parser("remove-index", help="从参考指标移除指数")
    remove_index.add_argument("keyword", help="指数的行情代码或名称")
    remove_index.set_defaults(action=lambda a: app.cmd_remove_index(a.keyword))

    move_index = commands.add_parser("move-index", help="指数在分类内上移/下移一位")
    move_index.add_argument("keyword", help="指数的行情代码或名称")
    move_index.add_argument("direction", choices=["up", "down"], nargs="?", default="up", help="默认 up")
    move_index.set_defaults(action=lambda a: app.cmd_move_index(a.keyword, a.direction))

    commands.add_parser("list", help="查看自选和参考指标").set_defaults(action=lambda a: app.cmd_list())

    commands.add_parser("feed", help="刷新博主动态（小红书/B站，配置见 watchlist.json 的 feed 段）并重建看板").set_defaults(action=lambda a: app.cmd_feed())

    serve = commands.add_parser("serve", help="启动本地服务：在看板页面上直接新增/删除分类和指数、排序")
    serve.add_argument("--port", type=int, default=None, help="端口（默认 8765，被占用时自动换）")
    serve.set_defaults(action=lambda a: app.cmd_serve(a.port))

    args = parser.parse_args(argv)
    if not args.command:
        return app.cmd_update()
    try:
        return args.action(args)
    except KeyboardInterrupt:
        print("\n已中断")
        return 130


if __name__ == "__main__":
    sys.exit(main())
