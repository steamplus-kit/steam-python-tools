"""Fetch Steam delisted and region-blocked datasets from steam-tracker.com."""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

API_URL = "https://steam-tracker.com/api?action=GetAppListV3"
DELISTED_URL = "https://steam-tracker.com/apps/delisted"
DEFAULT_BLOCKED_CATEGORY_IDS = (3, 20)  # 3 = Purchase disabled, 20 = Banned
from . import __version__

USER_AGENT = f"steam-python-tools/{__version__} (+https://github.com/steamplus-kit/steam-python-tools)"

DELIST_TYPE_MAP = {
    "purchase disabled": "purchase_disabled",
    "purchase_disabled": "purchase_disabled",
    "f2p (unavailable)": "f2p_unavailable",
    "f2p_unavailable": "f2p_unavailable",
    "retail only": "retail_only",
    "retail_only": "retail_only",
    "test app": "test_app",
    "test_app": "test_app",
    "delisted": "delisted",
}
SCARCITY_ORDER = {
    "delisted": 5,
    "test_app": 4,
    "purchase_disabled": 3,
    "retail_only": 2,
    "f2p_unavailable": 1,
}


def _session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
    return session


def map_delist_type(type_text: str) -> str:
    normalized = (type_text or "").lower().strip()
    for key, value in DELIST_TYPE_MAP.items():
        if key in normalized:
            return value
    return "purchase_disabled"


def convert_date(date_str: str) -> str:
    trimmed = (date_str or "").strip()
    parts = trimmed.split("/")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return f"{parts[1]}-{parts[0].zfill(2)}"
    return trimmed


def parse_owner_percentage(text: str) -> float:
    cleaned = (text or "").replace("%", "").replace("✔", "").replace("\xa0", "").strip()
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return 0.0


def parse_keyshop_price(text: str) -> float | None:
    cleaned = (text or "").replace("$", "").replace(",", "").replace("\xa0", "").strip()
    if not cleaned:
        return None
    try:
        value = float(cleaned)
        return round(value, 2) if value > 0 else None
    except ValueError:
        return None


def parse_achievements(text: str) -> int:
    cleaned = (text or "").replace("?", "").strip()
    try:
        return int(cleaned)
    except ValueError:
        return -1


def _parse_tracker_table(soup: BeautifulSoup, table_id: str) -> list[dict]:
    table = soup.find("table", id=table_id)
    if table is None:
        print(f"[warn] HTML 中未找到表格 #{table_id}", file=sys.stderr)
        return []
    rows: list[dict] = []
    for tr in table.select("tr"):
        cells = tr.find_all("td")
        if len(cells) < 7:
            continue
        appid_text = cells[1].get_text(strip=True)
        if not appid_text.isdigit():
            continue
        rows.append(
            {
                "appid": int(appid_text),
                "name": cells[2].get_text(strip=True),
                "owners": cells[0].get_text(strip=True),
                "type": cells[3].get_text(strip=True),
                "changed": cells[4].get_text(strip=True),
                "keyshops": cells[5].get_text(strip=True),
                "achievements": cells[6].get_text(strip=True),
            }
        )
    return rows


def parse_delisted_html(html_text: str, fetched_at: str | None = None) -> list[dict]:
    """Parse both delisted-apps and unscannable-apps tables and dedupe by scarcity."""
    fetched_at = fetched_at or datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    soup = BeautifulSoup(html_text, "html.parser")
    raw_rows = _parse_tracker_table(soup, "delisted-apps") + _parse_tracker_table(soup, "unscannable-apps")

    best_by_appid: dict[int, dict] = {}
    for row in raw_rows:
        if not row["name"]:
            continue
        current = best_by_appid.get(row["appid"])
        if current is None or SCARCITY_ORDER.get(map_delist_type(row["type"]), 0) > SCARCITY_ORDER.get(
            map_delist_type(current["type"]), 0
        ):
            best_by_appid[row["appid"]] = row

    result = [
        {
            "appId": row["appid"],
            "name": row["name"],
            "delistType": map_delist_type(row["type"]),
            "delistedAt": convert_date(row["changed"]),
            "ownerPercentage": parse_owner_percentage(row["owners"]),
            "achievementCount": parse_achievements(row["achievements"]),
            "keyshopPrice": parse_keyshop_price(row["keyshops"]),
            "source": "steam-tracker",
            "fetchedAt": fetched_at,
        }
        for row in best_by_appid.values()
    ]
    result.sort(key=lambda item: item["appId"])
    return result


