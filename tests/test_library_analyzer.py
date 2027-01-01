import json
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

from steam_python_tools.library_analyzer import (
    _extract_games_list,
    analyze_library,
    build_prompt,
    run_library_stats,
)


class LibraryAnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.games = [
            {"appid": 1, "name": "Never", "playtime_forever": 0},
            {"appid": 2, "name": "Brief", "playtime_forever": 150},  # 2.5h
            {"appid": 3, "name": "Mid", "playtime_forever": 1800},   # 30h
            {"appid": 4, "name": "Pro", "playtime_forever": 12000},  # 200h
        ]

    def test_analyze_library_stats_and_prompt(self):
        report = analyze_library(self.games)
        self.assertEqual(report.total_games, 4)
        self.assertEqual(report.total_hours, 232.5)
        self.assertEqual(report.median_hours, 16.2)
        self.assertEqual(report.never_played_count, 1)
        self.assertEqual(report.dust_collectors_count, 1)  # only Brief (0 < 150 < 600)
        self.assertEqual(report.over_threshold_count, 1)
        self.assertEqual(report.playtime_distribution["0小时"], 1)
        self.assertEqual(report.playtime_distribution["2-10小时"], 1)
        self.assertEqual(report.top_games[0]["name"], "Pro")

        prompt = build_prompt(report)
        self.assertIn("游戏总数：4 款", prompt)
        self.assertIn("Pro: 200.0小时", prompt)
        self.assertNotIn("3,200", prompt)
        self.assertNotIn("成本", prompt)

    def test_extract_games_list_shapes(self):
        self.assertEqual(len(_extract_games_list({"response": {"games": [1]}})), 1)
        self.assertEqual(len(_extract_games_list({"games": [1, 2]})), 2)
        self.assertEqual(len(_extract_games_list([1, 2, 3])), 3)
        with self.assertRaises(ValueError):
            _extract_games_list({"foo": 1})

    def test_offline_run_library_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "owned.json"
            src.write_text(json.dumps({"response": {"games": self.games}}), encoding="utf-8")
            out = base / "report.json"
            rc = run_library_stats(
                Namespace(
                    from_json=str(src),
                    recent_json=None,
                    api_key=None,
                    steam_id=None,
                    dust_hours=10.0,
                    over_hours=100.0,
                    prompt_output=None,
                    print_prompt=False,
                    output=str(out),
                )
            )
            self.assertEqual(rc, 0)
            self.assertTrue(out.is_file())
            prompt_file = base / "report_prompt.txt"
            self.assertTrue(prompt_file.is_file())


if __name__ == "__main__":
    unittest.main()
