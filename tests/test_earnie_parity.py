"""Compatibility with Earnie: Earnie-TarEd prices the committed fixtures in ``tests/fixtures/earnie_parity``."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tared import api

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "earnie_parity"
TOLERANCE = 1e-4
DST_REPEATED_HOUR = {
    ("dst_autumn_2025", "import", "awattar_at"),
    ("dst_autumn_2025", "export", "dynamic_epex"),
}


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


TARIFFS = api.load_tariffs(FIXTURES / "tariffs.json")
GRID_FEES = api.load_grid_fees(FIXTURES / "grid_fees.json")


def _params(name: str) -> list:
    document = _load(name)
    return [
        pytest.param(window, expected, id=f"{window['name']}-{expected['direction']}-{expected['tariff_id']}-{expected['area_id']}")
        for window in document["windows"]
        for expected in window["expected"]
    ]


def _series(window: dict, expected: dict) -> tuple[list[datetime], api.PriceSeries]:
    slots = [datetime.fromisoformat(slot) for slot in window["slots"]]
    tariff = TARIFFS.get(expected["direction"], expected["tariff_id"])
    grid_fee = None
    if expected["area_id"]:
        config = api.parse_grid_fee_config({
            "area_id": expected["area_id"], "power_metering": "unmetered_power",
            "quarter_hour_meter": True, "include_status": ["verordnet"],
        })  # fmt: skip
        grid_fee = api.resolve_grid_fee(config, GRID_FEES)
    ctx = api.pricing_context("Europe/Vienna", expected["land"])
    market = dict(zip(slots, window["epex_cent"], strict=True)) if tariff.uses_market_price else None
    series = api.tariff_price_series(tariff, ctx, slots[0], slots[-1] + timedelta(minutes=15), market=market, grid_fee=grid_fee)
    return slots, series


def _assert_grid(series: api.PriceSeries, expected: dict) -> None:
    if expected["grid_net_cent"] is not None:
        assert [p.grid_cent for p in series.points] == pytest.approx(expected["grid_net_cent"], abs=TOLERANCE)


@pytest.mark.parametrize(("window", "expected"), _params("expected_prices.json"))
def test_matches_earnie_fixture(window, expected):
    slots, series = _series(window, expected)
    cents = [p.cent for p in series.points]
    assert len(cents) == len(expected["cent"])
    if (window["name"], expected["direction"], expected["tariff_id"]) in DST_REPEATED_HOUR:
        repeated = [slot.hour == 2 for slot in slots]
        assert sum(repeated) == 8
        hours = [cents[i : i + 4] for i in range(0, len(cents), 4)]
        assert all(len(set(hour)) == 1 for hour in hours)
        assert hours[2][0] != hours[3][0]
        assert expected["cent"][8:16] == [expected["cent"][8]] * 8
        markets = [p.market_cent for p in series.points]
        assert markets[8] == pytest.approx(sum(window["epex_cent"][8:12]) / 4, abs=TOLERANCE)
        assert markets[12] == pytest.approx(sum(window["epex_cent"][12:16]) / 4, abs=TOLERANCE)
        others = [(c, e) for c, e, r in zip(cents, expected["cent"], repeated, strict=True) if not r]
        assert [c for c, _ in others] == pytest.approx([e for _, e in others], abs=TOLERANCE)
    else:
        assert cents == pytest.approx(expected["cent"], abs=TOLERANCE)
    _assert_grid(series, expected)
    assert {p.method for p in series.points} == {api.METHOD_EXACT}


def test_fixture_covers_dst_snap_and_t1():
    windows = {window["name"]: window for window in _load("expected_prices.json")["windows"]}
    assert len(windows["dst_spring_2026"]["slots"]) == 12
    assert len(windows["dst_autumn_2025"]["slots"]) == 20
    tariffs = {(e["direction"], e["tariff_id"]) for e in windows["dst_autumn_2025"]["expected"]}
    assert {(d, t) for _, d, t in DST_REPEATED_HOUR} <= tariffs
    hourly = {(d, t) for d, t in tariffs if TARIFFS.get(d, t).is_spot and TARIFFS.get(d, t).settlement_mtu == "60min"}
    assert hourly == {(d, t) for _, d, t in DST_REPEATED_HOUR}


def _gross_with_grid_fee(name: str) -> list:
    return [
        param
        for param in _params(name)
        if param.values[1]["area_id"] and TARIFFS.get(param.values[1]["direction"], param.values[1]["tariff_id"]).prices_include_vat
    ]


@pytest.mark.parametrize(("window", "expected"), _gross_with_grid_fee("expected_prices.json"))
def test_gross_tariff_with_grid_fee_matches_earnie(window, expected):
    """A gross tariff with grid fee matches Earnie, VAT on the net grid fee."""
    _slots, series = _series(window, expected)
    vat = TARIFFS.get(expected["direction"], expected["tariff_id"]).vat_percent
    for point, earnie_cent in zip(series.points, expected["cent"], strict=True):
        assert point.grid_cent > 0
        assert earnie_cent == pytest.approx(point.supplier_cent + point.grid_cent * (1 + vat / 100), abs=TOLERANCE)
        assert abs(earnie_cent - (point.supplier_cent + point.grid_cent)) > TOLERANCE
        assert point.cent == pytest.approx(earnie_cent, abs=TOLERANCE)


def test_fixture_covers_a_gross_tariff_with_grid_fee():
    assert _gross_with_grid_fee("expected_prices.json")


@pytest.mark.parametrize(("window", "expected"), _params("monthly_fallback.json"))
def test_monthly_fallback_matches_earnie(window, expected):
    if "error" in expected:
        with pytest.raises(api.TaredError) as err:
            _series(window, expected)
        assert err.value.code == api.ErrorCode.PRICE_MISSING
        assert err.value.params["tariff_id"] == expected["tariff_id"]
        return
    _slots, series = _series(window, expected)
    assert [p.cent for p in series.points] == pytest.approx(expected["cent"], abs=TOLERANCE)
    _assert_grid(series, expected)
    fallbacks = [dict(w.params) for w in series.warnings if w.code == api.WarningCode.MONTH_RATE_FALLBACK]
    common = {"tariff_id": expected["tariff_id"], "direction": expected["direction"]}
    assert fallbacks == [common | item for item in expected["fallbacks"]]


def test_fallback_fixture_covers_the_catalog_edge_months():
    windows = {window["name"]: window for window in _load("monthly_fallback.json")["windows"]}
    rules = {
        item["rule"]
        for window in windows.values()
        for expected in window["expected"]
        for item in expected.get("fallbacks", [])
    }
    assert rules == {api.FALLBACK_PRIOR_YEAR, api.FALLBACK_PRIOR_MONTH}
    assert all(len(window["slots"]) == 288 for name, window in windows.items() if name != "prior_month_year_boundary")
    errors = {e["tariff_id"] for window in windows.values() for e in window["expected"] if "error" in e}
    assert errors == {"at_vkw_pv_flex", "at_oemag_gesetzlicher_marktpreis"}
