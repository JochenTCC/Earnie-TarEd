"""Publishing cycle: market data -> tariff price series -> retained MQTT topics."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from pathlib import Path
from zoneinfo import ZoneInfo

from tared.capacity import charge_for_month
from tared.editor.house import HouseSettings, load_house, load_house_grids
from tared.errors import ErrorCode, TaredError, TaredWarning, WarningCode
from tared.exchange import ExchangeClient, exchange_config_from_env
from tared.gridfee import GridFeeCatalog
from tared.legacy import check_environment
from tared.market.exchange_rate import load_exchange_rates
from tared.market.forecast import Forecaster
from tared.market.service import MarketData, MarketService, window_slots
from tared.market.sources import HttpGet, http_get, zone_for_land
from tared.publish import payloads
from tared.publish.config import (
    CONFIG_NAME,
    ExchangeSettings,
    MqttSettings,
    PublishConfig,
    TariffRef,
    load_publish_config,
)
from tared.publish.exchange_command import used_ref_map
from tared.publish.exchange_jobs import CatalogExchange
from tared.publish.forecasters import (
    FORECAST_KEY_ENV,
    build_forecaster,
    load_forecaster,
)
from tared.publish.mqtt import MqttLink, connect
from tared.series import (
    PricePoint,
    distinct_notes,
    grid_fixed_block,
    tariff_price_series,
)
from tared.store import TariffSet, load_tariffs
from tared.tariff import CHF, IMPORT, Tariff, version_at

log = logging.getLogger(__name__)

_QUARTER = timedelta(minutes=15)
_WAKE_DELAY_S = 2
_SLOTS_PER_HOUR = 4
ENTSOE_TOKEN_ENV = "ENTSOE_API_TOKEN"


@dataclass
class CycleReport:
    published: list[str] = field(default_factory=list)
    offline: list[tuple[str, TaredError]] = field(default_factory=list)
    notes: list[TaredWarning] = field(default_factory=list)


def _midnight(day, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, day_time(0), tzinfo=tz)


class Publisher:
    def __init__(
        self,
        config: PublishConfig,
        tariffs: TariffSet,
        house: HouseSettings,
        link: MqttLink,
        market: MarketService,
        forecaster: Forecaster | None = None,
        exchange: CatalogExchange | None = None,
        reload: Callable[[], TariffSet] | None = None,
        *,
        grids: Callable[[], GridFeeCatalog],
    ) -> None:
        self.config = config
        self.house = house
        self._grids = grids  # catalog and user grid areas; reloaded with the tariffs after a package import
        self.link = link
        self.market = market
        self.forecaster = forecaster
        self.exchange = exchange
        self.reload = reload
        self.tz = ZoneInfo(house.timezone)
        self.ctx = house.context()
        self.rate_notes: list[TaredWarning] = []
        self._take(tariffs)

    def _take(self, tariffs: TariffSet) -> None:
        self.grid_fee = self.house.grid_fee(self._grids())  # the house's area, resolved once per load
        self.items: list[tuple[TariffRef, Tariff]] = [(ref, tariffs.get(ref.direction, ref.id)) for ref in self.config.tariffs]

    # -- topics ---------------------------------------------------------------------------------

    def announce(self) -> None:
        """Home Assistant discovery for every configured tariff, and the bridge status."""
        base, prefix = self.config.mqtt.base_topic, self.config.mqtt.discovery_prefix
        for ref, tariff in self.items:
            body = payloads.discovery_payload(base=base, direction=ref.direction, tariff_id=ref.id, label=tariff.label, currency=tariff.price_currency)
            self.link.publish(payloads.discovery_topic(prefix, ref.direction, ref.id), payloads.encode(body))
        self.link.publish(payloads.bridge_status_topic(base), payloads.ONLINE)

    def _put(self, ref: TariffRef, leaf: str, payload: str) -> None:
        self.link.publish(payloads.topic(self.config.mqtt.base_topic, ref.direction, ref.id, leaf), payload)

    # -- one cycle ------------------------------------------------------------------------------

    def run_cycle(self, now: datetime) -> CycleReport:
        """Publish the current state of every tariff. A tariff without data goes ``offline``, never to a guess."""
        report = CycleReport()
        self._exchange(now, report)
        local = now.astimezone(self.tz)
        data = self._market_data(local, report)
        self.rate_notes = []
        for ref, tariff in self.items:
            try:
                self._publish_tariff(ref, tariff, local, data, report)
            except TaredError as err:
                log.warning("Tariff %s is offline: %s", ref.id, err)
                report.offline.append((ref.id, err))
                self._put(ref, "availability", payloads.OFFLINE)
        report.notes.extend(distinct_notes(self.rate_notes))
        return report

    def _exchange(self, now: datetime, report: CycleReport) -> None:
        """The catalog exchange jobs that are due; after a package import the tariffs are loaded again."""
        if self.exchange is None:
            return
        tick = self.exchange.tick(now, now.astimezone(self.tz).date())
        report.notes.extend(tick.notes)
        if tick.imported and self.reload is not None:
            self._take(self.reload())

    def _market_data(self, local: datetime, report: CycleReport) -> MarketData | None:
        if not any(tariff.any_version_uses_market_price for _, tariff in self.items):
            return None
        try:
            data = self.market.load(self.tz, local)
        except TaredError as err:
            log.warning("No market data: %s", err)
            report.offline.append(("market", err))
            return None
        report.notes.extend(data.notes)
        return data

    def _publish_tariff(self, ref: TariffRef, tariff: Tariff, local: datetime, data: MarketData | None, report: CycleReport) -> None:
        points, tomorrow_valid = self._points(tariff, local, data)
        forecast = self._forecast(tariff, local, data, points, report)
        body = payloads.attributes(
            tariff_id=ref.id, label=tariff.label, direction=ref.direction, resolution_min=self.config.resolution_min,
            points=points, forecast=forecast, now=local, tomorrow_valid=tomorrow_valid, market=data,
            currency=tariff.price_currency,
            forecast_method=self._forecast_label() if forecast else None,
            catalog=self.exchange.status_block(ref, local.date()) if self.exchange else None,
            grid_fixed=grid_fixed_block(self.grid_fee, local.date()) if self.grid_fee is not None and tariff.direction == IMPORT else None,
        )  # fmt: skip
        self._put(ref, "state", payloads.state_payload(payloads.current_point(points, local)))
        self._put(ref, "attributes", payloads.encode(body))
        self._put(ref, "availability", payloads.ONLINE)
        report.published.append(ref.id)
        log.info("Published %s: %s ct/kWh", ref.id, body["current_cent_kwh"])

    def _rates(self, tariff: Tariff, now: datetime, start: datetime, end: datetime) -> Mapping[tuple[int, int], float] | None:
        """EUR/CHF per month for a CHF tariff on market prices; its notes go into the cycle's report."""
        if tariff.price_currency != CHF or not tariff.any_version_uses_market_price:
            return None
        loaded = load_exchange_rates(start, end, self.market.path.parent, self.tz, get=self.market.get, timeout=self.market.timeout, now=now)
        self.rate_notes.extend(loaded.notes)
        return loaded.rates

    def _forecast_label(self) -> str | None:
        settings = self.config.forecast
        return (settings.name or settings.method) if settings else None

    def _slots_known(self, data: MarketData, start: datetime, end: datetime) -> bool:
        return all(slot in data.prices for slot in window_slots(start, end))

    def _valid_on(self, tariff: Tariff, day: date) -> bool:
        """Whether tariff, grid area and capacity charge have a version for ``day``. On the last valid day today is
        still published, with ``tomorrow_valid`` false; the next day the tariff goes offline."""
        try:
            version_at(tariff, day)
            if self.grid_fee is not None and tariff.direction == IMPORT:
                self.grid_fee.at(day)
                charge_for_month(self.grid_fee.capacity, day, self.grid_fee.area_id)
        except TaredError as err:
            log.warning("Tariff %s has no prices for %s: %s", tariff.id, day, err)
            return False
        return True

    def _points(self, tariff: Tariff, local: datetime, data: MarketData | None) -> tuple[tuple[PricePoint, ...], bool]:
        day0 = _midnight(local.date(), self.tz)
        day1 = _midnight(local.date() + timedelta(days=1), self.tz)
        day2 = _midnight(local.date() + timedelta(days=2), self.tz)
        end, tomorrow_valid = day2, True
        if tariff.uses_market_price_on(day0.date()) and (data is None or not self._slots_known(data, day0, day1)):
            raise TaredError(ErrorCode.MARKET_DATA_UNAVAILABLE, "Today's market prices are missing.", zone=data.zone if data else "")
        if tariff.uses_market_price_on(day1.date()):
            tomorrow_valid = data is not None and self._slots_known(data, day1, day2)
            end = day2 if tomorrow_valid else day1
        if not self._valid_on(tariff, day1.date()):
            end, tomorrow_valid = day1, False
        series = tariff_price_series(
            tariff, self.ctx, day0, end,
            resolution_min=self.config.resolution_min,
            market=data.prices if data else None,
            exchange_rates=self._rates(tariff, local, day0, end),
            grid_fee=self.grid_fee if tariff.direction == IMPORT else None,
            capabilities=set(self.house.capabilities),
        )  # fmt: skip
        return series.points, tomorrow_valid

    def _forecast(self, tariff: Tariff, now: datetime, data: MarketData | None, points: tuple[PricePoint, ...], report: CycleReport) -> tuple[PricePoint, ...]:
        settings = self.config.forecast
        if self.forecaster is None or settings is None or data is None or not tariff.any_version_uses_market_price or not points:
            return ()
        start = points[-1].end
        label = settings.name or settings.method
        try:
            extra = self.forecaster.forecast(data.prices, start.astimezone(UTC), (start + timedelta(hours=settings.hours)).astimezone(UTC))
            end = _covered_end(extra, start.astimezone(UTC), start.astimezone(UTC) + timedelta(hours=settings.hours))
            if end <= start.astimezone(UTC):
                return ()
            series = tariff_price_series(
                tariff, self.ctx, start, end,
                resolution_min=self.config.resolution_min,
                market={**data.prices, **extra},
                exchange_rates=self._rates(tariff, now, start, end),
                forecast_from=start,
                forecast_method=label,
                grid_fee=self.grid_fee if tariff.direction == IMPORT else None,
                capabilities=set(self.house.capabilities),
            )  # fmt: skip
        except Exception as exc:  # noqa: BLE001 - a plug-in must never take the exact prices down with it
            log.warning("Forecaster '%s' failed: %s", label, exc)
            report.notes.append(TaredWarning(WarningCode.FORECAST_FAILED, f"{label}: {exc}", {"name": label, "reason": str(exc)}))
            return ()
        return series.points

    # -- loop -----------------------------------------------------------------------------------

    def run_forever(self, clock: Callable[[], datetime] | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
        """Publish at start and at every quarter-hour. Ctrl+C says ``offline`` and returns."""
        now_fn = clock or (lambda: datetime.now(UTC))
        self.announce()
        try:
            while True:
                self.run_cycle(now_fn())
                sleep(seconds_to_next_quarter(now_fn()))
        except KeyboardInterrupt:
            log.info("Stopping.")
        finally:
            self.link.close()


def _covered_end(prices: Mapping[datetime, float], start: datetime, end: datetime) -> datetime:
    """End of the gap-free part of ``[start, end)``, cut to whole hours so every tariff can use it."""
    count, slot = 0, start
    while slot < end and slot in prices:
        count += 1
        slot += _QUARTER
    return start + _QUARTER * (count - count % _SLOTS_PER_HOUR)


def seconds_to_next_quarter(now: datetime) -> float:
    """Seconds until the next quarter-hour boundary (plus a small delay)."""
    base = now.astimezone(UTC).replace(second=0, microsecond=0, minute=now.astimezone(UTC).minute // 15 * 15)
    return max(1.0, (base + _QUARTER - now).total_seconds() + _WAKE_DELAY_S)


def build_publisher(
    data_dir: Path,
    *,
    catalog: Path | None = None,
    config_path: Path | None = None,
    link_factory: Callable[[MqttSettings], MqttLink] = connect,
    get: HttpGet = http_get,
    env: Mapping[str, str] | None = None,
    forecaster_loader: Callable[[str, str], Forecaster] = load_forecaster,
    exchange_factory: Callable[[ExchangeSettings], CatalogExchange | None] | None = None,
) -> Publisher:
    """Wire a publisher from the files in ``data_dir``. The ENTSO-E token is read from ``ENTSOE_API_TOKEN``, the forecast key from ``TARED_FORECAST_KEY``,
    the exchange settings from ``TARED_EXCHANGE_URL`` / ``TARED_EXCHANGE_OFF``."""
    environment = os.environ if env is None else env
    check_environment(environment)
    config = load_publish_config(config_path or data_dir / CONFIG_NAME)
    house = load_house(data_dir / "house.json")
    user_file = data_dir / "user_tariffs.json"
    tariffs = load_tariffs(catalog, user_file)
    market = MarketService(zone_for_land(house.land), data_dir, entsoe_token=environment.get(ENTSOE_TOKEN_ENV, ""), get=get)
    settings = config.forecast
    key = environment.get(FORECAST_KEY_ENV, "")
    forecaster = build_forecaster(settings.method, settings.name, key, ZoneInfo(house.timezone), forecaster_loader) if settings else None
    exchange = None
    if config.exchange is not None and config.exchange.any:
        make = exchange_factory or (lambda settings: _exchange_from_env(settings, data_dir, catalog, config, environment))
        exchange = make(config.exchange)
    house.grid_fee(load_house_grids(catalog, data_dir))  # an unknown or unmigrated grid area stops before MQTT connects
    return Publisher(config, tariffs, house, link_factory(config.mqtt), market, forecaster, exchange,
                     reload=lambda: load_tariffs(catalog, user_file), grids=lambda: load_house_grids(catalog, data_dir))  # fmt: skip


def _exchange_from_env(settings: ExchangeSettings, data_dir: Path, catalog: Path | None, config: PublishConfig,
                       env: Mapping[str, str]) -> CatalogExchange | None:  # fmt: skip
    """The exchange of the stand-alone publisher, or ``None`` (logged) when ``TARED_EXCHANGE_OFF=1`` switches it off."""
    exchange_config = exchange_config_from_env(env)
    if exchange_config is None:
        log.warning("Catalog exchange is configured in publish.json but switched off by TARED_EXCHANGE_OFF=1.")
        return None
    log.info("Catalog exchange with %s: report use %s, status %s, packages %s.", exchange_config.base_url,
             settings.report_use, settings.status, settings.packages)  # fmt: skip
    return CatalogExchange(ExchangeClient(exchange_config, env=env), settings, data_dir, catalog, config.tariffs,
                           lambda: used_ref_map(data_dir, catalog, config.tariffs))  # fmt: skip
