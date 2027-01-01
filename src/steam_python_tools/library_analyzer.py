"""Steam library statistics and LLM profile prompt generator."""

from __future__ import annotations

import json
import os
import statistics
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import requests

API_BASE = "https://api.steampowered.com"
ENV_API_KEY = "STEAM_API_KEY"


@dataclass
class LibraryReport:
    total_games: int
    total_hours: float
    avg_hours: float
    median_hours: float
    over_hours_threshold: float
    over_threshold_count: int
    never_played_count: int
    dust_threshold_hours: float
    dust_collectors_count: int
    dust_rate_percent: float
    top_games: list[dict]
    recent_games: list[dict]
    playtime_distribution: dict[str, int] = field(default_factory=dict)


def _extract_games_list(payload: Any, key: str = "games") -> list[dict]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        response = payload.get("response")
        if isinstance(response, dict) and isinstance(response.get(key), list):
            return response[key]
        if isinstance(payload.get(key), list):
            return payload[key]
    raise ValueError(f"无法识别的游戏列表 JSON 格式（应为数组或包含 {key} 字段的对象）")


def analyze_library(
    games: list[dict],
    recent_games: list[dict] | None = None,
    dust_threshold_hours: float = 10.0,
    over_hours_threshold: float = 100.0,
) -> LibraryReport:
    total_games = len(games)
    minutes_list = [max(int(g.get("playtime_forever", 0) or 0), 0) for g in games]
    hours_list = [m / 60.0 for m in minutes_list]
    total_hours = round(sum(hours_list), 1)
    avg_hours = round(total_hours / total_games, 1) if total_games else 0.0
    median_hours = round(statistics.median(hours_list), 1) if total_games else 0.0

    never_played = sum(1 for m in minutes_list if m == 0)
    over_threshold = sum(1 for m in minutes_list if m >= over_hours_threshold * 60)
    dust_minutes_max = dust_threshold_hours * 60
    dust_count = sum(1 for m in minutes_list if 0 < m < dust_minutes_max)
    dust_rate = round(dust_count / total_games * 100, 1) if total_games else 0.0

    sorted_games = sorted(games, key=lambda g: g.get("playtime_forever", 0) or 0, reverse=True)
    top_games = [
        {"appid": g.get("appid"), "name": g.get("name") or f"app/{g.get('appid')}", "hours": round((g.get("playtime_forever") or 0) / 60, 1)}
        for g in sorted_games[:10]
    ]

    if recent_games is None:
        recent_source = [g for g in games if (g.get("playtime_2weeks") or 0) > 0]
    else:
        recent_source = recent_games
    recent_sorted = sorted(recent_source, key=lambda g: g.get("playtime_2weeks", 0) or 0, reverse=True)
    recent = [
        {"appid": g.get("appid"), "name": g.get("name") or f"app/{g.get('appid')}", "hours": round((g.get("playtime_2weeks") or 0) / 60, 1)}
        for g in recent_sorted
    ]

    buckets = {"0小时": 0, "0-2小时": 0, "2-10小时": 0, "10-50小时": 0, "50-100小时": 0, "100小时以上": 0}
    for h in hours_list:
        if h <= 0:
            buckets["0小时"] += 1
        elif h < 2:
            buckets["0-2小时"] += 1
        elif h < 10:
            buckets["2-10小时"] += 1
        elif h < 50:
            buckets["10-50小时"] += 1
        elif h < 100:
            buckets["50-100小时"] += 1
        else:
            buckets["100小时以上"] += 1

    return LibraryReport(
        total_games=total_games,
        total_hours=total_hours,
        avg_hours=avg_hours,
        median_hours=median_hours,
        over_hours_threshold=over_hours_threshold,
        over_threshold_count=over_threshold,
        never_played_count=never_played,
        dust_threshold_hours=dust_threshold_hours,
        dust_collectors_count=dust_count,
        dust_rate_percent=dust_rate,
        top_games=top_games,
        recent_games=recent,
        playtime_distribution=buckets,
    )


def build_prompt(report: LibraryReport) -> str:
    recent_text = "、".join(f"{g['name']}（{g['hours']}h）" for g in report.recent_games[:10]) or "近两周暂无游玩记录"
    top_lines = "\n".join(f"{i}. {g['name']}: {g['hours']}小时" for i, g in enumerate(report.top_games, 1))
    buckets_text = "、".join(f"{k}: {v}款" for k, v in report.playtime_distribution.items())
    return f"""你是一位资深的 Steam 游戏库分析师，擅长以幽默犀利又不失温度的口吻，对玩家的 Steam 游戏库进行深度画像分析。文风轻松俏皮，评价一针见血但不过度刻薄。

## 玩家游戏库统计数据

### 基础统计
- 游戏总数：{report.total_games} 款
- 总游玩时长：{report.total_hours} 小时
- 平均每款时长：{report.avg_hours} 小时（中位数：{report.median_hours} 小时）

### 游玩习惯
- 超过 {report.over_hours_threshold:g} 小时的游戏：{report.over_threshold_count} 款
- 完全未游玩的游戏（0 小时）：{report.never_played_count} 款
- 轻度试水后搁置的游戏（0 < 时长 < {report.dust_threshold_hours:g} 小时）：{report.dust_collectors_count} 款，占比 {report.dust_rate_percent}%
- 时长分布：{buckets_text}
- 最近两周游玩：{recent_text}

### 游戏时长 Top {len(report.top_games)}
{top_lines or "暂无数据"}

## 输出要求

请按以下五个维度输出分析报告，每个维度用【】标注标题：

### 【库存概况】
结合中位数与平均时长的差异分析玩家库存结构，给出玩家类型定性。

### 【游玩习惯分析】
分析深度游玩（长时长游戏）与浅尝辄止（未游玩、低时长游戏）的比例及近期活跃度。

### 【游戏偏好画像】
根据 Top 游戏名单推断核心品类与偏好（如游戏库标签信息未提供，不要编造具体标签统计）。

### 【库存亮点与槽点】
给出有趣的亮点与善意的吐槽，可结合未游玩/低时长库存调侃，但保持友好。

### 【一句话总结】
用一句话概括，参考句式："这是一个把 XX 当主职、XX 当副业、XX 当精神寄托的……"

注意：引用数据必须来自上方统计与名单（如具体款数、小时数），不要编造未提供的消费金额或标签数据。
"""


