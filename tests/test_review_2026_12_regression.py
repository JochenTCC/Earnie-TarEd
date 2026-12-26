"""Bugs found in the code review of December 2026: price sources, publisher loop, exchange jobs, catalog preview."""

import http.client
import json
import os
import socket
import threading
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from market_helpers import FakeWeb, awattar_json, energy_charts_json, utc
from test_catalog_package import grid_doc
from test_mqtt_link import SETTINGS, fake_paho
from test_publish import SPOT
from test_publish import setup as publisher_setup

from tared import exchange as exchange_module
from tared.catalog_import import plan_package_import
from tared.errors import ErrorCode, TaredError
from tared.exchange import (
    ExchangeClient,
    ExchangeConfig,
    HttpAnswer,
    UsageReport,
    install_secret,
)
from tared.market.archive import MarketArchive
from tared.market.cache import cache_path
from tared.market.service import MarketService
from tared.market.sources import SourceError, http_get
from tared.publish import mqtt
from tared.publish.config import ExchangeSettings, TariffRef
from tared.publish.exchange_jobs import CatalogExchange
from tared.rules import PricingContext
from tared.series import tariff_price_series
from tared.store import parse_tariff_documents
from tared.tariff import DbRef

VIENNA = ZoneInfo("Europe/Vienna")
DAY_START = utc("2026-12-14T23:00")  # 2026-12-15 00:00 in Vienna
MORNING = utc("2026-12-15T09:00")
AFTERNOON = utc("2026-12-15T12:00")  # tomorrow is published
QUARTERS = (60.0, 120.0, 180.0, 240.0)


def quarter_hourly(hours):
    return energy_charts_json(DAY_START, hours, price=lambda index: QUARTERS[index % 4], step_min=15)


def hourly(hours):
    return awattar_json(DAY_START, hours, price=lambda index: 150.0)


def first_hour(data, day=0):
    start = DAY_START + timedelta(days=day)
    return [data.prices[start + timedelta(minutes=15 * index)] for index in range(4)]


def load(tmp_path, web, now):
    return MarketService("AT", tmp_path, get=web).load(VIENNA, now)


# --- hourly means must not replace quarter-hour prices ------------------------------------------------


def test_hourly_source_keeps_the_known_quarter_hour_prices(tmp_path):
    load(tmp_path, FakeWeb(energy_charts=quarter_hourly(24)), MORNING)
    data = load(tmp_path, FakeWeb(energy_charts=SourceError("503"), awattar=hourly(48)), AFTERNOON)
    assert data.complete
    assert first_hour(data) == [6.0, 12.0, 18.0, 24.0]
    assert first_hour(data, day=1) == [15.0] * 4


def test_partial_quarter_hour_answer_of_the_same_request_wins_over_the_hourly_one(tmp_path):
    data = load(tmp_path, FakeWeb(energy_charts=quarter_hourly(24), awattar=hourly(48)), AFTERNOON)
    assert data.complete
    assert first_hour(data) == [6.0, 12.0, 18.0, 24.0]


def test_hourly_prices_are_replaced_as_soon_as_a_finer_source_has_them(tmp_path):
    load(tmp_path, FakeWeb(energy_charts=SourceError("503"), awattar=hourly(48)), AFTERNOON)
    soon = FakeWeb(energy_charts=quarter_hourly(48))
    assert first_hour(load(tmp_path, soon, AFTERNOON + timedelta(minutes=45))) == [15.0] * 4
    assert soon.calls == []
    later = AFTERNOON + timedelta(minutes=60)
    data = load(tmp_path, FakeWeb(energy_charts=quarter_hourly(48)), later)
    assert (first_hour(data, day=1), data.source, data.complete) == ([6.0, 12.0, 18.0, 24.0], "energy-charts", True)
    settled = FakeWeb()
    load(tmp_path, settled, later + timedelta(hours=3))
    assert settled.calls == []


