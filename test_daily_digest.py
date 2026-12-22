import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import daily_digest


class DigestTests(unittest.TestCase):
    def test_collect_digest_makes_three_api_calls_and_parses_payloads(self):
        responses = [
            {"hits": [{"title": "Headline", "url": "https://example.com/story"}]},
            {
                "current": {
                    "temperature_2m": 20,
                    "apparent_temperature": 19,
                    "weather_code": 0,
                    "relative_humidity_2m": 40,
                    "wind_speed_10m": 5,
                }
            },
            {"quote": "Keep going.", "author": "A. Writer"},
        ]
        with patch.object(daily_digest, "fetch_json", side_effect=responses) as fetch:
            result = daily_digest.collect_digest(10, 20)
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(result["headlines"][0]["title"], "Headline")
        self.assertEqual(result["weather"]["temperature_2m"], 20)
        self.assertEqual(result["quote"]["author"], "A. Writer")

    def test_html_escapes_api_content(self):
        data = {
            "date": "Today",
            "headlines": [{"title": "<script>alert(1)</script>", "url": "https://example.com"}],
            "weather": {"temperature_2m": 2, "apparent_temperature": 1, "weather_code": 0},
            "quote": {"quote": "<b>Be kind</b>", "author": "A < B"},
        }
        rendered = daily_digest.render_html(data, "Town & City")
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertIn("Town &amp; City", rendered)
        self.assertIn("&lt;b&gt;Be kind&lt;/b&gt;", rendered)


class UtilityTests(unittest.TestCase):
    def test_csv_summary_reports_numeric_and_missing_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scores.csv"
            with path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["score", "name"])
                writer.writerow(["2", "Ada"])
                writer.writerow(["4", ""])
            report = daily_digest.summarize_csv(path)
        self.assertIn("Rows: 2", report)
        self.assertIn("Numeric: min 2, max 4, mean 3", report)
        self.assertIn("name: 1 filled, 1 missing", report)

    def test_organizer_dry_run_and_collision_safe_moves(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "report.TXT").write_text("one", encoding="utf-8")
            (folder / "notes.txt").write_text("two", encoding="utf-8")
            dry_run = daily_digest.organize_files(folder)
            self.assertEqual(len(dry_run), 2)
            self.assertTrue((folder / "report.TXT").exists())
            actual = daily_digest.organize_files(folder, apply_changes=True)
            self.assertEqual(len(actual), 2)
            self.assertTrue((folder / "txt" / "report.TXT").exists())
            self.assertTrue((folder / "txt" / "notes.txt").exists())

    def test_prompt_sheet_contains_ten_tasks(self):
        self.assertEqual(len(daily_digest.PROMPTS), 10)


if __name__ == "__main__":
    unittest.main()