def _fetch_owned_games(api_key: str, steam_id: str, timeout: float = 30.0) -> list[dict]:
    url = f"{API_BASE}/IPlayerService/GetOwnedGames/v1/"
    try:
        resp = requests.get(
            url,
            params={
                "key": api_key,
                "steamid": steam_id,
                "include_appinfo": 1,
                "include_played_free_games": 1,
                "format": "json",
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        games = (resp.json().get("response") or {}).get("games")
        if not isinstance(games, list):
            raise RuntimeError("Steam API 未返回游戏列表：请检查 SteamID 是否正确以及个人资料「游戏详情」是否公开")
        return games
    except requests.RequestException as exc:
        raise RuntimeError(f"Steam API 请求失败: {str(exc).replace(api_key, '***')}") from None


def _fetch_recently_played(api_key: str, steam_id: str, timeout: float = 30.0) -> list[dict]:
    url = f"{API_BASE}/IPlayerService/GetRecentlyPlayedGames/v1/"
    try:
        resp = requests.get(url, params={"key": api_key, "steamid": steam_id, "format": "json"}, timeout=timeout)
        resp.raise_for_status()
        return (resp.json().get("response") or {}).get("games") or []
    except requests.RequestException:
        return []


def _resolve_steam_id(api_key: str, identifier: str) -> str:
    if identifier.isdigit() and len(identifier) == 17:
        return identifier
    url = f"{API_BASE}/ISteamUser/ResolveVanityURL/v1/"
    try:
        resp = requests.get(url, params={"key": api_key, "vanityurl": identifier.strip()}, timeout=30)
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise RuntimeError(f"解析 SteamID 请求失败: {str(exc).replace(api_key, '***')}") from None
    data = resp.json().get("response") or {}
    if data.get("success") == 1 and data.get("steamid"):
        return str(data["steamid"])
    raise RuntimeError(f"无法解析 Steam 自定义链接名: {identifier!r}，也可直接传入 17 位 SteamID64")


def run_library_stats(args) -> int:
    api_key = (args.api_key or os.environ.get(ENV_API_KEY, "")).strip()
    steam_id = args.steam_id or os.environ.get("STEAM_ID", "").strip()
    recent_games: list[dict] | None = None

    try:
        if args.from_json:
            payload = json.loads(Path(args.from_json).expanduser().read_text(encoding="utf-8"))
            games = _extract_games_list(payload, "games")
            if args.recent_json:
                recent_payload = json.loads(Path(args.recent_json).expanduser().read_text(encoding="utf-8"))
                recent_games = _extract_games_list(recent_payload, "games")
        else:
            if not api_key:
                print(f"在线拉取需通过 --api-key 或环境变量 {ENV_API_KEY} 提供 Steam Web API Key，或使用 --from-json 离线分析", file=sys.stderr)
                return 2
            if not steam_id:
                print("在线拉取需通过 --steam-id 或环境变量 STEAM_ID 提供 SteamID64 或自定义链接名", file=sys.stderr)
                return 2
            resolved = _resolve_steam_id(api_key, steam_id)
            print(f"正在拉取 SteamID {resolved} 的游戏库...")
            games = _fetch_owned_games(api_key, resolved)
            recent_games = _fetch_recently_played(api_key, resolved)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"获取游戏库数据失败: {exc}", file=sys.stderr)
        return 1

    report = analyze_library(
        games,
        recent_games=recent_games,
        dust_threshold_hours=args.dust_hours,
        over_hours_threshold=args.over_hours,
    )
    prompt = build_prompt(report)

    output_path = Path(args.output).expanduser()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    prompt_path = (
        Path(args.prompt_output).expanduser()
        if args.prompt_output
        else output_path.with_name(output_path.stem + "_prompt.txt")
    )
    prompt_path.parent.mkdir(parents=True, exist_ok=True)
    prompt_path.write_text(prompt, encoding="utf-8")

    print(
        f"共 {report.total_games} 款游戏 | 总时长 {report.total_hours}h | 平均 {report.avg_hours}h | "
        f"中位数 {report.median_hours}h | 未游玩 {report.never_played_count} 款 | "
        f"低时长搁置({args.dust_hours:g}h 内) {report.dust_collectors_count} 款"
    )
    print(f"统计 JSON: {output_path}")
    print(f"LLM 画像 Prompt: {prompt_path}（可直接复制到任意大模型对话）")
    if args.print_prompt:
        print("\n" + prompt)
    return 0
