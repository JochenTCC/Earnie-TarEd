"""Public docs stay free of method docs (rule ``.claude/rules/docs-separation.md``)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\]\(([^)\s]+)\)")
MODULE_PATH = re.compile(r"\b(?:src/tared|tests)/[\w/]+\.py\b")


def _pages() -> list[Path]:
    pages = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *(ROOT / "backlog").glob("*.md")]
    return sorted([*pages, ROOT / "catalog" / "README.md"])


def test_spec_folder_holds_only_the_format():
    assert [path.name for path in (ROOT / "docs" / "spec").iterdir()] == ["tariff-format.md"]


def test_relative_links_resolve():
    missing = []
    for page in _pages():
        for target in LINK.findall(page.read_text(encoding="utf-8")):
            if not re.match(r"[a-z]+:|#", target) and not (page.parent / target.split("#")[0]).exists():
                missing.append(f"{page.relative_to(ROOT).as_posix()}: {target}")
    assert missing == []


def test_user_docs_and_backlog_name_no_modules():
    hits = []
    for page in _pages():
        if page.parent == ROOT:
            continue
        for match in MODULE_PATH.finditer(page.read_text(encoding="utf-8")):
            hits.append(f"{page.relative_to(ROOT).as_posix()}: {match.group(0)}")
    assert hits == []
