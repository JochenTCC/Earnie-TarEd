"""Validity versions of a catalog grid area (DatedGrid P1): selection by day, checks, callers without a slot.

All numbers are placeholders, no real price sheet.
"""

import copy
import json
from datetime import UTC, date, datetime

import pytest
from conftest import at
from test_grid_areas import AREA, DOC, LEVIES, NET
from test_publish import FakeLink, FakeWeb

from tared.capacity import charge_for_month
from tared.catalog_import import _changes, _grouped
from tared.cli import main
from tared.context import PricingContext
from tared.editor.house import GridDraft, HouseSettings, save_house
from tared.editor.invoice import BASE_BAND, invoice_bands, invoice_check
from tared.errors import ErrorCode, TaredError
from tared.exchange import ExchangeClient, ExchangeConfig, used_grid_ref
from tared.gridfee import (
    CATALOG,
    USER,
    area_document,
    parse_grid_fee_catalog,
    parse_grid_fee_config,
    resolve_grid_fee,
)
from tared.identity import entry_version, grid_db_ref_for, grid_document_versions
from tared.publish.command import build_publisher
from tared.publish.config import ExchangeSettings, TariffRef
from tared.publish.exchange_command import house_grid_ref
from tared.publish.exchange_jobs import CatalogExchange
from tared.report import grid_fixed_lines
from tared.series import grid_fixed_block, tariff_price_series
from tared.tariff import EXPORT, IMPORT, evaluate, parse_tariff

VIENNA = PricingContext("Europe/Vienna", "AT", "8")
JUNE, JULY = date(2027, 6, 30), date(2027, 7, 1)


def new_levies():
    levies = copy.deepcopy(LEVIES)
    levies["components"][0]["cent_kwh"] = {"unmetered_power": 0.7, "metered_power": 0.6}
    levies["fixed_eur_year"][0]["eur_year"] = 26.0
    return levies


def dated(first=None, second=None, change=(None, "2027-06-30", "2027-07-01", None)):
    """Two versions: 5 ct and 70 EUR up to June, 8 ct and 86 EUR from July (own levy set, no time window)."""
    doc = copy.deepcopy(DOC)
    doc["levy_sets"]["LEVIES_NEW"] = new_levies()
    old, new = copy.deepcopy(AREA), copy.deepcopy(AREA)
    new |= {"base_cent_kwh": {"unmetered_power": 8.0, "metered_power": 6.0}, "levy_set": "LEVIES_NEW", "source": "new sheet"}
    new["fixed_eur_year"][0]["eur_year"]["unmetered_power"] = 60.0
    del new["rule_set"]
    for area, start, end in ((old, *change[:2]), (new, *change[2:])):
        area |= {key: value for key, value in (("valid_from", start), ("valid_to", end)) if value is not None}
    old |= first or {}
    new |= second or {}
    doc["areas"] = [new, old]  # the file order does not matter
    return doc


def resolved(doc, area_id="AT-Q", **config):
    config = parse_grid_fee_config({"area_id": area_id, "quarter_hour_meter": True, **config})
    return resolve_grid_fee(config, parse_grid_fee_catalog(doc))


def error_of(call, *args, **kwargs):
    with pytest.raises(TaredError) as caught:
        call(*args, **kwargs)
    return caught.value


def tariff():
    return parse_tariff(NET, IMPORT)


# --- selection by day -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "before", "after"),
    [
        ((None, "2027-06-30", "2027-07-01", None), "2027-06-30 23:45", "2027-07-01 00:00"),
        ((None, "2026-12-31", "2027-01-01", None), "2026-12-31 23:45", "2027-01-01 00:00"),
    ],
)
def test_the_price_changes_at_local_midnight(change, before, after):
    fee = resolved(dated(change=change))
    assert fee.slot(at(before), VIENNA).total_cent == pytest.approx(5.0 + 0.4 + 0.5 + 0.03)
    assert fee.slot(at(after), VIENNA).total_cent == pytest.approx(8.0 + 0.4 + 0.7 + 0.03)
    assert fee.work_cent(at(before), VIENNA)[0] == 5.0 and fee.work_cent(at(after), VIENNA)[0] == 8.0


