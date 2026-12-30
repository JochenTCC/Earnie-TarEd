# Open Bugs

Completed items → [Backlog-Erledigt.md](Backlog-Erledigt.md) (sections `### Bugfix …` / `### Document Review …`)

Work of the running sprint → [Sprint.md](Sprint.md)

## Classification

Group open bugs by topic chapters (`## Bug <Topic>`). Each code bugfix gets a regression test proposal (skill `bugfix-regression-test`).

## Bugfix Verifications Pending

Fix is implemented and committed, acceptance (real tariff check, Home Assistant test, reporter confirmation) is outstanding. Do not archive before acceptance.

- [ ] **Published price wrong in the repeated hour of the clock change** *(found and fixed 2026-12-28, released in `v0.1.23`)* — on the last Sunday in October the publisher sent the price of the first hour from 02:00 to 03:00 again in the second one, and `next` was wrong as well.
  - **Acceptance:** on the last Sunday in October the published price changes correctly from 02:00 to 03:00 in both hours, and `next` names the price that follows.
- [ ] **`tared series --market-csv` fails on the day of the autumn clock change** *(found and fixed 2026-12-28, released in `v0.1.23`)* — the prices of the repeated hour replaced those of the first one, so the command reported a missing price or showed wrong prices from 02:00 to 03:00.
  - **Acceptance:** `tared series` with a market file for the last Sunday in October (times with UTC offset) lists 25 hours, each with its own price.
- [ ] **Price forecast one hour short across the spring clock change** *(found and fixed 2026-12-28, released in `v0.1.23`)* — a forecast of 24 hours that spanned the last Sunday in March reached only 23 hours; its prices were right.
  - **Acceptance:** on the Saturday before the last Sunday in March, in the morning before the prices for Sunday are out, the published forecast reaches as many hours as set in `hours`.
- [ ] **Code review of December 2026: price sources, publisher loop, exchange jobs** *(found and fixed 2026-12-25, released in `v0.1.20`)*
  - Hourly prices replaced known quarter-hour prices until the next noon; they now only fill gaps, with a notice.
  - A cut answer, or a broker that is away, ended the stand-alone publisher; prices then stayed on their last value.
  - One rejected use report held up the reports behind it.
  - A tariff whose versions differ in kind or settlement was priced with the rule of its newest version.
  - **Acceptance:** stop the MQTT broker for half an hour while the publisher runs: it goes on, and the sensors have the current price after the restart of the broker.
- [ ] **Swiss tariffs mix CHF and EUR** *(found 2026-12-19 while entering Swiss tariffs; fixed 2026-12-23, released in `v0.1.20`)* — market prices (EUR) were added to a CHF tariff one to one. They are now converted with the monthly mean rate of the Swiss customs office BAZG; a missing rate is an error, a month without a rate yet takes the last known one with a warning. A tariff with `land: CH` and no `currency` counts as CHF.
  - **Acceptance:** a real LKWfree invoice month matches. Earnie contains the fix since 2026-12-26 and shows francs since 2026-12-28.
- [ ] **Invoice check ignores the time windows of the grid fee** *(found 2026-12-25 in the Earnie code review; fixed 2026-12-26, released in `v0.1.21`)* — in areas with the reduced summer midday rate a correct invoice from April to September showed a deviation; months with a window have one more field now.
  - **Acceptance:** a real summer invoice from an area with the midday rate shows no deviation.
- [ ] **The embedded editor saves tariffs its host cannot load** *(found 2026-12-25 in the Earnie code review; fixed 2026-12-26, released in `v0.1.21`)* — Earnie rejects monthly rates of 0 and below, the editor saved them. It now shows the reason and writes nothing.
  - **Acceptance:** on Earnie's *Tarife* page a new monthly feed-in tariff with 0.0 has no save button and names the month. Earnie contains it since 2026-12-26.
- [ ] **A tariff ID with a space at its end gets past the import's collision check** *(found 2026-12-26 in a review; fixed 2026-12-29, released in `v0.1.23`; older than `v0.1.21`)* — importing such an ID next to the same one without the space wrote a second entry, and the whole file then failed to load with `ID_COLLISION`. Both now count as the same tariff.
  - **Acceptance:** import a saved tariff again as JSON with a space behind its ID: the import asks before it replaces, and the tariff is there once.
- [ ] **A package import whose grid area does not fit the house ends the publisher** *(found 2026-12-26 in a review; fixed 2026-12-29, released in `v0.1.23`; older than `v0.1.21`)* — the publisher stopped, or went on with the old prices when the area was missing from the package. Now the purchase tariffs go offline with the reason in the log, feed-in tariffs go on.
  - **Acceptance:** after an import with an area that does not fit, the sensors of the purchase tariffs show `offline`, the publisher goes on, and the log names the area.
- [ ] **Overview shows CHF tariffs under a EUR heading** *(found 2026-12-23 in a code review; fixed 2026-12-29, released in `v0.1.23`)* — the column "Grundgebühr EUR/Monat" listed francs, and the comparison chart drew Rappen and EUR cents on one axis. The overview now names the currency, and the comparison has one chart per currency.
  - **Acceptance:** with an Austrian and a Swiss tariff listed, the column *Währung* appears, the fee heading names no currency, and the comparison draws two charts.

## New Bugs (do not remove - even if empty)


## Minor improvements (do not remove - even if empty)
- [ ] Does it make sense to have "2. Zeitfenster" enabled for tariffs built on Börsenpreis? Check and remove

## Document Review Findings

Docs-only corrections (README, user docs, spec links). Skill `doc-review-findings`.
