#!/usr/bin/env python3
"""
Offline tests for tour_brief.py analysis logic.
No network required — all data is synthetic.
"""

import unittest
from datetime import datetime, date, timedelta, time

from tour_brief import (
    m_to_ft,
    wind_dir_to_compass,
    hour_to_str,
    verify_refreeze,
    compute_warmup_rate,
    compute_corn_window,
    METERS_TO_FEET,
)


def _make_row(hour, fzl_ft, trip_date=None):
    """Build a minimal hourly row dict for testing."""
    d = trip_date or date(2026, 5, 9)
    return {
        "time": datetime.combine(d, time(hour, 0)),
        "fzl_ft": fzl_ft,
        "fzl_m": fzl_ft / METERS_TO_FEET if fzl_ft is not None else None,
        "temp_2m": 2.0,
        "t_850": -1.0,
        "t_700": -5.0,
        "t_500": -20.0,
        "wind_850_kt": 10.0,
        "wind_850_dir": 270.0,
        "cloud": 50.0,
        "rh": 70.0,
        "precip": 0.0,
    }


class TestMToFt(unittest.TestCase):
    def test_zero(self):
        self.assertAlmostEqual(m_to_ft(0), 0.0)

    def test_conversion(self):
        self.assertAlmostEqual(m_to_ft(1000), 3280.84, places=1)

    def test_none(self):
        self.assertIsNone(m_to_ft(None))


class TestWindDirToCompass(unittest.TestCase):
    def test_north(self):
        self.assertEqual(wind_dir_to_compass(0), "N")

    def test_east(self):
        self.assertEqual(wind_dir_to_compass(90), "E")

    def test_south(self):
        self.assertEqual(wind_dir_to_compass(180), "S")

    def test_west(self):
        self.assertEqual(wind_dir_to_compass(270), "W")

    def test_northeast(self):
        self.assertEqual(wind_dir_to_compass(45), "NE")

    def test_none(self):
        self.assertEqual(wind_dir_to_compass(None), "?")


class TestHourToStr(unittest.TestCase):
    def test_midnight(self):
        self.assertEqual(hour_to_str(0.0), "12:00 am")

    def test_noon(self):
        self.assertEqual(hour_to_str(12.0), "12:00 pm")

    def test_half_hour(self):
        self.assertEqual(hour_to_str(9.5), "9:30 am")

    def test_late_afternoon(self):
        self.assertEqual(hour_to_str(14.0), "2:00 pm")

    def test_rounding_to_next_hour(self):
        # 11.9983... rounds to 12:00 pm
        result = hour_to_str(11 + 59.9 / 60)
        self.assertIn("pm", result)


class TestVerifyRefreeze(unittest.TestCase):
    def _overnight_rows(self, fzl_values, base_date=None):
        """Build overnight rows (18:00 prev day → 08:00 trip day)."""
        d = base_date or date(2026, 5, 9)
        prev = d - timedelta(days=1)
        rows = []
        # 18:00–23:00 previous day, then 00:00–08:00 trip day
        hours_prev = list(range(18, 24))
        hours_trip = list(range(0, 9))
        all_hours = [(prev, h) for h in hours_prev] + [(d, h) for h in hours_trip]
        for (day, hr), fzl in zip(all_hours, fzl_values):
            rows.append({
                "time": datetime.combine(day, time(hr, 0)),
                "fzl_ft": fzl,
            })
        return rows

    def test_pass(self):
        # 15 hours all below 5000 ft — should PASS threshold of 6
        rows = self._overnight_rows([4000] * 15)
        result = verify_refreeze(rows, threshold_ft=5000, min_hours=6)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["longest_hours"], 15)

    def test_marginal(self):
        # Exactly 5 consecutive hours below 5000 (threshold 6 → N-1 = 5)
        fzls = [6000] * 5 + [4500] * 5 + [6000] * 5
        rows = self._overnight_rows(fzls)
        result = verify_refreeze(rows, threshold_ft=5000, min_hours=6)
        self.assertEqual(result["status"], "MARGINAL")

    def test_fail(self):
        # Only 3 hours below threshold, far short of 6
        fzls = [6000] * 6 + [4500] * 3 + [6000] * 6
        rows = self._overnight_rows(fzls)
        result = verify_refreeze(rows, threshold_ft=5000, min_hours=6)
        self.assertEqual(result["status"], "FAIL")

    def test_empty(self):
        result = verify_refreeze([], threshold_ft=5000, min_hours=6)
        self.assertEqual(result["longest_hours"], 0)
        self.assertEqual(result["status"], "FAIL")
        self.assertIsNone(result["block_start"])


