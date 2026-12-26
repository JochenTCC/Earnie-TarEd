# Open Bugs

Completed items → [Backlog-Erledigt.md](Backlog-Erledigt.md) (sections `### Bugfix …` / `### Document Review …`)

Feature roadmap → [Backlog.md](Backlog.md)

## Classification

Group open bugs by topic chapters (`## Bug <Topic>`). Each code bugfix gets a regression test proposal (skill `bugfix-regression-test`).

## Bugfix Verifications Pending

Fix is implemented and committed, acceptance (real tariff check, Home Assistant test, reporter confirmation) is outstanding. Do not archive before acceptance.

- [ ] **Code review of December 2026: price sources, publisher loop, exchange jobs** *(found and fixed 2026-12-25, not released)* — tests: `tests/test_review_2026_12_regression.py`.
  - Hourly means of aWATTar replaced known quarter-hour prices of today and tomorrow until the next noon. They now fill gaps only and are replaced by a finer source, asked once an hour. While they are in use, `notes` has `MARKET_DATA_HOURLY` for a host's warning (2026-12-26, test `tests/test_hourly_note_regression.py`).
  - A cut price or exchange answer, or a broker that is away, ended the stand-alone publisher; prices then stayed on their last retained value.
  - One rejected use report held up the reports behind it and was sent again every quarter hour.
  - A tariff whose versions differ in kind or settlement (15/60 min, spot/fixed) was priced with the market rule of its newest version.
  - Smaller: repeated requests in the week after the end of summer time; a cache time in the future blocked the sources; a failed write left an empty `exchange_secret`; two partial answers that together were complete ended in an `IndexError`; the package preview did not count changed levy sets.
  - **Acceptance:** stop the MQTT broker for half an hour while the publisher runs: it goes on, and the sensors have the current price after the restart of the broker.
- [ ] **Swiss tariffs mix CHF and EUR** *(found 2026-12-19 while entering Swiss tariffs; fixed 2026-12-23, not released)* — market prices (always EUR) were added to a CHF tariff's Rappen one to one. They are now converted with the monthly mean rate of the Swiss customs office BAZG (`api.exchange_rates`, cache per data folder); a missing rate is an error, a month without a rate yet takes the last known one with a warning. A tariff with `land: CH` and no `currency` counts as CHF; the publisher names `CHF/kWh`. Tests: `tests/test_chf_market_regression.py`.
  - **Rate:** the LKWfree price sheet converts with the BAZG monthly mean rate valid at delivery, which is the rate published for the delivery month (read 2026-12-23).
  - **Acceptance:** a real LKWfree invoice month matches. Earnie must pass `exchange_rates` when it raises its pin; until then it prices CHF spot tariffs one to one, after it without the rates they fail with `EXCHANGE_RATE_MISSING`.

- [ ] **Invoice check ignores the time windows of the grid fee** *(found 2026-12-25 in the Earnie code review; fixed 2026-12-26, released in `v0.1.21`)* — in areas with the reduced summer midday rate a correct invoice from April to September showed a deviation, because the bands followed the tariff rules only. `editor/invoice.py::invoice_bands` now splits them by tariff rule and grid fee rule (`Band.rule_id`, `Band.grid_label`), one more field in months with a window. Tests: `tests/test_invoice_grid_window_regression.py`.
  - **Acceptance:** a real summer invoice from an area with the midday rate shows no deviation.
- [ ] **The embedded editor saves tariffs its host cannot load** *(found 2026-12-25 in the Earnie code review; fixed 2026-12-26, released in `v0.1.21`)* — Earnie rejects monthly rates of 0 and below, the editor saved them. New optional hook `UiConfig.save_guard`: the host's text is shown and nothing is written (save, prompt for unsaved changes, JSON import, copy of several tariffs). Stand-alone nothing changes. Tests: `tests/test_save_guard_regression.py`.
  - **Acceptance:** on Earnie's *Tarife* page a new monthly feed-in tariff with 0.0 has no save button and names the month. Needs Earnie's pin raise to `v0.1.21`.

## New Bugs (do not remove - even if empty)

- [ ] **A tariff ID with a space at its end gets past the import's collision check** *(found 2026-12-26 in the review of Earnie's pin raise, reproduced at library level; not fixed; older than `v0.1.21`)* — with `user_x` saved, importing `"id": "user_x "` reports no collision and writes a second entry; the parser strips the ID, so the whole file then fails with `ID_COLLISION`. `editor/userstore.py` (`_item`, `save_user_tariff`) compares the raw IDs. **Fix:** strip the ID on import and save, with a regression test.
- [ ] **A package import whose grid area does not fit the house ends the publisher** *(found 2026-12-26 in the review of DatedGrid P1, by reading, not reproduced; older than `v0.1.21`; not fixed)* — after an import `Publisher._exchange` loads tariffs and grid area again without catching errors. An imported area without a value for the house's metering (`GRID_METERING_NOT_MODELED`), or without the chosen area, ends `run_forever` instead of taking the tariffs offline.
- [ ] **Overview shows CHF tariffs under a EUR heading** *(found 2026-12-23 in a code review; not fixed)* — with an Austrian and a Swiss tariff selected, the column "Grundgebühr EUR/Monat" (`ui.ov.col.monthly_fee`) lists francs, and the comparison chart draws Rappen and EUR cents on one ct/kWh axis (`editor/comparison.py`, `day_curves`).


## Minor improvements (do not remove - even if empty)
- [ ] Does it make sense to have "2. Zeitfenster" enabled for tariffs built on Börsenpreis? Check and remove

## Document Review Findings

Docs-only corrections (README, user docs, spec links). Skill `doc-review-findings`.
