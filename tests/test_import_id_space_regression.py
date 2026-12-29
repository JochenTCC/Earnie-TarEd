"""A tariff ID with spaces around it is the same ID."""

import json

import pytest

pytest.importorskip("streamlit")
from test_ui_app import start

from tared.editor.userstore import (
    delete_user_tariff,
    parse_import_text,
    read_document,
    save_user_tariff,
    user_tariff_ids,
)
from tared.store import load_tariffs
from tared.tariff import EXPORT, IMPORT
from tared.ui.config import ENV_CATALOG, ENV_DATA_DIR, ENV_LANG

RAW = {"id": "user_x", "label": "X", "type": "fixed_cent", "supplier_id": "user_s", "fix_cent_kwh": 30.0, "vat_percent": 20}
SPACED = {**RAW, "id": "user_x ", "fix_cent_kwh": 31.0}


@pytest.mark.parametrize("tariff_id", ["user_x ", " user_x", "user_x\t"])
def test_import_sees_the_collision(tariff_id):
    (item,) = parse_import_text(json.dumps({**RAW, "id": tariff_id}), IMPORT, {IMPORT: {"user_x"}, EXPORT: set()})
    assert item.collides and item.renamed_from is None
    assert item.raw["id"] == item.tariff.id == "user_x"


def test_saving_replaces_the_tariff_and_the_file_still_loads(tmp_path):
    path = tmp_path / "user_tariffs.json"
    save_user_tariff(path, RAW, IMPORT)
    save_user_tariff(path, SPACED, IMPORT)
    assert [(item["id"], item["fix_cent_kwh"]) for item in read_document(path)["import_tariffs"]] == [("user_x", 31.0)]
    assert load_tariffs(None, path).get(IMPORT, "user_x").fix_cent_kwh == 31.0


def test_a_spaced_id_already_in_the_file_is_found_replaced_and_deleted(tmp_path):
    path = tmp_path / "user_tariffs.json"
    document = {"tariff_format": 1, "import_tariffs": [SPACED], "export_tariffs": []}
    path.write_text(json.dumps(document), encoding="utf-8")
    assert user_tariff_ids(path)[IMPORT] == {"user_x"}
    save_user_tariff(path, RAW, IMPORT)
    assert [item["id"] for item in read_document(path)["import_tariffs"]] == ["user_x"]
    path.write_text(json.dumps(document), encoding="utf-8")
    delete_user_tariff(path, "user_x", IMPORT)
    assert read_document(path)["import_tariffs"] == []


def test_the_import_dialog_asks_before_it_replaces(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV_DATA_DIR, str(tmp_path))
    monkeypatch.setenv(ENV_LANG, "en")
    monkeypatch.delenv(ENV_CATALOG, raising=False)
    path = tmp_path / "user_tariffs.json"
    save_user_tariff(path, RAW, IMPORT)
    app = start()
    app.text_area(key="import.text").set_value(json.dumps(SPACED)).run()
    assert app.button(key="import.add").disabled
    app.checkbox(key="import.replace.0").check().run()
    app.button(key="import.add").click().run()
    assert not app.exception
    assert load_tariffs(None, path).get(IMPORT, "user_x").fix_cent_kwh == 31.0
