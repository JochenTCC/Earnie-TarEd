"""Regression: a host can refuse a tariff before the editor writes it (``UiConfig.save_guard``).

Earnie rejects monthly rates of 0 and below; the editor saved them and Earnie's pages stopped loading.
"""

import json
from datetime import date
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from overview_helpers import run_action, select
from streamlit.testing.v1 import AppTest

from tared.editor.userstore import read_document, save_user_tariff
from tared.tariff import EXPORT, IMPORT

P = "host."


def host_page(data_dir: str, catalog: str | None, open_id: str | None) -> None:
    from pathlib import Path

    from tared.context import PricingContext
    from tared.contribution import ShareDefault
    from tared.ui.config import HostHouse, UiConfig
    from tared.ui.embed import render_editor

    def guard(direction, raw):
        bad = [row for row in raw.get("monthly_rates", []) if row["tariff_cent_kwh"] <= 0]
        return f"Host refuses {direction}/{raw['id']}" if bad else None

    house = HostHouse(PricingContext("Europe/Vienna", "AT", "8"), None)
    config = UiConfig(Path(data_dir), Path(catalog) if catalog else None, "de", "host.", house, save_guard=guard)
    render_editor(config, share_default=ShareDefault.OPT_IN, open_tariff=("export", open_id) if open_id else None)


def start(data_dir: Path, catalog: Path | None = None, open_id: str | None = None) -> AppTest:
    kwargs = {"data_dir": str(data_dir), "catalog": str(catalog) if catalog else None, "open_id": open_id}
    app = AppTest.from_function(host_page, kwargs=kwargs, default_timeout=60).run()
    assert not app.exception
    return app


def monthly(tariff_id: str, cent: float) -> dict:
    today = date.today()  # the preview prices the current month
    rates = [{"year": today.year, "month": today.month, "tariff_cent_kwh": cent}]
    return {"id": tariff_id, "label": tariff_id, "type": "monthly_table", "land": "AT", "supplier_id": "user_s", "monthly_rates": rates, "vat_percent": 0}


def errors(app: AppTest) -> str:
    return "\n".join(item.value for item in app.error)


def test_a_refused_draft_has_no_save_button_and_leaves_the_file_unchanged(tmp_path):
    path = tmp_path / "user_tariffs.json"
    save_user_tariff(path, monthly("user_zero", 0.0), EXPORT)
    before = path.read_bytes()
    app = start(tmp_path, open_id="user_zero")
    assert "Host refuses export/user_zero" in errors(app)
    assert not [b for b in app.button if b.key == f"{P}ui.save"]
    label = f"{P}{app.session_state[P + 'ui.ver']}.label"
    app.text_input(key=label).set_value("Changed").run()
    app.button(key=f"{P}new.export").click().run()  # the prompt for unsaved changes must not save it either
    assert app.button(key=f"{P}leave.save").disabled
    assert any("Host refuses" in caption.value for caption in app.caption)
    assert path.read_bytes() == before


def test_an_accepted_draft_is_saved(tmp_path):
    save_user_tariff(tmp_path / "user_tariffs.json", monthly("user_ok", 7.0), EXPORT)
    app = start(tmp_path, open_id="user_ok")
    app.button(key=f"{P}ui.save").click().run()
    assert not app.exception and not app.error and app.success


def test_a_refused_import_cannot_be_added(tmp_path):
    app = start(tmp_path)
    text = json.dumps({"tariff_format": 1, "export_tariffs": [monthly("user_zero", 0.0), monthly("user_ok", 7.0)]})
    app.text_area(key=f"{P}import.text").set_value(text).run()
    assert "Host refuses export/user_zero" in errors(app)
    app.button(key=f"{P}import.add").click().run()
    assert not app.exception
    assert [raw["id"] for raw in read_document(tmp_path / "user_tariffs.json")["export_tariffs"]] == ["user_ok"]


def test_copies_of_several_tariffs_are_all_saved_or_none(tmp_path):
    catalog = tmp_path / "tariffs.json"
    entries = [monthly("at_zero", 0.0), monthly("at_ok", 7.0)]
    catalog.write_text(json.dumps({"tariff_format": 1, "import_tariffs": entries}), encoding="utf-8")
    app = start(tmp_path / "data", catalog)
    select(app, IMPORT, ["at_zero", "at_ok"], P)
    run_action(app, IMPORT, "copy", P)
    assert not app.exception
    assert "Host refuses import/user_" in errors(app)
    assert not (tmp_path / "data" / "user_tariffs.json").exists()
