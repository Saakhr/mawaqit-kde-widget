"""Fetch prayer schedules from a Mawaqit mosque page and export to CSV or JSON."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests
from bs4 import BeautifulSoup

DEFAULT_URL = "https://mawaqit.net/en/mushalla-annajah-depok-kota-depok-16434-indonesia"
DEFAULT_OUTPUT = "prayer_times_30d.csv"
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "masjid_time"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36"
)

ADHAN_FIELDS = ("fajr", "shuruq", "dhuhr", "asr", "maghrib", "isha")
IQAMA_PRAYERS = ("fajr", "dhuhr", "asr", "maghrib", "isha")
IQAMA_FIELDS = tuple(f"{prayer}_iqama" for prayer in IQAMA_PRAYERS)
# Indices in ADHAN_FIELDS corresponding to the 5 iqama prayers (skipping shuruq at index 1).
IQAMA_ADHAN_INDICES = (0, 2, 3, 4, 5)
CSV_COLUMNS = ("date", *ADHAN_FIELDS, *IQAMA_FIELDS)
HIJRI_MONTHS = (
    "Muharram",
    "Safar",
    "Rabi al-Awwal",
    "Rabi al-Thani",
    "Jumada al-Ula",
    "Jumada al-Akhirah",
    "Rajab",
    "Sha'ban",
    "Ramadan",
    "Shawwal",
    "Dhu al-Qi'dah",
    "Dhu al-Hijjah",
)


def normalize_mosque_url(url_or_slug: str) -> str:
    """Normalize a full Mawaqit URL or bare mosque slug into a full HTTPS URL."""
    cleaned = url_or_slug.strip()
    if not cleaned:
        raise ValueError("Mosque URL or slug cannot be empty")
    if cleaned.startswith(("http://", "https://")):
        return cleaned
    return f"https://mawaqit.net/en/{cleaned.lstrip('/')}"


def fetch_html(url: str, timeout: int = 15) -> str:
    """Fetch raw HTML for a public Mawaqit mosque page."""
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    response.raise_for_status()
    return response.text


def extract_conf_data(html: str) -> dict[str, Any]:
    """Extract and parse the embedded `confData` JSON object from Mawaqit HTML."""
    soup = BeautifulSoup(html, "html.parser")
    decoder = json.JSONDecoder()

    for script in soup.find_all("script"):
        text = script.string
        if not text or "confData" not in text:
            continue

        marker_idx = text.find("confData")
        brace_idx = text.find("{", marker_idx)
        if brace_idx == -1:
            continue

        conf_data, _ = decoder.raw_decode(text, brace_idx)
        if isinstance(conf_data, dict):
            return conf_data

    raise ValueError("Could not locate valid confData JSON in the page HTML.")


def _hhmm_to_minutes(hhmm: str) -> int:
    """Convert an 'HH:MM' string into minutes since midnight."""
    hour_str, minute_str = hhmm.strip().split(":", maxsplit=1)
    return int(hour_str) * 60 + int(minute_str)


def resolve_iqama_time(adhan_hhmm: str, iqama_spec: str | None) -> str:
    """Resolve an iqama time from an offset (e.g. '+10') or fixed 'HH:MM' value."""
    if not iqama_spec:
        return ""

    spec = iqama_spec.strip()
    if ":" in spec:
        return spec

    try:
        offset_minutes = int(spec)
    except ValueError:
        return spec

    total_minutes = (_hhmm_to_minutes(adhan_hhmm) + offset_minutes) % (24 * 60)
    return f"{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def compute_iqama_wait_minutes(adhan_hhmm: str, iqama_hhmm: str) -> int | None:
    """Return minutes between adhan and iqama, handling midnight rollover."""
    if not adhan_hhmm or not iqama_hhmm or ":" not in iqama_hhmm:
        return None
    try:
        return (_hhmm_to_minutes(iqama_hhmm) - _hhmm_to_minutes(adhan_hhmm)) % (24 * 60)
    except ValueError:
        return None


def resolve_mosque_today(conf_data: dict[str, Any]) -> dt.date:
    """Return today's date in the mosque's configured timezone, falling back to local date."""
    tz_name = conf_data.get("timezone")
    if isinstance(tz_name, str) and tz_name:
        try:
            return dt.datetime.now(ZoneInfo(tz_name)).date()
        except ZoneInfoNotFoundError:
            pass
    return dt.date.today()


def resolve_utc_offset_seconds(conf_data: dict[str, Any]) -> int:
    """Return the mosque timezone's current UTC offset in seconds."""
    tz_name = conf_data.get("timezone")
    if isinstance(tz_name, str) and tz_name:
        try:
            offset = dt.datetime.now(ZoneInfo(tz_name)).utcoffset()
            if offset is not None:
                return int(offset.total_seconds())
        except ZoneInfoNotFoundError:
            pass
    local_offset = dt.datetime.now().astimezone().utcoffset()
    return int(local_offset.total_seconds()) if local_offset is not None else 0


