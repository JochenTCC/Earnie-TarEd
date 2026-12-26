"""Forecaster choice of the product: the free methods plus ``tared.forecasters`` plug-ins with a key."""

from __future__ import annotations

from collections.abc import Callable
from importlib.metadata import entry_points
from zoneinfo import ZoneInfo

from tared.errors import ErrorCode, TaredError
from tared.market.forecast import BUILTIN_METHODS, Forecaster, builtin_forecaster

ENTRY_POINT_GROUP = "tared.forecasters"
FORECAST_KEY_ENV = "TARED_FORECAST_KEY"
METHOD_PLUGIN = "plugin"
METHODS = (*BUILTIN_METHODS, METHOD_PLUGIN)


def available_forecasters() -> dict[str, str]:
    """Registered forecasters by name."""
    return {point.name: point.value for point in entry_points(group=ENTRY_POINT_GROUP)}


def load_forecaster(name: str, key: str) -> Forecaster:
    """The forecaster registered as ``name``; a missing plug-in or key is an error, never a silent skip."""
    for point in entry_points(group=ENTRY_POINT_GROUP):
        if point.name == name:
            if not key.strip():
                raise TaredError(ErrorCode.FORECAST_KEY_MISSING, "A key is needed to use the forecast.", env=FORECAST_KEY_ENV)
            return point.load()(key=key.strip())
    raise TaredError(ErrorCode.FORECASTER_UNAVAILABLE, f"No forecaster '{name}' is installed.", name=name)


def build_forecaster(
    method: str, name: str, key: str, tz: ZoneInfo, loader: Callable[[str, str], Forecaster] = load_forecaster
) -> Forecaster:
    """The forecaster for a ``publish.json`` method. Only ``plugin`` needs a name and a key."""
    if method == METHOD_PLUGIN:
        return loader(name, key)
    return builtin_forecaster(method, tz)
