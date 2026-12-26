"""Regression: the invoice check splits its bands by the time windows of the grid fee.

With the reduced summer midday rate a correct invoice from April to September showed a deviation:
every kWh was priced at the rate outside the window.
"""

from datetime import date

import pytest
from conftest import at, load_example, make
from test_grid_areas import NET, SNAP, fee

from tared.editor import invoice
from tared.editor.invoice import BASE_BAND, grid_band_id, invoice_bands, invoice_check
from tared.tariff import EXPORT, IMPORT, evaluate, parse_tariff

JULY, JANUARY = date(2026, 7, 1), date(2026, 1, 1)
WINDOW = grid_band_id(BASE_BAND, "SNAP")
NOON_WINDOW = grid_band_id("noon", "SNAP")


@pytest.fixture
def tariff():
    return parse_tariff(NET, IMPORT)


def test_two_bands_in_july_one_in_january(ctx_at, tariff):
    july = {band.id: band for band in invoice_bands(tariff, ctx_at, JULY, grid_fee=fee())}
    assert set(july) == {BASE_BAND, WINDOW}
    assert (july[WINDOW].rule_id, july[WINDOW].grid_label) == (None, "Summer low")
    assert july[WINDOW].cent == evaluate(tariff, at("2026-07-15 12:00"), ctx_at, None, fee()).cent
    assert july[BASE_BAND].cent == evaluate(tariff, at("2026-07-15 20:00"), ctx_at, None, fee()).cent
    assert july[WINDOW].cent == pytest.approx(july[BASE_BAND].cent - 1.2)  # 20 % of 5 ct, with 20 % VAT
    (january,) = invoice_bands(tariff, ctx_at, JANUARY, grid_fee=fee())
    assert (january.id, january.grid_label) == (BASE_BAND, None)


def test_a_correct_july_invoice_has_no_deviation(ctx_at, tariff):
    noon = evaluate(tariff, at("2026-07-15 12:00"), ctx_at, None, fee()).cent
    night = evaluate(tariff, at("2026-07-15 20:00"), ctx_at, None, fee()).cent
    total = (300 * noon + 100 * night) / 100 + 70.0 / 12 * 1.2
    check = invoice_check(tariff, ctx_at, JULY, {WINDOW: 300.0, BASE_BAND: 100.0}, round(total, 2), grid_fee=fee())
    assert check.ok and abs(check.deviation_percent) <= 0.01  # the invoice is rounded to cents


def test_tariff_windows_are_split_where_they_overlap(ctx_at):
    rule = {"id": "noon", "label": "Noon", "time": {"from": "12:00", "to": "20:00"}, "effect": {"mode": "add_cent", "value": -2.0}}
    bands = {band.id: band for band in invoice_bands(parse_tariff({**NET, "rules": [rule]}, IMPORT), ctx_at, JULY, grid_fee=fee())}
    assert set(bands) == {BASE_BAND, WINDOW, "noon", NOON_WINDOW}
    assert len({band.cent for band in bands.values()}) == 4
    assert (bands[NOON_WINDOW].rule_id, bands[NOON_WINDOW].label) == ("noon", "Noon")


def test_checking_window_edges_finds_the_same_bands_as_every_quarter_hour(ctx_at, monkeypatch):
    rules = [
        {"id": "late", "label": "Late", "time": {"from": "22:10", "to": "05:50"}, "effect": {"mode": "add_cent", "value": -1.0}},
        {"id": "weekend", "label": "Weekend", "weekdays": ["weekend"], "effect": {"mode": "add_cent", "value": -3.0}},
        {"id": "odd", "label": "Odd", "time": {"from": "15:50", "to": "16:20"}, "effect": {"mode": "add_cent", "value": 2.0}},
    ]
    tariff = parse_tariff({**NET, "rules": rules}, IMPORT)
    edges = [invoice_bands(tariff, ctx_at, date(2026, month, 1), grid_fee=fee()) for month in (1, 3, 7, 10)]
    monkeypatch.setattr(invoice, "_window_starts", lambda _rules: list(range(96)))
    assert edges == [invoice_bands(tariff, ctx_at, date(2026, month, 1), grid_fee=fee()) for month in (1, 3, 7, 10)]


def test_no_split_without_a_grid_window_or_for_feed_in(ctx_at, ctx_de, tariff):
    assert len(invoice_bands(tariff, ctx_at, JULY, grid_fee=fee(quarter_hour_meter=False))) == 1  # the window needs the meter
    export = make({"id": "e", "type": "fixed", "supplier_id": "s", "k_push_cent": 5.0, "vat_percent": 0}, direction=EXPORT)
    assert len(invoice_bands(export, ctx_at, JULY, grid_fee=fee())) == 1
    assert len(invoice_bands(make(load_example("fixed_day_night.json")), ctx_de, JULY)) == 3
    assert SNAP["months"] == [4, 5, 6, 7, 8, 9]


def _rule(rule_id: str) -> dict:
    return {"id": rule_id, "label": "Base", "time": {"from": "22:00", "to": "06:00"}, "effect": {"mode": "add_cent", "value": -2.0}}


@pytest.mark.parametrize("rule_id", ["base", "base@grid:SNAP"])
def test_a_time_window_named_like_the_base_band_keeps_its_own_band(ctx_at, rule_id):
    """A window labelled "Base" gets the ID ``base``: two bands with one ID broke the page."""
    named = parse_tariff({**NET, "rules": [_rule(rule_id)]}, IMPORT)
    bands = invoice_bands(named, ctx_at, JULY, grid_fee=fee())
    assert len(bands) == len({band.id for band in bands}) == 3
    check = invoice_check(named, ctx_at, JANUARY, {BASE_BAND: 100.0, rule_id: 0.0}, 26.12, grid_fee=fee())
    assert check.ok  # priced as the base price, not as the window


def test_the_form_shows_a_window_named_base():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_function(invoice_page, kwargs={"rule_id": "base"}, default_timeout=60).run()
    app.date_input(key="t.ui.inv_month").set_value(JANUARY).run()
    assert not app.exception
    assert len([box for box in app.number_input if ".ui.inv." in box.key]) == 2


def invoice_page(rule_id: str | None = None) -> None:
    from pathlib import Path

    from test_grid_areas import NET, fee

    from tared.context import PricingContext
    from tared.i18n import Translator
    from tared.tariff import IMPORT, parse_tariff
    from tared.ui import preview, state
    from tared.ui.config import UiConfig

    window = {"id": rule_id, "time": {"from": "22:00", "to": "06:00"}, "effect": {"mode": "add_cent", "value": -2.0}}
    raw = {**NET, "rules": [window]} if rule_id else NET
    with state.scope("t."):
        state.init(UiConfig(Path("."), None, "de", "t."))
        preview._invoice(Translator("de"), parse_tariff(raw, IMPORT), PricingContext("Europe/Vienna", "AT", "8"), fee())


def test_the_form_shows_one_more_field_in_a_month_with_a_window():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_function(invoice_page, default_timeout=60).run()
    assert not app.exception
    app.date_input(key="t.ui.inv_month").set_value(JULY).run()
    labels = [box.label for box in app.number_input if box.key.startswith("t.") and ".ui.inv." in box.key]
    assert len(labels) == 2 and any("Basispreis, Netzentgelt „Summer low“" in label for label in labels), labels
    app.date_input(key="t.ui.inv_month").set_value(JANUARY).run()
    labels = [box.label for box in app.number_input if box.key.startswith("t.") and ".ui.inv." in box.key]
    assert len(labels) == 1 and "Netzentgelt" not in labels[0]
