"""Migration of the tariff files to the current ``tariff_format``: documents in, documents out, no disk access.

The caller passes ``{file name: document}``, shows the questions and writes the returned documents itself.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from tared._fields import as_dict, invalid
from tared.errors import ErrorCode, TaredError
from tared.fileformat import (
    CATALOG_FILE,
    FORMAT_KEY,
    GRID_CATALOG_FILE,
    TARIFF_FORMAT,
    TARIFF_TRACK_FILES,
    USER_FILE,
    USER_GRID_FILE,
    check_tariff_format,
)
from tared.gridfee import (
    CATALOG,
    USER,
    empty_user_grid_document,
    merge_grid_fee_catalogs,
    parse_grid_fee_catalog,
)
from tared.store import USER_PREFIX, parse_tariff_documents
from tared.tariff import EXPORT, IMPORT, LEGACY_DB_REF_FIELD, LEGACY_GRID_FEE_FIELD

LEGACY_KEY = "earnie_data_model"
STANDARD_VAT_PERCENT = {"AT": 20.0, "DE": 19.0, "CH": 8.1}  # [%]
QUESTION_VAT_PERCENT = "VAT_PERCENT"  # UI text: question.VAT_PERCENT
SECTIONS = {IMPORT: "import_tariffs", EXPORT: "export_tariffs"}
MOVED_FEE_ID = "grid_base_fee"
MOVED_FEE_LABEL = "Grid base fee"

Docs = Mapping[str, Mapping[str, Any] | None]


@dataclass(frozen=True)
class MigrationQuestion:
    """Input the migration needs. ``id`` is the key of the answer; the UI shows ``question.<code>`` with ``params``."""

    id: str  # e.g. "vat_percent:import:user_my_tariff"
    code: str  # QUESTION_VAT_PERCENT
    file: str
    kind: str  # "number"
    required: bool
    default: float | None  # prefill to offer; None if there is none
    params: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MigrationBlocker:
    """A problem the migration cannot solve; the UI shows ``error.<code>`` with ``params``."""

    code: ErrorCode
    file: str | None
    params: Mapping[str, Any]
    message: str  # English, for logs


@dataclass(frozen=True)
class MigrationPlan:
    """What :func:`migrate` would do. ``current`` holds each given file's ``tariff_format`` (``None`` = untagged)."""

    current: Mapping[str, Any]
    to_format: int
    changed_files: tuple[str, ...]  # files migrate() writes
    questions: tuple[MigrationQuestion, ...]
    blockers: tuple[MigrationBlocker, ...]

    @property
    def needed(self) -> bool:
        """True if the files need a migration run (changes, questions or blockers)."""
        return bool(self.changed_files or self.questions or self.blockers)

    @property
    def can_run(self) -> bool:
        return not self.blockers


@dataclass(frozen=True)
class MigrationResult:
    """All given documents after the migration; with blockers unchanged copies and no ``changed_files``."""

    docs: dict[str, dict[str, Any]]
    changed_files: tuple[str, ...]
    blockers: tuple[MigrationBlocker, ...]


@dataclass
class _Run:
    docs: dict[str, dict[str, Any]]
    questions: list[MigrationQuestion] = field(default_factory=list)
    blockers: list[MigrationBlocker] = field(default_factory=list)
    pending_vat: list[tuple[str, int, float | None]] = field(default_factory=list)  # (direction, index, prefill)
    moves_grid_fee: bool = False
    probe_docs: dict[str, dict[str, Any]] | None = None

    def block(self, error: TaredError, file: str | None) -> None:
        self.blockers.append(MigrationBlocker(error.code, file, dict(error.params), str(error)))

    def blocked(self, file: str) -> bool:
        return any(blocker.file == file for blocker in self.blockers)


def _copy_docs(docs: Docs) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for name, document in docs.items():
        if name not in TARIFF_TRACK_FILES:
            raise invalid("docs", name)
        if document is not None:
            result[name] = copy.deepcopy(dict(as_dict(document, name)))
    return result


