---
description: Backlog lifecycle — features, bugfixes (incl. Verifications Pending), Document Review Findings, and Erledigt archive format
paths:
  - "backlog/**"
---

# Backlog management and bugfix lifecycle

Ported from the Earnie repo and reduced to what Earnie-TarEd needs. Backlog files are **English**.

## 1. File structure and responsibilities

* **`backlog/Sprint.md`:** Work of the **running sprint** only (two weeks; heading `## Sprint <year>/<increment> S<n> (<from> to <to>)`).
* **Future backlog (private, outside this repo):** everything open that is not in the running sprint, plus research items: `../Earnie-Projekt/Entwicklungsplan/Backlog-Zukunft-TarEd.md`, sorted by increment, same format and IDs. Model since 2026-12-30.
* **`ROADMAP.md`** (repo root): goals of the running increment and the themes after it; no exact dates, no IDs, no business details.
* **Sprint planning** (one commit per repo): the items of the sprint move from the private file into `backlog/Sprint.md` (short) and the internal `Sprint.md` (full text, §8), IDs unchanged, without references to private content. Unfinished items stay in `Sprint.md` for the next sprint; new items outside the sprint go to the private file. Tracker rows switch the repo part of `backlog` (skill `tracker-sync`).
* **`backlog/Backlog-Bugfixes.md`:** Open bugs, deviations, regressions. Contains the dedicated chapters `## Bugfix Verifications Pending` and `## Document Review Findings`.
* **`backlog/Backlog-Erledigt.md`:** Archive of completed features, bugfixes, and document-review findings, in short form (§8).

## 2. Archiving and maintenance rules

* **No strikethrough:** Completed items are not formatted with `~~…~~`. They are deleted from the open files and moved to the archive.
* **Partially completed:** For incomplete epics, only the remaining open phases/items stay in the source file.
* **Archive format (`backlog/Backlog-Erledigt.md`):**
  * Structure: `### <Topic, Bugfix or Document Review …> (YYYY-MM-DD)`, newest on top, date according to Europe/Vienna.
  * Checkboxes: entries are `- [x] …`.
* **References:** Operational reference tables belong in user docs, not in `backlog/Sprint.md`.

## 3. Bugfix 3-step workflow

Bugfixes go through three strict phases in `backlog/Backlog-Bugfixes.md`:

1. **Open:** The bug is known but unresolved → listed in the relevant chapter.
2. **Verifications Pending:** The fix is implemented and committed → move the entry to `## Bugfix Verifications Pending` (**do not archive yet**). If verification fails, return it to its topic or create a follow-up item.
3. **Done:** Only after successful acceptance (real tariff check, Home Assistant test, or the reporter confirms), remove from *Pending* and move to `backlog/Backlog-Erledigt.md`.

For each code bugfix follow skill `bugfix-regression-test` (hard rule: a new regression test in the same commit as the fix; note the test path, or the exception and its reason, in the internal entry, §8).

## 3b. Document Review Findings (2-step)

Chapter `## Document Review Findings` in `backlog/Backlog-Bugfixes.md` (keep the heading even if empty). Doc/review corrections only (README, user docs, renames, TOC) — **not** code bugs.

1. **Open:** Finding listed under that chapter → corrected following skill `doc-review-findings`.
2. **Done:** After the correction, **remove** the item and archive it in `backlog/Backlog-Erledigt.md` as `### Document Review … (YYYY-MM-DD)` with `- [x]`.

**Do not** route these through `## Bugfix Verifications Pending`.

## 4. Anonymize user names (before commit)

Before committing `backlog/Backlog-Bugfixes.md` or `backlog/Backlog-Erledigt.md`, scrub personal names using stable aliases. See `.claude/rules/backlog-anonymize-users.md`.

## 5. Hints / remarks (not todos)

* Orientation notes, scope reminders, and cross-epic pointers are **hints**, not work items.
* Format: `- **Note:** …` or `- **Hint:** …` — **never** `- [ ]` / `- [x]`.
* Checkboxes are only for actionable tasks that can be completed and archived.

## 6. Versioning and release

* Changes to the package version must **never** be made without explicit user approval (see `versioning.md`).
* During an ongoing MINOR cycle (letter steps / release chapter still open) there is **no automatic bump** — propose and ask.

## 7. Relation to Earnie

Earnie-TarEd is developed separately, but Earnie consumes it. Earnie-side integration work (using Earnie-TarEd for tariffs) is tracked in the Earnie backlog; engine, editor, catalog and publishers are tracked here.

## 8. Short public entry, full text internal

Decided 2026-12-26 (maintainer, `docs-separation.md`). Every item exists twice under **the same title and marker**:

| | Public `backlog/*.md` | Internal doc `backlog` (same file names; place: skill `docs-separation`) |
|---|---|---|
| **Open item** | title, marker, one or two sentences on the effect for users, observable **Done when**, **Tracker** line, sub-item titles | design, decisions with reasons, measurements, findings, module names |
| **Bug** | symptom, status, **Live check** / **Acceptance** that a user could do | cause, fix, tests, how it was found |
| **Archive** | title, date, marker, one sentence on the effect | everything else |

* **Never public:** algorithms, model or tuning values, module / function / test names, measurements of a plant, and the topics the skill `docs-separation` lists as internal.
* Write the internal entry first, then the short public one, both in the same change. Moving an item (pending, done) moves it in both.
* The test path of a bugfix goes into the internal entry and the commit, not into the public entry.
