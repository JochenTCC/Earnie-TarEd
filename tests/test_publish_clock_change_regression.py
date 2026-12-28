"""In the repeated hour of the clock change the publisher sent the price of the first one."""

from datetime import timedelta

import pytest
from market_helpers import FakeWeb, energy_charts_json, utc
from test_publish import SPOT, setup


@pytest.mark.parametrize("resolution_min", [15, 60])
@pytest.mark.parametrize(
    ("midnight", "hours"), [("2026-10-24T22:00", 25), ("2026-03-28T23:00", 23)], ids=["autumn", "spring"]
)
def test_every_interval_of_a_clock_change_day_has_its_own_price(tmp_path, midnight, hours, resolution_min):
    start = utc(midnight)
    web = FakeWeb(energy_charts=energy_charts_json(start, hours + 24, price=lambda i: 100.0 + i))
    publisher, link = setup(tmp_path, [SPOT], web, resolution_min=resolution_min)
    count = hours * 60 // resolution_min
    for index in range(count - 1):
        publisher.run_cycle(start + timedelta(minutes=index * resolution_min + 5))
        attributes = link.attributes("user_spot")
        raw = attributes["raw_today"]
        assert len(raw) == len({row["start"] for row in raw}) == count
        assert float(link.state("user_spot")) == raw[index]["value"], raw[index]["start"]
        assert attributes["current_cent_kwh"] == pytest.approx(raw[index]["value"] * 100)
        assert attributes["next"] == raw[index + 1]["value"], raw[index]["start"]
    assert len({row["value"] for row in raw}) == hours