def test_series_across_the_change_uses_house_time_not_utc():
    fee = resolved(dated())
    start, end = datetime(2027, 6, 30, 21, 45, tzinfo=UTC), datetime(2027, 6, 30, 22, 15, tzinfo=UTC)  # 23:45 to 00:15
    series = tariff_price_series(tariff(), VIENNA, start, end, grid_fee=fee)
    assert [dict(point.grid_breakdown)["work"] for point in series.points] == [5.0, 8.0]
    assert series.to_dict()["grid_fixed"]["total_eur_year"] == 70.0
    assert series.to_dict()["grid_fixed"]["valid_to"] == "2027-06-30"


def test_rules_of_one_version_do_not_reach_the_other():
    fee = resolved(dated())
    assert fee.slot(at("2027-06-30 12:00"), VIENNA).rule_id == "SNAP"
    assert fee.slot(at("2027-07-01 12:00"), VIENNA).rule_id is None


def test_a_day_in_a_gap_or_after_the_end_is_an_error():
    fee = resolved(dated(change=("2027-01-01", "2027-05-31", "2027-07-01", "2027-12-31")))
    for moment in ("2026-12-31 12:00", "2027-06-15 12:00", "2028-01-01 00:00"):
        error = error_of(fee.slot, at(moment), VIENNA)
        assert (error.code, error.params) == (ErrorCode.GRID_AREA_NOT_VALID, {"area_id": "AT-Q", "date": moment[:10]})
    assert error_of(evaluate, tariff(), at("2027-06-15 12:00"), VIENNA, None, fee).code == ErrorCode.GRID_AREA_NOT_VALID


def test_one_entry_with_an_end_is_not_priced_after_it():
    doc = copy.deepcopy(DOC)
    doc["areas"][0]["valid_to"] = "2027-06-30"
    fee = resolved(doc)
    assert fee.work_cent(at("2027-06-30 23:45"), VIENNA)[0] == 5.0
    assert error_of(fee.work_cent, at("2027-07-01 00:00"), VIENNA).code == ErrorCode.GRID_AREA_NOT_VALID


def test_an_area_without_dates_is_unchanged():
    fee = resolved(DOC)
    assert (fee.periods, fee.at(JUNE), fee.at(JULY), fee.next_version(JUNE)) == ((), fee, fee, None)
    assert "valid_to" not in grid_fixed_block(fee, JUNE)


def test_three_versions_and_the_next_change():
    doc = dated()
    doc["areas"][0]["valid_to"] = "2027-12-31"
    doc["areas"].append({**copy.deepcopy(AREA), "valid_from": "2028-01-01"})
    fee = resolved(doc)
    assert [version.valid_from for version in fee.periods] == [None, JULY, date(2028, 1, 1)]
    assert fee.next_version(JUNE).valid_from == JULY
    assert fee.next_version(JULY).valid_from == date(2028, 1, 1)
    assert fee.next_version(date(2028, 1, 1)) is None


# --- checks on load ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("change", [
    (None, "2027-07-31", "2027-07-01", None),
    (None, None, "2027-07-01", None),  # the older one needs an end
    ("2027-01-01", "2027-12-31", "2027-01-01", "2027-12-31"),
])  # fmt: skip
def test_overlapping_versions_are_refused(change):
    error = error_of(parse_grid_fee_catalog, dated(change=change))
    assert (error.code, error.params) == (ErrorCode.GRID_VALIDITY_OVERLAP, {"area_id": "AT-Q"})


def test_a_plain_duplicate_stays_a_collision():
    assert error_of(parse_grid_fee_catalog, dated(change=(None,) * 4)).code == ErrorCode.GRID_ID_COLLISION


@pytest.mark.parametrize(("key", "value"), [
    ("valid_from", "2027-07-15"), ("valid_to", "2027-07-30"), ("valid_to", "2027-05-31"), ("valid_from", "soon"),
])  # fmt: skip
def test_versions_start_and_end_with_a_month(key, value):
    error = error_of(parse_grid_fee_catalog, dated(second={key: value}))
    assert error.code == ErrorCode.VALUE_INVALID and error.params["field"].endswith(key)


