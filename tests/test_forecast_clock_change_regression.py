"""A forecast across the spring clock change was one hour shorter than configured."""

from datetime import timedelta

import pytest
from market_helpers import FakeWeb, energy_charts_json, utc
from test_publish import SPOT, FakeForecaster, setup


@pytest.mark.parametrize("hours", [24, 48])
@pytest.mark.parametrize("midnight", ["2026-03-27T23:00", "2026-10-23T22:00"], ids=["spring", "autumn"])
def test_forecast_across_a_clock_change_has_the_configured_length(tmp_path, midnight, hours):
    start = utc(midnight)
    known_end = start + timedelta(hours=24)
    web = FakeWeb(energy_charts=energy_charts_json(start, 24))
    forecaster = FakeForecaster()
    publisher, link = setup(tmp_path, [SPOT], web, loader=lambda name, key: forecaster, forecast={"method": "plugin", "name": "demo", "hours": hours})
    publisher.run_cycle(start + timedelta(hours=9))
    assert forecaster.requests == [(known_end, known_end + timedelta(hours=hours))]
    assert len(link.attributes("user_spot")["forecast"]) == hours * 4