def filter_blocked_api(payload: Any, category_ids: set[int] | tuple[int, ...] = DEFAULT_BLOCKED_CATEGORY_IDS) -> list[dict]:
    if not isinstance(payload, dict) or not payload.get("success") or not isinstance(payload.get("removed_apps"), list):
        raise ValueError("steam-tracker API 响应缺少 success/removed_apps 字段")
    allowed = set(category_ids)
    apps: list[dict] = []
    for item in payload["removed_apps"]:
        category_id = item.get("category_id")
        appid = item.get("appid")
        if category_id in allowed and appid and int(appid) > 0:
            apps.append(
                {
                    "appid": int(appid),
                    "name": str(item.get("name") or "").strip(),
                    "category": str(item.get("category") or "").strip(),
                    "categoryId": int(category_id),
                    "type": item.get("type") or "game",
                    "source": "api",
                    "changedAt": item.get("changed_at") or "",
                }
            )
    return apps


def parse_regional_html(html_text: str) -> list[dict]:
    """Parse a steam-tracker category table (Owners | AppID | Name | Type | Changed | ...)."""
    soup = BeautifulSoup(html_text, "html.parser")
    apps: list[dict] = []
    for row in soup.select("table tr"):
        cells = row.find_all("td")
        if len(cells) < 4:
            continue
        appid_text = cells[1].get_text(strip=True)
        if not appid_text.isdigit():
            continue
        apps.append(
            {
                "appid": int(appid_text),
                "name": cells[2].get_text(strip=True),
                "category": "Regional variant",
                "categoryId": 10,
                "type": "game",
                "source": "html",
                "changedAt": cells[4].get_text(strip=True) if len(cells) > 4 else "",
            }
        )
    return apps


def merge_blocked_apps(*groups: list[dict]) -> list[dict]:
    """Merge app lists by appid; earlier groups take precedence."""
    merged: dict[int, dict] = {}
    for group in groups:
        for app in group:
            appid = int(app["appid"])
            if appid not in merged:
                merged[appid] = app
    return list(merged.values())


def read_manual_csv(path: Path, category: str = "manual", category_id: int = 0) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or not any(c.lower() == "appid" for c in reader.fieldnames):
            raise ValueError(f"{path}: CSV 需要包含 appid 列")
        appid_col = next(c for c in reader.fieldnames if c.lower() == "appid")
        items: list[dict] = []
        for row in reader:
            raw = (row.get(appid_col) or "").strip()
            if not raw.isdigit():
                continue
            item = {
                "appid": int(raw),
                "name": (row.get("name") or "").strip(),
                "category": (row.get("category") or category).strip() or category,
                "categoryId": category_id,
                "type": "game",
                "source": "manual",
                "changedAt": "",
            }
            items.append(item)
    return items


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_rows_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _wants_csv(path: Path, fmt: str) -> bool:
    return fmt == "csv" or (fmt == "auto" and path.suffix.lower() == ".csv")


def run_delisted(args) -> int:
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    if args.from_html:
        html_text = Path(args.from_html).expanduser().read_text(encoding="utf-8", errors="replace")
    else:
        session = _session()
        try:
            print(f"正在下载 {DELISTED_URL} ...")
            resp = session.get(DELISTED_URL, timeout=args.timeout)
            resp.raise_for_status()
            html_text = resp.text
        except requests.RequestException as exc:
            print(f"下载失败: {exc}", file=sys.stderr)
            return 1
        finally:
            session.close()

    games = parse_delisted_html(html_text, fetched_at=fetched_at)
    if not games:
        print("未解析到任何绝版游戏记录", file=sys.stderr)
        return 1

    output_path = Path(args.output).expanduser()
    counts: dict[str, int] = {}
    for game in games:
        counts[game["delistType"]] = counts.get(game["delistType"], 0) + 1
    print(f"共解析 {len(games)} 款，按类型分布: {counts}")

    if _wants_csv(output_path, args.format):
        _write_rows_csv(
            output_path,
            ["appId", "name", "delistType", "delistedAt", "ownerPercentage", "achievementCount", "keyshopPrice"],
            games,
        )
    else:
        payload = {
            "version": "1.0.0",
            "source": "steam-tracker.com",
            "fetchedAt": fetched_at,
            "totalCount": len(games),
            "data": games,
        }
        _write_json(output_path, payload)
    print(f"已保存 -> {output_path} ({output_path.stat().st_size // 1024} KB)")
    return 0


