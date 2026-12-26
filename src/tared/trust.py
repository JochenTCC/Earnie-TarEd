"""Check state and trust level of a tariff-database version."""

from __future__ import annotations

from datetime import date, timedelta

UNCHECKED = "unchecked"
CHECKED = "checked"
RELEASED_BY_SUPPLIER = "released_by_supplier"
REJECTED = "rejected"
CHECK_STATES = (UNCHECKED, CHECKED, RELEASED_BY_SUPPLIER, REJECTED)
CATALOG_CHECK_STATES = (CHECKED, RELEASED_BY_SUPPLIER)  # the states in a signed catalog package

# Trust levels, strongest first
TRUST_RELEASED = "released_by_supplier"
TRUST_CHECKED = "checked"
TRUST_RELIABLE = "reliable"
TRUST_UNCHECKED = "unchecked"
TRUST_LEVELS = (TRUST_RELEASED, TRUST_CHECKED, TRUST_RELIABLE, TRUST_UNCHECKED)

CHECK_INTERVAL = timedelta(days=91)
OVERDUE_GRACE = timedelta(days=30)


def trust_level(check_state: str | None, reliable: bool) -> str:
    """Trust level: released by supplier, checked, reliable or unchecked; ``None`` state counts as unchecked."""
    if check_state == RELEASED_BY_SUPPLIER:
        return TRUST_RELEASED
    if check_state == CHECKED:
        return TRUST_CHECKED
    return TRUST_RELIABLE if reliable else TRUST_UNCHECKED


def check_overdue(check_state: str | None, checked_at: date | None, today: date, *, grid_fee: bool = False) -> bool:
    """True when a checked or released version needs a new check; other states and no date: False."""
    if check_state not in CATALOG_CHECK_STATES or checked_at is None:
        return False
    if today - checked_at > CHECK_INTERVAL + OVERDUE_GRACE:
        return True
    return grid_fee and checked_at.year < today.year
