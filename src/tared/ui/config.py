"""UI configuration: from environment variables (``python -m tared ui``) or built by a host page."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tared.context import PricingContext
from tared.gridfee import GridFee
from tared.i18n import SOURCE_LANGUAGE, SUPPORTED_LANGUAGES
from tared.legacy import DATA_DIR, check_data_dir, check_environment

if TYPE_CHECKING:
    from tared.contribution import ContributionTransport
    from tared.exchange import ExchangeClient

ENV_DATA_DIR = "TARED_DATA_DIR"
ENV_CATALOG = "TARED_CATALOG"
ENV_LANG = "TARED_LANG"


@dataclass(frozen=True)
class HostHouse:
    """House facts a host application supplies. The editor shows them read-only and keeps no ``house.json``."""

    context: PricingContext
    grid_fee: GridFee | None
    capabilities: tuple[str, ...] = ()
    description: str = ""


@dataclass(frozen=True)
class UiConfig:
    """Where the editor reads and writes, and what a host page hooks into.

    ``delete_guard(direction, tariff_id)``: a warning text when deleting that user tariff needs a
    confirmation (e.g. the host's scenarios that use it), or ``None`` to delete right away.
    ``save_guard(direction, raw)``: a text when the host cannot use that tariff entry; it is shown as an error and the
    tariff is not written. ``None`` allows saving.
    ``on_change(action, direction, tariff_id)``: called after the editor wrote ``user_tariffs.json``
    (``action`` is ``"save"`` or ``"delete"``), before the page reruns.
    ``contribution_transport``: sends shared tariffs to the tariff database; ``None`` = no endpoint configured,
    sharing is off and the share section says so.
    ``exchange``: client of the tariff database server for the package download and the status of a copied
    tariff; ``None`` = both are off and the editor says so.
    """

    data_dir: Path
    catalog: Path | None
    language: str
    key_prefix: str = ""
    host_house: HostHouse | None = None
    delete_guard: Callable[[str, str], str | None] | None = None
    on_change: Callable[[str, str, str], None] | None = None
    contribution_transport: ContributionTransport | None = None
    exchange: ExchangeClient | None = None
    save_guard: Callable[[str, Mapping[str, Any]], str | None] | None = None

    @property
    def user_file(self) -> Path:
        return self.data_dir / "user_tariffs.json"

    def save_refusal(self, direction: str, raw: Mapping[str, Any]) -> str | None:
        """Why the host refuses to have this tariff saved, or ``None``."""
        return None if self.save_guard is None else self.save_guard(direction, raw)

    @property
    def house_file(self) -> Path:
        return self.data_dir / "house.json"


def check_language(language: str, source: str) -> str:
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f"{source}='{language}' is not supported. Supported: {', '.join(SUPPORTED_LANGUAGES)}.")
    return language


def config_from_env() -> UiConfig:
    """Data folder (default ``./tared_data``), optional catalog file, start language, and the client of the
    tariff database server with its share transport (both off with ``TARED_EXCHANGE_OFF=1``)."""
    from tared.exchange import (
        ExchangeClient,
        ServerTransport,
        exchange_config_from_env,
    )

    check_environment(os.environ)
    data_dir = Path(os.environ.get(ENV_DATA_DIR, str(DATA_DIR)))
    check_data_dir(data_dir)
    language = check_language(os.environ.get(ENV_LANG, SOURCE_LANGUAGE), ENV_LANG)
    catalog = os.environ.get(ENV_CATALOG)
    settings = exchange_config_from_env()
    client = None if settings is None else ExchangeClient(settings)
    transport = None if client is None else ServerTransport(client)
    return UiConfig(data_dir, Path(catalog) if catalog else None, language,
                    contribution_transport=transport, exchange=client)  # fmt: skip