@pytest.mark.parametrize(("key", "value"), [
    ("label", "Other"), ("land", "DE"), ("regions", ["7"]), ("operator", "Other"),
])  # fmt: skip
def test_versions_name_the_same_area(key, value):
    error = error_of(parse_grid_fee_catalog, dated(second={"regions": None, key: value} if key == "land" else {key: value}))
    assert (error.code, error.params["field"]) == (ErrorCode.VALUE_INVALID, f"AT-Q.{key}")


def test_user_files_have_no_versions():
    area = {"id": "user_house", "land": "AT", "base_cent_kwh": {"unmetered_power": 5.0, "metered_power": 5.0}}
    doc = {"tariff_format": 1, "areas": [{**area, "valid_from": "2027-07-01"}]}
    assert error_of(parse_grid_fee_catalog, doc, USER).params["field"].endswith("valid_from")
    doc["areas"] = [area, area]
    assert error_of(parse_grid_fee_catalog, doc, USER).code == ErrorCode.GRID_ID_COLLISION


# --- capacity charges ---------------------------------------------------------------------------------------------


def charge(charge_id, cent, **dates):
    return {"id": charge_id, "status": "verordnet", "basis": "monthly_peak_15min", "min_kw": 0,
            "bands": [{"up_to_kw": None, "cent_per_kw_month": cent}], **dates}  # fmt: skip


def test_each_version_bills_its_own_capacity_charge():
    fee = resolved(dated({"capacity_charges": [charge("old", 100)]}, {"capacity_charges": [charge("new", 200)]}))
    assert charge_for_month(fee.capacity, date(2027, 6, 1), "AT-Q").id == "old"
    assert charge_for_month(fee.capacity, date(2027, 7, 1), "AT-Q").id == "new"
    series = tariff_price_series(tariff(), VIENNA, at("2027-06-30 00:00"), at("2027-07-02 00:00"), grid_fee=fee)
    assert [(item["charge_id"], item["month"]) for item in series.capacity] == [("old", "2027-06"), ("new", "2027-07")]


def test_a_charge_from_the_change_on_is_not_billed_before_it():
    fee = resolved(dated(None, {"capacity_charges": [charge("new", 200)]}))
    assert charge_for_month(fee.capacity, date(2027, 6, 1), "AT-Q") is None
    assert charge_for_month(fee.capacity, date(2027, 7, 1), "AT-Q").id == "new"


def test_a_charge_that_the_next_version_drops_is_an_error_not_zero():
    fee = resolved(dated({"capacity_charges": [charge("old", 100)]}))
    assert error_of(charge_for_month, fee.capacity, JULY, "AT-Q").code == ErrorCode.CAPACITY_CHARGE_MISSING


def test_a_charge_outside_its_version_is_refused():
    late = {"capacity_charges": [charge("late", 100, valid_from="2027-07-01")]}
    error = error_of(parse_grid_fee_catalog, dated(late))
    assert error.code == ErrorCode.VALUE_INVALID and "capacity_charges[0]" in error.params["field"]


# --- callers without a slot ----------------------------------------------------------------------------------------


def test_invoice_check_uses_the_version_of_its_month():
    fee = resolved(dated())
    june = invoice_check(tariff(), VIENNA, date(2027, 6, 1), {BASE_BAND: 100}, 30.0, grid_fee=fee)
    july = invoice_check(tariff(), VIENNA, date(2027, 7, 1), {BASE_BAND: 100}, 30.0, grid_fee=fee)
    assert (june.grid_fixed_eur, july.grid_fixed_eur) == (round(70 / 12 * 1.2, 2), round(86 / 12 * 1.2, 2))
    assert (june.energy_eur, july.energy_eur) == (pytest.approx(19.12, abs=0.01), pytest.approx(22.96, abs=0.01))
    assert [band.grid_label for band in invoice_bands(tariff(), VIENNA, date(2027, 6, 1), grid_fee=fee)] == [None, "Summer low"]
    assert [band.grid_label for band in invoice_bands(tariff(), VIENNA, date(2027, 7, 1), grid_fee=fee)] == [None]


