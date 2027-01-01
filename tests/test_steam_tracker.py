import csv
import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from steam_python_tools.steam_tracker import (
    filter_blocked_api,
    merge_blocked_apps,
    parse_delisted_html,
    parse_regional_html,
    read_manual_csv,
    run_blocked,
    run_delisted,
)

DELISTED_HTML = """
<html><body>
<table id="delisted-apps"><tbody>
  <tr><td>61.51% ✔</td><td>1001</td><td>Game One</td><td>Purchase disabled</td><td>12/2024</td><td>$1,234.50</td><td>25</td></tr>
  <tr><td>0.5%</td><td>1002</td><td>Game Two</td><td>Retail only</td><td>03/2020</td><td></td><td>?</td></tr>
</tbody></table>
<table id="unscannable-apps"><tbody>
  <tr><td>10%</td><td>1001</td><td>Game One Real Delist</td><td>Delisted</td><td>05/2023</td><td>$5</td><td>10</td></tr>
</tbody></table>
</body></html>
"""


class SteamTrackerTests(unittest.TestCase):
    def test_parse_delisted_scarcity_dedup_and_types(self):
        games = parse_delisted_html(DELISTED_HTML, fetched_at="2027-01-01T00:00:00+00:00")
        self.assertEqual(len(games), 2)
        by_id = {g["appId"]: g for g in games}
        self.assertEqual(by_id[1001]["delistType"], "delisted")
        self.assertEqual(by_id[1001]["delistedAt"], "2023-05")
        self.assertEqual(by_id[1001]["ownerPercentage"], 10.0)
        self.assertEqual(by_id[1001]["keyshopPrice"], 5.0)
        self.assertEqual(by_id[1002]["delistType"], "retail_only")
        self.assertEqual(by_id[1002]["achievementCount"], -1)
        self.assertIsNone(by_id[1002]["keyshopPrice"])

    def test_blocked_api_filter_and_regional_html(self):
        payload = {
            "success": True,
            "removed_apps": [
                {"appid": 10, "name": "Banned Game", "category_id": 20, "category": "Banned"},
                {"appid": 20, "name": "Buy Disabled", "category_id": 3, "category": "Purchase disabled"},
                {"appid": 30, "name": "Other", "category_id": 99},
            ],
        }
        api_apps = filter_blocked_api(payload)
        self.assertEqual([a["appid"] for a in api_apps], [10, 20])

        html = "<table><tr><th>Owner</th></tr><tr><td>5%</td><td>40</td><td>Regional</td><td>game</td><td>2024-01</td></tr></table>"
        regional = parse_regional_html(html)
        self.assertEqual(len(regional), 1)
        self.assertEqual(regional[0]["appid"], 40)
        self.assertEqual(regional[0]["categoryId"], 10)

        merged = merge_blocked_apps(api_apps, regional, [{"appid": 10, "name": "Dup Manual"}])
        self.assertEqual(len(merged), 3)
        self.assertEqual(merged[0]["name"], "Banned Game")

    def test_manual_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "m.csv"
            p.write_text("AppID,name,category\n440,TF2,好评500\n,empty\n", encoding="utf-8")
            items = read_manual_csv(p)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["category"], "好评500")
            self.assertEqual(items[0]["source"], "manual")

    def test_offline_cli_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            h_path = base / "delisted.html"
            h_path.write_text(DELISTED_HTML, encoding="utf-8")
            csv_out = base / "delisted.csv"
            rc = run_delisted(Namespace(from_html=str(h_path), format="auto", timeout=1, output=str(csv_out)))
            self.assertEqual(rc, 0)
            with csv_out.open(encoding="utf-8-sig") as fh:
                self.assertEqual(len(list(csv.DictReader(fh))), 2)

            api_json = base / "api.json"
            api_json.write_text(json.dumps({"success": True, "removed_apps": [{"appid": 10, "name": "A", "category_id": 20}]}), encoding="utf-8")
            manual_csv = base / "manual.csv"
            manual_csv.write_text("appid,name\n10,Dup\n50,ManualGame\n", encoding="utf-8")
            out_json = base / "blocked.json"
            rc = run_blocked(
                Namespace(
                    category_ids="3,20",
                    skip_api=False,
                    from_api_json=str(api_json),
                    regional_url=None,
                    regional_html=None,
                    manual_csv=[str(manual_csv)],
                    manual_category="manual",
                    manual_category_id=500,
                    merge_existing=False,
                    strict=False,
                    format="json",
                    timeout=1,
                    output=str(out_json),
                )
            )
            self.assertEqual(rc, 0)
            data = json.loads(out_json.read_text(encoding="utf-8"))["data"]
            self.assertEqual(len(data), 2)


if __name__ == "__main__":
    unittest.main()