def gregorian_to_hijri(
    gregorian_date: dt.date, adjustment_days: int = 0
) -> tuple[int, int, int]:
    """Convert a Gregorian date (with optional day adjustment) to tabular Islamic `(year, month, day)`."""
    shifted = gregorian_date + dt.timedelta(days=adjustment_days)
    # Fliegel-Van Flandern integer conversion matching Qt QCalendar::System::IslamicCivil.
    l_val = (shifted.toordinal() + 1721425) - 1948440 + 10632
    n_val = (l_val - 1) // 10631
    l_val = l_val - 10631 * n_val + 354
    j_val = ((10985 - l_val) // 5316) * ((50 * l_val) // 17719) + (
        l_val // 5670
    ) * ((43 * l_val) // 15238)
    l_val = (
        l_val
        - ((30 - j_val) // 15) * ((17719 * j_val) // 50)
        - (j_val // 16) * ((15238 * j_val) // 43)
        + 29
    )
    month = (24 * l_val) // 709
    day = l_val - (709 * month) // 24
    year = 30 * n_val + j_val - 30
    return year, month, day


def format_hijri_date(gregorian_date: dt.date, adjustment_days: int = 0) -> str:
    """Format a Gregorian date into a human-readable Hijri date string."""
    year, month, day = gregorian_to_hijri(gregorian_date, adjustment_days)
    return f"{day} {HIJRI_MONTHS[month - 1]} {year} AH"


def extract_prayer_days(
    conf_data: dict[str, Any],
    start_date: dt.date | None = None,
    days: int = 30,
) -> list[dict[str, str]]:
    """Build daily prayer time records for `days` consecutive days starting at `start_date`."""
    if days < 1:
        raise ValueError("days must be at least 1")

    calendar = conf_data.get("calendar")
    if not isinstance(calendar, list) or len(calendar) != 12:
        raise ValueError("confData.calendar must be a 12-month list")

    iqama_calendar = conf_data.get("iqamaCalendar")
    has_iqama = (
        conf_data.get("iqamaEnabled", True)
        and isinstance(iqama_calendar, list)
        and len(iqama_calendar) == 12
    )

    origin = start_date or resolve_mosque_today(conf_data)
    records: list[dict[str, str]] = []

    for offset in range(days):
        current = origin + dt.timedelta(days=offset)
        month_idx = current.month - 1
        day_key = str(current.day)

        adhan_times = calendar[month_idx].get(day_key)
        if not isinstance(adhan_times, list) or len(adhan_times) != len(ADHAN_FIELDS):
            raise KeyError(f"Missing or invalid adhan schedule for {current.isoformat()}")

        row: dict[str, str] = {"date": current.isoformat()}
        for field, value in zip(ADHAN_FIELDS, adhan_times):
            row[field] = str(value)

        iqama_specs: list[Any] = []
        if has_iqama:
            raw_iqama = iqama_calendar[month_idx].get(day_key)
            if isinstance(raw_iqama, list) and len(raw_iqama) == len(IQAMA_FIELDS):
                iqama_specs = raw_iqama

        for idx, iqama_field in enumerate(IQAMA_FIELDS):
            spec = str(iqama_specs[idx]) if idx < len(iqama_specs) else None
            row[iqama_field] = resolve_iqama_time(
                adhan_times[IQAMA_ADHAN_INDICES[idx]], spec
            )

        records.append(row)

    return records


def build_widget_payload(
    conf_data: dict[str, Any],
    start_date: dt.date | None = None,
    stale_cache: bool = False,
) -> dict[str, Any]:
    """Build a JSON payload with today + tomorrow schedules for desktop widgets."""
    days = extract_prayer_days(conf_data, start_date=start_date, days=2)

    raw_adj = conf_data.get("hijriAdjustment", 0)
    try:
        hijri_adjustment = int(raw_adj)
    except (TypeError, ValueError):
        hijri_adjustment = 0

    def enrich_day(day_row: dict[str, str]) -> dict[str, Any]:
        waits: dict[str, int | None] = {}
        for prayer in IQAMA_PRAYERS:
            waits[prayer] = compute_iqama_wait_minutes(
                day_row[prayer], day_row[f"{prayer}_iqama"]
            )
        day_date = dt.date.fromisoformat(day_row["date"])
        return {
            **day_row,
            "hijri": format_hijri_date(day_date, hijri_adjustment),
            "hijri_after_maghrib": format_hijri_date(day_date, hijri_adjustment + 1),
            "iqama_wait_minutes": waits,
        }

    return {
        "mosque": conf_data.get("name") or "Mosque",
        "timezone": conf_data.get("timezone") or "",
        "utc_offset_seconds": resolve_utc_offset_seconds(conf_data),
        "hijriAdjustment": hijri_adjustment,
        "stale_cache": stale_cache,
        "today": enrich_day(days[0]),
        "tomorrow": enrich_day(days[1]),
    }


def _cache_file_for_url(cache_dir: Path, url: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    return cache_dir / f"mawaqit_{digest}.json"


def load_or_fetch_conf_data(
    url: str,
    html_file: Path | None = None,
    cache_dir: Path | None = None,
    force_refresh: bool = False,
) -> tuple[dict[str, Any], bool]:
    """Return `(conf_data, stale_cache)` using a daily cache when `cache_dir` is set."""
    if html_file is not None:
        return extract_conf_data(html_file.read_text(encoding="utf-8")), False

    if cache_dir is None:
        return extract_conf_data(fetch_html(url)), False

    cache_path = _cache_file_for_url(cache_dir, url)
    cached_conf: dict[str, Any] | None = None

    if cache_path.exists():
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            candidate = payload.get("conf_data")
            if isinstance(candidate, dict):
                cached_conf = candidate
                if not force_refresh:
                    today_str = resolve_mosque_today(candidate).isoformat()
                    if payload.get("fetched_date") == today_str:
                        return candidate, False
        except (OSError, json.JSONDecodeError):
            cached_conf = None

    try:
        conf_data = extract_conf_data(fetch_html(url))
    except Exception:
        if cached_conf is not None:
            return cached_conf, True
        raise

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_payload = {
        "fetched_date": resolve_mosque_today(conf_data).isoformat(),
        "url": url,
        "conf_data": conf_data,
    }
    cache_path.write_text(json.dumps(cache_payload), encoding="utf-8")
    return conf_data, False


def write_csv(records: list[dict[str, str]], output_path: Path) -> None:
    """Write extracted prayer time records to a CSV file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(records)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Fetch prayer times from Mawaqit and export to CSV or widget JSON."
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="Public Mawaqit mosque URL")
    parser.add_argument("--days", type=int, default=30, help="Number of days for CSV export")
    parser.add_argument(
        "--start-date",
        type=dt.date.fromisoformat,
        default=None,
        help="Start date (YYYY-MM-DD); defaults to today in the mosque timezone",
    )
    parser.add_argument(
        "--format",
        choices=("csv", "json"),
        default="csv",
        help="Output format (csv writes a file; json writes today+tomorrow to stdout or --output)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help=f"Destination path (defaults to {DEFAULT_OUTPUT} for csv, stdout for json)",
    )
    parser.add_argument(
        "--html-file",
        type=Path,
        default=None,
        help="Read HTML from a local file instead of making an HTTP request",
    )
    parser.add_argument(
        "--use-cache",
        action="store_true",
        help=f"Cache annual confData daily in {DEFAULT_CACHE_DIR} (with offline fallback)",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Custom cache directory (implies --use-cache)",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass today's cached copy and re-fetch from Mawaqit",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    cache_dir = args.cache_dir or (DEFAULT_CACHE_DIR if args.use_cache else None)
    mosque_url = normalize_mosque_url(args.url)

    conf_data, stale_cache = load_or_fetch_conf_data(
        url=mosque_url,
        html_file=args.html_file,
        cache_dir=cache_dir,
        force_refresh=args.refresh,
    )

    if args.format == "json":
        payload = build_widget_payload(
            conf_data, start_date=args.start_date, stale_cache=stale_cache
        )
        encoded = json.dumps(payload, indent=2)
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(encoded, encoding="utf-8")
        else:
            print(encoded)
        return 0

    output_path = args.output or Path(DEFAULT_OUTPUT)
    records = extract_prayer_days(conf_data, start_date=args.start_date, days=args.days)
    write_csv(records, output_path)

    mosque_name = conf_data.get("name", "Mosque")
    print(
        f"Saved {len(records)} days ({records[0]['date']} to {records[-1]['date']}) "
        f"for {mosque_name} -> {output_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
