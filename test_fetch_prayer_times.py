"""Unit tests for Mawaqit prayer time extraction, caching, and widget JSON export."""

from __future__ import annotations

import csv
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fetch_prayer_times import (
    CSV_COLUMNS,
    build_widget_payload,
    compute_iqama_wait_minutes,
    extract_conf_data,
    extract_prayer_days,
    format_hijri_date,
    load_or_fetch_conf_data,
    normalize_mosque_url,
    resolve_iqama_time,
    write_csv,
)


def _sample_conf_data() -> dict:
    """Build a minimal 12-month Mawaqit confData fixture."""
    calendar = []
    iqama_calendar = []
    for _month in range(1, 13):
        month_adhan = {}
        month_iqama = {}
        for day in range(1, 32):
            month_adhan[str(day)] = [
                "04:25",
                "05:27",
                "11:41",
                "15:06",
                "17:54",
                "18:56",
            ]
            month_iqama[str(day)] = ["+10", "+10", "+10", "+5", "19:15"]
        calendar.append(month_adhan)
        iqama_calendar.append(month_iqama)

    return {
        "name": "Test Mosque",
        "timezone": "Asia/Jakarta",
        "hijriAdjustment": -1,
        "iqamaEnabled": True,
        "calendar": calendar,
        "iqamaCalendar": iqama_calendar,
    }


class TestMawaqitExtractor(unittest.TestCase):
    def test_normalize_mosque_url_accepts_full_url_and_slug(self) -> None:
        self.assertEqual(
            normalize_mosque_url(" https://mawaqit.net/fr/mosquee-test "),
            "https://mawaqit.net/fr/mosquee-test",
        )
        self.assertEqual(
            normalize_mosque_url("mushalla-annajah-depok-kota-depok-16434-indonesia"),
            "https://mawaqit.net/en/mushalla-annajah-depok-kota-depok-16434-indonesia",
        )
        with self.assertRaises(ValueError):
            normalize_mosque_url("   ")

    def test_extract_conf_data_handles_semicolon_inside_json_string(self) -> None:
        payload = _sample_conf_data()
        payload["announcements"] = [{"text": "hello }; world"}]
        html = f"""
        <html><head></head><body>
        <script>console.log("other");</script>
        <script>
            let confData = {json.dumps(payload)};
            let otherVar = 42;
        </script>
        </body></html>
        """
        extracted = extract_conf_data(html)
        self.assertEqual(extracted["name"], "Test Mosque")
        self.assertEqual(extracted["announcements"][0]["text"], "hello }; world")

    def test_resolve_iqama_time_and_wait_minutes(self) -> None:
        self.assertEqual(resolve_iqama_time("04:25", "+10"), "04:35")
        self.assertEqual(resolve_iqama_time("23:55", "+10"), "00:05")
        self.assertEqual(resolve_iqama_time("18:56", "19:15"), "19:15")
        self.assertEqual(resolve_iqama_time("11:41", None), "")
        self.assertEqual(compute_iqama_wait_minutes("04:25", "04:35"), 10)
        self.assertEqual(compute_iqama_wait_minutes("18:56", "19:15"), 19)
        self.assertEqual(compute_iqama_wait_minutes("23:55", "00:05"), 10)
        self.assertIsNone(compute_iqama_wait_minutes("11:41", ""))

    def test_extract_prayer_days_wraps_across_year_boundary(self) -> None:
        conf_data = _sample_conf_data()
        records = extract_prayer_days(
            conf_data, start_date=dt.date(2026, 12, 20), days=30
        )
        self.assertEqual(len(records), 30)
        self.assertEqual(records[0]["date"], "2026-12-20")
        self.assertEqual(records[11]["date"], "2026-12-31")
        self.assertEqual(records[12]["date"], "2027-01-01")
        self.assertEqual(records[-1]["date"], "2027-01-18")
        self.assertEqual(records[0]["fajr_iqama"], "04:35")
        self.assertEqual(records[0]["isha_iqama"], "19:15")

    def test_build_widget_payload_contains_today_tomorrow_and_waits(self) -> None:
        conf_data = _sample_conf_data()
        payload = build_widget_payload(conf_data, start_date=dt.date(2026, 11, 28))
        self.assertEqual(payload["mosque"], "Test Mosque")
        self.assertEqual(payload["hijriAdjustment"], -1)
        self.assertEqual(payload["utc_offset_seconds"], 7 * 3600)
        self.assertFalse(payload["stale_cache"])
        self.assertEqual(payload["today"]["date"], "2026-11-28")
        self.assertEqual(payload["today"]["hijri"], "16 Jumada al-Akhirah 1448 AH")
        self.assertEqual(
            payload["today"]["hijri_after_maghrib"], "17 Jumada al-Akhirah 1448 AH"
        )
        self.assertEqual(payload["tomorrow"]["date"], "2026-11-29")
        self.assertEqual(payload["today"]["iqama_wait_minutes"]["fajr"], 10)
        self.assertEqual(payload["today"]["iqama_wait_minutes"]["maghrib"], 5)
        self.assertEqual(payload["today"]["iqama_wait_minutes"]["isha"], 19)
        self.assertEqual(
            format_hijri_date(dt.date(2026, 11, 28), 0),
            "17 Jumada al-Akhirah 1448 AH",
        )

    def test_cache_reuses_same_day_and_falls_back_when_offline(self) -> None:
        conf_data = _sample_conf_data()
        html = f"<html><body><script>let confData = {json.dumps(conf_data)};</script></body></html>"

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_dir = Path(tmpdir)
            with mock.patch("fetch_prayer_times.fetch_html", return_value=html) as m_fetch:
                data1, stale1 = load_or_fetch_conf_data(
                    "https://mawaqit.net/en/test", cache_dir=cache_dir
                )
                data2, stale2 = load_or_fetch_conf_data(
                    "https://mawaqit.net/en/test", cache_dir=cache_dir
                )
                self.assertEqual(m_fetch.call_count, 1)
                self.assertEqual(data1["name"], "Test Mosque")
                self.assertEqual(data2["name"], "Test Mosque")
                self.assertFalse(stale1)
                self.assertFalse(stale2)

            with mock.patch(
                "fetch_prayer_times.fetch_html", side_effect=RuntimeError("offline")
            ):
                data3, stale3 = load_or_fetch_conf_data(
                    "https://mawaqit.net/en/test",
                    cache_dir=cache_dir,
                    force_refresh=True,
                )
                self.assertEqual(data3["name"], "Test Mosque")
                self.assertTrue(stale3)

    def test_write_csv_outputs_expected_header_and_rows(self) -> None:
        conf_data = _sample_conf_data()
        records = extract_prayer_days(
            conf_data, start_date=dt.date(2026, 11, 28), days=30
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "out.csv"
            write_csv(records, csv_path)
            with csv_path.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))

        self.assertEqual(len(rows), 30)
        self.assertEqual(tuple(rows[0].keys()), CSV_COLUMNS)
        self.assertEqual(rows[0]["date"], "2026-11-28")
        self.assertEqual(rows[-1]["date"], "2026-12-27")


if __name__ == "__main__":
    unittest.main()
