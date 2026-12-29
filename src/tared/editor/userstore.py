"""Reading and writing ``user_tariffs.json`` and importing tariffs from files or pasted text."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tared._fields import as_dict
from tared.editor.model import slugify
from tared.errors import ErrorCode, TaredError
from tared.fileformat import (
    FORMAT_KEY,
    TARIFF_FORMAT,
    check_tariff_format,
    write_json_atomic,
)
from tared.store import ROOT_FIELDS, USER_PREFIX
from tared.tariff import (
    EXPORT,
    IMPORT,
    Tariff,
    parse_tariff,
)

SECTIONS = {IMPORT: "import_tariffs", EXPORT: "export_tariffs"}


def read_document(path: Path) -> dict[str, Any]:
    """The user file as dict, an empty document if missing; an unsupported ``tariff_format`` raises."""
    if not path.exists():
        return {FORMAT_KEY: TARIFF_FORMAT, "import_tariffs": [], "export_tariffs": []}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TaredError(ErrorCode.FILE_INVALID, f"Cannot read '{path}': {exc}", path=str(path)) from exc
    result = dict(as_dict(document, str(path)))
    check_tariff_format(result, str(path))
    return result


def _entry_id(item: Mapping[str, Any]) -> str:
    return str(item.get("id", "")).strip()


def save_user_tariff(path: Path, raw: Mapping[str, Any], direction: str) -> str:
    """Add or replace a tariff (same ID and direction) after validating it; returns the stored ID."""
    tariff_id = parse_tariff(raw, direction).id
    document = read_document(path)
    section = [item for item in document.get(SECTIONS[direction], []) if _entry_id(item) != tariff_id]
    section.append({**raw, "id": tariff_id})
    document[SECTIONS[direction]] = section
    other = SECTIONS[EXPORT if direction == IMPORT else IMPORT]
    document.setdefault(other, [])
    write_json_atomic(path, document)
    return tariff_id


def delete_user_tariff(path: Path, tariff_id: str, direction: str) -> None:
    document = read_document(path)
    document[SECTIONS[direction]] = [i for i in document.get(SECTIONS[direction], []) if _entry_id(i) != tariff_id]
    write_json_atomic(path, document)


def user_tariff_ids(path: Path) -> dict[str, set[str]]:
    document = read_document(path)
    return {d: {_entry_id(item) for item in document.get(SECTIONS[d], [])} for d in (IMPORT, EXPORT)}


def copy_as_template(
    raw: Mapping[str, Any], taken: set[str], label_suffix: str, db_ref: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Own copy with new ``user_`` ID and label, without validity dates and check; ``db_ref`` if given."""
    copy = json.loads(json.dumps(raw))
    copy.pop("valid_from", None)
    copy.pop("valid_to", None)
    copy.pop("db_ref", None)
    copy.pop("check", None)
    if db_ref is not None:
        copy["db_ref"] = dict(db_ref)
    base = USER_PREFIX + slugify(str(raw.get("id", "tariff")).removeprefix(USER_PREFIX))
    candidate, number = base, 2
    while candidate in taken:
        candidate, number = f"{base}_{number}", number + 1
    copy["id"] = candidate
    copy["label"] = f"{raw.get('label', raw.get('id', ''))} {label_suffix}".strip()
    copy["supplier_id"] = USER_PREFIX + slugify(str(raw.get("supplier_id", "")).removeprefix(USER_PREFIX))
    return copy


@dataclass(frozen=True)
class ImportItem:
    """One tariff found in an import: validated, possibly renamed, possibly clashing with an existing ID."""

    direction: str
    raw: dict[str, Any]
    tariff: Tariff | None
    error: TaredError | None
    renamed_from: str | None
    collides: bool


def _direction_of(raw: Mapping[str, Any], hint: str) -> str:
    tariff_type = raw.get("type")
    if tariff_type == "fixed":
        return EXPORT
    if tariff_type == "fixed_cent":
        return IMPORT
    return hint


def _item(raw: Mapping[str, Any], direction: str, taken: Mapping[str, set[str]]) -> ImportItem:
    data = dict(raw)
    if isinstance(data.get("id"), str):
        data["id"] = data["id"].strip()
    renamed = None
    tariff_id = str(data.get("id", ""))
    if tariff_id and not tariff_id.startswith(USER_PREFIX):
        renamed, data["id"] = tariff_id, USER_PREFIX + slugify(tariff_id)
    try:
        tariff, error = parse_tariff(data, direction), None
    except TaredError as err:
        tariff, error = None, err
    return ImportItem(direction, data, tariff, error, renamed, str(data.get("id")) in taken.get(direction, set()))


def parse_import_text(text: str, direction_hint: str, taken: Mapping[str, set[str]]) -> list[ImportItem]:
    """Import items from JSON text (one tariff or a document); IDs get ``user_``; nothing is stored."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise TaredError(ErrorCode.FILE_INVALID, f"Pasted text is not valid JSON: {exc}", path="(text)") from exc
    document = as_dict(data, "(text)")
    if not any(key in document for key in SECTIONS.values()):
        return [_item(document, _direction_of(document, direction_hint), taken)]
    unknown = [key for key in document if key not in ROOT_FIELDS]
    if unknown:
        raise TaredError(ErrorCode.TARIFF_UNKNOWN_FIELD, f"Unknown field '{unknown[0]}'.", field=unknown[0])
    if FORMAT_KEY in document:
        check_tariff_format(document, "(text)")
    items: list[ImportItem] = []
    for direction, section in SECTIONS.items():
        items.extend(_item(entry, direction, taken) for entry in document.get(section, []))
    return items
