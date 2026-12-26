"""The editor as a component of a host page, and a tariff preview for the host."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import streamlit as st

from tared.contribution import ShareDefault, check_share_default
from tared.editor.model import TariffDraft
from tared.editor.userstore import SECTIONS, read_document
from tared.errors import ErrorCode, TaredError
from tared.i18n import Translator
from tared.tariff import EXPORT, IMPORT, Tariff
from tared.ui import db_status, preview, share, sidebar, state
from tared.ui.config import HostHouse, UiConfig, check_language
from tared.ui.sidebar import show_notice
from tared.ui.steps import render_steps

__all__ = ["render_body", "render_editor", "render_preview", "show_notice"]

DIRECTIONS = (IMPORT, EXPORT)


def _check_prefix(prefix: str) -> None:
    if not prefix:
        raise ValueError("An embedded editor needs a non-empty key_prefix, e.g. 'host.tariffs.'.")


def _find_user_tariff(config: UiConfig, direction: str, tariff_id: str) -> Mapping[str, Any]:
    if direction not in DIRECTIONS:
        raise ValueError(f"open_tariff direction must be one of {DIRECTIONS}, got '{direction}'.")
    for raw in read_document(config.user_file).get(SECTIONS[direction], []):
        if raw.get("id") == tariff_id:
            return raw
    raise TaredError(
        ErrorCode.TARIFF_NOT_FOUND, f"No user tariff '{tariff_id}' in '{config.user_file}'.", tariff_id=tariff_id
    )


def _open_requested(t: Translator, config: UiConfig, request: tuple[str, str] | None) -> None:
    if request is None or request == state.opened():
        return
    state.set_opened(request)
    direction, tariff_id = request
    try:
        raw = _find_user_tariff(config, direction, tariff_id)
    except TaredError as err:
        st.error(t.error(err))
        return
    state.adopt(TariffDraft.from_raw(dict(raw), direction))
    state.set_view(state.EDIT)


def render_body(t: Translator, config: UiConfig) -> None:
    """Form and preview of the open tariff; draws nothing in the overview view."""
    if state.view() != state.EDIT:
        return
    draft = state.draft()
    if draft is None:
        st.info(t.t("ui.start_hint"))
        return
    if state.unsaved():
        st.caption(f":orange[● {t.t('ui.unsaved_mark')}]")
    editor, side = st.columns([5, 7])
    with editor:
        db_status.render(t, config, draft)
        render_steps(t, draft)
    with side:
        preview.render(t, draft, config)


def render_editor(
    config: UiConfig,
    *,
    share_default: ShareDefault,
    list_container: Any = None,
    open_tariff: tuple[str, str] | None = None,
) -> None:
    """Editor in a host page; needs ``config.key_prefix``; ``open_tariff=(direction, id)`` opens a user tariff."""
    check_share_default(share_default)
    _check_prefix(config.key_prefix)
    check_language(config.language, "language")
    with state.scope(config.key_prefix):
        state.init(config)
        t = state.translator()
        _open_requested(t, config, open_tariff)
        with list_container if list_container is not None else st.container():
            sidebar.render_house(t, config)
            sidebar.render_grid(t, config)
            sidebar.render_tools(t, config)
            share.render(t, config, share_default)
        render_body(t, config)


def render_preview(tariff: Tariff, house: HostHouse, *, language: str, key_prefix: str) -> None:
    """Hints and price curves of ``tariff`` for ``house`` (the host's preview of a selected tariff)."""
    _check_prefix(key_prefix)
    t = Translator(check_language(language, "language"))
    with state.scope(key_prefix):
        preview.render_curves(t, tariff, house.context, house.grid_fee, list(house.capabilities))
