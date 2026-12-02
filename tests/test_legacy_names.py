"""Names from before the rename Edibert -> Earnie-TarEd: old environment variables and the old data folder stop
loudly (the old package root key: test_catalog_package)."""

import pytest

from tared.cli import main
from tared.errors import ErrorCode, TaredError
from tared.exchange import exchange_config_from_env, exchange_off
from tared.i18n import SUPPORTED_LANGUAGES, Translator
from tared.legacy import check_data_dir, check_environment


def code_of(func, *args):
    with pytest.raises(TaredError) as err:
        func(*args)
    return err.value


def test_old_exchange_off_switch_is_not_ignored():
    # EDIBERT_EXCHANGE_OFF=1 must never turn into "exchange on" after the rename.
    error = code_of(exchange_off, {"EDIBERT_EXCHANGE_OFF": "1"})
    assert error.code == ErrorCode.LEGACY_ENVIRONMENT
    assert "TARED_EXCHANGE_OFF" in error.params["names"]
    assert (
        code_of(exchange_config_from_env, {"EDIBERT_EXCHANGE_URL": "http://x"}).code
        == ErrorCode.LEGACY_ENVIRONMENT
    )


def test_new_names_pass():
    check_environment({"TARED_EXCHANGE_OFF": "1", "PATH": "x"})
    assert exchange_off({"TARED_EXCHANGE_OFF": "1"}) is True


def test_old_data_folder_stops_when_the_default_is_used(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "edibert_data").mkdir()
    from pathlib import Path

    assert code_of(check_data_dir, Path("tared_data")).code == ErrorCode.LEGACY_DATA_DIR
    check_data_dir(Path("elsewhere"))  # an explicit folder is the user's choice
    (tmp_path / "tared_data").mkdir()
    check_data_dir(Path("tared_data"))


def test_cli_reports_old_environment(monkeypatch, capsys):
    monkeypatch.setenv("EDIBERT_LANG", "de")
    assert main(["schema"]) == 2
    assert "TARED_LANG" in capsys.readouterr().err


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_legacy_errors_are_translated(language):
    t = Translator(language)
    for code in (ErrorCode.LEGACY_ENVIRONMENT, ErrorCode.LEGACY_DATA_DIR):
        text = t.error(TaredError(code, "x", names="A -> B", legacy="a", path="b"))
        assert "{" not in text
