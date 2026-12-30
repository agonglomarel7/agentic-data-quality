"""Tests des règles SCH-001, SCH-002, MIS-001 et MIS-002.

Deux niveaux : des tests unitaires sur de petites tables en mémoire, et un test
d'intégration qui compare le moteur au fichier des anomalies attendues.
"""

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from data_quality.config import load_contracts
from data_quality.ingestion import IngestionResult, ingest_csv
from data_quality.models import SourceContract
from data_quality.rules.base import RULE_SEVERITY, Violation, data_line
from data_quality.rules.engine import run_rules
from data_quality.rules.missing import check_missing
from data_quality.rules.schema import check_structure, check_types

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "data" / "samples"
SCOPE = {"SCH-001", "SCH-002", "MIS-001", "MIS-002"}


def make_contract(columns: list[dict[str, Any]]) -> SourceContract:
    """Construit un contrat minimal pour les tests unitaires."""
    return SourceContract.model_validate({"name": "test", "columns": columns})


def make_frame(data: dict[str, list[str]]) -> pd.DataFrame:
    """Construit un DataFrame de chaînes, comme le fait l'ingestion."""
    return pd.DataFrame(data, dtype=str)


# --- SCH-001 : colonnes absentes -------------------------------------------------


def test_missing_required_column_gives_sch001_at_file_level() -> None:
    contract = make_contract([{"name": "id", "type": "string"}])
    violations = check_structure(["id"], contract)
    assert [(v.rule_id, v.line, v.column) for v in violations] == [("SCH-001", None, "id")]


def test_missing_optional_column_is_not_an_error() -> None:
    contract = make_contract(
        [{"name": "id", "type": "string"}, {"name": "note", "type": "string", "required": False}]
    )
    assert check_structure(["note"], contract) == []


# --- SCH-002 : valeur non numérique ----------------------------------------------


@pytest.mark.parametrize("value", ["abc", "n/a", "--"])
def test_non_numeric_text_in_integer_column_gives_sch002(value: str) -> None:
    contract = make_contract([{"name": "qty", "type": "integer"}])
    violations = check_types(make_frame({"qty": ["3", value]}), contract)
    assert [(v.rule_id, v.line, v.value) for v in violations] == [("SCH-002", 3, value)]


def test_decimal_with_comma_is_left_to_fmt002() -> None:
    """« 12,50 » ressemble à un nombre : SCH-002 ne doit pas le signaler."""
    contract = make_contract([{"name": "price", "type": "decimal"}])
    assert check_types(make_frame({"price": ["12,50"]}), contract) == []


def test_integer_with_decimal_point_is_left_to_fmt002() -> None:
    contract = make_contract([{"name": "qty", "type": "integer"}])
    assert check_types(make_frame({"qty": ["12.0"]}), contract) == []


def test_negative_and_signed_numbers_are_valid() -> None:
    contract = make_contract([{"name": "qty", "type": "integer"}])
    assert check_types(make_frame({"qty": ["-3", "+7", "0"]}), contract) == []


def test_empty_cell_is_not_a_type_error() -> None:
    """Une cellule vide relève de MIS-001 / MIS-002, pas de SCH-002."""
    contract = make_contract([{"name": "qty", "type": "integer"}])
    assert check_types(make_frame({"qty": [""]}), contract) == []


def test_text_columns_are_not_type_checked() -> None:
    contract = make_contract([{"name": "label", "type": "string"}])
    assert check_types(make_frame({"label": ["abc"]}), contract) == []


# --- MIS-001 / MIS-002 : valeurs manquantes --------------------------------------


def test_blank_required_cell_gives_mis001_error() -> None:
    contract = make_contract([{"name": "id", "type": "string"}])
    violations = check_missing(make_frame({"id": ["A", "  "]}), contract)
    assert [(v.rule_id, v.line, v.column) for v in violations] == [("MIS-001", 3, "id")]
    assert violations[0].severity == "error"


def test_blank_optional_cell_gives_mis002_warning() -> None:
    contract = make_contract([{"name": "note", "type": "string", "required": False}])
    violations = check_missing(make_frame({"note": [""]}), contract)
    assert [v.rule_id for v in violations] == ["MIS-002"]
    assert violations[0].severity == "warning"


def test_absent_column_is_not_checked_for_missing_values() -> None:
    """Une colonne absente est traitée par SCH-001, pas par MIS-001."""
    contract = make_contract([{"name": "id", "type": "string"}])
    assert check_missing(make_frame({"other": [""]}), contract) == []


# --- Socle commun ----------------------------------------------------------------


def test_severity_comes_from_the_rule_table() -> None:
    violation = Violation(rule_id="MIS-002", line=2, column="x", value="", message="m")
    assert violation.severity == RULE_SEVERITY["MIS-002"] == "warning"


def test_line_numbering_counts_header_as_line_one() -> None:
    assert data_line(0) == 2
    assert data_line(54) == 56


def test_violation_dict_has_report_fields() -> None:
    violation = Violation(rule_id="SCH-001", line=None, column="id", value=None, message="m")
    assert set(violation.to_dict()) == {"rule_id", "severity", "line", "column", "value", "message"}


def test_engine_output_is_deterministic_and_sorted(
    tmp_path: Path, references: dict[str, frozenset[str]]
) -> None:
    contracts = load_contracts(REPO_ROOT / "config" / "sources")
    path = tmp_path / "orders.csv"
    path.write_text(
        "order_id,order_date,customer_id,product_id,quantity,unit_price,total_amount,delivery_date\n"
        ",2026-01-02,,PRD-1,abc,1.00,2.00,\n",
        encoding="utf-8",
    )
    result = ingest_csv(path, contracts["orders"])
    first = run_rules(result, contracts["orders"], references=references)
    second = run_rules(result, contracts["orders"], references=references)
    assert first == second
    assert [v.line for v in first] == sorted(v.line or 0 for v in first)


# --- Intégration : moteur contre le fichier attendu ------------------------------


def expected_tuples(report: dict[str, Any], path_key: str) -> set[tuple[str, Any, Any, Any]]:
    """Anomalies attendues du jeu fictif, restreintes au périmètre de cette étape."""
    entries = report["files"][path_key]["anomalies"]
    return {
        (e["rule_id"], e["line"], e["column"], e["value"]) for e in entries if e["rule_id"] in SCOPE
    }


def actual_tuples(violations: list[Violation]) -> set[tuple[str, Any, Any, Any]]:
    return {(v.rule_id, v.line, v.column, v.value) for v in violations if v.rule_id in SCOPE}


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
def test_engine_matches_expected_anomalies(
    relative: str, source: str, references: dict[str, frozenset[str]]
) -> None:
    contracts = load_contracts(REPO_ROOT / "config" / "sources")
    report = json.loads((SAMPLES / "expected" / "anomalies.json").read_text(encoding="utf-8"))
    result = ingest_csv(SAMPLES / relative, contracts[source])
    violations = run_rules(result, contracts[source], references=references)
    assert actual_tuples(violations) == expected_tuples(report, relative)


def test_clean_samples_produce_no_scope_violation(references: dict[str, frozenset[str]]) -> None:
    contracts = load_contracts(REPO_ROOT / "config" / "sources")
    for source in ("orders", "customers", "products"):
        result: IngestionResult = ingest_csv(SAMPLES / "clean" / f"{source}.csv", contracts[source])
        assert actual_tuples(run_rules(result, contracts[source], references=references)) == set()
