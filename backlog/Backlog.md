# Project Roadmap & Backlog

This file says what changes for users and how to see that it is done. Designs, measurements and decisions on the method are kept in the internal docs under the same titles.

Completed items → [Backlog-Erledigt.md](Backlog-Erledigt.md)

Open bugfixes → [Backlog-Bugfixes.md](Backlog-Bugfixes.md)

Spec: [`docs/spec/tariff-format.md`](../docs/spec/tariff-format.md)

## Research Items

- [ ] **Name and trademark clearance** *(deferred)*
- [ ] **Legal review of the draft texts** — contribution terms, privacy notice, data license of shared tariffs, consent for code contributions
  - **Note (2026-11-02, owner decision):** until the reviewed texts are published the tariff database is a **preview**: it offers templates, but sharing stays closed (no submissions accepted).
  - **Tracker:** get offers from 2–3 reviewers; commission the review before the Earnie-TarEd release / Earnie 2.9.
- [ ] **Verify test fixtures against real price sheets**
- [ ] **Legal texts per country** — separate versions for Germany, Austria and Switzerland, each in the national language
- [ ] **HACS publishing requirements** — check before any HACS release
- [ ] **Capacity charge AT 2027: verify against the SNE-T-V** — prices and introduction date per grid area, once the ordinance is final
- [ ] **14a-Atlas license** — may its data be used for a DE grid-fee catalog?
- [ ] **evcc custom tariff POC** *(added 2026-10-31)* — can evcc take the published total price live over MQTT? **Done:** a working evcc config, or the reason it does not work, in the user docs (`publishing.md`, EN and DE).
  - **Tracker:** run the evcc POC when there is time.
- [ ] **Shared library (weather)** — own repository and name for the weather access Earnie uses
- [ ] **License when Earnie contains the library** — decide before both ship as one product
- [ ] **Editor technology** — later a Home Assistant config flow or ingress page for stand-alone use

## Feature Backlog

- [ ] **Rename Edibert -> Earnie-TarEd** `[dev]` *(decided 2026-12-02)*: package `tared` (distribution `earnie-tared`), environment variables `TARED_*`, data folder `tared_data`, MQTT base topic and client id `tared`. Old names are never read silently.
  - **Left:** the signing key. Stand-alone publishers get new Home Assistant entities; old retained discovery topics under `edibert` must be cleared by hand.

### Version 1.0 — Engine, editor, contribution path

- **Note (2026-12-10, maintainer):** the first release after Earnie 2.8 is `1.0.0`, not `0.1.0`. The work chapters keep their letters `0.1.a` … `0.1.q` (done) and `0.1.e2` (open); the quality gate is `1.0.r`, future minors are `1.+1`. Package version changes only with the maintainer's approval.

- [ ] **0.1.d3 — Catalog: shared tariffs as templates only, no catalog package** `[feat]` *(decided 2026-12-10, maintainer; before `1.0.0`)*: checked tariffs are no longer distributed; the tariff database keeps only the tariffs users share, offered to others as copy templates.
  - [ ] **Client:** no catalog package any more; submit, status, use reports and templates stay.
  - [ ] **Data license of the templates:** non-commercial, decided with the legal review; shown on the templates page and in the README.
  - [ ] **Docs:** format spec § 11, user manuals, README, `catalog/README.md`.
  - **Done when:** client, server and docs follow the template-only model.

- [ ] **0.1.e2 — Publish: native Home Assistant integration** *(0.1.e done)*: a sensor with today's, tomorrow's and forecast prices, the same series as over MQTT; topics of tariffs removed from `publish.json` are cleaned up.
- [ ] **Editor: "used in" column from the host** `[feat]` *(2026-11-11)*: the tariff overview shows where an own tariff is used (in Earnie: the scenarios).
- [ ] **1.0.r — Quality / release hardening** *(skill `quality-gate`; after 0.1.a–0.1.e)*
  - [ ] **Cognitive complexity ≤ 15** `[dev]` *(added 2026-12-25)*
- [ ] **1.0.0 — Release** *(user decision; version bump only with approval)*

### Version 1.+1

- [ ] **Dynamic tariffs tied to a standard tariff (EKZ)** `[feat]` *(added 2026-12-19)*: tariffs whose daily mean equals a standard tariff cannot be described yet. **Done:** an EKZ tariff prices a day within rounding of the published prices.
- [ ] **Soft defaults in one place (design pattern from Earnie)** `[dev]` *(added 2026-10-31)*: editor and file format use the same default values.
- [ ] **Simple tariff comparison** `[feat]` *(after `0.1.d`; decided 2026-10-31)*: yearly cost of several tariffs on the user's own logged grid meter data (CSV), with energy, grid fee, fixed fees, feed-in revenue and net cost per tariff.
  - No standard load profile and no input of the annual consumption only.
  - Gaps, duplicate hours, counter resets and unclear units are errors that name the rows.
  - The meter file stays local; it is never part of a sharing payload or a use report.
- [ ] **Graphical comparison of multiple tariffs without consumption**: open are a time span over several days, import and export together, and different line styles.
- [ ] Tiers and free allowances (class B)
- [ ] **Capacity charge AT 2027 (class B, spec section 5b)** — monthly peak-based grid fee; the calculation is done in `0.1.q`. Open: input in the editor, line in the invoice check, sensor attributes, comparison with a logged consumption file.
- [ ] Output formats for evcc, EMHASS, Predbat; price source from a Home Assistant entity (I3b)
- [ ] Import adapters: open-energy-tariffs, SmartGridready dynamic tariff (CH)
- [ ] DE grid-fee catalog (depends on data source and license)
- [ ] Tariffs that change over time (new prices from a date): several validity versions of one user tariff and of one user grid area