def test_fixed_amounts_follow_the_day():
    from tared.i18n import Translator

    fee = resolved(dated())
    assert (grid_fixed_block(fee, JUNE)["total_eur_year"], grid_fixed_block(fee, JULY)["total_eur_year"]) == (70.0, 86.0)
    assert "86" in grid_fixed_lines(Translator("en"), fee, JULY)[-1]


@pytest.mark.parametrize(("now", "total"), [
    (datetime(2027, 6, 30, 21, 30, tzinfo=UTC), 70.0), (datetime(2027, 6, 30, 22, 30, tzinfo=UTC), 86.0),
])  # fmt: skip
def test_publisher_shows_the_fixed_amounts_of_today(tmp_path, now, total):
    house = HouseSettings(timezone="Europe/Vienna", land="AT", region="8", grid_area_id="AT-Q")
    save_house(tmp_path / "house.json", house)
    own = {**NET, "id": "user_fix", "label": "Fix"}
    (tmp_path / "user_tariffs.json").write_text(
        json.dumps({"tariff_format": 1, "import_tariffs": [own], "export_tariffs": []}), encoding="utf-8")  # fmt: skip
    config = {"mqtt": {"host": "broker.local", "base_topic": "tared"}, "tariffs": [{"id": "user_fix"}]}
    (tmp_path / "publish.json").write_text(json.dumps(config), encoding="utf-8")
    link = FakeLink()
    publisher = build_publisher(tmp_path, catalog=catalog_files(tmp_path), link_factory=lambda _: link, get=FakeWeb(), env={})
    assert publisher.run_cycle(now).offline == []
    assert link.attributes("user_fix")["grid_fixed"]["total_eur_year"] == total


def catalog_files(folder, doc=None):
    path = folder / "catalog" / "tariffs.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"tariff_format": 1, "import_tariffs": [], "export_tariffs": []}), encoding="utf-8")
    (path.parent / "grid_fees.json").write_text(json.dumps(doc or dated()), encoding="utf-8")
    return path


def test_grid_check_lists_every_version(tmp_path, capsys):
    path = tmp_path / "grid.json"
    path.write_text(json.dumps(dated()), encoding="utf-8")
    assert main(["grid", "check", str(path)]) == 0
    out = capsys.readouterr().out
    assert out.count("AT/grid/AT-Q") == 2
    assert "( – 2027-06-30)" in out and "(2027-07-01 – )" in out
    assert "70" in out and "86" in out


# --- identity, copy, use reference, import ------------------------------------------------------------------------


def test_area_document_names_a_version_by_day():
    doc = dated()
    assert area_document(doc, "AT-Q", JUNE)["area"]["base_cent_kwh"]["unmetered_power"] == 5.0
    assert area_document(doc, "AT-Q", JULY)["levies"]["fixed_eur_year"][0]["eur_year"] == 26.0
    assert error_of(area_document, doc, "AT-Q").code == ErrorCode.GRID_AREA_DAY_MISSING
    gap = dated(change=(None, "2027-05-31", "2027-07-01", None))
    assert error_of(area_document, gap, "AT-Q", JUNE).code == ErrorCode.GRID_AREA_NOT_VALID


def test_the_version_is_that_of_the_prices_without_the_dates():
    doc = dated()
    versions = [version for _, version in grid_document_versions(doc)]
    assert len(set(versions)) == 2
    assert grid_db_ref_for(doc, "AT-Q", JUNE)["version"] == grid_db_ref_for(DOC, "AT-Q")["version"] == versions[1]


def test_copy_as_own_values_has_no_dates_and_keeps_the_version():
    doc = dated()
    entry = area_document(doc, "AT-Q", JULY)
    draft = GridDraft.from_entry(entry)
    (area,) = [item for item in draft.document()["areas"] if item["id"] == "user_house"]
    assert "valid_from" not in area and "valid_to" not in area
    assert entry_version(draft.entry()) == entry_version(entry)
    house = HouseSettings(timezone="Europe/Vienna", land="AT", region="8")
    assert draft.resolve(house).work_cent(at("2026-01-01 00:00"), VIENNA)[0] == 8.0


