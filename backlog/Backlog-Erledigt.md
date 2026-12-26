# Completed Items

Archive of completed work in short form. Open todos → [Backlog.md](Backlog.md) · Bugfixes → [Backlog-Bugfixes.md](Backlog-Bugfixes.md).

### DatedGrid P1 — validity versions of a grid area (2026-12-26)

- [x] **DatedGrid P1 — Validity versions of a grid area** `[feat]` *(epic **DatedGrid**; decided 2026-12-26, maintainer; needed by Earnie 2.9, before 2027-07-01)*: a catalog area may have several versions with `valid_from` / `valid_to`, so decided prices can be stored ahead of their date (format spec section 5a). Files without dates price as before.
  - **Left:** not released; needs a version and the pin in Earnie (P3). A catalog package may carry versions only when every receiver can read them.

### Editor: "Public holidays count" only for deviating tariffs (2026-12-25)

- [x] **"Feiertage zählen" in step 4 only for a tariff that differs from the default**: file format and prices are unchanged.

### Bugfix — editor hint on missing months (2026-12-25)

- [x] **Editor hint on missing months is stale**: the text described an outdated behaviour.

### Bugfix — ENTSO-E: AT's EXAA auction taken as day-ahead price (2026-12-10)

- [x] **ENTSO-E: AT's EXAA auction taken as day-ahead price**: Austrian prices from ENTSO-E could come from the wrong auction.

### Bugfix — new tariff kept the step of the previous one (2026-11-26)

- [x] **New tariff kept the step of the previous one**

### Bugfix — unknown timezone in house.json (2026-11-25)

- [x] **Unknown timezone in house.json silently replaced**

### Editor: tariff overview (0.1.c2, 2026-11-11)

- [x] **0.1.c2 — Editor: tariff overview tables** `[feat]`: one overview with import and export tariffs, selection, actions, and a comparison of up to five day curves.

### Number text per language shared with hosts (0.1.13, 0.1.14, 2026-11-06)

- [x] **Number text per language for hosts**, also in tables.

### Editor: persistence and logic tests (0.1.h, 2026-10-31)

- [x] **0.1.h — Editor: persistence and logic tests for the embedded editor**

### Tariff database and grid areas (0.1.d, 0.1.d2, 0.1.d2b, 2026-10-31)

- [x] **0.1.d — Catalog: one tariff database, client and signed catalog packages (technical part)**: validity versions of tariffs, package check and import, sharing client; not opened to the public.
- [x] **0.1.d2 — Grid areas: complete grid-fee model and operator path**
- [x] **0.1.d2b — Grid areas: check the other 13 AT areas against the 2026 price sheets**
- [x] **Earnie: share consent and exchange settings**
- [x] **Editor manual: where catalog tariffs come from**
- [x] **Share section: server rejection without a reason**

### Bugfix gross tariff: VAT on the net grid fee (2026-10-30)

- [x] **Gross tariff: net grid fee added without VAT**

### Capacity charge AT 2027: engine (0.1.q, 2026-10-29)

- [x] **0.1.q — Capacity charge engine**: monthly peak-based grid fee (spec section 5b).

### Editor for host pages (0.1.m – 0.1.p, 2026-10-28)

- [x] **0.1.p — Editor findings from the embedded editor on Earnie's *Tarife* page**
- [x] **0.1.o — Delete guard and change hook in the embed**
- [x] **0.1.n — Land field in the editor**
- [x] **0.1.m — Editor embed**

### Library and file format (0.1.f – 0.1.l, 2026-10-27)

- [x] **0.1.k, 0.1.l — Library: public live market prices**
- [x] **0.1.g — Tariff supply for the past and the future**
- [x] **0.1.i — Tariff-format version, user grid areas and migrations**
- [x] **0.1.f, 0.1.j — Library API**

### Engine, editor, MQTT publisher (0.1.a – 0.1.e, 2026-10-12)

- [x] **0.1.e — Publish P2: MQTT**
- [x] **0.1.c — Editor**: form, preview, import.
- [x] **0.1.b — Engine P2**: grid fee and price series.
- [x] **0.1.a — Engine P1**: rules, user tariffs, holidays.
- [x] **Language policy** and **multilingual skeleton**
