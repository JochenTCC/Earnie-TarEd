"""Day-ahead price chain: cache -> ENTSO-E (token) -> Energy-Charts -> aWATTar.

Same order and same freshness idea as Earnie: the Day-Ahead auction is published around 12:00 CET, so
from 12:00 on tomorrow's prices are expected. A cache is current when it covers every slot of today
and, after the publish hour, of tomorrow. Nothing is invented; if no source delivers everything, the
best partial answer is used and the missing part is reported. An hourly source (aWATTar) only fills
slots no finer source has; those slots are asked again from the finer sources once an hour.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from tared._fields import invalid
from tared.errors import ErrorCode, TaredError, TaredWarning, WarningCode
from tared.market.cache import CacheEntry, cache_path, read_cache, write_cache
from tared.market.sources import (
    AWATTAR_URLS,
    ENTSOE_EIC,
    HOURLY_SOURCES,
    SLOT,
    SOURCE_AWATTAR,
    SOURCE_ENERGY_CHARTS,
    SOURCE_ENTSOE,
    HttpGet,
    Prices,
    SourceError,
    fetch_awattar,
    fetch_energy_charts,
    fetch_entsoe,
    http_get,
    redact,
)

log = logging.getLogger(__name__)

DAY_AHEAD_PUBLISH_HOUR = 12
HISTORY_DAYS = 7  # kept in the cache for the mirror forecast
RETRY_MINUTES = 10
HOURLY_RETRY = timedelta(minutes=60)  # the cache is complete, but holds hourly means
SOURCE_CACHE = "cache"


@dataclass(frozen=True)
class MarketData:
    zone: str
    prices: Prices  # cent/kWh per 15-minute slot start (UTC)
    source: str
    fetched_at: datetime
    complete: bool  # covers every slot that is expected right now
    notes: tuple[TaredWarning, ...] = ()


def last_day_ahead_date(now_local: datetime) -> date:
    """The latest day whose Day-Ahead prices exist: tomorrow from the publish hour on, else today."""
    return now_local.date() + timedelta(days=1 if now_local.hour >= DAY_AHEAD_PUBLISH_HOUR else 0)


def expected_window(now: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Start of today and end of the last Day-Ahead day, both local and aware."""
    local = now.astimezone(tz)
    start = datetime.combine(local.date(), time(0), tzinfo=tz)
    end = datetime.combine(last_day_ahead_date(local) + timedelta(days=1), time(0), tzinfo=tz)
    return start, end


def window_slots(start: datetime, end: datetime) -> list[datetime]:
    """The 15-minute slot starts (UTC) of ``[start, end)``; a DST day has 92 or 100 of them."""
    first, last = start.astimezone(UTC), end.astimezone(UTC)
    return [first + SLOT * index for index in range(int((last - first) / SLOT))]


def checked_within(checked_at: datetime, now: datetime, span: timedelta) -> bool:
    """True if the sources were asked less than ``span`` ago; a time in the future (clock was set back) does not count."""
    return timedelta(0) <= now - checked_at < span


def _missing(prices: Prices, slots: list[datetime]) -> list[datetime]:
    return [slot for slot in slots if slot not in prices]


def _with_finer(cached: CacheEntry | None, candidates: list[tuple[str, Prices]], moment: datetime, zone: str) -> CacheEntry | None:
    """The cache plus the incomplete quarter-hour answers of this request, so an hourly answer does not replace them."""
    finer: Prices = {}
    for source, prices in reversed(candidates):  # the first source in the chain wins
        if source not in HOURLY_SOURCES:
            finer.update(prices)
    if not finer:
        return cached
    known, hourly = (cached.prices, cached.hourly) if cached else ({}, frozenset())
    return CacheEntry(zone, candidates[0][0], moment, moment, {**known, **finer}, hourly - finer.keys())


