import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import requests

from steam_python_tools.price_tools import (
    ItadApiError,
    ItadClient,
    collect_appids,
    first_discount_days,
    format_price,
    read_appids_from_csv,
)


class PriceToolsTests(unittest.TestCase):
    def test_collect_appids_formats_and_dedup(self):
        ids = collect_appids(["730, 570", "440，730", "app/570"])
        self.assertEqual(ids, ["730", "570", "440"])
        with self.assertRaises(ValueError):
            collect_appids(["not-a-number"])

    def test_read_appids_from_csv_case_insensitive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "games.csv"
            path.write_text("Steam_ID,name\n8930,Game A\n,Empty\n440,Game B\n", encoding="utf-8")
            self.assertEqual(read_appids_from_csv(path), ["8930", "440"])

    def test_first_discount_days_uses_earliest_timestamp(self):
        history = [
            {"timestamp": "2021-07-15T00:00:00Z", "deal": {"cut": 50}},
            {"timestamp": "2021-02-15T00:00:00Z", "deal": {"cut": 25}},
            {"timestamp": "2021-12-31T00:00:00Z", "deal": {"cut": 50}},
            {"timestamp": "2020-06-15T00:00:00Z", "deal": {"cut": 0}},
        ]
        days = first_discount_days(history, "2021-01-01")
        self.assertEqual(days[25], 45)
        self.assertEqual(days[50], 195)
        self.assertNotIn(0, days)
        self.assertEqual(first_discount_days(history, None), {})

    def test_format_price(self):
        self.assertEqual(format_price({"amount": 68.0, "currency": "CNY"}), "¥68.00")
        self.assertEqual(format_price({"amount": 9.99, "currency": "USD"}), "$9.99")
        self.assertEqual(format_price(None), "N/A")

    def test_api_error_redacts_key(self):
        client = ItadClient("super-secret-key")
        resp = MagicMock(status_code=400)
        resp.raise_for_status.side_effect = requests.HTTPError("400 Bad Request", response=resp)
        client.session = MagicMock()
        client.session.request.return_value = resp
        with self.assertRaises(ItadApiError) as ctx:
            client.game_info("abc")
        self.assertNotIn("super-secret-key", str(ctx.exception))

    def test_lookup_appids_maps_response(self):
        client = ItadClient("k")
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {"app/730": "uuid-1", "app/999999": None}
        client.session = MagicMock()
        client.session.request.return_value = resp
        self.assertEqual(client.lookup_appids(["730", "999999"]), {"730": "uuid-1", "999999": None})


if __name__ == "__main__":
    unittest.main()
