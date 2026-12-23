"""EUR/CHF for market prices: monthly mean rates of the Swiss customs office (BAZG), with a cache.

Every market source delivers EUR, also for zone ``CH``; Swiss suppliers bill the market part with the monthly
mean rate valid at delivery. BAZG fixes the rate of a month before the month starts: the mean of the daily rates
from the 25th two months before to the 24th of the month before (checked 2026-12-23 for 2026-10 to 2027-01). So a
published rate is final. A coming month without a rate yet takes the last known one, reported as
``EXCHANGE_RATE_FALLBACK``. A past month never borrows a rate.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from tared._fields import invalid
from tared.errors import ErrorCode, TaredError, TaredWarning, WarningCode
from tared.market.sources import HttpGet, SourceError, http_get

log = logging.getLogger(__name__)

SOURCE_BAZG = "bazg"
BAZG_MONTH_URL = "https://www.backend-rates.bazg.admin.ch/api/xmlavgmonth"
CACHE_NAME = "exchange_rates_CHF.json"
RETRY_UNPUBLISHED = timedelta(hours=1)  # a month without a rate is asked again after this time

Month = tuple[int, int]
Table = dict[Month, tuple[float | None, datetime]]  # rate (None: not published) and when it was asked


@dataclass(frozen=True)
class ExchangeRates:
    rates: Mapping[Month, float]  # CHF per EUR by (year, month), local time
    notes: tuple[TaredWarning, ...] = ()


def month_text(month: Month) -> str:
    return f"{month[0]}-{month[1]:02d}"


def _next(month: Month) -> Month:
    return (month[0] + 1, 1) if month[1] == 12 else (month[0], month[1] + 1)


def _previous(month: Month) -> Month:
    return (month[0] - 1, 12) if month[1] == 1 else (month[0], month[1] - 1)


def parse_bazg_month(text: str, month: Month) -> float | None:
    """CHF per EUR from the monthly feed; ``None`` when BAZG has no rate for the month yet (an empty root element)."""
    try:
        root = ET.fromstring(text)
        if len(root) == 0 and root.tag.endswith("}monatsmittelkurs"):
            return None
        given = (root.findtext("{*}monat") or "").strip()
        if given != month_text(month):
            raise ValueError(f"answer is for '{given}', not {month_text(month)}")
        euro = next((node for node in root.findall("{*}devise") if node.get("code") == "eur"), None)
        if euro is None:
            return None
        unit, rate = (euro.findtext("{*}waehrung") or "").strip(), float(euro.findtext("{*}kurs") or "")
        if unit != "1 EUR" or rate <= 0:
            raise ValueError(f"unexpected EUR entry '{unit}' = {rate}")
    except (ET.ParseError, ValueError) as exc:
        raise SourceError(f"unexpected BAZG answer: {exc}") from exc
    return rate


def _read_entry(entry: Mapping[str, Any]) -> tuple[float | None, datetime]:
    rate, asked = entry["chf_per_eur"], datetime.fromisoformat(entry["fetched_at"])
    if asked.tzinfo is None:
        raise ValueError("'fetched_at' has no time zone")
    return (None if rate is None else float(rate)), asked


def _read(path: Path) -> Table:
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"months": {}}
        return {(int(key[:4]), int(key[5:7])): _read_entry(entry) for key, entry in data["months"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"cache '{path}' is unreadable: {exc}") from exc


def _write(path: Path, table: Table) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    months = {month_text(m): {"chf_per_eur": rate, "fetched_at": at.isoformat()} for m, (rate, at) in sorted(table.items())}
    handle, temp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump({"source": SOURCE_BAZG, "months": months}, stream)
        os.replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


class _Loader:
    def __init__(self, path: Path, tz: ZoneInfo, now: datetime, get: HttpGet, timeout: float) -> None:
        self.path, self.tz, self.now, self.get, self.timeout = path, tz, now, get, timeout
        self.notes: list[TaredWarning] = []
        self.asked: set[Month] = set()  # one request per month and call
        try:
            self.table = _read(path)
        except ValueError as exc:
            log.warning("%s", exc)
            self.notes.append(TaredWarning(WarningCode.MARKET_CACHE_UNREADABLE, str(exc), {"path": str(path)}))
            self.table = {}

    def _fresh(self, month: Month) -> bool:
        if month not in self.table:
            return False
        rate, asked = self.table[month]
        return rate is not None or timedelta(0) <= self.now - asked < RETRY_UNPUBLISHED

    def _save(self) -> None:
        try:
            _write(self.path, self.table)
        except OSError as exc:  # the rates are known; only the next call has to ask again
            log.warning("Exchange rate cache '%s' not written: %s", self.path, exc)

    def rate(self, month: Month) -> float | None:
        """The month's rate, ``None`` if BAZG has none yet or fails (failure noted)."""
        if not self._fresh(month) and month not in self.asked:
            self.asked.add(month)
            try:
                rate = parse_bazg_month(self.get(BAZG_MONTH_URL, {"j": str(month[0]), "m": str(month[1])}, self.timeout), month)
            except SourceError as exc:
                log.warning("Exchange rate %s failed: %s", month_text(month), exc)
                note = TaredWarning(WarningCode.MARKET_SOURCE_FAILED, f"{SOURCE_BAZG}: {exc}", {"source": SOURCE_BAZG, "reason": str(exc)})
                self.notes.append(note)
            else:
                self.table[month] = (rate, self.now)
                self._save()
        return self.table[month][0] if month in self.table else None

    def latest(self) -> tuple[Month, float] | None:
        """The running month's rate, else the previous month's (BAZG failed for the running one)."""
        local = self.now.astimezone(self.tz)
        running = (local.year, local.month)
        for month in (running, _previous(running)):
            rate = self.rate(month)
            if rate is not None:
                return month, rate
        return None


def load_exchange_rates(
    start: datetime, end: datetime, data_dir: Path, tz: ZoneInfo, *, get: HttpGet = http_get, timeout: float = 30, now: datetime | None = None
) -> ExchangeRates:
    """CHF per EUR for every local month of ``[start, end)``; see the module description."""
    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise invalid("end", end.isoformat())
    loader = _Loader(Path(data_dir) / CACHE_NAME, tz, now or datetime.now(UTC), get, timeout)
    local_now, first = loader.now.astimezone(tz), start.astimezone(tz)
    last = (end - timedelta(microseconds=1)).astimezone(tz)
    running, month = (local_now.year, local_now.month), (first.year, first.month)
    rates: dict[Month, float] = {}
    while month <= (last.year, last.month):
        rate = loader.rate(month) if month <= _next(running) else None  # published before the month starts
        if rate is None and month >= running and (known := loader.latest()) is not None:
            used, rate = known
            text = f"No exchange rate for {month_text(month)} yet; using {month_text(used)}."
            loader.notes.append(TaredWarning(WarningCode.EXCHANGE_RATE_FALLBACK, text, {"month": month_text(month), "used_month": month_text(used)}))
        if rate is None:
            raise TaredError(ErrorCode.EXCHANGE_RATE_UNAVAILABLE, f"No EUR/CHF rate for {month_text(month)}.", month=month_text(month))
        rates[month] = rate
        month = _next(month)
    return ExchangeRates(rates, tuple(loader.notes))