def _tag(run: _Run) -> None:
    for name, document in list(run.docs.items()):
        document.pop(LEGACY_KEY, None)
        if FORMAT_KEY not in document:
            run.docs[name] = {FORMAT_KEY: TARIFF_FORMAT, **document}
            continue
        try:
            check_tariff_format(document, name)
        except TaredError as error:
            run.block(error, name)


def _add_user_grid_areas(run: _Run, areas: Sequence[Mapping[str, Any]]) -> None:
    if not areas or run.blocked(USER_GRID_FILE):
        return
    document = run.docs.setdefault(USER_GRID_FILE, empty_user_grid_document())
    existing = document.setdefault("areas", [])
    if not isinstance(existing, list):
        run.block(invalid(f"{USER_GRID_FILE}.areas", existing), USER_GRID_FILE)
        return
    for raw in areas:
        area = dict(as_dict(raw, "user_grid_areas"))
        same = [item for item in existing if isinstance(item, dict) and item.get("id") == area.get("id")]
        if not same:
            existing.append(copy.deepcopy(area))
        elif same[0] != area:
            grid_id = str(area.get("id"))
            run.block(
                TaredError(
                    ErrorCode.GRID_ID_COLLISION,
                    f"User grid area '{grid_id}' exists with other values.",
                    grid_id=grid_id,
                ),
                USER_GRID_FILE,
            )


def _drop_legacy_db_ref(run: _Run) -> None:
    document = run.docs.get(USER_FILE)
    if document is None or run.blocked(USER_FILE):
        return
    for section in SECTIONS.values():
        entries = document.get(section)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            ref = entry.get("db_ref") if isinstance(entry, dict) else None
            if isinstance(ref, dict):
                ref.pop(LEGACY_DB_REF_FIELD, None)


def _add_user_grid_rule_sets(run: _Run, rule_sets: Mapping[str, Sequence[Any]]) -> None:
    if not rule_sets or run.blocked(USER_GRID_FILE):
        return
    document = run.docs.setdefault(USER_GRID_FILE, empty_user_grid_document())
    existing = document.setdefault("rule_sets", {})
    if not isinstance(existing, dict):
        run.block(invalid(f"{USER_GRID_FILE}.rule_sets", existing), USER_GRID_FILE)
        return
    for set_id, rules in rule_sets.items():
        if set_id not in existing:
            existing[set_id] = copy.deepcopy(list(rules))
        elif existing[set_id] != list(rules):
            run.block(
                TaredError(ErrorCode.GRID_ID_COLLISION, f"User rule set '{set_id}' exists with other rules.", grid_id=set_id),
                USER_GRID_FILE,
            )


def _net_year(entry: Mapping[str, Any]) -> float | None:
    value = entry.get(LEGACY_GRID_FEE_FIELD)
    vat = entry.get("vat_percent")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    if entry.get("prices_include_vat", True) is True:
        if isinstance(vat, bool) or not isinstance(vat, (int, float)):
            return None
        return round(value * 12 / (1 + vat / 100), 4)
    return round(value * 12.0, 4)


def _target_area(run: _Run, area_id: str | None) -> dict[str, Any] | None:
    if area_id is None or not area_id.startswith(USER_PREFIX) or run.blocked(USER_GRID_FILE):
        return None
    areas = (run.docs.get(USER_GRID_FILE) or {}).get("areas")
    if not isinstance(areas, list):
        return None
    return next((item for item in areas if isinstance(item, dict) and item.get("id") == area_id), None)


