import csv
import tempfile
import unittest
from pathlib import Path

from steam_python_tools.steamdb_html import collect_html_files, parse_steamdb_html, write_csv

SAMPLE_HTML = """
<html><body>
<a class="app" data-appid="999999">Header search item</a>
<table>
<tr class="app" data-appid="8930">
  <td data-sort="8930"><a href="/app/8930/" class="info-icon">Store</a></td>
  <td class="applogo"></td>
  <td><div><a class="b" href="/app/8930/">Sid Meier&apos;s Civilization&reg; V</a></div></td>
  <td data-sort="1285027200">Sep 2010</td>
</tr>
<tr class="app" data-appid="440">
  <td data-sort="440"></td>
  <td><a class="b" href="/app/440/">Team Fortress 2</a></td>
  <td data-sort="1194470400">Oct 2007</td>
</tr>
<tr class="app" data-appid="8930">
  <td><a class="b">Duplicate row</a></td>
</tr>
</table>
</body></html>
"""


class SteamDbHtmlTests(unittest.TestCase):
    def test_parse_rows_entities_dedup_and_sort(self):
        rows = parse_steamdb_html(SAMPLE_HTML)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["steam_id"], "8930")
        self.assertEqual(rows[0]["name"], "Sid Meier's Civilization® V")
        self.assertEqual(rows[0]["release_date"], "2010-09")
        self.assertEqual(rows[1]["steam_id"], "440")
        self.assertEqual(rows[1]["release_date"], "2007-10")

    def test_write_csv_and_collect_files(self):
        rows = parse_steamdb_html(SAMPLE_HTML)
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            csv_path = base / "out" / "games.csv"
            write_csv(rows, csv_path)
            with csv_path.open(encoding="utf-8-sig", newline="") as fh:
                loaded = list(csv.DictReader(fh))
            self.assertEqual(list(loaded[0].keys()), ["steam_id", "name", "release_date"])
            self.assertEqual(len(loaded), 2)

            (base / "a.html").write_text("<html></html>", encoding="utf-8")
            (base / "b.htm").write_text("<html></html>", encoding="utf-8")
            found = collect_html_files([str(base)])
            self.assertEqual({p.name for p in found}, {"a.html", "b.htm"})


if __name__ == "__main__":
    unittest.main()
