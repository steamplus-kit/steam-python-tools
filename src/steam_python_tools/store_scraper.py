"""Steam Store public search and appdetails scrapers (no Steam Web API key required)."""

from __future__ import annotations

import csv
import json
import os
import random
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

SEARCH_URL = "https://store.steampowered.com/search/results/"
APPDETAILS_URL = "https://store.steampowered.com/api/appdetails"
from . import __version__

USER_AGENT = f"steam-python-tools/{__version__} (+https://github.com/steamplus-kit/steam-python-tools)"
RETRY_STATUS_CODES = {429, 500, 502, 503, 504}


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "zh-CN,zh;q=0.9"})
    return session


def parse_search_html(results_html: str) -> list[dict]:
    soup = BeautifulSoup(results_html, "html.parser")
    items: list[dict] = []
    for row in soup.select("a.search_result_row"):
        appid = (row.get("data-ds-appid") or "").strip()
        if not appid.isdigit():
            continue
        title_tag = row.select_one(".title")
        released_tag = row.select_one(".search_released")
        review_tag = row.select_one(".search_review_summary")
        review_summary = ""
        if review_tag and review_tag.get("data-tooltip-html"):
            review_summary = review_tag["data-tooltip-html"].split("<br>")[0].strip()

        discount_tag = row.select_one(".discount_block")
        discount_percent = 0
        if discount_tag and str(discount_tag.get("data-discount", "")).lstrip("-").isdigit():
            discount_percent = abs(int(discount_tag["data-discount"]))

        final_price_tag = row.select_one(".discount_final_price") or row.select_one(".search_price")
        price_text = ""
        if final_price_tag:
            # Steam sometimes injects a screen-reader label into .search_price; strip aria label content.
            for label in final_price_tag.select(".discount_aria_label, .search_price_aria_label"):
                label.decompose()
            price_text = " ".join(final_price_tag.get_text(" ", strip=True).split())

        tagids: list[int] = []
        raw_tags = row.get("data-ds-tagids")
        if raw_tags:
            try:
                parsed = json.loads(raw_tags)
                if isinstance(parsed, list):
                    tagids = [int(t) for t in parsed]
            except (ValueError, TypeError):
                pass

        platforms = [
            name
            for name in ("win", "mac", "linux")
            if row.select_one(f".platform_img.{name}") is not None
        ]

        items.append(
            {
                "appid": int(appid),
                "name": title_tag.get_text(strip=True) if title_tag else "",
                "release_date": released_tag.get_text(strip=True) if released_tag else "",
                "review_summary": review_summary,
                "discount_percent": discount_percent,
                "price_text": price_text,
                "platforms": platforms,
                "tagids": tagids,
            }
        )
    return items


