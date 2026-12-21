# Open Bugs

Completed items → [Backlog-Erledigt.md](Backlog-Erledigt.md) (sections `### Bugfix …` / `### Document Review …`)

Feature roadmap → [Backlog.md](Backlog.md)

## Classification

Group open bugs by topic chapters (`## Bug <Topic>`). Each code bugfix gets a regression test proposal (skill `bugfix-regression-test`).

## Bugfix Verifications Pending

Fix is implemented and committed, acceptance (real tariff check, Home Assistant test, reporter confirmation) is outstanding. Do not archive before acceptance.

- [ ] **Editor hint on missing months is stale** *(found in Earnie P7 S1, 2026-10-27; fixed 2026-12-21, check in the browser open)* — `ui.monthly_hint` (en, de) said a missing month stops the calculation; since `0.1.g` the rate of the same month of the previous year, else of the previous month is used with the warning `MONTH_RATE_FALLBACK`. Both catalogs now say so, like the user manual. Test: `tests/test_i18n_catalogs.py::test_monthly_hint_describes_the_fallback`.
  - **Acceptance:** the monthly prices step of a new tariff shows the new text (de and en).

## New Bugs (do not remove - even if empty)

- [ ] **Swiss tariffs mix CHF and EUR** *(found 2026-12-19 while entering Swiss tariffs)* — every market source delivers EUR/MWh, also for zone `CH`, but a tariff with `currency: CHF` adds its settlement fee (Rp.) to the EUR cents and the sum is used as if it were one currency. Failure case: LKWfree (EPEX Spot CH + 1.40 Rp.) is off by the exchange rate on the spot part, and a fixed CHF tariff is compared with a spot tariff in EUR. Decide the source of the rate (LKW bills with the monthly mean rate of the Swiss customs office BAZG), convert or fail loud; regression test: a CHF spot tariff with a known rate.

## Minor improvements (do not remove - even if empty)
- [ ] The entry "Feiertage zählen" on 4. Erweitert can be removed - it's easier for user to include Feiertage in Zeitfenster for Sonntage
- [ ] Does it make sense to have "2. Zeitfenster" enabled for tariffs built on Börsenpreis? Check and remove

## Document Review Findings

Docs-only corrections (README, user docs, spec links). Skill `doc-review-findings`.
