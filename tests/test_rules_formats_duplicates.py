"""Tests des règles FMT-001/002/003, DUP-001/002, et de l'historique des clés.

Trois niveaux : tests unitaires sur de petites tables, tests de l'historique
JSON, et intégration contre le fichier des anomalies attendues.
"""

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from data_quality.config import load_contracts
from data_quality.history import HistoryError, load_history, record_if_accepted, save_history
from data_quality.ingestion import ingest_csv
from data_quality.models import SourceContract
from data_quality.rules.base import Violation, encode_key
from data_quality.rules.duplicates import (
    check_exact_duplicates,
    check_history_duplicates,
    check_key_duplicates,
)
from data_quality.rules.engine import run_rules
from data_quality.rules.format import check_dates, check_emails, check_number_format

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "data" / "samples"
# Règles implémentées à cette étape : l'intégration les vérifie toutes.
IMPLEMENTED = {
    "SCH-001",
    "SCH-002",
    "MIS-001",
    "MIS-002",
    "DUP-001",
    "DUP-002",
    "FMT-001",
    "FMT-002",
    "FMT-003",
}


def make_contract(**extra: Any) -> SourceContract:
    """Construit un contrat minimal ; ``extra`` ajoute des champs (clé, historique...)."""
    columns: list[dict[str, Any]] = extra.pop("columns", [{"name": "id", "type": "string"}])
    return SourceContract.model_validate({"name": "test", "columns": columns, **extra})


def make_frame(data: dict[str, list[str]]) -> pd.DataFrame:
    return pd.DataFrame(data, dtype=str)


# --- FMT-001 : dates --------------------------------------------------------------


@pytest.mark.parametrize(
    "value", ["31/02/2026", "2026-02-31", "2026-13-01", "26-01-02", "2026/01/02"]
)
def test_invalid_dates_give_fmt001(value: str) -> None:
    contract = make_contract(columns=[{"name": "d", "type": "date"}])
    violations = check_dates(make_frame({"d": [value]}), contract)
    assert [(v.rule_id, v.value) for v in violations] == [("FMT-001", value)]


def test_valid_iso_date_and_blank_cell_are_accepted() -> None:
    contract = make_contract(columns=[{"name": "d", "type": "date"}])
    assert check_dates(make_frame({"d": ["2026-02-28", ""]}), contract) == []


# --- FMT-002 : nombres mal écrits ------------------------------------------------


@pytest.mark.parametrize("value", ["12,50", "1 000", "1.000,50"])
def test_malformed_decimal_gives_fmt002(value: str) -> None:
    contract = make_contract(columns=[{"name": "p", "type": "decimal"}])
    violations = check_number_format(make_frame({"p": [value]}), contract)
    assert [v.rule_id for v in violations] == ["FMT-002"]


def test_well_formed_decimal_is_accepted() -> None:
    contract = make_contract(columns=[{"name": "p", "type": "decimal"}])
    assert check_number_format(make_frame({"p": ["12.50", "-3", "0"]}), contract) == []


def test_text_without_number_shape_is_left_to_sch002() -> None:
    """« abc » n'est pas un nombre mal écrit : c'est SCH-002, pas FMT-002."""
    contract = make_contract(columns=[{"name": "p", "type": "decimal"}])
    assert check_number_format(make_frame({"p": ["abc"]}), contract) == []


# --- FMT-003 : e-mails -----------------------------------------------------------


@pytest.mark.parametrize("value", ["jean.dupont(at)example", "sans-arobase", "a@b", "a b@c.fr"])
def test_invalid_email_gives_fmt003_warning(value: str) -> None:
    contract = make_contract(columns=[{"name": "e", "type": "email"}])
    violations = check_emails(make_frame({"e": [value]}), contract)
    assert [v.rule_id for v in violations] == ["FMT-003"]
    assert violations[0].severity == "warning"


def test_valid_email_is_accepted() -> None:
    contract = make_contract(columns=[{"name": "e", "type": "email"}])
    assert check_emails(make_frame({"e": ["ana@example.com", ""]}), contract) == []