def search_steam(
    term: str = "",
    tags: str = "",
    cc: str = "cn",
    lang: str = "schinese",
    count: int = 50,
    max_items: int = 0,
    max_pages: int = 0,
    sort_by: str = "",
    delay: float = 0.4,
    retries: int = 3,
    session: requests.Session | None = None,
) -> dict:
    own_session = session is None
    session = session or make_session()
    found: dict[int, dict] = {}
    total_reported: int | None = None
    start = 0
    page = 0

    try:
        while True:
            if max_items > 0 and len(found) >= max_items:
                break
            if max_pages > 0 and page >= max_pages:
                break

            page_size = min(count, max_items - len(found)) if max_items > 0 else count
            params: dict[str, Any] = {
                "query": term,
                "start": str(start),
                "count": str(page_size),
                "infinite": "1",
                "l": lang,
                "cc": cc,
            }
            if tags:
                params["tags"] = tags
            if sort_by:
                params["sort_by"] = sort_by

            payload: dict | None = None
            for attempt in range(retries):
                try:
                    resp = session.get(SEARCH_URL, params=params, timeout=30)
                    resp.raise_for_status()
                    payload = resp.json()
                    break
                except (requests.RequestException, ValueError) as exc:
                    if attempt + 1 >= retries:
                        raise RuntimeError(f"Steam 搜索请求失败 (start={start}): {exc}") from None
                    time.sleep(min(2 ** attempt, 8))

            assert payload is not None
            if total_reported is None:
                total_reported = payload.get("total_count")
            rows = parse_search_html(payload.get("results_html") or "")
            page += 1
            new_count = 0
            for item in rows:
                if item["appid"] not in found:
                    found[item["appid"]] = item
                    new_count += 1

            print(
                f"第 {page} 页 (start={start}): 本页 {len(rows)} 条，新增 {new_count} 条，"
                f"累计去重 {len(found)} 条 / 官方总数 {total_reported}"
            )

            if not rows or new_count == 0:
                break
            if total_reported is not None and total_reported > 0 and len(found) >= total_reported:
                break
            start += page_size
            if delay > 0:
                time.sleep(delay)

        items = list(found.values())
        if max_items > 0:
            items = items[:max_items]
        return {
            "term": term,
            "tags": tags,
            "cc": cc,
            "lang": lang,
            "total_count_reported": total_reported,
            "collected_count": len(items),
            "appids": [item["appid"] for item in items],
            "apps": items,
            "fetchedAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        }
    finally:
        if own_session:
            session.close()


def _simplify_appdetails(data: dict) -> dict:
    release = data.get("release_date") or {}
    price_overview = data.get("price_overview") or {}
    price_info: dict[str, Any] = {}
    if isinstance(price_overview, dict) and price_overview:
        price_info = {
            "currency": price_overview.get("currency", ""),
            "initial_formatted": price_overview.get("initial_formatted", ""),
            "final_formatted": price_overview.get("final_formatted", ""),
            "discount_percent": price_overview.get("discount_percent", 0),
        }

    achievements = data.get("achievements")
    achievement_count = achievements.get("total") if isinstance(achievements, dict) else None
    platforms_dict = data.get("platforms") or {}

    return {
        "name": data.get("name", ""),
        "type": data.get("type", ""),
        "is_free": bool(data.get("is_free", False)),
        "release_date": release.get("date", "") if isinstance(release, dict) else "",
        "coming_soon": bool(release.get("coming_soon", False)) if isinstance(release, dict) else False,
        "developers": data.get("developers") or [],
        "publishers": data.get("publishers") or [],
        "genres": [g.get("description", "") for g in (data.get("genres") or []) if g.get("description")],
        "platforms": [k for k in ("windows", "mac", "linux") if platforms_dict.get(k)],
        "achievements_total": achievement_count,
        "price": price_info,
    }


def fetch_appdetails_one(
    session: requests.Session,
    appid: str,
    countries: tuple[str, ...] = ("cn", "jp", "us"),
    lang: str = "schinese",
    retries: int = 4,
    timeout: float = 25.0,
) -> tuple[str, str, dict | None]:
    """Fetch simplified appdetails with region fallback. Returns (appid, status, data)."""
    last_status = "failed"
    for cc in countries:
        params = {"appids": appid, "l": lang, "cc": cc}
        for attempt in range(retries):
            try:
                resp = session.get(APPDETAILS_URL, params=params, timeout=timeout)
                if resp.status_code in RETRY_STATUS_CODES:
                    last_status = f"http_{resp.status_code}"
                    time.sleep(min(2 ** attempt + random.uniform(0, 0.5), 20))
                    continue
                if resp.status_code == 404:
                    last_status = "no_data"
                    break
                resp.raise_for_status()
                payload = resp.json().get(str(appid), {})
                if payload.get("success") and isinstance(payload.get("data"), dict):
                    return appid, "ok", _simplify_appdetails(payload["data"])
                # success=false often means region-locked: try next region
                last_status = "no_data"
                break
            except (requests.RequestException, ValueError):
                last_status = "request_error"
                time.sleep(min(1.5 * (attempt + 1), 10))
    return appid, last_status, None


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def read_appids_from_input_json(path: Path) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw_ids: list[Any] = []
    if isinstance(payload, list):
        raw_ids = payload
    elif isinstance(payload, dict):
        if isinstance(payload.get("appids"), list):
            raw_ids = payload["appids"]
        elif isinstance(payload.get("apps"), list):
            raw_ids = [item.get("appid") or item.get("id") for item in payload["apps"] if isinstance(item, dict)]
        elif isinstance(payload.get("apps_baseline"), dict):
            raw_ids = list(payload["apps_baseline"].keys())
    result = [str(v).removeprefix("app/") for v in raw_ids if str(v).removeprefix("app/").isdigit()]
    return list(dict.fromkeys(result))


def run_search(args) -> int:
    try:
        result = search_steam(
            term=args.term or "",
            tags=args.tags or "",
            cc=args.cc,
            lang=args.lang,
            count=args.count,
            max_items=args.max_items,
            max_pages=args.max_pages,
            sort_by=args.sort_by or "",
            delay=args.delay,
        )
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    output_path = Path(args.output).expanduser()
    if output_path.suffix.lower() == ".csv":
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = ["appid", "name", "release_date", "review_summary", "discount_percent", "price_text", "platforms", "tagids"]
        with output_path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for item in result["apps"]:
                row = dict(item)
                row["platforms"] = ";".join(item["platforms"])
                row["tagids"] = ";".join(str(t) for t in item["tagids"])
                writer.writerow(row)
    else:
        _atomic_write_text(output_path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"共收集 {result['collected_count']} 款游戏 -> {output_path}")
    return 0


def _details_to_csv_rows(records: dict[str, dict]) -> list[dict]:
    rows: list[dict] = []
    for appid in sorted(records.keys(), key=lambda x: int(x) if x.isdigit() else 0):
        rec = records[appid]
        data = rec.get("data") or {}
        price = data.get("price") or {}
        rows.append(
            {
                "appid": appid,
                "status": rec.get("status", ""),
                "name": data.get("name", ""),
                "release_date": data.get("release_date", ""),
                "developers": ";".join(data.get("developers") or []),
                "publishers": ";".join(data.get("publishers") or []),
                "genres": ";".join(data.get("genres") or []),
                "platforms": ";".join(data.get("platforms") or []),
                "is_free": data.get("is_free", ""),
                "discount_percent": price.get("discount_percent", ""),
                "final_price": price.get("final_formatted", "") or ("Free" if data.get("is_free") else ""),
            }
        )
    return rows


def run_appdetails(args) -> int:
    from .price_tools import collect_appids

    raw_appids: list[str] = []
    try:
        raw_appids.extend(collect_appids(args.appids, args.csv))
        for json_file in args.input_json or []:
            raw_appids.extend(read_appids_from_input_json(Path(json_file).expanduser()))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"读取输入 AppID 失败: {exc}", file=sys.stderr)
        return 1

    # Preserve order while deduplicating
    appids = list(dict.fromkeys(a for a in raw_appids if a.isdigit()))
    if not appids:
        print("请通过参数、--csv 或 --input-json 提供要查询的 AppID", file=sys.stderr)
        return 1

    output_path = Path(args.output).expanduser()
    cache_path = Path(args.cache).expanduser() if args.cache else Path(str(output_path) + ".partial.json")
    records: dict[str, dict] = {}
    if args.resume and cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            records = {str(k): v for k, v in (cached.get("records") or {}).items() if isinstance(v, dict)}
            print(f"从缓存恢复 {len(records)} 条记录: {cache_path}")
        except (OSError, ValueError) as exc:
            print(f"[warn] 缓存读取失败，将重新抓取: {exc}", file=sys.stderr)

    todo = [
        a for a in appids
        if str(records.get(a, {}).get("status")) not in ("ok", "no_data")
    ]
    countries = tuple(
        c for c in dict.fromkeys([args.cc] + [c.strip() for c in args.cc_fallbacks.split(",") if c.strip()]) if c
    )
    print(f"总计 {len(appids)} 个 AppID，待抓取 {len(todo)} 个（已完成 {len(appids) - len(todo)}），区服链: {list(countries)}")

    lock = threading.Lock()
    session_local = threading.local()
    done_count = 0

    def get_session() -> requests.Session:
        if not hasattr(session_local, "session"):
            session_local.session = make_session()
        return session_local.session

    def worker(appid: str) -> None:
        nonlocal done_count
        # Light jitter to smooth request bursts against Steam's storefront rate limit.
        time.sleep(random.uniform(0.05, max(args.interval, 0.05)))
        result_appid, status, data = fetch_appdetails_one(get_session(), appid, countries=countries, lang=args.lang)
        with lock:
            record: dict[str, Any] = {"status": status}
            if data is not None:
                record["data"] = data
            records[result_appid] = record
            done_count += 1
            current = done_count
        if current % args.save_every == 0:
            save_cache()

    def save_cache() -> None:
        with lock:
            snapshot = dict(records)
        _atomic_write_text(
            cache_path,
            json.dumps({"savedAt": datetime.now(timezone.utc).isoformat(), "records": snapshot}, ensure_ascii=False),
        )

    if todo:
        try:
            with ThreadPoolExecutor(max_workers=args.workers) as executor:
                futures = [executor.submit(worker, a) for a in todo]
                for future in as_completed(futures):
                    future.result()
        finally:
            save_cache()

    ordered = {str(a): records[a] for a in appids if a in records}
    counts: dict[str, int] = {}
    for rec in ordered.values():
        st = rec.get("status", "unknown")
        counts[st] = counts.get(st, 0) + 1

    if output_path.suffix.lower() == ".csv":
        _write_details_csv(output_path, _details_to_csv_rows(ordered))
    else:
        _atomic_write_text(
            output_path,
            json.dumps(
                {
                    "fetchedAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                    "total": len(ordered),
                    "summary": counts,
                    "records": ordered,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )

    if counts.get("ok", 0) == len(ordered) and cache_path.exists() and args.clean_cache:
        cache_path.unlink()
    print(f"完成: {counts} -> {output_path}")
    return 0 if counts.get("failed", 0) + sum(v for k, v in counts.items() if k.startswith("http_")) == 0 else 1


def _write_details_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "appid",
        "status",
        "name",
        "release_date",
        "developers",
        "publishers",
        "genres",
        "platforms",
        "is_free",
        "discount_percent",
        "final_price",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