def test_the_use_reference_is_the_version_valid_on_the_day():
    doc = dated()
    assert used_grid_ref(doc, "AT-Q", True, JUNE).version == grid_db_ref_for(doc, "AT-Q", JUNE)["version"]
    assert used_grid_ref(doc, "AT-Q", True, JULY).version == grid_db_ref_for(doc, "AT-Q", JULY)["version"]
    gap = dated(change=(None, "2027-05-31", "2027-07-01", None))
    assert used_grid_ref(gap, "AT-Q", True, JUNE) is None


def test_house_grid_ref_reads_a_dated_catalog(tmp_path):
    save_house(tmp_path / "house.json", HouseSettings(timezone="Europe/Vienna", land="AT", region="8", grid_area_id="AT-Q"))
    ref, db_ref = house_grid_ref(tmp_path, catalog_files(tmp_path), True)
    assert (ref.id, db_ref.id) == ("AT-Q", "AT/grid/AT-Q")


def test_a_running_exchange_reads_the_reference_again_in_a_new_month(tmp_path):
    calls = []

    def refs():
        calls.append(1)
        return {TariffRef("AT-Q", "grid"): f"version {len(calls)}"}

    jobs = CatalogExchange(
        ExchangeClient(ExchangeConfig("http://x"), send=None, env={}),
        ExchangeSettings(report_use=False, status=False, packages=False), tmp_path, None, (), refs,
    )  # fmt: skip
    for day, expected in ((date(2027, 6, 29), 1), (JUNE, 1), (JULY, 2), (date(2027, 7, 2), 2)):
        jobs.tick(datetime(day.year, day.month, day.day, 12, tzinfo=UTC))
        assert list(jobs.refs.values()) == [f"version {expected}"]


def test_package_import_sees_a_change_in_any_version():
    old, new = dated(), dated()
    new["areas"][1]["base_cent_kwh"]["unmetered_power"] = 5.5  # the older version, not the last entry of the ID
    new["areas"].reverse()
    old["areas"].reverse()
    changes = _changes("grid", _grouped(old, "areas"), _grouped(new, "areas"))
    assert [(item.key, item.change) for item in changes] == [("grid/AT-Q", "changed")]


def test_catalog_origin_is_kept():
    assert parse_grid_fee_catalog(dated()).origin == {"AT-Q": CATALOG}


# --- found by the code review of 2026-12-26 --------------------------------------------------------------------------


def test_invoice_bands_of_an_export_tariff_ignore_the_validity_of_the_grid_area():
    export = parse_tariff({"id": "user_out", "type": "fixed", "supplier_id": "user_x", "land": "AT", "k_push_cent": 5.0,
                           "vat_percent": 0}, EXPORT)  # fmt: skip
    fee = resolved(dated(change=("2027-01-01", "2027-06-30", "2027-07-01", None)))
    assert [band.cent for band in invoice_bands(export, VIENNA, date(2026, 12, 1), grid_fee=fee)] == [5.0]


def test_capacity_command_refuses_a_month_without_a_version(tmp_path, capsys):
    grid, house = tmp_path / "grid.json", tmp_path / "house_grid.json"
    grid.write_text(json.dumps(dated(change=("2027-01-01", "2027-05-31", "2027-07-01", None))), encoding="utf-8")
    house.write_text(json.dumps({"area_id": "AT-Q"}), encoding="utf-8")
    command = ["capacity", "--tz", "Europe/Vienna", "--grid-fee", str(house), "--grid-catalog", str(grid), "--month"]
    assert main([*command, "2027-05"]) == 0
    for month in ("2026-12", "2027-06"):
        assert main([*command, month]) == 2
        assert "no price version valid" in capsys.readouterr().err