# --- DUP-001 : lignes exactes ----------------------------------------------------


def test_exact_duplicate_flags_only_later_copies() -> None:
    frame = make_frame({"a": ["x", "y", "x"], "b": ["1", "2", "1"]})
    violations, flagged = check_exact_duplicates(frame)
    assert flagged == {2}
    assert [(v.rule_id, v.line, v.column) for v in violations] == [("DUP-001", 4, None)]


# --- DUP-002 : clés dans le fichier ----------------------------------------------


def test_key_duplicate_flags_second_occurrence_only() -> None:
    contract = make_contract(key=["id"])
    frame = make_frame({"id": ["A", "B", "A"]})
    violations, flagged = check_key_duplicates(frame, contract, skip=set())
    assert flagged == {2}
    assert [(v.rule_id, v.line, v.column, v.value) for v in violations] == [
        ("DUP-002", 4, "id", "A")
    ]


def test_blank_key_is_never_compared() -> None:
    contract = make_contract(key=["id"])
    frame = make_frame({"id": ["", "", "A"]})
    violations, _ = check_key_duplicates(frame, contract, skip=set())
    assert violations == []


def test_composite_key_uses_all_columns() -> None:
    contract = make_contract(
        key=["order", "line"],
        columns=[{"name": "order", "type": "string"}, {"name": "line", "type": "string"}],
    )
    frame = make_frame({"order": ["A", "A"], "line": ["1", "2"]})
    violations, _ = check_key_duplicates(frame, contract, skip=set())
    assert violations == []


def test_skipped_rows_are_not_flagged_as_key_duplicates() -> None:
    """Une ligne déjà signalée par DUP-001 ne l'est pas une seconde fois par DUP-002."""
    contract = make_contract(key=["id"])
    frame = make_frame({"id": ["A", "A"]})
    violations, flagged = check_key_duplicates(frame, contract, skip={1})
    assert violations == [] and flagged == set()


def test_precedence_exact_duplicate_is_not_double_reported() -> None:
    """Une copie exacte produit DUP-001 seulement, même si sa clé est répétée."""
    contract = make_contract(key=["id"])
    frame = make_frame({"id": ["A", "A"]})
    exact, exact_rows = check_exact_duplicates(frame)
    in_file, _ = check_key_duplicates(frame, contract, skip=exact_rows)
    assert [v.rule_id for v in exact] == ["DUP-001"]
    assert in_file == []


# --- DUP-002 : historique --------------------------------------------------------


def test_history_duplicate_is_flagged_when_contract_enables_it() -> None:
    contract = make_contract(key=["id"], check_history=True)
    frame = make_frame({"id": ["A", "B"]})
    known = {encode_key(["A"])}
    violations = check_history_duplicates(frame, contract, known, skip=set())
    assert [(v.rule_id, v.line, v.value) for v in violations] == [("DUP-002", 2, "A")]


def test_history_is_ignored_when_contract_disables_it() -> None:
    contract = make_contract(key=["id"], check_history=False)
    frame = make_frame({"id": ["A"]})
    assert check_history_duplicates(frame, contract, {encode_key(["A"])}, skip=set()) == []


def test_history_is_ignored_when_not_loaded() -> None:
    contract = make_contract(key=["id"], check_history=True)
    assert check_history_duplicates(make_frame({"id": ["A"]}), contract, None, skip=set()) == []


def test_history_keys_ignore_surrounding_spaces() -> None:
    contract = make_contract(key=["id"], check_history=True)
    frame = make_frame({"id": [" A "]})
    assert len(check_history_duplicates(frame, contract, {encode_key(["A"])}, skip=set())) == 1


# --- Historique : persistance et acceptation -------------------------------------


def test_missing_history_file_is_empty(tmp_path: Path) -> None:
    assert load_history(tmp_path / "absent.json") == {}


