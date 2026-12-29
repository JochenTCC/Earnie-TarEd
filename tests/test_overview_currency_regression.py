"""The overview names the currency of Swiss tariffs."""

import json
from datetime import date

import pytest

pytest.importorskip("streamlit")
from overview_helpers import comparison, select
from test_ui_app import start

from tared.context import PricingContext
from tared.editor.comparison import day_curves, parameter_lines
from tared.editor.overview import Basis, build_rows
from tared.tariff import IMPORT
from tared.ui.config import ENV_CATALOG, ENV_DATA_DIR, ENV_LANG


def entry(tariff_id: str, label: str, land: str, **extra) -> dict:
    """A placeholder tariff (no real supplier data)."""
    return {"id": tariff_id, "label": label, "type": "fixed_cent", "land": land, "supplier_id": "user_s", "fix_cent_kwh": 24.0,
            "monthly_fee_eur": 3.0, "vat_percent": 0, **extra}  # fmt: skip


DOCUMENT = {
    "tariff_format": 1,
    "import_tariffs": [entry("user_at", "Austria", "AT"), entry("user_at2", "Austria 2", "AT"), entry("user_ch", "Swiss", "CH")],
    "export_tariffs": [],
}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV_DATA_DIR, str(tmp_path))
    monkeypatch.setenv(ENV_LANG, "en")
    monkeypatch.delenv(ENV_CATALOG, raising=False)
    (tmp_path / "house.json").write_text(json.dumps({"timezone": "Europe/Vienna"}), encoding="utf-8")
    (tmp_path / "user_tariffs.json").write_text(json.dumps(DOCUMENT), encoding="utf-8")
    app = start()
    land = next(box for box in app.selectbox if box.key.startswith("ov.import.land."))
    if land.value != "":
        land.select("").run()
    return app


def table_element(app):
    (frame,) = [frame for frame in app.tabs[0].dataframe if "parameter" not in frame.value.columns]
    return frame


def heading(app, column: str) -> str:
    return json.loads(table_element(app).proto.columns)[column]["label"]


def shown_columns(app) -> list[str]:
    return list(table_element(app).proto.column_order)


def axis_titles(app) -> list[str]:
    charts = app.get("vega_lite_chart") or app.get("arrow_vega_lite_chart")
    return [json.loads(chart.proto.spec)["encoding"]["y"]["title"] for chart in charts]


def test_the_table_names_euro_only_when_every_fee_is_in_euro(app):
    assert heading(app, "monthly_fee") == "Monthly fee per month"
    assert "currency" in shown_columns(app)
    assert list(table_element(app).value["currency"]) == ["EUR", "EUR", "CHF"]
    land = next(box for box in app.selectbox if box.key.startswith("ov.import.land."))
    land.select("AT").run()
    assert heading(app, "monthly_fee") == "Monthly fee EUR/month" and "currency" not in shown_columns(app)
    land = next(box for box in app.selectbox if box.key.startswith("ov.import.land."))
    land.select("CH").run()
    assert heading(app, "monthly_fee") == "Monthly fee CHF/month" and "currency" in shown_columns(app)
    assert not app.exception


def test_the_comparison_draws_one_chart_per_currency(app):
    select(app, "import", ["Austria", "Swiss"])
    parameters = comparison(app, "import").set_index("parameter")
    assert (parameters.loc["Currency", "Austria"], parameters.loc["Currency", "Swiss"]) == ("EUR", "CHF")
    assert parameters.loc["Monthly fee per month", "diff"] == "≠"
    assert axis_titles(app) == ["ct/kWh (gross)", "Rappen/kWh (gross)"]
    select(app, "import", ["Austria", "Austria 2"])
    assert axis_titles(app) == ["ct/kWh (gross)"]
    select(app, "import", ["Swiss"])
    assert axis_titles(app) == ["Rappen/kWh (gross)"]
    assert "Monthly fee CHF/month" in list(comparison(app, "import")["parameter"])
    assert not app.exception


def test_equal_numbers_in_two_currencies_differ_and_points_carry_the_currency():
    rows = build_rows(IMPORT, DOCUMENT)
    today = date(2026, 11, 11)
    differs = {line.column.id: line.differs for line in parameter_lines([rows[0], rows[2]], Basis.GROSS, today)}
    assert differs["base_price"] and differs["monthly_fee"] and differs["currency"]
    assert not differs["price_cap"]
    same = {line.column.id: line.differs for line in parameter_lines(rows[:2], Basis.GROSS, today)}
    assert not same["base_price"] and not same["monthly_fee"] and not same["currency"]
    curves = day_curves(rows, PricingContext("Europe/Vienna", "AT", "9"), None, 2026, 11, "weekday", Basis.GROSS)
    assert {(point.row_key, point.currency) for point in curves.points} == {
        ("own:user_at", "EUR"), ("own:user_at2", "EUR"), ("own:user_ch", "CHF")
    }  # fmt: skip