def published_house(tmp_path, doc, **tariff_fields):
    save_house(tmp_path / "house.json", HouseSettings(timezone="Europe/Vienna", land="AT", region="8", grid_area_id="AT-Q"))
    own = {**NET, "id": "user_fix", "label": "Fix", **tariff_fields}
    (tmp_path / "user_tariffs.json").write_text(
        json.dumps({"tariff_format": 1, "import_tariffs": [own], "export_tariffs": []}), encoding="utf-8")  # fmt: skip
    config = {"mqtt": {"host": "broker.local", "base_topic": "tared"}, "tariffs": [{"id": "user_fix"}]}
    (tmp_path / "publish.json").write_text(json.dumps(config), encoding="utf-8")
    link = FakeLink()
    return build_publisher(tmp_path, catalog=catalog_files(tmp_path, doc), link_factory=lambda _: link, get=FakeWeb(), env={}), link


@pytest.mark.parametrize(("doc", "tariff_fields"), [
    (dated(change=(None, "2027-05-31", "2027-06-01", "2027-06-30")), {}),  # the area ends
    (dated({"capacity_charges": [charge("old", 100)]}), {}),  # no capacity charge known from tomorrow on
    (DOC, {"valid_to": "2027-06-30"}),  # the tariff ends
])  # fmt: skip
def test_the_last_valid_day_is_published_without_tomorrow(tmp_path, doc, tariff_fields):
    publisher, link = published_house(tmp_path, doc, **tariff_fields)
    assert publisher.run_cycle(datetime(2027, 6, 30, 10, tzinfo=UTC)).offline == []
    attributes = link.attributes("user_fix")
    assert (len(attributes["raw_today"]), attributes["raw_tomorrow"], attributes["tomorrow_valid"]) == (96, [], False)
    offline = publisher.run_cycle(datetime(2027, 7, 1, 10, tzinfo=UTC)).offline
    assert [name for name, _ in offline] == ["user_fix"]  # never priced with the old version


def month_jobs(tmp_path, refs):
    return CatalogExchange(
        ExchangeClient(ExchangeConfig("http://x"), send=None, env={}),
        ExchangeSettings(report_use=False, status=False, packages=False), tmp_path, None, (), refs,
    )  # fmt: skip


def test_the_reference_follows_the_month_of_the_house_not_utc(tmp_path):
    versions = iter(["old", "new"])
    jobs = month_jobs(tmp_path, lambda: {TariffRef("AT-Q", "grid"): next(versions)})
    jobs.tick(datetime(2027, 6, 30, 21, 45, tzinfo=UTC), JUNE)
    assert list(jobs.refs.values()) == ["old"]
    jobs.tick(datetime(2027, 6, 30, 22, 15, tzinfo=UTC), JULY)  # 00:15 in Vienna
    assert list(jobs.refs.values()) == ["new"]


def test_a_broken_grid_file_at_the_month_change_does_not_stop_the_publisher(tmp_path):
    save_house(tmp_path / "house.json", HouseSettings(timezone="Europe/Vienna", land="AT", region="8", grid_area_id="AT-Q"))
    catalog = catalog_files(tmp_path)

    def refs():
        ref, db_ref = house_grid_ref(tmp_path, catalog, True)
        return {ref: db_ref}

    jobs = month_jobs(tmp_path, refs)
    before = dict(jobs.refs)
    jobs.tick(datetime(2027, 6, 30, 12, tzinfo=UTC))
    (catalog.parent / "grid_fees.json").write_text("{ broken", encoding="utf-8")
    result = jobs.tick(datetime(2027, 7, 1, 12, tzinfo=UTC))
    assert jobs.refs == before and [note.params["code"] for note in result.notes] == [ErrorCode.FILE_INVALID]


def test_malformed_regions_and_a_spaced_id_are_coded_or_accepted(tmp_path):
    doc = copy.deepcopy(DOC)
    doc["areas"][0]["regions"] = [{}]
    assert error_of(parse_grid_fee_catalog, doc).code == ErrorCode.VALUE_INVALID
    doc = copy.deepcopy(DOC)
    doc["areas"][0]["id"] = "AT-Q "
    path = tmp_path / "grid.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert main(["grid", "check", str(path)]) == 0
