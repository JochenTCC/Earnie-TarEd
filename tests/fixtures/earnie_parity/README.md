# Earnie parity fixtures

Test input and expected prices for `tests/test_earnie_parity.py`.

| File | Content |
|---|---|
| `tariffs.json` | Excerpt of Earnie's catalog `share/config/tariffs.json` (`catalog_as_of` inside), plus the placeholder tariff `parity_prior_month` with placeholder prices. |
| `grid_fees.json` | Excerpt of Earnie's `share/config/grid_fees.json`: areas `AT-VBG`, `AT-WIEN` and their rule set. |
| `expected_prices.json` | Earnie's prices: 9 tariffs x 4 windows. |
| `monthly_fallback.json` | Earnie's prices, fallback (`prior_year` / `prior_month`) or error on the edge months of the monthly tables. |
| `make_fixture.py` | Regenerates the four files; usage in the script. |

**Unverified data.** The catalog excerpts are published supplier and grid-operator prices as Earnie's catalog holds them. They are not checked against the price sheets, need not be current and carry no personal data. Day-ahead prices are synthetic.
