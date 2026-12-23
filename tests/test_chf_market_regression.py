"""Regression: market prices are EUR, a CHF tariff added its Rappen to EUR cents without converting."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from market_helpers import energy_charts_json, utc

from tared import api
from tared.cli import main
from tared.editor.house import HouseSettings, save_house
from tared.editor.preview import day_curve
from tared.editor.userstore import save_user_tariff
from tared.market.exchange_rate import BAZG_MONTH_URL
from tared.publish.service import build_publisher
from tared.tariff import IMPORT

ZURICH = ZoneInfo("Europe/Zurich")
RATES = {(2026, 11): 0.9428, (2026, 12): 0.93}
SPOT_CHF = {"id": "user_ch", "type": "spot_hourly", "supplier_id": "user_s", "label": "CH", "land": "CH", "currency": "CHF",
            "settlement_fee_cent_kwh": 1.4, "prices_include_vat": True, "vat_percent": 8.1}  # fmt: skip
NOON = datetime(2026, 12, 15, 12)


def tariff(**changes):
    return api.parse_tariff({**SPOT_CHF, **changes}, IMPORT)


def ctx():
    return api.pricing_context("Europe/Zurich", "CH", "ZH")


def bazg_xml(month, rate):
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><monatsmittelkurs xmlns="https://www.backend-rates.bazg.admin.ch/avgratesmonth"><monat>{month}</monat>'
        f'<devise code="jpy"><waehrung>100 JPY</waehrung><kurs>0.5</kurs></devise><devise code="eur"><waehrung>1 EUR</waehrung><kurs>{rate}</kurs></devise></monatsmittelkurs>'
    )


NO_RATE = '<?xml version="1.0" encoding="UTF-8"?><monatsmittelkurs xmlns="https://www.backend-rates.bazg.admin.ch/avgratesmonth"/>'


class Bazg:
    """The customs feed: known months, an empty root element for the others, as BAZG answers; other URLs give market prices."""

    def __init__(self, known, market=None):
        self.known, self.market, self.months = known, market, []

    def __call__(self, url, params, timeout):
        if url != BAZG_MONTH_URL:
            return self.market
        key = (int(params["j"]), int(params["m"]))
        self.months.append(key)
        if isinstance(self.known, Exception):
            raise self.known
        return bazg_xml(f"{key[0]}-{key[1]:02d}", self.known[key]) if key in self.known else NO_RATE


def rates(web, tmp_path, start, end, now):
    return api.exchange_rates(start, end, tmp_path, ZURICH, get=web, now=now)


def test_spot_price_is_converted_before_the_fee():
    result = api.evaluate(tariff(), NOON, ctx(), 10.0, exchange_rates=RATES)
    assert result.cent == pytest.approx(10.70)  # 10 EUR cent = 9.30 Rappen, plus 1.40


def test_series_converts_with_the_rate_of_each_local_month():
    start = datetime(2026, 11, 30, 23)
    market = {start + timedelta(minutes=15 * i): 10.0 for i in range(8)}
    points = api.tariff_price_series(tariff(), ctx(), start, start + timedelta(hours=2), resolution_min=60, market=market, exchange_rates=RATES).points
    assert [p.market_cent for p in points] == pytest.approx([9.428, 9.3])
    assert [p.cent for p in points] == pytest.approx([10.828, 10.7])


def test_market_price_rule_uses_the_converted_price():
    rule = {"id": "low", "label": "low", "when_market_cent_kwh": {"below": 9.5}, "effect": {"mode": "absolute_cent", "value": 1.0}}
    assert api.evaluate(tariff(rules=[rule]), NOON, ctx(), 10.0, exchange_rates=RATES).cent == pytest.approx(1.0)


def test_missing_rate_is_an_error_and_never_one_to_one():
    for given in (None, {(2026, 11): 0.94}):
        with pytest.raises(api.TaredError) as err:
            api.evaluate(tariff(), NOON, ctx(), 10.0, exchange_rates=given)
        assert (err.value.code, err.value.params["month"]) == (api.ErrorCode.EXCHANGE_RATE_MISSING, "2026-12")


def test_fixed_chf_and_euro_spot_need_no_rate():
    fixed = {k: v for k, v in SPOT_CHF.items() if k != "settlement_fee_cent_kwh"} | {"type": "fixed_cent", "fix_cent_kwh": 27.0}
    assert api.evaluate(api.parse_tariff(fixed, IMPORT), NOON, ctx()).cent == pytest.approx(27.0)
    assert api.evaluate(tariff(currency="EUR"), NOON, ctx(), 10.0).cent == pytest.approx(11.4)


def test_rates_are_fetched_once_per_month(tmp_path):
    web, now = Bazg(RATES), utc("2026-12-15T09:00")
    span = (datetime(2026, 11, 20, tzinfo=ZURICH), datetime(2026, 12, 16, tzinfo=ZURICH))
    assert rates(web, tmp_path, *span, now).rates == RATES
    assert web.months == [(2026, 11), (2026, 12)]
    assert rates(web, tmp_path, *span, now + timedelta(hours=1)).rates == RATES
    rates(web, tmp_path, *span, now + timedelta(days=2))  # a published rate is final
    assert len(web.months) == 2


def test_next_month_uses_its_own_rate_published_before_it_starts(tmp_path):
    web = Bazg(RATES | {(2027, 1): 0.9336})
    got = rates(web, tmp_path, datetime(2026, 12, 31, tzinfo=ZURICH), datetime(2027, 1, 2, tzinfo=ZURICH), utc("2026-12-31T13:00"))
    assert (got.rates, got.notes) == ({(2026, 12): 0.93, (2027, 1): 0.9336}, ())


def test_unpublished_month_is_not_asked_again_within_the_hour(tmp_path):
    web, now = Bazg(RATES), utc("2026-12-10T09:00")
    span = (datetime(2026, 12, 31, tzinfo=ZURICH), datetime(2027, 1, 2, tzinfo=ZURICH))
    for minutes in (0, 15, 75):
        rates(web, tmp_path, *span, now + timedelta(minutes=minutes))
    assert web.months.count((2027, 1)) == 2


def test_cache_without_time_zone_is_unreadable_not_a_crash(tmp_path):
    cache = {"months": {"2026-12": {"chf_per_eur": 0.5, "fetched_at": "2026-12-15T09:00:00"}}}
    (tmp_path / "exchange_rates_CHF.json").write_text(json.dumps(cache), encoding="utf-8")
    got = rates(Bazg(RATES), tmp_path, datetime(2026, 12, 1, tzinfo=ZURICH), datetime(2026, 12, 2, tzinfo=ZURICH), utc("2026-12-15T10:00"))
    assert got.rates == {(2026, 12): 0.93}
    assert [n.code for n in got.notes] == [api.WarningCode.MARKET_CACHE_UNREADABLE]


def test_unwritable_cache_keeps_the_fetched_rate(tmp_path, monkeypatch):
    def denied(*args):
        raise PermissionError("in use")

    monkeypatch.setattr("tared.market.exchange_rate.os.replace", denied)
    got = rates(Bazg(RATES), tmp_path, datetime(2026, 12, 1, tzinfo=ZURICH), datetime(2026, 12, 2, tzinfo=ZURICH), utc("2026-12-15T10:00"))
    assert got.rates == {(2026, 12): 0.93}


def test_unknown_currency_is_rejected():
    with pytest.raises(api.TaredError) as err:
        tariff(currency="chf")
    assert err.value.params["field"].endswith(".currency")


def test_month_without_a_rate_yet_takes_the_last_one_with_a_warning(tmp_path):
    span = (datetime(2026, 12, 31, tzinfo=ZURICH), datetime(2027, 1, 2, tzinfo=ZURICH))
    for folder, now in (("a", utc("2026-12-31T13:00")), ("b", utc("2027-01-01T01:00"))):
        got = rates(Bazg(RATES), tmp_path / folder, *span, now)
        assert got.rates == {(2026, 12): 0.93, (2027, 1): 0.93}
        assert [(n.code, n.params["month"], n.params["used_month"]) for n in got.notes] == [(api.WarningCode.EXCHANGE_RATE_FALLBACK, "2027-01", "2026-12")]


def test_source_failure_borrows_the_last_rate_with_a_warning_else_fails(tmp_path):
    now, span = utc("2026-12-15T09:00"), (datetime(2026, 12, 1, tzinfo=ZURICH), datetime(2026, 12, 16, tzinfo=ZURICH))
    broken = Bazg(api.MarketSourceError("HTTP 503"))
    with pytest.raises(api.TaredError) as err:
        rates(broken, tmp_path, *span, now)
    assert err.value.code == api.ErrorCode.EXCHANGE_RATE_UNAVAILABLE
    november = (datetime(2026, 11, 1, tzinfo=ZURICH), datetime(2026, 11, 2, tzinfo=ZURICH))
    rates(Bazg(RATES), tmp_path, *november, now)
    got = rates(broken, tmp_path, *span, now)
    assert got.rates == {(2026, 12): 0.9428}
    assert [n.code for n in got.notes] == [api.WarningCode.MARKET_SOURCE_FAILED, api.WarningCode.EXCHANGE_RATE_FALLBACK]


def test_a_past_month_never_borrows_another_months_rate(tmp_path):
    with pytest.raises(api.TaredError) as err:
        rates(Bazg({(2026, 9): 0.95}), tmp_path, datetime(2026, 9, 1, tzinfo=ZURICH), datetime(2026, 11, 1, tzinfo=ZURICH), utc("2026-12-15T09:00"))
    assert (err.value.code, err.value.params["month"]) == (api.ErrorCode.EXCHANGE_RATE_UNAVAILABLE, "2026-10")


class Link:
    def __init__(self):
        self.sent = {}

    def publish(self, topic, payload, *, retain=True):
        self.sent[topic] = payload

    def close(self):
        pass


def test_publisher_converts_and_names_the_currency(tmp_path):
    save_house(tmp_path / "house.json", HouseSettings(timezone="Europe/Zurich", land="CH"))
    save_user_tariff(tmp_path / "user_tariffs.json", SPOT_CHF, IMPORT)
    (tmp_path / "publish.json").write_text(json.dumps({"mqtt": {"host": "b", "base_topic": "tared"}, "tariffs": [{"id": "user_ch"}]}), encoding="utf-8")
    link = Link()
    web = Bazg(RATES, energy_charts_json(utc("2026-12-14T23:00"), 24, price=lambda i: 100.0))
    publisher = build_publisher(tmp_path, link_factory=lambda settings: link, get=web, env={})
    publisher.announce()
    report = publisher.run_cycle(utc("2026-12-15T09:00"))
    assert (report.published, report.offline) == (["user_ch"], [])
    assert link.sent["tared/import/user_ch/state"] == "0.107"
    assert json.loads(link.sent["tared/import/user_ch/attributes"])["unit"] == "CHF/kWh"
    assert json.loads(link.sent["homeassistant/sensor/tared_import_user_ch/config"])["unit_of_measurement"] == "CHF/kWh"


def test_editor_curve_is_in_the_tariffs_currency():
    curve = day_curve(tariff(), ctx(), NOON.date(), market_profile=(10.0,) * 96)
    assert curve[0].cent == pytest.approx(11.4)  # the example curve is in the tariff's currency


def test_swiss_tariff_without_currency_is_in_francs():
    """The editor writes no ``currency``; before the fix such a tariff was priced one to one too."""
    swiss = api.parse_tariff({k: v for k, v in SPOT_CHF.items() if k != "currency"}, IMPORT)
    assert swiss.price_currency == "CHF"
    assert api.evaluate(swiss, NOON, ctx(), 10.0, exchange_rates=RATES).cent == pytest.approx(10.70)


def test_cli_takes_the_rate(tmp_path, capsys):
    path = tmp_path / "ch.json"
    path.write_text(json.dumps(SPOT_CHF), encoding="utf-8")
    arguments = ["price", "--tariff", str(path), "--direction", "import", "--at", "2026-12-15T12:00", "--tz", "Europe/Zurich", "--epex", "10"]
    assert main(["--lang", "en", *arguments, "--eur-chf", "0.93"]) == 0
    assert "10.7" in capsys.readouterr().out


def test_publisher_forecast_does_not_date_the_rate_into_the_future(tmp_path):
    save_house(tmp_path / "house.json", HouseSettings(timezone="Europe/Zurich", land="CH"))
    save_user_tariff(tmp_path / "user_tariffs.json", SPOT_CHF, IMPORT)
    config = {"mqtt": {"host": "b", "base_topic": "tared"}, "tariffs": [{"id": "user_ch"}], "forecast": {"method": "hold", "hours": 24}}
    (tmp_path / "publish.json").write_text(json.dumps(config), encoding="utf-8")
    link = Link()
    web = Bazg(RATES, energy_charts_json(utc("2026-12-14T23:00"), 48, price=lambda i: 100.0))
    publisher = build_publisher(tmp_path, link_factory=lambda settings: link, get=web, env={})
    for clock in ("00:00", "12:00", "12:15"):  # from noon on the forecast starts more than a day after the first request
        assert publisher.run_cycle(utc(f"2026-12-15T{clock}")).offline == []
    assert json.loads(link.sent["tared/import/user_ch/attributes"])["forecast"][0]["value"] == 0.107
    assert web.months == [(2026, 12)]  # one request a day, also with a forecast