def _move_grid_monthly_fee(run: _Run, grid_fee_area: str | None) -> None:
    document = run.docs.get(USER_FILE)
    if document is None or run.blocked(USER_FILE):
        return
    carriers: list[tuple[dict[str, Any], float | None]] = []
    for section in SECTIONS.values():
        entries = document.get(section)
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and LEGACY_GRID_FEE_FIELD in entry:
                carriers.append((entry, _net_year(entry)))
    if not carriers:
        return
    moving = [(entry, value) for entry, value in carriers if entry.get(LEGACY_GRID_FEE_FIELD) != 0]
    if any(value is None for _, value in moving):
        return
    if moving:
        ids = ", ".join(str(entry.get("id")) for entry, _ in moving)
        values = sorted({value for _, value in moving if value is not None})
        target = _target_area(run, grid_fee_area)
        if target is None:
            run.block(
                TaredError(
                    ErrorCode.GRID_MONTHLY_FEE_NO_TARGET,
                    f"Tariffs {ids} carry a monthly grid fee, but there is no own grid area to move it to "
                    f"(house area: {grid_fee_area or '-'}).",
                    tariff_ids=ids,
                    area_id=grid_fee_area or "-",
                ),
                USER_FILE,
            )
            return
        fixed = target.setdefault("fixed_eur_year", [])
        present = [item.get("eur_year") for item in fixed if isinstance(item, dict) and item.get("id") == MOVED_FEE_ID]
        if len(values) > 1 or (present and present[0] != values[0]):
            shown = ", ".join(f"{value:g}" for value in [*values, *present])
            run.block(
                TaredError(
                    ErrorCode.GRID_MONTHLY_FEE_AMBIGUOUS,
                    f"Tariffs {ids} carry different grid base fees ({shown} EUR/year net); decide the area's value.",
                    tariff_ids=ids,
                    values=shown,
                ),
                USER_FILE,
            )
            return
        if not present:
            fixed.append({"id": MOVED_FEE_ID, "label": MOVED_FEE_LABEL, "eur_year": values[0]})
    for entry, _ in carriers:
        entry.pop(LEGACY_GRID_FEE_FIELD)


def _vat_answer(question_id: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise invalid(question_id, value)
    return float(value)


def _ask_vat(run: _Run, answers: Mapping[str, Any] | None) -> None:
    document = run.docs.get(USER_FILE)
    if document is None or run.blocked(USER_FILE):
        return
    for direction, section in SECTIONS.items():
        entries = document.get(section)
        if not isinstance(entries, list):
            continue
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict) or entry.get("vat_percent") is not None:
                continue
            tariff_id = str(entry.get("id"))
            question_id = f"vat_percent:{direction}:{tariff_id}"
            land = entry.get("land")
            prefill = STANDARD_VAT_PERCENT.get(land.upper()) if isinstance(land, str) else None
            if answers is None:
                run.pending_vat.append((direction, index, prefill))
                params = {"tariff_id": tariff_id, "label": str(entry.get("label", tariff_id)), "direction": direction}
                params["prices"] = "gross" if entry.get("prices_include_vat", True) is True else "net"
                params["land"] = land if isinstance(land, str) else ""
                run.questions.append(
                    MigrationQuestion(question_id, QUESTION_VAT_PERCENT, USER_FILE, "number", True, prefill, params)
                )
            elif question_id in answers:
                entry["vat_percent"] = _vat_answer(question_id, answers[question_id])
            else:
                raise TaredError(
                    ErrorCode.MIGRATION_ANSWER_MISSING,
                    f"Migration question '{question_id}' has no answer.",
                    question_id=question_id,
                )


def _probe_docs(run: _Run) -> dict[str, dict[str, Any]]:
    if run.probe_docs is not None:
        return run.probe_docs
    if not run.pending_vat:
        return run.docs
    probe = copy.deepcopy(run.docs)
    for direction, index, prefill in run.pending_vat:
        probe[USER_FILE][SECTIONS[direction]][index]["vat_percent"] = prefill if prefill is not None else 0.0
    return probe


def _check(run: _Run, file: str, check: Callable[[], object]) -> bool:
    try:
        check()
    except TaredError as error:
        run.block(error, file)
        return False
    return True


