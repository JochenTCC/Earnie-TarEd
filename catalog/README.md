# Tariff catalog

This directory is **reserved** for the tariff catalog. No catalog is stored here.

Planned structure:

- **One tariff database**, free, without a key. Every version carries a check state; the trust level shown to users is: released by supplier > checked > reliable > unchecked.
- The **catalog** holds the checked and supplier-released versions as a **signed catalog package**, importable by hand or loaded from the server (see the [CLI manual](../docs/user/en/cli.md)). All other admitted versions are **templates**, only ever copied into the user's own tariffs. Contributions earn no access; there is no GitHub-issue route.
- Each catalog tariff carries: country, grid area, supplier, product, rules and prices, `source` (URL or document name), `last_verified` and its check. Grid areas are in the same database.
- The terms are published after legal review, per country in the national language.
- **Decided (2026-10-28):** the public Earnie catalog (`share/config/tariffs.json`, `share/config/grid_fees.json`) is a frozen seed. It gets corrections and its monthly reference curves, but no new entries; new tariffs and grid areas reach users only through this channel.

Open before anything is published here:

- Legal review of the terms of use, of data protection for sharing, and of the data license.
