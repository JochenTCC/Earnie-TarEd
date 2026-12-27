---
description: Public docs say what users need; how the code works is documented outside this repository, and code carries no explanations
paths:
  - "**/*.py"
  - "docs/**"
  - "*.md"
  - "catalog/**"
  - "backlog/**"
---

# User docs and code method docs are separate

Decided 2026-12-26 (maintainer), same rule as in the Earnie repo.

| Class | Content | Place |
|---|---|---|
| **User** | What a user sees, sets and can check: editor, CLI, publishing, file format of the tariffs and how a price is made up | `README*.md`, `docs/user/`, `docs/spec/tariff-format.md`, `examples/`, `catalog/README.md` |
| **Contributing** | Setup, tests, sharing terms | `CONTRIBUTING.md` |
| **Method** | Architecture, library internals, market chain, server exchange, reasons, plans | internal docs, **not in this repository** (place: ecosystem index, skill `docs-separation`) |

**Test question:** does a user need the sentence to install, operate or check Earnie-TarEd? If not, it is method.

- Public docs describe what happens, not how it is calculated inside; no module or function names except commands to run. Never link to internal docs.
- **No explanations in code:** no comment or docstring on how or why a method works, no derivation, no history. Allowed: a one-line docstring on what a public function returns, units and signs, licence and source notices (never remove them), tool directives, an issue number.
- The reason behind a choice goes into the internal doc of the topic in the same change; the code may name it as `internal doc <name>`.
- Existing explanations are removed only after their content is in the internal doc, never as a side effect of another change.
- `tests/test_code_explanations.py` fails on function and class docstrings over one line, module docstrings over 13 lines, docstrings of private functions, free strings and comment blocks over two lines; a single explaining line is for the review.
- Public backlog entries, commit messages, PR texts and issues name the effect, not the method.