def _validate(run: _Run) -> None:
    docs = _probe_docs(run)

    def present(name: str) -> dict[str, Any] | None:
        return None if run.blocked(name) else docs.get(name)

    catalog, user = present(CATALOG_FILE), present(USER_FILE)
    ok = catalog is None or _check(run, CATALOG_FILE, lambda: parse_tariff_documents(catalog, None))
    ok = (user is None or _check(run, USER_FILE, lambda: parse_tariff_documents(None, user))) and ok
    if ok and catalog is not None and user is not None:
        _check(run, USER_FILE, lambda: parse_tariff_documents(catalog, user))
    grid, user_grid = present(GRID_CATALOG_FILE), present(USER_GRID_FILE)
    parsed: dict[str, Any] = {}
    for name, document, origin in ((GRID_CATALOG_FILE, grid, CATALOG), (USER_GRID_FILE, user_grid, USER)):
        if document is not None:
            _check(run, name, lambda d=document, o=origin, n=name: parsed.setdefault(n, parse_grid_fee_catalog(d, o, n)))
    if len(parsed) == 2:
        _check(run, USER_GRID_FILE, lambda: merge_grid_fee_catalogs(parsed[GRID_CATALOG_FILE], parsed[USER_GRID_FILE]))


def _run(
    docs: Docs,
    answers: Mapping[str, Any] | None,
    user_grid_areas: Sequence[Mapping[str, Any]],
    user_grid_rule_sets: Mapping[str, Sequence[Any]],
    grid_fee_area: str | None,
) -> _Run:
    run = _Run(_copy_docs(docs))
    _tag(run)
    _add_user_grid_rule_sets(run, user_grid_rule_sets)
    _add_user_grid_areas(run, user_grid_areas)
    _drop_legacy_db_ref(run)
    _ask_vat(run, answers)
    if not run.pending_vat:
        _move_grid_monthly_fee(run, grid_fee_area)
    else:
        probe = _Run(_probe_docs(run))
        _move_grid_monthly_fee(probe, grid_fee_area)
        run.blockers.extend(probe.blockers)
        if probe.docs.get(USER_GRID_FILE) != run.docs.get(USER_GRID_FILE):
            run.moves_grid_fee = True
        run.probe_docs = probe.docs
    _validate(run)
    return run


def _changed(before: Docs, after: Mapping[str, dict[str, Any]]) -> tuple[str, ...]:
    return tuple(name for name in TARIFF_TRACK_FILES if name in after and before.get(name) != after[name])


def plan_migration(
    docs: Docs,
    *,
    user_grid_areas: Sequence[Mapping[str, Any]] = (),
    user_grid_rule_sets: Mapping[str, Sequence[Any]] | None = None,
    grid_fee_area: str | None = None,
) -> MigrationPlan:
    """Changes, questions and blockers of :func:`migrate`; ``grid_fee_area`` is the house's user grid area."""
    run = _run(docs, None, user_grid_areas, user_grid_rule_sets or {}, grid_fee_area)
    changed = _changed(docs, run.docs)
    pending = {USER_FILE} if run.pending_vat else set()
    if run.moves_grid_fee:
        pending.add(USER_GRID_FILE)
    if pending - set(changed):
        changed = tuple(name for name in TARIFF_TRACK_FILES if name in changed or name in pending)
    current = {name: document.get(FORMAT_KEY) for name, document in docs.items() if document is not None}
    return MigrationPlan(current, TARIFF_FORMAT, changed, tuple(run.questions), tuple(run.blockers))


def migrate(
    docs: Docs,
    answers: Mapping[str, Any] | None = None,
    *,
    user_grid_areas: Sequence[Mapping[str, Any]] = (),
    user_grid_rule_sets: Mapping[str, Sequence[Any]] | None = None,
    grid_fee_area: str | None = None,
) -> MigrationResult:
    """Migrate the documents; ``answers`` maps question IDs to values, a missing one raises."""
    run = _run(docs, answers or {}, user_grid_areas, user_grid_rule_sets or {}, grid_fee_area)
    if run.blockers:
        return MigrationResult(_copy_docs(docs), (), tuple(run.blockers))
    return MigrationResult(run.docs, _changed(docs, run.docs), ())