def test_a_finer_source_that_stays_down_is_asked_once_an_hour_and_the_hourly_prices_stay(tmp_path):
    web = FakeWeb(energy_charts=SourceError("503"), awattar=hourly(48))
    load(tmp_path, web, AFTERNOON)
    web.calls.clear()
    for quarter in range(1, 13):
        data = load(tmp_path, web, AFTERNOON + timedelta(minutes=15 * quarter))
        assert data.complete
        assert first_hour(data) == [15.0] * 4
    assert web.hosts() == ["api.energy-charts.info"] * 3


def test_cache_written_before_the_marker_existed_still_loads(tmp_path):
    load(tmp_path, FakeWeb(energy_charts=SourceError("503"), awattar=hourly(48)), AFTERNOON)
    path = cache_path(tmp_path, "AT")
    document = json.loads(path.read_text(encoding="utf-8"))
    document.pop("hourly")
    path.write_text(json.dumps(document), encoding="utf-8")
    web = FakeWeb()
    assert load(tmp_path, web, AFTERNOON + timedelta(hours=2)).complete
    assert web.calls == []


def test_two_partial_answers_that_complete_each_other_are_complete(tmp_path):
    load(tmp_path, FakeWeb(energy_charts=quarter_hourly(24)), MORNING)
    tomorrow = energy_charts_json(DAY_START + timedelta(days=1), 24, step_min=15)
    data = load(tmp_path, FakeWeb(energy_charts=tomorrow), AFTERNOON)
    assert (data.complete, data.notes[0].params["source"]) == (True, "awattar")


# --- cache window and clock -----------------------------------------------------------------------------


def test_history_is_kept_whole_after_the_end_of_summer_time(tmp_path):
    now = datetime(2026, 10, 27, 8, tzinfo=VIENNA)
    start = datetime(2026, 10, 19, tzinfo=VIENNA).astimezone(utc("2026-01-01T00:00").tzinfo)
    web = FakeWeb(energy_charts=energy_charts_json(start, 24 * 12, step_min=15))
    for minutes in (0, 15, 30):
        data = MarketService("AT", tmp_path, get=web, history_days=7).load(VIENNA, now + timedelta(minutes=minutes))
        assert data.complete
    assert len(web.calls) == 1


def test_a_cache_from_the_future_does_not_block_the_sources(tmp_path):
    load(tmp_path, FakeWeb(energy_charts=quarter_hourly(12)), MORNING + timedelta(days=30))
    data = load(tmp_path, FakeWeb(energy_charts=quarter_hourly(24)), MORNING)
    assert data.complete


def test_an_archive_month_from_the_future_does_not_block_the_source(tmp_path):
    clock = [utc("2026-12-20T09:00")]
    answers = [energy_charts_json(utc("2026-12-01T00:00"), 24, step_min=15), energy_charts_json(utc("2026-12-01T00:00"), 48, step_min=15)]
    archive = MarketArchive("AT", tmp_path, get=lambda *_args: answers.pop(0), clock=lambda: clock[0])
    archive.prices(utc("2026-12-01T00:00"), utc("2026-12-02T00:00"))
    clock[0] = utc("2026-12-10T09:00")
    assert archive.prices(utc("2026-12-02T00:00"), utc("2026-12-03T00:00")).missing == ()


# --- cut connections --------------------------------------------------------------------------------------