def test_history_round_trip_is_sorted_and_stable(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    save_history(path, {"orders": {"ORD-2", "ORD-1"}, "customers": {"CUS-1"}})
    first = path.read_text(encoding="utf-8")
    assert load_history(path) == {"orders": {"ORD-1", "ORD-2"}, "customers": {"CUS-1"}}
    save_history(path, load_history(path))
    assert path.read_text(encoding="utf-8") == first


@pytest.mark.parametrize(
    "content",
    [
        "pas du json",
        '{"version": 2, "sources": {}}',
        '{"version": 1}',
        '{"version": 1, "sources": {"o": [1]}}',
    ],
)
def test_invalid_history_file_is_rejected(tmp_path: Path, content: str) -> None:
    path = tmp_path / "history.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(HistoryError):
        load_history(path)


def test_rejected_file_is_not_recorded() -> None:
    contract = make_contract(key=["id"], check_history=True)
    frame = make_frame({"id": ["A"]})
    error = Violation(rule_id="DUP-001", line=2, column=None, value=None, message="m")
    history: dict[str, set[str]] = {}
    assert record_if_accepted(history, frame, contract, [error]) is False
    assert history == {}


def test_accepted_file_is_recorded_even_with_warnings() -> None:
    contract = make_contract(key=["id"], check_history=True)
    frame = make_frame({"id": ["A", "B"]})
    warning = Violation(rule_id="MIS-002", line=2, column="x", value="", message="m")
    history: dict[str, set[str]] = {}
    assert record_if_accepted(history, frame, contract, [warning]) is True
    assert history == {"test": {encode_key(["A"]), encode_key(["B"])}}


def test_contract_without_history_records_nothing() -> None:
    contract = make_contract(key=["id"], check_history=False)
    history: dict[str, set[str]] = {}
    assert record_if_accepted(history, make_frame({"id": ["A"]}), contract, []) is False
    assert history == {}


# --- Intégration -----------------------------------------------------------------


def expected_tuples(report: dict[str, Any], path_key: str) -> set[tuple[str, Any, Any, Any]]:
    entries = report["files"][path_key]["anomalies"]
    return {
        (e["rule_id"], e["line"], e["column"], e["value"])
        for e in entries
        if e["rule_id"] in IMPLEMENTED
    }


def actual_tuples(violations: list[Violation]) -> set[tuple[str, Any, Any, Any]]:
    return {(v.rule_id, v.line, v.column, v.value) for v in violations if v.rule_id in IMPLEMENTED}


@pytest.mark.parametrize(
    ("relative", "source"),
    [
        ("dirty/orders.csv", "orders"),
        ("dirty/orders_missing_column.csv", "orders"),
        ("dirty/customers.csv", "customers"),
        ("dirty/products.csv", "products"),
        ("clean/orders.csv", "orders"),
        ("clean/customers.csv", "customers"),
        ("clean/products.csv", "products"),
    ],
)
def test_engine_matches_expected_anomalies_for_implemented_rules(
    relative: str, source: str, references: dict[str, frozenset[str]]
) -> None:
    contracts = load_contracts(REPO_ROOT / "config" / "sources")
    report = json.loads((SAMPLES / "expected" / "anomalies.json").read_text(encoding="utf-8"))
    result = ingest_csv(SAMPLES / relative, contracts[source])
    # Sans historique : DUP-002 ne porte que sur les doublons à l'intérieur du fichier.
    violations = run_rules(result, contracts[source], known_keys=None, references=references)
    assert actual_tuples(violations) == expected_tuples(report, relative)


def test_history_detects_order_already_accepted_on_a_previous_day(
    references: dict[str, frozenset[str]],
) -> None:
    """Une commande déjà acceptée la veille est signalée par DUP-002 (historique)."""
    contracts = load_contracts(REPO_ROOT / "config" / "sources")
    result = ingest_csv(SAMPLES / "clean" / "orders.csv", contracts["orders"])
    known = {encode_key(["ORD-000001"])}
    violations = run_rules(result, contracts["orders"], known_keys=known, references=references)
    assert [(v.rule_id, v.line, v.value) for v in violations] == [("DUP-002", 2, "ORD-000001")]
