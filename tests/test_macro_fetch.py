import unittest
from pydantic import ValidationError

from backend.data_story import DataStory
from backend.macro_fetch import (
    DataFetchRequest,
    _aggregate_points,
    _align_series,
    _date_chunks,
    _parse_ssi_date,
    _resolve_country,
    _sanitize_name,
)


class MacroFetchTests(unittest.TestCase):
    def test_request_validation(self):
        req = DataFetchRequest(provider="ssi", symbols=["FPT", "VCB"], metric="invest_100m")
        self.assertEqual(req.provider, "ssi")
        self.assertEqual(req.metric, "invest_100m")
        with self.assertRaises(ValidationError):
            DataFetchRequest(provider="unknown")

    def test_bucketing_and_alignment(self):
        pts_a = [("2020-01-15", 10.0), ("2020-03-20", 12.5), ("2020-06-28", 15.0)]
        pts_b = [("2020-03-10", 20.0), ("2020-06-30", 18.0)]
        ba = _aggregate_points(pts_a, "quarterly", "last")
        bb = _aggregate_points(pts_b, "quarterly", "last")
        self.assertEqual(ba, {"2020-03": 12.5, "2020-06": 15.0})
        periods, series = _align_series(
            [
                {"name": "FPT Corp!", "color": "#EA580C", "points": ba},
                {"name": "VCB", "color": "#15803D", "points": bb},
            ],
            decimals=1,
        )
        self.assertEqual(periods, ["2020-03", "2020-06"])
        self.assertEqual(series[0]["name"], "FPT Corp")
        # Kết quả phải hợp lệ trực tiếp với DataStory!
        story = DataStory(
            title="Test",
            source_label="SSI",
            data_mode="absolute",
            unit="nghìn VNĐ",
            periods=periods,
            series=series,
        )
        self.assertEqual(len(story.series), 2)

    def test_ssi_helpers_and_countries(self):
        self.assertEqual(_parse_ssi_date("24/01/2025"), "2025-01-24")
        self.assertIsNone(_parse_ssi_date("bad"))
        chunks = _date_chunks("2020-01-01", "2026-01-01", max_days=1000)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(_resolve_country("vn"), ("vn", "VNM", "Việt Nam"))
        self.assertEqual(_resolve_country("USA"), ("us", "USA", "Mỹ"))
        self.assertEqual(_sanitize_name("  FPT / Corp @ 2026  "), "FPT Corp 2026")


if __name__ == "__main__":
    unittest.main()