def run_blocked(args) -> int:
    category_ids = [int(x.strip()) for x in args.category_ids.replace("，", ",").split(",") if x.strip()]
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    groups: list[list[dict]] = []
    failures = 0

    if args.from_api_json:
        payload = json.loads(Path(args.from_api_json).expanduser().read_text(encoding="utf-8"))
        api_apps = filter_blocked_api(payload, category_ids)
        groups.append(api_apps)
    elif not args.skip_api:
        session = _session()
        try:
            print(f"正在请求 API: {API_URL}")
            resp = session.get(API_URL, timeout=args.timeout)
            resp.raise_for_status()
            api_apps = filter_blocked_api(resp.json(), category_ids)
            print(f"API 过滤后 {len(api_apps)} 条 (category_id in {sorted(category_ids)})")
            groups.append(api_apps)
        except (requests.RequestException, ValueError) as exc:
            print(f"[warn] API 抓取失败: {exc}", file=sys.stderr)
            failures += 1
        finally:
            session.close()

    regional_html: str | None = None
    if args.regional_html:
        regional_html = Path(args.regional_html).expanduser().read_text(encoding="utf-8", errors="replace")
    elif args.regional_url:
        session = _session()
        try:
            print(f"正在抓取 HTML 列表: {args.regional_url}")
            resp = session.get(args.regional_url, timeout=args.timeout)
            resp.raise_for_status()
            regional_html = resp.text
        except requests.RequestException as exc:
            print(f"[warn] HTML 抓取失败: {exc}", file=sys.stderr)
            failures += 1
        finally:
            session.close()
    if regional_html is not None:
        regional_apps = parse_regional_html(regional_html)
        print(f"HTML 列表解析到 {len(regional_apps)} 条")
        groups.append(regional_apps)

    manual_groups: list[dict] = []
    for csv_path in args.manual_csv or []:
        manual_groups.extend(read_manual_csv(Path(csv_path).expanduser(), args.manual_category, args.manual_category_id))

    output_path = Path(args.output).expanduser()
    if args.merge_existing and output_path.is_file():
        try:
            existing = json.loads(output_path.read_text(encoding="utf-8"))
            kept = [a for a in existing.get("data", []) if a.get("source") == "manual"]
            manual_groups.extend(kept)
            print(f"保留已有文件中的 source=manual 条目 {len(kept)} 条")
        except (OSError, ValueError) as exc:
            print(f"[warn] 读取已有输出失败: {exc}", file=sys.stderr)

    groups.append(manual_groups)
    merged = merge_blocked_apps(*groups)
    if not merged:
        print("所有数据源均无数据，为避免覆盖已有文件，已中止", file=sys.stderr)
        return 1
    if failures and args.strict:
        print("部分数据源失败且指定了 --strict，已中止写入", file=sys.stderr)
        return 1

    merged.sort(key=lambda item: item["appid"])
    payload = {
        "version": "1.0.0",
        "source": "steam-tracker.com",
        "fetchedAt": fetched_at,
        "totalCount": len(merged),
        "data": merged,
    }
    if _wants_csv(output_path, args.format):
        _write_rows_csv(
            output_path,
            ["appid", "name", "category", "categoryId", "type", "source", "changedAt"],
            merged,
        )
    else:
        _write_json(output_path, payload)
    print(f"合并去重后共 {len(merged)} 条 -> {output_path}")
    return 0
