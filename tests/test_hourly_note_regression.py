"""While aWATTar's hourly means are in use the result says so (``MARKET_DATA_HOURLY``).

Symptom (Earnie production, 2026-12-24 to 2026-12-26): both quarter-hour sources were down, the plan used hourly
prices for two days, and nothing told the host.
"""

from datetime import timedelta
from zoneinfo import ZoneInfo

from market_helpers import FakeWeb, awattar_json, energy_charts_json, utc

from tared.errors import WarningCode
from tared.market.service import MarketService

VIENNA = ZoneInfo("Europe/Vienna")
DAY_START = utc("2026-12-14T23:00")  # 2026-12-15 00:00 in Vienna
MORNING = utc("2026-12-15T09:00")
AFTERNOON = utc("2026-12-15T12:30")  # tomorrow is published


def load(tmp_path, web, now):
    return MarketService("AT", tmp_path, get=web).load(VIENNA, now)


def hourly_params(data):
    return [note.params for note in data.notes if note.code == WarningCode.MARKET_DATA_HOURLY]


def span(first, last, slots):
    return [{"zone": "AT", "first": first, "last": last, "slots": slots}]


BOTH_DAYS = span("2026-12-15T00:00:00+01:00", "2026-12-16T23:45:00+01:00", 192)


def test_hourly_prices_are_reported_until_a_finer_source_has_replaced_them(tmp_path):
    outage = FakeWeb(awattar=awattar_json(DAY_START, 48))
    assert hourly_params(load(tmp_path, outage, AFTERNOON)) == BOTH_DAYS
    assert hourly_params(load(tmp_path, FakeWeb(), AFTERNOON + timedelta(minutes=15))) == BOTH_DAYS  # from the cache
    assert hourly_params(load(tmp_path, FakeWeb(), AFTERNOON + timedelta(hours=1))) == BOTH_DAYS  # still down
    fine = FakeWeb(energy_charts=energy_charts_json(DAY_START, 48, step_min=15))
    assert load(tmp_path, fine, AFTERNOON + timedelta(hours=2)).notes == ()


def test_only_the_hourly_slots_are_named(tmp_path):
    load(tmp_path, FakeWeb(energy_charts=energy_charts_json(DAY_START, 24, step_min=15)), MORNING)
    data = load(tmp_path, FakeWeb(awattar=awattar_json(DAY_START, 48)), AFTERNOON)
    assert hourly_params(data) == span("2026-12-16T00:00:00+01:00", "2026-12-16T23:45:00+01:00", 96)


def test_missing_and_hourly_slots_are_both_reported(tmp_path):
    data = load(tmp_path, FakeWeb(awattar=awattar_json(DAY_START, 24)), AFTERNOON)
    assert not data.complete
    assert [note.code for note in data.notes][-2:] == [WarningCode.MARKET_DATA_INCOMPLETE, WarningCode.MARKET_DATA_HOURLY]
