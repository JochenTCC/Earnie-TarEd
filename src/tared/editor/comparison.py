"""Comparison of overview rows: parameters side by side and day curves (no UI)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from tared.context import PricingContext
from tared.editor.overview import (
    COMPARE_LIMIT,
    Basis,
    Column,
    OverviewRow,
    Unit,
    columns,
    row_values,
)
from tared.editor.preview import DAY_KEYS, day_curve, representative_dates
from tared.errors import ErrorCode, TaredError, TaredWarning
from tared.gridfee import GridFee
from tared.tariff import monthly_rate


class TooManyToCompare(ValueError):
    """More rows than ``COMPARE_LIMIT``: no comparison is drawn."""


def check_count(rows: Sequence[OverviewRow]) -> None:
    if not rows:
        raise ValueError("Nothing to compare.")
    if len(rows) > COMPARE_LIMIT:
        raise TooManyToCompare(f"{len(rows)} tariffs selected; the comparison takes at most {COMPARE_LIMIT}.")
    directions = {row.tariff.direction for row in rows}
    if len(directions) != 1:
        raise ValueError(f"A comparison holds one direction, got {sorted(directions)}.")


@dataclass(frozen=True)
class ParameterLine:
    """One parameter across the compared tariffs (values in the order of the rows)."""

    column: Column
    values: tuple[Any, ...]
    differs: bool


def _comparable(column: Column, row: OverviewRow, value: Any) -> Any:
    if isinstance(value, list):
        return tuple(value)
    if isinstance(value, float):
        value = round(value, 6)
    if value is not None and column.unit in (Unit.CENT, Unit.FEE_MONTH):
        return value, row.tariff.price_currency
    return value


def parameter_lines(rows: Sequence[OverviewRow], basis: Basis, today: date) -> list[ParameterLine]:
    """One line per overview column except the label; ``differs`` if the tariffs' values differ."""
    check_count(rows)
    cells = [row_values(row, basis, today).values for row in rows]
    lines = []
    for column in columns(rows[0].tariff.direction):
        if column.id == "label":
            continue
        values = tuple(cell[column.id] for cell in cells)
        distinct = {_comparable(column, row, value) for row, value in zip(rows, values, strict=True)}
        lines.append(ParameterLine(column, values, len(distinct) > 1))
    return lines


@dataclass(frozen=True)
class CurvePoint:
    row_key: str
    hour: float
    cent: float  # [ct/kWh], CHF: [Rappen/kWh]
    currency: str


@dataclass(frozen=True)
class CurveGap:
    """A tariff without a curve: ``reason`` is ``no_calendar``, ``no_holiday`` or ``error`` (with ``error``)."""

    row_key: str
    reason: str
    error: TaredError | None = None


@dataclass(frozen=True)
class Curves:
    day_key: str
    points: tuple[CurvePoint, ...]
    gaps: tuple[CurveGap, ...]
    notes: tuple[tuple[str, TaredWarning], ...] = ()  # (row key, warning)


def _net(cent: float, row: OverviewRow, basis: Basis) -> float:
    if basis == Basis.GROSS:
        return cent
    if basis == Basis.NET:
        return cent / (1.0 + row.tariff.vat_percent / 100.0)
    raise ValueError(f"Unknown price basis '{basis}'.")


def _holiday_gap(row: OverviewRow, ctx: PricingContext) -> str:
    try:
        ctx.calendar_for(row.tariff.extra_holiday_dates)
    except TaredError as err:
        if err.code != ErrorCode.HOLIDAY_REGION_MISSING:
            raise
        return "no_calendar"
    return "no_holiday"


def day_curves(
    rows: Sequence[OverviewRow],
    ctx: PricingContext,
    grid_fee: GridFee | None,
    year: int,
    month: int,
    day_key: str,
    basis: Basis,
) -> Curves:
    """Day curves of one ``day_key`` [ct/kWh on ``basis``] with gaps (tariffs without one) and notes."""
    check_count(rows)
    if day_key not in DAY_KEYS:
        raise ValueError(f"Unknown day type '{day_key}'.")
    points: list[CurvePoint] = []
    gaps: list[CurveGap] = []
    notes: list[tuple[str, TaredWarning]] = []
    for row in rows:
        try:
            day = representative_dates(ctx, row.tariff, year, month).get(day_key)
            if day is None:
                gaps.append(CurveGap(row.key, _holiday_gap(row, ctx)))
                continue
            curve = day_curve(row.tariff, ctx, day, grid_fee=grid_fee)
            if row.tariff.type == "monthly_table":
                notes.extend((row.key, note) for note in monthly_rate(row.tariff, ctx.to_local(datetime(year, month, 1)))[1])
        except TaredError as err:
            gaps.append(CurveGap(row.key, "error", err))
            continue
        for point in curve:
            hour = point.start.hour + point.start.minute / 60
            points.append(CurvePoint(row.key, hour, round(_net(point.cent, row, basis), 4), row.tariff.price_currency))
    return Curves(day_key, tuple(points), tuple(gaps), tuple(notes))
