"""Price overview and discount-timing analysis via the IsThereAnyDeal API."""

from __future__ import annotations

import csv
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
import requests

from . import __version__

BASE_URL = "https://api.isthereanydeal.com"
SHOP_STEAM = 61
ENV_API_KEY = "ITAD_API_KEY"


class ItadApiError(RuntimeError):
    pass


def _redact_secret(text: str, secret: str) -> str:
    return text.replace(secret, "***") if secret else text


class ItadClient:
    def __init__(self, api_key: str, timeout: float = 30.0, shop: int = SHOP_STEAM) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.shop = shop
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": f"steam-python-tools/{__version__}", "Accept": "application/json"})

    def close(self) -> None:
        self.session.close()

    def _request(self, method: str, path: str, *, params: dict | None = None, body: Any = None) -> Any:
        merged = {"key": self.api_key}
        if params:
            merged.update(params)
        url = f"{BASE_URL}{path}"
        try:
            resp = self.session.request(method, url, params=merged, json=body, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        except requests.HTTPError as exc:
            code = exc.response.status_code if exc.response is not None else "?"
            raise ItadApiError(f"ITAD API HTTP {code}: {method} {path}") from None
        except requests.RequestException as exc:
            raise ItadApiError(_redact_secret(str(exc), self.api_key)) from None
        except ValueError:
            raise ItadApiError(f"ITAD API 返回了非 JSON 响应: {method} {path}") from None

    def lookup_appids(self, appids: list[str]) -> dict[str, str | None]:
        result: dict[str, str | None] = {}
        for start in range(0, len(appids), 100):
            batch = appids[start : start + 100]
            payload = [f"app/{appid}" for appid in batch]
            data = self._request("POST", f"/lookup/id/shop/{self.shop}/v1", body=payload)
            for appid, key in zip(batch, payload):
                value = data.get(key) if isinstance(data, dict) else None
                result[appid] = str(value) if value else None
        return result

    def game_info(self, itad_id: str) -> dict:
        data = self._request("GET", "/games/info/v2", params={"id": itad_id})
        return data if isinstance(data, dict) else {}

    def overviews(self, itad_ids: list[str], country: str = "CN") -> dict[str, dict]:
        result: dict[str, dict] = {}
        for start in range(0, len(itad_ids), 100):
            batch = itad_ids[start : start + 100]
            data = self._request(
                "POST",
                "/games/overview/v2",
                params={"country": country.upper(), "shops": self.shop},
                body=batch,
            )
            for item in (data or {}).get("prices", []) if isinstance(data, dict) else []:
                if isinstance(item, dict) and item.get("id"):
                    result[str(item["id"])] = item
        return result

    def price_history(self, itad_id: str, country: str = "CN", years: int = 10) -> list[dict]:
        params: dict[str, Any] = {"id": itad_id, "country": country.upper(), "shops": self.shop}
        attempts: list[dict] = []
        if years > 0:
            cutoff = datetime.now(timezone.utc) - timedelta(days=365 * years)
            attempts.append({**params, "since": cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")})
            attempts.append({**params, "since": cutoff.strftime("%Y-%m-%d")})
        attempts.append(params)

        last_error: ItadApiError | None = None
        for attempt_params in attempts:
            try:
                data = self._request("GET", "/games/history/v2", params=attempt_params)
                if isinstance(data, list) and data:
                    return sorted(data, key=lambda item: str(item.get("timestamp") or ""))
            except ItadApiError as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        return []


def format_price(price_obj: dict | None) -> str:
    if not isinstance(price_obj, dict):
        return "N/A"
    amount = price_obj.get("amount")
    if amount is None:
        return "N/A"
    currency = str(price_obj.get("currency", "")).upper()
    symbols = {"CNY": "¥", "USD": "$", "EUR": "€"}
    symbol = symbols.get(currency)
    return f"{symbol}{amount:.2f}" if symbol else f"{amount:.2f} {currency}".strip()


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")[:10]).date()
    except ValueError:
        return None


def first_discount_days(history: list[dict], release_date: str | None) -> dict[int, int]:
    """Return {discount_cut_percent: days_after_release} for the first occurrence of each cut."""
    released = parse_date(release_date)
    if released is None:
        return {}

    ordered = sorted(history, key=lambda item: str(item.get("timestamp") or ""))
    result: dict[int, int] = {}
    for item in ordered:
        deal = item.get("deal") or {}
        cut = deal.get("cut") or 0
        day = parse_date(item.get("timestamp"))
        if cut and cut > 0 and cut not in result and day is not None:
            result[int(cut)] = (day - released).days
    return result


def read_appids_from_csv(csv_path: Path) -> list[str]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            return []
        id_column = next((col for col in reader.fieldnames if col.lower() == "steam_id"), None)
        if id_column is None:
            raise ValueError(f"{csv_path}: CSV 中缺少 steam_id 列")
        values = [(row.get(id_column) or "").strip() for row in reader]
    return [v for v in values if v]


def collect_appids(raw_values: list[str], csv_files: list[str] | None = None) -> list[str]:
    collected: list[str] = []
    for raw in raw_values:
        collected.extend(part.strip() for part in raw.replace("，", ",").split(",") if part.strip())
    for csv_file in csv_files or []:
        collected.extend(read_appids_from_csv(Path(csv_file).expanduser()))

    unique: list[str] = []
    seen: set[str] = set()
    for value in collected:
        digits = value.removeprefix("app/")
        if not digits.isdigit() or int(digits) <= 0:
            raise ValueError(f"无效的 Steam AppID: {value!r}")
        normalized = str(int(digits))
        if normalized not in seen:
            seen.add(normalized)
            unique.append(normalized)
    return unique


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def run_price(args) -> int:
    api_key = (args.api_key or os.environ.get(ENV_API_KEY, "")).strip()
    if not api_key:
        print(f"请通过 --api-key 或环境变量 {ENV_API_KEY} 提供 IsThereAnyDeal API Key", file=sys.stderr)
        return 2

    try:
        appids = collect_appids(args.appids, args.csv)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not appids:
        print("请提供至少一个 Steam AppID 或包含 steam_id 列的 --csv 文件", file=sys.stderr)
        return 1

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = (
        Path(args.output).expanduser()
        if args.output
        else Path("out") / (f"price_history_{stamp}.csv" if args.history else f"discount_matrix_{stamp}.csv")
    )

    client = ItadClient(api_key)
    try:
        id_map = client.lookup_appids(appids)
        found = [(appid, id_map[appid]) for appid in appids if id_map.get(appid)]
        missing = [appid for appid, itad in id_map.items() if not itad]
        print(f"ID 转换完成：找到 {len(found)} 款游戏，未找到 {len(missing)} 款")
        if missing:
            print("未找到的 AppID: " + ", ".join(missing))

        itad_ids = [itad for _, itad in found if itad]
        overview_map: dict[str, dict] = {}
        if not args.history and itad_ids:
            try:
                overview_map = client.overviews(itad_ids, country=args.country)
            except ItadApiError as exc:
                print(f"价格概览获取失败（继续历史分析）: {exc}", file=sys.stderr)

        if args.history:
            history_rows: list[dict] = []
            for index, (appid, itad) in enumerate(found, 1):
                info = client.game_info(itad) if appid else {}
                title = info.get("title") or f"app/{appid}"
                print(f"[{index}/{len(found)}] {title} ({appid})")
                try:
                    history = client.price_history(itad, country=args.country, years=args.years)
                except ItadApiError as exc:
                    print(f"  历史获取失败: {exc}", file=sys.stderr)
                    continue
                for item in history:
                    deal = item.get("deal") or {}
                    cut = deal.get("cut") or 0
                    if cut <= 0 and not args.include_base:
                        continue
                    history_rows.append(
                        {
                            "steam_id": appid,
                            "title": title,
                            "date": (item.get("timestamp") or "")[:10],
                            "price": format_price(deal.get("price")),
                            "regular_price": format_price(deal.get("regular")),
                            "cut_percent": cut,
                            "shop": (item.get("shop") or {}).get("name", "Steam"),
                        }
                    )
                if args.delay > 0 and index < len(found):
                    time.sleep(args.delay)
            _write_csv(
                output_path,
                ["steam_id", "title", "date", "price", "regular_price", "cut_percent", "shop"],
                history_rows,
            )
            print(f"\n共导出 {len(history_rows)} 条折扣记录 -> {output_path}")
            return 0

        results: list[dict] = []
        all_cuts: set[int] = set()
        for index, (appid, itad) in enumerate(found, 1):
            info: dict = {}
            error = ""
            discounts: dict[int, int] = {}
            try:
                info = client.game_info(itad)
                history = client.price_history(itad, country=args.country, years=args.years)
                discounts = first_discount_days(history, info.get("releaseDate"))
                all_cuts.update(discounts.keys())
            except ItadApiError as exc:
                error = str(exc)
            results.append({"steam_id": appid, "itad_id": itad, "info": info, "discounts": discounts, "error": error})
            print(f"[{index}/{len(found)}] {info.get('title', appid)}: {len(discounts)} 种折扣")
            if args.delay > 0 and index < len(found):
                time.sleep(args.delay)

        sorted_cuts = sorted(all_cuts)
        fieldnames = ["steam_id", "title", "release_date", "current_price", "lowest_price", "error"] + [
            f"-{cut}%" for cut in sorted_cuts
        ]
        csv_rows: list[dict] = []
        for item in results:
            info = item["info"]
            overview = overview_map.get(item["itad_id"], {})
            current = (overview.get("current") or {}).get("price")
            lowest = (overview.get("lowest") or {}).get("price")
            row = {
                "steam_id": item["steam_id"],
                "title": info.get("title", "N/A"),
                "release_date": info.get("releaseDate") or "N/A",
                "current_price": format_price(current),
                "lowest_price": format_price(lowest),
                "error": item["error"],
            }
            for cut in sorted_cuts:
                row[f"-{cut}%"] = item["discounts"].get(cut, "-")
            csv_rows.append(row)

        _write_csv(output_path, fieldnames, csv_rows)
        print(f"\n结果已保存至: {output_path}")
        for row in csv_rows:
            days_summary = ", ".join(f"-{c}%: {row[f'-{c}%']}天" for c in sorted_cuts[:8])
            print(
                f"  {row['title'][:32]} | 现价 {row['current_price']} | 史低 {row['lowest_price']}"
                + (f" | {days_summary}" if days_summary else "")
            )
        return 0
    except ItadApiError as exc:
        print(f"API 请求失败: {exc}", file=sys.stderr)
        return 1
    finally:
        client.close()
