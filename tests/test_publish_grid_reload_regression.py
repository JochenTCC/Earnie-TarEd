"""An imported package whose grid area does not fit the house."""

import json
from datetime import timedelta

import pytest
from test_publish_exchange import (
    AREA,
    BASE,
    CHECK,
    KEY_ID,
    NOW,
    Server,
    setup,
    signing,  # noqa: F401 (fixture)
    tariffs_doc,
)

from tared.editor.house import HouseSettings
from tared.errors import ErrorCode
from tared.package import build_package

FEED = {"id": "at_x_feed", "label": "X Feed", "type": "fixed", "supplier_id": "x", "land": "AT", "k_push_cent": 5.0, "vat_percent": 0}
NOT_MODELED = {**AREA, "components": [{"id": "loss", "label": "Loss", "cent_kwh": {"unmetered_power": None, "metered_power": 0.5}}]}
OTHER_AREA = {**AREA, "id": "AT-Y", "label": "Y"}
PACKAGES = {"report_use": False, "status": False, "packages": True}
WEEK = timedelta(days=7, minutes=1)


def package(key, area, package_id):
    manifest = {"package_id": package_id, "issued_at": "2026-12-14T08:00:00+00:00", "valid_until": "2027-03-31",
                "tariff_format": 1, "key_id": KEY_ID}  # fmt: skip
    tariffs = tariffs_doc({**BASE, "check": CHECK}) | {"export_tariffs": [{**FEED, "check": CHECK}]}
    return build_package(tariffs, {"tariff_format": 1, "rule_sets": {}, "areas": [area]}, manifest, key)


def publisher_with_grid(tmp_path, signing, server):  # noqa: F811
    catalog = tariffs_doc(BASE, package={"package_id": "2026-11-a", "issued_at": "2026-11-01T00:00:00+00:00",
                                         "valid_until": "2027-01-31"}) | {"export_tariffs": [FEED]}  # fmt: skip
    house = HouseSettings(timezone="Europe/Vienna", land="AT", grid_area_id="AT-X", power_metering="unmetered_power")
    published = [{"id": "at_x_fix"}, {"id": "at_x_feed", "direction": "export"}]
    return setup(tmp_path, signing, server, settings=PACKAGES, catalog_doc=catalog, published=published, house=house)


def availability(link):
    return [link.sent[f"tared/{ref}/availability"] for ref in ("import/at_x_fix", "export/at_x_feed")]


@pytest.mark.parametrize(
    ("area", "code"), [(NOT_MODELED, ErrorCode.GRID_METERING_NOT_MODELED), (OTHER_AREA, ErrorCode.GRID_AREA_UNKNOWN)]
)
def test_purchase_tariffs_go_offline_and_the_publisher_goes_on(tmp_path, signing, area, code):  # noqa: F811
    server = Server(package(signing[0], area, "2026-12-a"))
    publisher, link = publisher_with_grid(tmp_path, signing, server)
    report = publisher.run_cycle(NOW)
    assert json.loads((tmp_path / "tariffs.json").read_text(encoding="utf-8"))["package"]["package_id"] == "2026-12-a"
    assert [(tariff_id, err.code) for tariff_id, err in report.offline] == [("at_x_fix", code)]
    assert report.published == ["at_x_feed"]
    assert availability(link) == ["offline", "online"]
    later = publisher.run_cycle(NOW + timedelta(minutes=15))
    assert [err.code for _, err in later.offline] == [code]


def test_a_later_package_that_fits_brings_the_tariff_back(tmp_path, signing):  # noqa: F811
    server = Server(package(signing[0], NOT_MODELED, "2026-12-a"))
    publisher, link = publisher_with_grid(tmp_path, signing, server)
    publisher.run_cycle(NOW)
    server.package_doc = package(signing[0], AREA, "2026-12-b")
    report = publisher.run_cycle(NOW + WEEK)
    assert report.offline == [] and availability(link) == ["online", "online"]
    assert link.state("at_x_fix") == "0.296"


def test_an_unreadable_file_takes_all_tariffs_offline_until_it_is_back(tmp_path, signing):  # noqa: F811
    publisher, link = publisher_with_grid(tmp_path, signing, Server(package(signing[0], AREA, "2026-12-a")))
    user_file = tmp_path / "user_tariffs.json"
    user_file.write_text("{oops", encoding="utf-8")
    report = publisher.run_cycle(NOW)
    assert [err.code for _, err in report.offline] == [ErrorCode.FILE_INVALID] * 2
    assert availability(link) == ["offline", "offline"]
    user_file.unlink()
    assert publisher.run_cycle(NOW + timedelta(minutes=15)).published == ["at_x_fix", "at_x_feed"]
