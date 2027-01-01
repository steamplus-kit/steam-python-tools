import csv
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import MagicMock, patch

from steam_python_tools.store_scraper import (
    fetch_appdetails_one,
    parse_search_html,
    read_appids_from_input_json,
    run_appdetails,
    search_steam,
)

RESULTS_HTML = """
<div>
<a class="search_result_row" data-ds-appid="4209920" data-ds-tagids="[493,7926]">
  <div class="search_name"><span class="title">测试游戏</span></div>
  <span class="platform_img win"></span><span class="platform_img mac"></span>
  <div class="search_released">2026 年 9 月 23 日</div>
  <span class="search_review_summary" data-tooltip-html="特别好评&lt;br&gt;此游戏的 2,937 篇评测"></span>
  <div class="discount_block" data-discount="37"><div class="discount_pct">-37%</div><div class="discount_final_price">¥18.71</div></div>
</a>
<a class="search_result_row" data-ds-appid="440">
  <span class="title">Team Fortress 2</span>
  <div class="search_price">Free To Play</div>
</a>
</div>
"""


class StoreScraperTests(unittest.TestCase):
    def test_parse_search_html(self):
        items = parse_search_html(RESULTS_HTML)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["appid"], 4209920)
        self.assertEqual(items[0]["name"], "测试游戏")
        self.assertEqual(items[0]["review_summary"], "特别好评")
        self.assertEqual(items[0]["discount_percent"], 37)
        self.assertEqual(items[0]["price_text"], "¥18.71")
        self.assertEqual(items[0]["platforms"], ["win", "mac"])
        self.assertEqual(items[0]["tagids"], [493, 7926])
        self.assertEqual(items[1]["price_text"], "Free To Play")

    def test_search_steam_pagination_dedup(self):
        session = MagicMock()
        page1 = MagicMock()
        page1.raise_for_status.return_value = None
        page1.json.return_value = {"total_count": 3, "results_html": RESULTS_HTML}
        page2 = MagicMock()
        page2.raise_for_status.return_value = None
        page2.json.return_value = {"total_count": 3, "results_html": '<a class="search_result_row" data-ds-appid="570"><span class="title">Dota 2</span></a>'}
        session.get.side_effect = [page1, page2]
        result = search_steam(tags="18594", delay=0, session=session)
        self.assertEqual(result["collected_count"], 3)
        self.assertEqual(result["appids"], [4209920, 440, 570])
        self.assertEqual(session.get.call_count, 2)

    def test_fetch_appdetails_region_fallback_and_simplify(self):
        session = MagicMock()
        cn_resp = MagicMock()
        cn_resp.status_code = 200
        cn_resp.raise_for_status.return_value = None
        cn_resp.json.return_value = {"730": {"success": False}}
        jp_data = {
            "name": "Test Game",
            "type": "game",
            "is_free": False,
            "release_date": {"coming_soon": False, "date": "Jan 1, 2024"},
            "developers": ["Dev"],
            "publishers": ["Pub"],
            "genres": [{"id": "1", "description": "Action"}],
            "platforms": {"windows": True, "mac": False, "linux": True},
            "achievements": {"total": 42, "highlighted": []},
            "price_overview": {"currency": "JPY", "initial_formatted": "¥1000", "final_formatted": "¥500", "discount_percent": 50},
        }
        jp_resp = MagicMock()
        jp_resp.status_code = 200
        jp_resp.raise_for_status.return_value = None
        jp_resp.json.return_value = {"730": {"success": True, "data": jp_data}}
        session.get.side_effect = [cn_resp, jp_resp]

        with patch("steam_python_tools.store_scraper.time.sleep", return_value=None):
            appid, status, data = fetch_appdetails_one(session, "730", countries=("cn", "jp"))
        self.assertEqual((appid, status), ("730", "ok"))
        self.assertEqual(data["name"], "Test Game")
        self.assertEqual(data["genres"], ["Action"])
        self.assertEqual(data["platforms"], ["windows", "linux"])
        self.assertEqual(data["achievements_total"], 42)
        self.assertEqual(data["price"]["discount_percent"], 50)

    def test_read_appids_from_input_json_and_run_appdetails_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            in_json = base / "search.json"
            in_json.write_text(json.dumps({"appids": [730, 440, 440]}), encoding="utf-8")
            self.assertEqual(read_appids_from_input_json(in_json), ["730", "440"])

            out_csv = base / "details.csv"
            with patch("steam_python_tools.store_scraper.fetch_appdetails_one") as mock_fetch, patch(
                "steam_python_tools.store_scraper.time.sleep", return_value=None
            ):
                def fake_fetch(session, appid, countries, lang):
                    return appid, "ok", {"name": f"G{appid}", "developers": ["D"], "publishers": [], "genres": [], "platforms": [], "price": {}}

                mock_fetch.side_effect = fake_fetch
                args = Namespace(
                    appids=[],
                    csv=None,
                    input_json=[str(in_json)],
                    output=str(out_csv),
                    cache=str(base / "cache.json"),
                    resume=True,
                    clean_cache=True,
                    cc="cn",
                    cc_fallbacks="jp,us",
                    lang="schinese",
                    workers=2,
                    interval=0,
                    save_every=1,
                )
                self.assertEqual(run_appdetails(args), 0)
                self.assertFalse((base / "cache.json").exists())
                with out_csv.open(encoding="utf-8-sig") as fh:
                    rows = list(csv.DictReader(fh))
                self.assertEqual(len(rows), 2)
                self.assertEqual(mock_fetch.call_count, 2)


if __name__ == "__main__":
    unittest.main()
