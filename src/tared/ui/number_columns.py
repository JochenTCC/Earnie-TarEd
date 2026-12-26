"""Numeric Streamlit table columns in the browser's number format."""

from __future__ import annotations

import streamlit as st


def localized_number_column(label: str | None = None, *, decimals: int | None = None, **options):
    """Sortable ``NumberColumn`` in browser locale; ``decimals`` also sets ``step`` (not with ``step``)."""
    if decimals is not None:
        if "step" in options:
            raise ValueError("Pass either decimals or step, not both.")
        options["step"] = 10**-decimals
    return st.column_config.NumberColumn(label, format="localized", **options)