class MarketService:
    """Gets day-ahead prices for one bidding zone and keeps the cache."""

    def __init__(
        self,
        zone: str,
        data_dir: Path,
        *,
        entsoe_token: str = "",
        get: HttpGet = http_get,
        timeout: float = 30,
        retry_minutes: int = RETRY_MINUTES,
        clock: Callable[[], datetime] | None = None,
        history_days: int = 0,
    ) -> None:
        if not 0 <= history_days <= HISTORY_DAYS:
            raise invalid("history_days", history_days)
        self.zone = zone
        self.path = cache_path(data_dir, zone)
        self.token = entsoe_token.strip()
        self.get = get
        self.timeout = timeout
        self.retry = timedelta(minutes=retry_minutes)
        self.clock = clock or (lambda: datetime.now(UTC))
        self.history = timedelta(days=history_days)

    def load(self, tz: ZoneInfo, now: datetime | None = None) -> MarketData:
        """Prices covering today and, once published, tomorrow. See the module description.

        With ``history_days`` the expected window starts that many local days before today (mirror
        sources of a forecaster); those days are fetched like today, not only taken from the cache.
        """
        moment = now or self.clock()
        start, end = expected_window(moment, tz)
        first = (start.replace(tzinfo=None) - self.history).replace(tzinfo=tz)
        slots = window_slots(first, end)
        notes: list[TaredWarning] = []
        cached = self._read(notes)
        if cached and not _missing(cached.prices, slots):
            if cached.hourly.isdisjoint(slots) or checked_within(cached.checked_at, moment, HOURLY_RETRY):
                return self._result(cached, slots, tz, notes)
            return self._refine(cached, first, end, slots, moment, tz, notes)
        if cached and checked_within(cached.checked_at, moment, self.retry):
            return self._result(cached, slots, tz, notes)
        candidates = self._fetch_all(first, end, slots, notes)
        for source, prices in candidates:
            if not _missing(prices, slots):
                entry = self._save(source, prices, _with_finer(cached, candidates, moment, self.zone), moment, moment, start)
                return self._result(entry, slots, tz, notes)
        pool = [(source, prices, moment) for source, prices in candidates]
        if cached:
            pool.append((cached.source, cached.prices, cached.fetched_at))
        if not pool:
            raise TaredError(ErrorCode.MARKET_DATA_UNAVAILABLE, f"No market prices for zone '{self.zone}'.", zone=self.zone)
        best_source, best, fetched = max(pool, key=lambda item: len(slots) - len(_missing(item[1], slots)))
        fresh = {} if cached and best is cached.prices else best
        entry = self._save(best_source, fresh, _with_finer(cached, candidates, moment, self.zone), fetched, moment, start)
        return self._result(entry, slots, tz, notes)  # complete if the parts complete each other

    def _refine(
        self, cached: CacheEntry, first: datetime, end: datetime, slots: list[datetime], moment: datetime, tz: ZoneInfo, notes: list[TaredWarning]
    ) -> MarketData:
        """Replace hourly means by quarter-hour prices as far as a finer source has them by now."""
        candidates = self._fetch_all(first, end, slots, notes, finer_only=True)
        source, prices = max(candidates, key=lambda item: len(slots) - len(_missing(item[1], slots)), default=(cached.source, {}))
        fetched = moment if prices else cached.fetched_at
        today, _ = expected_window(moment, tz)
        entry = self._save(source, prices, _with_finer(cached, candidates, moment, self.zone), fetched, moment, today)
        return self._result(entry, slots, tz, notes)

    def _read(self, notes: list[TaredWarning]) -> CacheEntry | None:
        try:
            return read_cache(self.path)
        except ValueError as exc:
            log.warning("%s", exc)
            notes.append(TaredWarning(WarningCode.MARKET_CACHE_UNREADABLE, str(exc), {"path": str(self.path)}))
            return None

    def _save(self, source: str, prices: Prices, old: CacheEntry | None, fetched: datetime, checked: datetime, today: datetime) -> CacheEntry:
        """Write the prices plus the cached history of the last days; returns what was written."""
        floor = (today.replace(tzinfo=None) - timedelta(days=HISTORY_DAYS)).replace(tzinfo=today.tzinfo).astimezone(UTC)
        known, hourly = (old.prices, old.hourly) if old else ({}, frozenset())
        if source in HOURLY_SOURCES:
            fresh = {slot: cent for slot, cent in prices.items() if slot not in known or slot in hourly}
            hourly = hourly | fresh.keys()
        else:
            fresh = prices
            hourly = hourly - fresh.keys()
        merged = {slot: cent for slot, cent in {**known, **fresh}.items() if slot >= floor}
        entry = CacheEntry(self.zone, source, fetched, checked, merged, hourly & merged.keys())
        write_cache(self.path, entry)
        return entry

    def _result(self, entry: CacheEntry, slots: list[datetime], tz: ZoneInfo, notes: list[TaredWarning]) -> MarketData:
        """The answer from ``entry``; slots without a price or with only an hourly mean are named in ``notes``."""
        missing = _missing(entry.prices, slots)
        if missing:
            first_missing = missing[0].astimezone(tz).isoformat()
            notes.append(TaredWarning(
                WarningCode.MARKET_DATA_INCOMPLETE,
                f"Market data for '{self.zone}' ends before {first_missing}.",
                {"zone": self.zone, "missing_from": first_missing},
            ))  # fmt: skip
        hourly = sorted(entry.hourly.intersection(slots))
        if hourly:
            span = {"first": hourly[0].astimezone(tz).isoformat(), "last": hourly[-1].astimezone(tz).isoformat()}
            notes.append(TaredWarning(
                WarningCode.MARKET_DATA_HOURLY,
                f"Market data for '{self.zone}' has only hourly prices for {len(hourly)} slots from {span['first']} to {span['last']}.",
                {"zone": self.zone, **span, "slots": len(hourly)},
            ))  # fmt: skip
        return MarketData(self.zone, entry.prices, entry.source, entry.fetched_at, not missing, tuple(notes))

    def _fetch_all(
        self, start: datetime, end: datetime, slots: list[datetime], notes: list[TaredWarning], *, finer_only: bool = False
    ) -> list[tuple[str, Prices]]:
        """Ask the sources in order (``finer_only``: without the hourly ones) and stop at the first one that covers everything."""
        attempts: list[tuple[str, Callable[[], Prices]]] = []
        if self.token and self.zone in ENTSOE_EIC:
            attempts.append((SOURCE_ENTSOE, lambda: fetch_entsoe(self.zone, start, end, self.token, self.get, self.timeout)))
        attempts.append((SOURCE_ENERGY_CHARTS, lambda: fetch_energy_charts(self.zone, start, end, self.get, self.timeout)))
        if self.zone in AWATTAR_URLS:
            attempts.append((SOURCE_AWATTAR, lambda: fetch_awattar(self.zone, start, end, self.get, self.timeout)))
        results: list[tuple[str, Prices]] = []
        for source, fetch in attempts:
            if finer_only and source in HOURLY_SOURCES:
                continue
            try:
                prices = fetch()
            except SourceError as exc:
                reason = redact(str(exc))
                log.warning("Market source %s failed for %s: %s", source, self.zone, reason)
                notes.append(TaredWarning(WarningCode.MARKET_SOURCE_FAILED, f"{source}: {reason}", {"source": source, "reason": reason}))
                continue
            results.append((source, prices))
            if not _missing(prices, slots):
                break
        return results
