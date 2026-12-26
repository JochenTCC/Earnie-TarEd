# Open Bugs

Completed items → [Backlog-Erledigt.md](Backlog-Erledigt.md) (sections `### Bugfix …` / `### Document Review …`)

Feature roadmap → [Backlog.md](Backlog.md)

## Classification

Group open bugs by topic chapters (`## Bug <Topic>`). Each code bugfix gets a regression test proposal (skill `bugfix-regression-test`).

## Bugfix Verifications Pending

Fix is implemented and committed, acceptance (real tariff check, Home Assistant test, reporter confirmation) is outstanding. Do not archive before acceptance.

- [ ] **Code review of December 2026: price sources, publisher loop, exchange jobs** *(found and fixed 2026-12-25, not released)*
  - Hourly prices replaced known quarter-hour prices until the next noon; they now only fill gaps, with a notice.
  - A cut answer, or a broker that is away, ended the stand-alone publisher; prices then stayed on their last value.
  - One rejected use report held up the reports behind it.
  - A tariff whose versions differ in kind or settlement was priced with the rule of its newest version.
  - **Acceptance:** stop the MQTT broker for half an hour while the publisher runs: it goes on, and the sensors have the current price after the restart of the broker.
- [ ] **Swiss tariffs mix CHF and EUR** *(found 2026-12-19 while entering Swiss tariffs; fixed 2026-12-23, not released)* — market prices (EUR) were added to a CHF tariff one to one. They are now converted with the monthly mean rate of the Swiss customs office BAZG; a missing rate is an error, a month without a rate yet takes the last known one with a warning. A tariff with `land: CH` and no `currency` counts as CHF.
  - **Acceptance:** a real LKWfree invoice month matches. Earnie needs a change with the new version.
- [ ] **Invoice check ignores the time windows of the grid fee** *(found 2026-12-25 in the Earnie code review; fixed 2026-12-26, not released)* — in areas with the reduced summer midday rate a correct invoice from April to September showed a deviation; months with a window have one more field now.
  - **Acceptance:** a real summer invoice from an area with the midday rate shows no deviation.
- [ ] **The embedded editor saves tariffs its host cannot load** *(found 2026-12-25 in the Earnie code review; fixed 2026-12-26, not released)* — Earnie rejects monthly rates of 0 and below, the editor saved them. It now shows the reason and writes nothing.
  - **Acceptance:** on Earnie's *Tarife* page a new monthly feed-in tariff with 0.0 has no save button and names the month. Needs a release and Earnie's pin raise.

## New Bugs (do not remove - even if empty)

- [ ] **Overview shows CHF tariffs under a EUR heading** *(found 2026-12-23 in a code review; not fixed)* — with an Austrian and a Swiss tariff selected, the column "Grundgebühr EUR/Monat" lists francs, and the comparison chart draws Rappen and EUR cents on one axis.

## Minor improvements (do not remove - even if empty)
- [ ] Does it make sense to have "2. Zeitfenster" enabled for tariffs built on Börsenpreis? Check and remove

## Document Review Findings

Docs-only corrections (README, user docs, spec links). Skill `doc-review-findings`.
