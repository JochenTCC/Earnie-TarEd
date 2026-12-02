"""Names from before the rename Edibert -> Earnie-TarEd (2026-12-02).

None of them is read silently under its old name. An old environment variable or an old data folder stops with a
clear error naming the new one (``TARED_EXCHANGE_OFF=1`` in particular must never be lost to a rename). A catalog
package file with the old root key is the same format and is read as such (:mod:`tared.package`).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from tared.errors import ErrorCode, TaredError

LEGACY_ENV_PREFIX = "EDIBERT_"
ENV_PREFIX = "TARED_"
DATA_DIR = Path("tared_data")
LEGACY_DATA_DIR = Path("edibert_data")
LEGACY_PACKAGE_KEY = "edibert_package"


def check_environment(env: Mapping[str, str]) -> None:
    """Stop when an environment variable still carries the old prefix ``EDIBERT_``."""
    names = sorted(name for name in env if name.upper().startswith(LEGACY_ENV_PREFIX))
    if names:
        renamed = ", ".join(
            f"{name} -> {ENV_PREFIX}{name[len(LEGACY_ENV_PREFIX) :]}" for name in names
        )
        raise TaredError(
            ErrorCode.LEGACY_ENVIRONMENT,
            f"Environment variables were renamed with Earnie-TarEd: {renamed}.",
            names=renamed,
        )


def check_data_dir(data_dir: Path) -> None:
    """Stop when the default data folder is asked for but only the old one ``edibert_data`` exists."""
    if data_dir == DATA_DIR and not data_dir.exists() and LEGACY_DATA_DIR.is_dir():
        raise TaredError(
            ErrorCode.LEGACY_DATA_DIR,
            f"Found the old data folder '{LEGACY_DATA_DIR}'; rename it to '{DATA_DIR}' or pass --data-dir.",
            legacy=str(LEGACY_DATA_DIR),
            path=str(DATA_DIR),
        )
