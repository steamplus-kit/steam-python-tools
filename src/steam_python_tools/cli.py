"""Unified command-line entry point for steam-python-tools."""

from __future__ import annotations

import argparse

from . import __version__
from .cloud_storage import run_clean, run_merge
from .cover_downloader import run_covers
from .price_tools import run_price
from .steamdb_html import run as run_steamdb_html


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="steam-python-tools",
        description="Steam 实用 Python 工具集：SteamDB 列表解析、ITAD 折扣分析、云存储分类整理、缺失封面下载。",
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

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "concurrency", 1) < 1:
        parser.error("--concurrency 必须 >= 1")
    return int(args.func(args))
