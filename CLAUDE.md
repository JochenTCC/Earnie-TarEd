# CLAUDE.md — Earnie-TarEd

Tariff editor and price service. Status: draft (`0.1.x`). Rule engine, price series with grid fee, browser editor and MQTT publisher work; a native Home Assistant integration does not exist yet (`README.md`).

Project rules live in `.claude/rules/*.md` and `.claude/skills/*/SKILL.md` (same layout as the Earnie repo). Rules with `paths:` load when a matching file is read, the others with any file of this repo; before acting in an area without having read a file there, open its rule yourself. This file only lists the essentials and points there.

## Rules and skills

| File | Topic |
|---|---|
| `.claude/rules/tared-project.md` | Guardrails: license, legal drafts, no real data, tariff semantics |
| `.claude/rules/no-implicit-fallbacks.md` | Fail loud instead of silent fallbacks |
| `.claude/rules/docs-separation.md` | User docs public, method docs outside this repository; no explanations in code |
| `.claude/rules/docs-language.md` | Technical docs English only; user manuals EN+DE (English authoritative); UI via translation catalogs; legal texts per country in the national language |
| `.claude/rules/versioning.md` | Version bumps only with explicit approval |
| `.claude/rules/backlog.md` | Backlog files, bugfix lifecycle, archive format |
| `.claude/rules/roadmap-nomenclature.md` | Version letters, epics/phases/steps, commit syntax |
| `.claude/rules/backlog-anonymize-users.md` | Scrub personal names in the bugfix/archive files before commit |
| `.claude/rules/streamlit-ui-state.md` | Editor state: language-independent versioned keys, row uids, callbacks |
| `.claude/skills/streamlit-apptest/` | Headless AppTest tests of the editor |
| `.claude/skills/bugfix-regression-test/` | Hard rule: every bugfix comes with a new regression test in the same commit |
| `.claude/skills/doc-review-findings/` | Process `## Document Review Findings` |
| `.claude/skills/session-abschluss/` | End of session: backlog sync, commit, push, publish decision (lean) |
| `.claude/skills/quality-gate/` | `X.Y.r` release hardening incl. SonarCloud snapshot |

Not ported from Earnie (Earnie-specific): test-health scripts, branching playbook, EHAL rules, Docker hooks, release promote job.

## Backlog

`backlog/Sprint.md` (work of the running sprint; later work with the chapters `0.1.a`…, quality gate `1.0.r` and release `1.0.0` is in the private future backlog, `backlog.md` §1), `backlog/Backlog-Bugfixes.md`, `backlog/Backlog-Erledigt.md`. Backlog files are **English**. Mapping to the development document: T1 = `0.1.a`, T2 = `0.1.b`, T3 = `0.1.c`, T4/T4b = `0.1.d`.

## SonarCloud

CI scans `main` and pull requests (`.github/workflows/sonarcloud.yml`, `sonar-project.properties`, project key `JochenTCC_Earnie-TarEd`). It needs a SonarCloud project and a `SONAR_TOKEN` repository secret, which the user sets up; do not create or change either. Local runs do not call Sonar. The snapshot is part of the quality gate skill.

## Tests

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONUTF8='1'
$env:PYTHONPATH='src'; .venv\Scripts\python.exe -m pytest -q
```

Always the venv's Python, never bare `python`. UTF-8 env is required on Windows (cp1252 console crashes on `→`, umlauts). New CLI entry points switch stdout / stderr to UTF-8 (`reconfigure(encoding="utf-8", errors="replace")`); never replace Unicode in UI texts or docs to avoid a console error.

## Shell

Windows PowerShell 5.x: no `&&` / `||`. In the Bash tool (Git Bash) POSIX syntax is fine.

## Chat language

Reply in **German** in Claude Code chat (the user switches language spontaneously when needed; follow that). Commit messages, spec, code, issues, and all technical documents stay English. User manuals and the README exist in English (authoritative) and German (`docs-language.md`). Legal texts are written per country in the national language, outside this repo until reviewed.

## Versioning and publishing

- **Never change the version** (`pyproject.toml`, `src/tared/__init__.py`) without explicit user approval; propose and ask (`versioning.md`).
- Do not commit, push, tag, or publish unless asked.

## Code changes

- **No silent fallbacks:** unsupported tariff features (`tiers`, `applies_to` other than `"main"`, unknown fields) must fail loudly, never be ignored (`no-implicit-fallbacks.md`).
- Spec: `docs/spec/tariff-format.md` (English), derived from the internal development document `Earnie-Benutzertarife-Entwicklungsdokument.md` in the Earnie project folder; keep both consistent.
- Never commit real customer data, addresses, meter numbers, or invoice files. Examples use placeholder prices.

## Legal

- `LICENSE` is the verbatim PolyForm Noncommercial 1.0.0 text and must not be edited.
- Draft legal texts (catalog terms, contribution terms, privacy notice, review checklist) are **not in this repo**. They live in the Earnie project folder under `Entwicklungsplan/Offen/Earnie-TarEd-Bedingungstexte/` until legally reviewed. Do not re-add them here and do not describe them as final.
