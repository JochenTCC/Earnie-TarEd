# Backlog — current sprint

This file holds the work of the running sprint: what changes for users and how to see that it is done. Designs, measurements and decisions on the method are kept in the internal docs under the same titles. Goals and themes are in the [roadmap](../ROADMAP.md).

Completed items → [Backlog-Erledigt.md](Backlog-Erledigt.md)

Open bugfixes → [Backlog-Bugfixes.md](Backlog-Bugfixes.md)

Spec: [`docs/spec/tariff-format.md`](../docs/spec/tariff-format.md)

## Sprint 2027/1 S1 (2027-01-04 to 2027-01-17)

- [ ] **Capacity charge AT 2027: verify against the SNE-T-V** — prices and introduction date per grid area, once the ordinance is final

- [ ] **Rename Edibert -> Earnie-TarEd** `[dev]` *(decided 2026-12-02)*: package `tared` (distribution `earnie-tared`), environment variables `TARED_*`, data folder `tared_data`, MQTT base topic and client id `tared`. Old names are never read silently.
  - **Left:** the signing key. Stand-alone publishers get new Home Assistant entities; old retained discovery topics under `edibert` must be cleared by hand.
