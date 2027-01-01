"""Download 600x900 portrait custom covers from SteamGridDB for Steam games."""

from __future__ import annotations

import asyncio
import os
import platform
import struct
import sys
from pathlib import Path

import aiohttp

SGDB_API_BASE = "https://www.steamgriddb.com/api/v2"
ENV_API_KEY = "SGDB_API_KEY"
LOCAL_COVER_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
MAX_IMAGE_BYTES = 20 * 1024 * 1024


def default_steam_path() -> Path:
    env_path = os.environ.get("STEAM_PATH")
    if env_path:
        return Path(env_path).expanduser()
    system = platform.system()
    if system == "Windows":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"SOFTWARE\Valve\Steam") as key:
                return Path(winreg.QueryValueEx(key, "SteamPath")[0])
        except (ImportError, OSError):
            return Path("C:/Program Files (x86)/Steam")
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Steam"
    local_share = Path.home() / ".local" / "share" / "Steam"
    if local_share.is_dir():
        return local_share
    return Path.home() / ".steam" / "steam"


def resolve_grid_dir(
    steam_path: str | None = None,
    user_id: str | None = None,
    grid_dir: str | None = None,
) -> Path:
    if grid_dir:
        return Path(grid_dir).expanduser()

    base = Path(steam_path).expanduser() if steam_path else default_steam_path()
    if user_id:
        account_dir = str(user_id)
    else:
        userdata = base / "userdata"
        candidates = (
            sorted(p.name for p in userdata.iterdir() if p.is_dir() and p.name.isdigit() and p.name != "0")
            if userdata.is_dir()
            else []
        )
        if len(candidates) != 1:
            hint = f"候选账号目录: {', '.join(candidates)}" if candidates else "未在 userdata 下找到账号目录"
            raise ValueError(f"无法唯一确定 Steam 用户目录（{hint}），请使用 --user-id 指定 SteamID3 账号目录名")
        account_dir = candidates[0]

    return base / "userdata" / account_dir / "config" / "grid"


def find_local_cover(grid_dir: Path, appid: str) -> Path | None:
    for suffix in LOCAL_COVER_SUFFIXES:
        candidate = grid_dir / f"{appid}p{suffix}"
        if candidate.is_file():
            return candidate
    return None


def image_info(data: bytes) -> tuple[int, int, str]:
    """Return (width, height, file_extension) for PNG, JPEG or WebP bytes."""
    if len(data) >= 24 and data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        return width, height, ".png"

    if len(data) >= 4 and data.startswith(b"\xff\xd8"):
        pos = 2
        size = len(data)
        while pos + 4 <= size:
            if data[pos] != 0xFF:
                pos += 1
                continue
            while pos < size and data[pos] == 0xFF:
                pos += 1
            if pos >= size:
                break
            marker = data[pos]
            pos += 1
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                continue
            if pos + 2 > size:
                break
            seg_len = struct.unpack(">H", data[pos : pos + 2])[0]
            if seg_len < 2 or pos + seg_len > size:
                break
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                if seg_len >= 7 and pos + 7 <= size:
                    height, width = struct.unpack(">HH", data[pos + 3 : pos + 7])
                    return width, height, ".jpg"
                break
            pos += seg_len

    if len(data) >= 20 and data[0:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk_type = data[12:16]
        if chunk_type == b"VP8X":
            width = 1 + int.from_bytes(data[24:27], "little")
            height = 1 + int.from_bytes(data[27:30], "little")
            return width, height, ".webp"
        if chunk_type == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
            bits = int.from_bytes(data[21:25], "little")
            width = (bits & 0x3FFF) + 1
            height = ((bits >> 14) & 0x3FFF) + 1
            return width, height, ".webp"
        if chunk_type == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
            width = struct.unpack("<H", data[26:28])[0] & 0x3FFF
            height = struct.unpack("<H", data[28:30])[0] & 0x3FFF
            return width, height, ".webp"

    raise ValueError("不支持的图片格式或图片头不完整")


async def _download_first_valid(
    session: aiohttp.ClientSession,
    appid: str,
    grid_dir: Path,
    candidates: list[dict],
    dry_run: bool,
) -> str:
    for cover in candidates[:5]:
        url = cover.get("url")
        if not url:
            continue
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=45)) as resp:
                if resp.status != 200:
                    continue
                data = await resp.read()
            if len(data) > MAX_IMAGE_BYTES:
                continue
            width, height, ext = image_info(data)
            if (width, height) != (600, 900):
                continue
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            continue

        dest = grid_dir / f"{appid}p{ext}"
        if not dry_run:
            tmp = dest.with_name(dest.name + ".part")
            tmp.write_bytes(data)
            os.replace(tmp, dest)
        return f"downloaded:{dest.name}:id={cover.get('id')}"

    return "no_valid_image"


