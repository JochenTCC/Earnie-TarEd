"""``tared series --market-csv`` lost the prices of the repeated hour of the clock change."""

import json
from datetime import timedelta

import pytest
from conftest import EXAMPLES
from market_helpers import utc

from tared.cli import main


@pytest.mark.parametrize(
    ("midnight", "day", "following", "slots"),
    [("2026-10-24T22:00", "2026-10-25", "2026-10-26", 100), ("2026-03-28T23:00", "2026-03-29", "2026-03-30", 92)],
    ids=["autumn", "spring"],
)
def test_market_csv_prices_every_slot_of_a_clock_change_day(capsys, tmp_path, midnight, day, following, slots):
    start = utc(midnight)
    market = tmp_path / "market.csv"
    rows = [f"{(start + timedelta(minutes=15 * index)).isoformat()},{index}" for index in range(slots)]
    market.write_text("timestamp,cent_kwh\n" + "\n".join(rows), encoding="utf-8")
    code = main([
        "series", "--tariff", str(EXAMPLES / "spot_evening_surcharge_cap.json"), "--from", f"{day}T00:00", "--to", f"{following}T00:00",
        "--tz", "Europe/Vienna", "--market-csv", str(market), "--resolution", "15", "--format", "json",
    ])  # fmt: skip
    captured = capsys.readouterr()
    assert code == 0, captured.err
    assert [point["market_cent"] for point in json.loads(captured.out)["points"]] == list(range(slots))