@pytest.fixture
def cut_server():
    """An HTTP server that promises more bytes than it sends."""
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            with connection:
                connection.recv(4096)
                connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\nContent-Type: application/json\r\n\r\n{")

    threading.Thread(target=serve, daemon=True).start()
    yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    listener.close()


def test_a_cut_price_answer_is_a_source_error(cut_server, monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with pytest.raises(SourceError):
        http_get(cut_server, {}, 5)


@pytest.mark.parametrize("error", [ConnectionResetError("reset"), http.client.IncompleteRead(b"")])
def test_a_reset_while_reading_is_a_source_error(monkeypatch, error):
    def broken(*_args, **_kwargs):
        raise error

    monkeypatch.setattr("urllib.request.urlopen", broken)
    with pytest.raises(SourceError):
        http_get("http://example.invalid", {}, 5)


def test_a_cut_exchange_answer_is_unreachable(cut_server, monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    client = ExchangeClient(ExchangeConfig(cut_server, 5), env={})
    with pytest.raises(TaredError) as err:
        client.query_status([("AT/import/at_x", "a" * 16)])
    assert err.value.code == ErrorCode.EXCHANGE_UNREACHABLE


# --- MQTT broker away ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("error", [RuntimeError("Message publish failed: not connected"), ValueError("queue size")])
def test_a_broker_that_is_away_does_not_end_the_publisher(monkeypatch, caplog, error):
    fake_paho(monkeypatch)
    link = mqtt.PahoLink(SETTINGS, None, None)

    def not_connected(_timeout):
        raise error

    monkeypatch.setattr(link.client, "publish", lambda *_a, **_kw: SimpleNamespace(wait_for_publish=not_connected))
    link.publish("tared/x", "1")
    link.close()
    assert "tared/x" in caplog.text
    assert link.client.calls[-2:] == [("loop_stop",), ("disconnect",)]


# --- use reports ----------------------------------------------------------------------------------------------


class ReportServer:
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, method, url, body, headers, timeout):
        db_id = json.loads(body)["db_id"]
        self.asked.append(db_id)
        return HttpAnswer(self.answers.get(db_id, 204), {}, b"{}")


def reports(tmp_path, answers):
    refs = {TariffRef(name, "import"): DbRef(f"AT/import/{name}", "a" * 16) for name in ("at_a", "at_b", "at_c")}
    server = ReportServer(answers)
    jobs = CatalogExchange(
        ExchangeClient(ExchangeConfig("http://x"), send=server, env={}), ExchangeSettings(report_use=True, status=False, packages=False),
        tmp_path, None, tuple(refs), lambda: refs,
        planner=lambda items, secret, start: [UsageReport(start, ref.id, ref.version, "unused") for ref in items],
    )  # fmt: skip
    return jobs, server


def test_a_rejected_use_report_does_not_hold_up_the_others(tmp_path):
    jobs, server = reports(tmp_path, {"AT/import/at_a": 404})
    first = jobs.tick(MORNING)
    jobs.tick(MORNING + timedelta(minutes=15))
    assert server.asked == ["AT/import/at_a", "AT/import/at_b", "AT/import/at_c"]
    assert [note.params["code"] for note in first.notes] == [str(ErrorCode.EXCHANGE_REJECTED)]


@pytest.mark.parametrize("status", [429, 503, 403])
def test_a_use_report_the_server_could_not_take_now_is_sent_again(tmp_path, status):
    answers = {"AT/import/at_a": status}
    jobs, server = reports(tmp_path, answers)
    jobs.tick(MORNING)
    answers.clear()
    jobs.tick(MORNING + timedelta(minutes=15))
    assert server.asked == ["AT/import/at_a", "AT/import/at_a", "AT/import/at_b", "AT/import/at_c"]


def test_a_failed_write_leaves_no_broken_secret(tmp_path, monkeypatch):
    def full(*_args):
        raise OSError("no space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(exchange_module.os, "replace", full)
        with pytest.raises(OSError, match="no space"):
            install_secret(tmp_path)
    assert list(tmp_path.iterdir()) == []
    secret = install_secret(tmp_path)
    assert install_secret(tmp_path) == secret
    if os.name == "posix":  # Windows has no group / other permission bits
        assert (tmp_path / exchange_module.SECRET_FILE).stat().st_mode & 0o077 == 0


# --- a tariff that changes its kind with a new version ----------------------------------------------------------


def versioned(old, new):
    common = {"id": "at_x", "label": "X", "supplier_id": "x", "land": "AT", "vat_percent": 20.0, "prices_include_vat": False}
    document = {
        "tariff_format": 1, "export_tariffs": [],
        "import_tariffs": [
            {**common, "valid_from": "2026-01-01", "valid_to": "2026-12-15", **old},
            {**common, "valid_from": "2026-12-16", **new},
        ],
    }  # fmt: skip
    return parse_tariff_documents(document, None)


SPOT_15 = {"type": "spot_hourly", "settlement_mtu": "15min"}
SPOT_60 = {"type": "spot_hourly", "settlement_mtu": "60min"}
FIXED = {"type": "fixed_cent", "fix_cent_kwh": 20.0}
LAST_HOUR = datetime(2026, 12, 15, 23, tzinfo=VIENNA)


def change_of_day(old, new):
    market = {LAST_HOUR + timedelta(minutes=15 * index): float(index % 4 * 10) for index in range(8)}
    tariff = versioned(old, new).imports["at_x"]
    return tariff_price_series(tariff, PricingContext("Europe/Vienna", "AT"), LAST_HOUR, LAST_HOUR + timedelta(hours=2), market=market, forecast_from=LAST_HOUR).points


@pytest.mark.parametrize(
    ("old", "new", "supplier", "quality"),
    [
        (SPOT_15, FIXED, [0, 10, 20, 30, 20, 20, 20, 20], ["forecast"] * 4 + ["exact"] * 4),
        (FIXED, SPOT_15, [20, 20, 20, 20, 0, 10, 20, 30], ["exact"] * 4 + ["forecast"] * 4),
        (SPOT_15, SPOT_60, [0, 10, 20, 30, 15, 15, 15, 15], ["forecast"] * 8),
    ],
)
def test_each_slot_uses_the_market_rule_of_its_version(old, new, supplier, quality):
    points = change_of_day(old, new)
    assert [point.supplier_cent for point in points] == supplier
    assert [point.quality for point in points] == quality


@pytest.mark.parametrize(("old", "new"), [(SPOT_15, FIXED), (FIXED, SPOT_15)])
def test_the_publisher_loads_market_prices_when_only_one_version_needs_them(tmp_path, old, new):
    web = FakeWeb(energy_charts=quarter_hourly(48))
    publisher, link = publisher_setup(tmp_path, [SPOT], web)
    publisher.items = [(TariffRef("at_x", "import"), versioned(old, new).imports["at_x"])]
    report = publisher.run_cycle(AFTERNOON)
    assert (report.published, report.offline) == (["at_x"], [])
    attributes = link.attributes("at_x")
    assert (len(attributes["raw_today"]), len(attributes["raw_tomorrow"])) == (96, 96)


def test_a_fixed_version_today_is_published_while_the_spot_version_of_tomorrow_has_no_prices(tmp_path):
    publisher, link = publisher_setup(tmp_path, [SPOT], FakeWeb())
    publisher.items = [(TariffRef("at_x", "import"), versioned(FIXED, SPOT_15).imports["at_x"])]
    assert publisher.run_cycle(MORNING).published == ["at_x"]
    attributes = link.attributes("at_x")
    assert (len(attributes["raw_today"]), attributes["tomorrow_valid"]) == (96, False)


# --- preview of a catalog package ---------------------------------------------------------------------------------


def test_the_preview_counts_changed_levies():
    fees = grid_doc()
    local = {**fees, "levy_sets": {"AT_LEVIES": [{"id": "tax", "cent_kwh": 0.1}]}}
    new = {**fees, "levy_sets": {"AT_LEVIES": [{"id": "tax", "cent_kwh": 1.5}]}}
    changes = plan_package_import(SimpleNamespace(tariffs={}, grid_fees=new), None, local).changes
    assert [(item.key, item.change) for item in changes] == [("levy_set/AT_LEVIES", "changed")]
