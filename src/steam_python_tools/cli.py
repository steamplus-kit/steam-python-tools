"""Unified command-line entry point for steam-python-tools."""

from __future__ import annotations

import argparse

from . import __version__
from .cloud_storage import run_clean, run_merge
from .cover_downloader import run_covers
from .library_analyzer import run_library_stats
from .price_tools import run_price
from .steam_tracker import run_blocked, run_delisted
from .steamdb_html import run as run_steamdb_html
from .store_scraper import run_appdetails, run_search


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="steam-python-tools",
        description="Steam 实用 Python 工具集：价格折扣分析、商店搜索与详情、绝版/锁区数据、游戏库画像、云存储分类与封面下载。",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_html = sub.add_parser("steamdb-html", help="解析本地保存的 SteamDB HTML 列表为 CSV")
    p_html.add_argument("inputs", nargs="+", help="HTML 文件或包含 HTML 文件的目录")
    p_html.add_argument("-o", "--output", help="输出 CSV 路径（单输入）或输出目录（多输入）")
    p_html.set_defaults(func=run_steamdb_html)

    p_price = sub.add_parser("price", help="查询 ITAD 价格概览、折扣历史与首次折扣到达天数")
    p_price.add_argument("appids", nargs="*", help="Steam AppID，支持空格或中英文逗号分隔")
    p_price.add_argument("--csv", action="append", help="包含 steam_id 列的 CSV 文件（可重复指定）")
    p_price.add_argument("--api-key", help="ITAD API Key（默认读取环境变量 ITAD_API_KEY）")
    p_price.add_argument("--country", default="CN", help="国家/地区代码，默认 CN")
    p_price.add_argument("--years", type=int, default=10, help="查询最近多少年的历史价格，0 表示不限制，默认 10")
    p_price.add_argument("--history", action="store_true", help="导出逐条折扣历史记录（默认导出首次折扣天数矩阵）")
    p_price.add_argument("--include-base", action="store_true", help="配合 --history 包含 0%% 原价记录")
    p_price.add_argument("--delay", type=float, default=0.2, help="每次历史查询之间的间隔秒数，默认 0.2")
    p_price.add_argument("-o", "--output", help="输出 CSV 文件路径（默认写入 out/ 目录）")
    p_price.set_defaults(func=run_price)

    p_cloud = sub.add_parser("cloud-storage", help="离线清理或合并 Steam 云存储 namespace JSON")
    cloud_sub = p_cloud.add_subparsers(dest="cloud_command", required=True)

    p_clean = cloud_sub.add_parser("clean", help="清理通知追踪、已删除占位与冲突字段")
    p_clean.add_argument("files", nargs="*", help="要清理的 JSON 文件（默认当前目录两个 namespace 文件）")
    p_clean.add_argument("-n", "--dry-run", action="store_true", help="仅预览统计，不写入文件")
    p_clean.add_argument("--no-backup", action="store_true", help="写入前不创建备份")
    p_clean.set_defaults(func=run_clean)

    p_merge = cloud_sub.add_parser("merge", help="将源文件中的 user-collections 分类合并到目标文件")
    p_merge.add_argument("--target", required=True, help="目标 namespace JSON（被覆盖方）")
    p_merge.add_argument("--source", required=True, help="源 namespace JSON（分类来源）")
    p_merge.add_argument("-o", "--output", help="输出路径（默认 target 同级 merged/ 目录）")
    p_merge.add_argument("--in-place", action="store_true", help="直接写回目标文件（仍默认先备份）")
    p_merge.add_argument("--no-backup", action="store_true", help="不创建备份文件")
    p_merge.add_argument("--preview", action="store_true", help="额外输出一份缩进格式的预览 JSON")
    p_merge.add_argument("-y", "--yes", action="store_true", help="跳过交互确认（脚本调用时使用）")
    p_merge.set_defaults(func=run_merge)

    p_covers = sub.add_parser("covers", help="从 SteamGridDB 下载 600x900 竖版封面到 Steam grid 目录")
    p_covers.add_argument("appids", nargs="*", help="Steam AppID，支持空格或中英文逗号分隔")
    p_covers.add_argument("--csv", action="append", help="包含 steam_id 列的 CSV 文件（可重复指定）")
    p_covers.add_argument("--api-key", help="SteamGridDB API Key（默认读取环境变量 SGDB_API_KEY）")
    p_covers.add_argument("--steam-path", help="Steam 安装目录（默认自动检测）")
    p_covers.add_argument("--user-id", help="SteamID3 账号目录名（userdata 下的数字目录）")
    p_covers.add_argument("--grid-dir", help="直接指定 grid 输出目录（优先于 --steam-path/--user-id）")
    p_covers.add_argument("--min-score", type=float, default=0.0, help="仅使用评分不低于该值的封面，默认 0")
    p_covers.add_argument("--styles", help="封面风格过滤，逗号分隔，如 alternate,material,no_logo")
    p_covers.add_argument("--overwrite", action="store_true", help="覆盖已有的自定义竖版封面")
    p_covers.add_argument("--dry-run", action="store_true", help="只查询不写入图片文件")
    p_covers.add_argument("--concurrency", type=int, default=6, help="最大并发请求数，默认 6")
    p_covers.set_defaults(func=run_covers)

    p_delisted = sub.add_parser("delisted", help="抓取或离线解析 steam-tracker 下架/绝版游戏列表")
    p_delisted.add_argument("--from-html", help="离线解析本地已保存的 delisted HTML 文件（跳过联网下载）")
    p_delisted.add_argument("--format", choices=["auto", "json", "csv"], default="auto", help="输出格式，默认根据扩展名判断")
    p_delisted.add_argument("--timeout", type=float, default=60.0, help="下载超时秒数，默认 60")
    p_delisted.add_argument("-o", "--output", default="out/steam_delisted_apps.json", help="输出文件路径，默认 out/steam_delisted_apps.json")
    p_delisted.set_defaults(func=run_delisted)

    p_blocked = sub.add_parser("blocked", help="抓取或合并 steam-tracker 锁区/禁售/区域特供游戏列表")
    p_blocked.add_argument("--category-ids", default="3,20", help="API 过滤的 category_id，逗号分隔（3=禁购，20=封禁），默认 3,20")
    p_blocked.add_argument("--skip-api", action="store_true", help="跳过 API 数据源")
    p_blocked.add_argument("--from-api-json", help="从本地 JSON 文件读取 API 响应（离线模式）")
    p_blocked.add_argument("--regional-url", help="可选：指定你自己的 steam-tracker 分类列表页 URL（如 category 10 区域特供）")
    p_blocked.add_argument("--regional-html", help="可选：本地保存的区域特供 HTML 文件")
    p_blocked.add_argument("--manual-csv", action="append", help="人工补充的 CSV 文件（需含 appid 列，可选 name/category 列），可重复指定")
    p_blocked.add_argument("--manual-category", default="manual", help="manual-csv 默认分类名称，默认 manual")
    p_blocked.add_argument("--manual-category-id", type=int, default=0, help="manual-csv 默认 categoryId，默认 0")
    p_blocked.add_argument("--merge-existing", action="store_true", help="合并已有输出文件中 source=manual 的人工条目")
    p_blocked.add_argument("--strict", action="store_true", help="任一在线数据源失败即中止且不写文件")
    p_blocked.add_argument("--format", choices=["auto", "json", "csv"], default="auto", help="输出格式，默认根据扩展名判断")
    p_blocked.add_argument("--timeout", type=float, default=25.0, help="单次请求超时秒数，默认 25")
    p_blocked.add_argument("-o", "--output", default="out/steam_blocked_apps.json", help="输出文件路径，默认 out/steam_blocked_apps.json")
    p_blocked.set_defaults(func=run_blocked)

    p_search = sub.add_parser("search", help="分页抓取 Steam 官方商店搜索结果（无需 Steam API Key）")
    p_search.add_argument("--term", help="搜索关键词")
    p_search.add_argument("--tags", help="Steam 标签 ID，多个用逗号分隔（如 18594 或 19,21）")
    p_search.add_argument("--sort-by", help="商店排序字段，如 Released_DESC、Price_ASC、Reviews_DESC")
    p_search.add_argument("--cc", default="cn", help="国家/地区代码，默认 cn")
    p_search.add_argument("--lang", default="schinese", help="语言代码，默认 schinese")
    p_search.add_argument("--count", type=int, default=50, help="每页请求条数，默认 50")
    p_search.add_argument("--max-items", type=int, default=0, help="最多收集多少款（0 表示不限制），默认 0")
    p_search.add_argument("--max-pages", type=int, default=0, help="最多抓取多少页（0 表示不限制），默认 0")
    p_search.add_argument("--delay", type=float, default=0.4, help="翻页间隔秒数，默认 0.4")
    p_search.add_argument("-o", "--output", default="out/steam_search.json", help="输出 .json 或 .csv 路径，默认 out/steam_search.json")
    p_search.set_defaults(func=run_search)

    p_details = sub.add_parser("appdetails", help="批量抓取 Steam appdetails 精简详情，支持区服回退与断点续传")
    p_details.add_argument("appids", nargs="*", help="Steam AppID，支持空格或中英文逗号分隔")
    p_details.add_argument("--csv", action="append", help="包含 steam_id 列的 CSV 文件（可重复指定）")
    p_details.add_argument("--input-json", action="append", help="search 子命令产出的 JSON 文件（或含 appids/apps 的 JSON），可重复指定")
    p_details.add_argument("--cc", default="cn", help="主区服代码，默认 cn")
    p_details.add_argument("--cc-fallbacks", default="jp,us", help="锁区/无数据时的回退区服，逗号分隔，默认 jp,us")
    p_details.add_argument("--lang", default="schinese", help="返回语言，默认 schinese")
    p_details.add_argument("--workers", type=int, default=4, help="并发线程数，默认 4（建议不超过 8）")
    p_details.add_argument("--interval", type=float, default=0.25, help="单请求随机抖动间隔上限秒数，默认 0.25")
    p_details.add_argument("--save-every", type=int, default=25, help="每完成多少个任务增量保存一次缓存，默认 25")
    p_details.add_argument("--resume", dest="resume", action="store_true", default=True, help="使用缓存断点续传（默认开启）")
    p_details.add_argument("--no-resume", dest="resume", action="store_false", help="忽略已有缓存重新抓取")
    p_details.add_argument("--clean-cache", action="store_true", help="全部成功时删除临时缓存文件")
    p_details.add_argument("--cache", help="缓存文件路径（默认 <output>.partial.json）")
    p_details.add_argument("-o", "--output", default="out/steam_appdetails.json", help="输出 .json 或 .csv 路径，默认 out/steam_appdetails.json")
    p_details.set_defaults(func=run_appdetails)

    p_lib = sub.add_parser("library-stats", help="统计 Steam 游戏库并生成 LLM 画像 Prompt")
    p_lib.add_argument("--from-json", help="本地 GetOwnedGames JSON 文件（离线模式，无需 Steam API Key）")
    p_lib.add_argument("--recent-json", help="可选：本地 GetRecentlyPlayedGames JSON 文件（离线模式补充近两周数据）")
    p_lib.add_argument("--api-key", help="Steam Web API Key（默认读取环境变量 STEAM_API_KEY）")
    p_lib.add_argument("--steam-id", help="SteamID64 或自定义个人链接名（默认读取环境变量 STEAM_ID）")
    p_lib.add_argument("--dust-hours", type=float, default=10.0, help="低时长吃灰界定小时数（0 < 时长 < 该值），默认 10")
    p_lib.add_argument("--over-hours", type=float, default=100.0, help="深度游玩界定小时数，默认 100")
    p_lib.add_argument("--prompt-output", help="LLM Prompt 文本保存路径（默认与统计 JSON 同目录）")
    p_lib.add_argument("--print-prompt", action="store_true", help="在终端同时打印生成的 Prompt")
    p_lib.add_argument("-o", "--output", default="out/library_report.json", help="统计结果 JSON 路径，默认 out/library_report.json")
    p_lib.set_defaults(func=run_library_stats)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "concurrency", 1) < 1:
        parser.error("--concurrency 必须 >= 1")
    if getattr(args, "workers", 1) < 1:
        parser.error("--workers 必须 >= 1")
    if getattr(args, "save_every", 1) < 1:
        parser.error("--save-every 必须 >= 1")
    return int(args.func(args))