async def _process_app(
    session: aiohttp.ClientSession,
    semaphore: asyncio.Semaphore,
    api_key: str,
    appid: str,
    grid_dir: Path,
    args,
) -> tuple[str, str]:
    async with semaphore:
        existing = find_local_cover(grid_dir, appid)
        if existing and not args.overwrite:
            return appid, f"skipped:existing ({existing.name})"

        params = {"dimensions": "600x900"}
        if args.styles:
            params["styles"] = args.styles

        try:
            async with session.get(
                f"{SGDB_API_BASE}/grids/steam/{appid}",
                params=params,
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status == 404:
                    return appid, "no_sgdb_game"
                if resp.status in (401, 403):
                    return appid, "error:invalid_or_unauthorized_api_key"
                if resp.status == 429:
                    return appid, "error:rate_limited"
                if resp.status != 200:
                    return appid, f"error:http_{resp.status}"
                payload = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return appid, "error:network"

        grids = payload.get("data") or [] if payload.get("success") else []
        grids = [g for g in grids if g.get("score", 0) >= args.min_score]
        grids.sort(key=lambda g: g.get("score", 0), reverse=True)
        if not grids:
            return appid, "no_matching_grid"

        result = await _download_first_valid(session, appid, grid_dir, grids, args.dry_run)
        return appid, result


async def _run_async(appids: list[str], grid_dir: Path, api_key: str, args) -> dict[str, int]:
    semaphore = asyncio.Semaphore(args.concurrency)
    timeout = aiohttp.ClientTimeout(total=60)
    connector = aiohttp.TCPConnector(limit=max(args.concurrency, 1))
    counts: dict[str, int] = {}

    async with aiohttp.ClientSession(timeout=timeout, connector=connector, trust_env=True) as session:
        tasks = [
            asyncio.create_task(_process_app(session, semaphore, api_key, appid, grid_dir, args))
            for appid in appids
        ]
        for coro in asyncio.as_completed(tasks):
            appid, status = await coro
            category = status.split(":", 1)[0]
            counts[category] = counts.get(category, 0) + 1
            label = "预览" if args.dry_run and category == "downloaded" else status
            print(f"AppID {appid}: {label}")
    return counts


def run_covers(args) -> int:
    from .price_tools import collect_appids

    api_key = (args.api_key or os.environ.get(ENV_API_KEY, "")).strip()
    if not api_key:
        print(f"请通过 --api-key 或环境变量 {ENV_API_KEY} 提供 SteamGridDB API Key", file=sys.stderr)
        return 2

    try:
        appids = collect_appids(args.appids, args.csv)
        grid_dir = resolve_grid_dir(args.steam_path, args.user_id, args.grid_dir)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if not appids:
        print("请提供至少一个 Steam AppID 或 --csv 文件", file=sys.stderr)
        return 1

    if not grid_dir.exists() and not args.dry_run:
        grid_dir.mkdir(parents=True, exist_ok=True)
    print(f"封面输出目录: {grid_dir}（共 {len(appids)} 款游戏）")

    counts = asyncio.run(_run_async(appids, grid_dir, api_key, args))
    print(f"汇总: {counts}")
    if counts.get("error") and counts["error"] >= len(appids):
        return 1
    return 0