class TestComputeWarmupRate(unittest.TestCase):
    def _day_rows(self, fzl_at_5, fzl_at_11, trip_date=None):
        d = trip_date or date(2026, 5, 9)
        return [_make_row(h, fzl_at_5 if h == 5 else fzl_at_11 if h == 11 else 4500, d)
                for h in range(4, 19)]

    def test_gentle(self):
        result = compute_warmup_rate(self._day_rows(4000, 5000))
        self.assertEqual(result["classification"], "GENTLE")
        self.assertAlmostEqual(result["rise_ft"], 1000)

    def test_moderate(self):
        result = compute_warmup_rate(self._day_rows(3000, 5000))
        self.assertEqual(result["classification"], "MODERATE")
        self.assertAlmostEqual(result["rise_ft"], 2000)

    def test_fast(self):
        result = compute_warmup_rate(self._day_rows(3000, 6500))
        self.assertEqual(result["classification"], "FAST")
        self.assertAlmostEqual(result["rise_ft"], 3500)

    def test_missing_hours(self):
        # No rows at all → should return None
        self.assertIsNone(compute_warmup_rate([]))

    def test_none_fzl(self):
        d = date(2026, 5, 9)
        rows = [_make_row(h, None, d) for h in range(4, 19)]
        self.assertIsNone(compute_warmup_rate(rows))


class TestComputeCornWindow(unittest.TestCase):
    def _gentle_warmup(self):
        return {"classification": "GENTLE", "rise_ft": 800,
                "start_fzl": 4000, "end_fzl": 4800, "start_hour": 5, "end_hour": 11}

    def test_valid_aspect_band_count(self):
        result = compute_corn_window(8500, 5500, "SW", self._gentle_warmup())
        self.assertIn("bands", result)
        # 8500, 7500, 6500, 5500 → 4 bands
        self.assertEqual(len(result["bands"]), 4)

    def test_unknown_aspect_returns_error(self):
        result = compute_corn_window(8500, 5500, "N", self._gentle_warmup())
        self.assertIn("error", result)

    def test_aspect_uppercased(self):
        result = compute_corn_window(8000, 7000, "sw", self._gentle_warmup())
        self.assertEqual(result["aspect"], "SW")

    def test_opens_before_closes(self):
        result = compute_corn_window(8000, 5000, "SE", self._gentle_warmup())
        for band in result["bands"]:
            self.assertLess(band["opens"], band["closes"])

    def test_lower_bands_open_earlier(self):
        result = compute_corn_window(8000, 5000, "E", self._gentle_warmup())
        bands = result["bands"]
        for i in range(len(bands) - 1):
            self.assertGreaterEqual(bands[i]["opens"], bands[i + 1]["opens"],
                                    "Higher elevations should open later or same")

    def test_fast_warmup_narrower_window(self):
        fast = {"classification": "FAST", "rise_ft": 4000,
                "start_fzl": 3000, "end_fzl": 7000, "start_hour": 5, "end_hour": 11}
        gentle = self._gentle_warmup()
        fast_result = compute_corn_window(8000, 8000, "SW", fast)
        gentle_result = compute_corn_window(8000, 8000, "SW", gentle)
        fast_width = fast_result["bands"][0]["closes"] - fast_result["bands"][0]["opens"]
        gentle_width = gentle_result["bands"][0]["closes"] - gentle_result["bands"][0]["opens"]
        self.assertLess(fast_width, gentle_width)


if __name__ == "__main__":
    unittest.main()
