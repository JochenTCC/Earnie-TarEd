"""Price forecast beyond the known day-ahead prices: forecaster interface and ``mirror`` and ``hold``."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import UTC, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from tared._fields import invalid
from tared.market.sources import SLOT, Prices

MAX_MIRROR_LOOKBACK_DAYS = 7
METHOD_MIRROR = "mirror"
METHOD_HOLD = "hold"
BUILTIN_METHODS = (METHOD_MIRROR, METHOD_HOLD)


class Forecaster(Protocol):
    """``forecast`` returns cent/kWh per 15-minute slot start (UTC) for ``[start, end)``."""

    def forecast(self, known: Mapping[datetime, float], start: datetime, end: datetime) -> Prices: ...


def _slots(start: datetime, end: datetime) -> Iterator[datetime]:
    slot = start
    while slot < end:
        yield slot
        slot += SLOT


class HoldLastForecaster:
    """The last known price stays constant."""

    def forecast(self, known: Mapping[datetime, float], start: datetime, end: datetime) -> Prices:
        earlier = [slot for slot in known if slot < start]
        if not earlier:
            return {}
        price = known[max(earlier)]
        return {slot: price for slot in _slots(start, end)}


class MirrorForecaster:
    """The price of the same local time of day on a recent earlier day; slots without one are left out."""

    def __init__(self, tz: ZoneInfo) -> None:
        self.tz = tz

    def forecast(self, known: Mapping[datetime, float], start: datetime, end: datetime) -> Prices:
        result: Prices = {}
        for slot in _slots(start, end):
            wall = slot.astimezone(self.tz).replace(tzinfo=None)
            for days in range(1, MAX_MIRROR_LOOKBACK_DAYS + 1):
                earlier = (wall - timedelta(days=days)).replace(tzinfo=self.tz).astimezone(UTC)
                if earlier in known:
                    result[slot] = known[earlier]
                    break
        return result


def builtin_forecaster(method: str, tz: ZoneInfo) -> Forecaster:
    """The free forecaster for ``mirror`` or ``hold``; any other method is an error."""
    if method == METHOD_MIRROR:
        return MirrorForecaster(tz)
    if method == METHOD_HOLD:
        return HoldLastForecaster()
    raise invalid("forecast.method", method)
