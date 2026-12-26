"""Invoice check: recompute one month from the kWh per price band and compare with the real invoice."""

from __future__ import annotations

import calendar
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from tared._fields import invalid
from tared.context import PricingContext
from tared.gridfee import GridFee
from tared.rules import Rule, day_info, matching_rule
from tared.tariff import EXPORT, Tariff, evaluate

# Rule IDs are stripped, so an ID with a space at its start or end never equals the ID of a rule ("base" is one).
BASE_BAND = " base"
TOLERANCE_PERCENT = 2.0  # deviation up to this is "ok"; rounding on invoices explains small gaps


@dataclass(frozen=True)
class Band:
    """A price band of a month: one pair of tariff rule (or base price) and grid fee rule (or base work price)."""

    id: str
    label: str
    cent: float  # final price in cent/kWh, incl. grid fee and VAT as configured
    rule_id: str | None = None  # the tariff rule, None = base price
    grid_label: str | None = None  # the time window of the grid fee, None = outside every window


@dataclass(frozen=True)
class InvoiceCheck:
    expected_eur: float
    invoice_eur: float
    energy_eur: float
    fees_eur: float
    deviation_percent: float
    ok: bool
    grid_fixed_eur: float = 0.0  # the grid area's fixed amounts for the month, with the tariff's VAT


def _window_starts(rules: Iterable[Rule]) -> list[int]:
    """Quarter hours of a day at which a window can start or end; the matching rule never changes in between."""
    minutes = {0, *(minute for rule in rules for minute in (rule.from_min, rule.to_min))}
    return sorted({index for minute in minutes if (index := -(-minute // 15)) < 96})


def _slots_of_month(month: date, indexes: Iterable[int]):
    for number in range(1, calendar.monthrange(month.year, month.month)[1] + 1):
        for index in indexes:
            yield datetime(month.year, month.month, number, index // 4, index % 4 * 15)


def grid_band_id(band_id: str, grid_rule: str) -> str:
    """ID of the part of a band that lies inside a window of the grid fee."""
    return f"{band_id}@grid:{grid_rule} "


def _band(rule: Rule | None, grid_rule: str | None, grid_labels: Mapping[str, str], cent: float) -> Band:
    band_id = rule.id if rule else BASE_BAND
    label = rule.label if rule else "base"
    if grid_rule is None:
        return Band(band_id, label, cent, rule.id if rule else None)
    return Band(grid_band_id(band_id, grid_rule), label, cent, rule.id if rule else None, grid_labels[grid_rule])


def invoice_bands(
    tariff: Tariff,
    ctx: PricingContext,
    month: date,
    *,
    market_cent: float | None = None,
    grid_fee: GridFee | None = None,
) -> list[Band]:
    """Bands that occur in the month, each priced at the first slot with its pair of tariff rule and grid fee rule.

    A grid fee window splits the band of the tariff, because the final price differs inside and outside of it.

    ``market_cent`` is the month's average market price and is needed for spot tariffs, in the
    tariff's currency.
    """
    if grid_fee is not None:  # versions change at the start of a month only; an export tariff has no grid fee
        grid_fee = None if tariff.direction == EXPORT else grid_fee.at(month)
    grid_labels = {} if grid_fee is None else {rule.id: rule.label for rule in grid_fee.rules}
    most = (len(tariff.rules) + 1) * (len(grid_labels) + 1)
    found: dict[tuple[str | None, str | None], Band] = {}
    starts = _window_starts((*tariff.rules, *(grid_fee.rules if grid_fee is not None and grid_labels else ())))
    for slot in _slots_of_month(month, starts):
        local = ctx.to_local(slot)
        info = day_info(tariff.rules, tariff.holiday_mode, tariff.extra_holiday_dates, local, ctx)
        rule = matching_rule(
            tariff.rules, local, info, holiday_mode=tariff.holiday_mode, epex_cent=market_cent, tariff_id=tariff.id
        )
        grid_rule = grid_fee.slot(local, ctx).rule_id if grid_fee is not None and grid_labels else None
        key = (rule.id if rule else None, grid_rule)
        if key not in found:
            cent = evaluate(tariff, slot, ctx, market_cent, grid_fee, market_currency=tariff.price_currency).cent
            found[key] = _band(rule, grid_rule, grid_labels, cent)
        if len(found) == most:
            break
    return list(found.values())


def monthly_fees_eur(tariff: Tariff) -> float:
    """Fixed monthly fees as they appear on the invoice (gross, like the work price)."""
    total = sum(tariff.fees.values())
    return total if tariff.prices_include_vat else total * (1.0 + tariff.vat_percent / 100.0)


def grid_fixed_month_eur(tariff: Tariff, grid_fee: GridFee | None, month: date) -> float:
    """One twelfth of the grid area's fixed yearly amounts (net) in ``month`` with the tariff's VAT, as on the invoice."""
    if grid_fee is None or tariff.direction == EXPORT:
        return 0.0
    return grid_fee.at(month).fixed_eur_year / 12.0 * (1.0 + tariff.vat_percent / 100.0)


def invoice_check(
    tariff: Tariff,
    ctx: PricingContext,
    month: date,
    kwh_by_band: Mapping[str, float],
    invoice_eur: float,
    *,
    market_cent: float | None = None,
    grid_fee: GridFee | None = None,
) -> InvoiceCheck:
    """Compare the invoice total with kWh per band times band price plus the monthly fees and the grid area's
    fixed amounts (one twelfth of the yearly amount)."""
    if tariff.direction == EXPORT or invoice_eur <= 0:
        raise invalid("invoice_eur", invoice_eur)
    bands = {band.id: band for band in invoice_bands(tariff, ctx, month, market_cent=market_cent, grid_fee=grid_fee)}
    for band_id in kwh_by_band:
        if band_id not in bands:
            raise invalid(f"kwh_by_band.{band_id}", band_id)
    energy = sum(kwh * bands[band_id].cent / 100.0 for band_id, kwh in kwh_by_band.items())
    fees = monthly_fees_eur(tariff)
    grid_fixed = grid_fixed_month_eur(tariff, grid_fee, month)
    expected = energy + fees + grid_fixed
    deviation = (expected - invoice_eur) / invoice_eur * 100.0
    return InvoiceCheck(
        round(expected, 2), round(invoice_eur, 2), round(energy, 2), round(fees, 2), round(deviation, 2),
        abs(deviation) <= TOLERANCE_PERCENT, round(grid_fixed, 2),
    )  # fmt: skip


__all__ = ["BASE_BAND", "Band", "InvoiceCheck", "grid_band_id", "grid_fixed_month_eur", "invoice_bands", "invoice_check", "monthly_fees_eur", "timedelta"]
