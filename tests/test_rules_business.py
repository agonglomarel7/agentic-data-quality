"""Tests des règles métier BUS-001 à BUS-006 et de l'intégration complète.

L'intégration vérifie le critère 1 : toutes les anomalies injectées sont détectées
et le jeu propre ne produit aucune anomalie.
"""

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from pydantic import ValidationError

from data_quality.config import load_contracts
from data_quality.ingestion import ingest_csv
from data_quality.models import SourceContract
from data_quality.rules.base import RULE_SEVERITY, Violation
from data_quality.rules.business import (
    MissingReferenceError,
    check_delivery_order,
    check_price_bounds,
    check_quantity,
    check_references,
    check_totals,
    collect_reference_keys,
)
from data_quality.rules.engine import run_rules

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "data" / "samples"


def make_contract(**extra: Any) -> SourceContract:
    """Contrat de commandes minimal, avec les rôles et bornes utiles aux règles BUS."""
    columns: list[dict[str, Any]] = [
        {"name": "order_id", "type": "string"},
        {"name": "order_date", "type": "date"},
        {"name": "customer_id", "type": "string"},
        {"name": "quantity", "type": "integer"},
        {"name": "unit_price", "type": "decimal", "min_value": 1.00, "max_value": 5000.00},
        {"name": "total_amount", "type": "decimal"},
        {"name": "delivery_date", "type": "date", "required": False},
    ]
    business = {
        "quantity": "quantity",
        "unit_price": "unit_price",
        "total": "total_amount",
        "order_date": "order_date",
        "delivery_date": "delivery_date",
    }
    base: dict[str, Any] = {
        "name": "orders",
        "key": ["order_id"],
        "columns": columns,
        "business": business,
    }
    base.update(extra)
    return SourceContract.model_validate(base)


def frame(data: dict[str, list[str]]) -> pd.DataFrame:
    return pd.DataFrame(data, dtype=str)


def row(**values: str) -> pd.DataFrame:
    """Une ligne de commande valide, modifiable par les arguments nommés."""
    base = {
        "order_id": "ORD-1",
        "order_date": "2026-01-10",
        "customer_id": "CUS-1",
        "quantity": "2",
        "unit_price": "10.00",
        "total_amount": "20.00",
        "delivery_date": "2026-01-12",
    }
    base.update(values)
    return frame({key: [value] for key, value in base.items()})


# --- BUS-001 : quantité ----------------------------------------------------------


@pytest.mark.parametrize("quantity", ["0", "-3"])
def test_non_positive_quantity_gives_bus001(quantity: str) -> None:
    violations = check_quantity(row(quantity=quantity), make_contract())
    assert [(v.rule_id, v.value) for v in violations] == [("BUS-001", quantity)]


def test_positive_quantity_and_text_are_not_bus001() -> None:
    assert check_quantity(row(quantity="1"), make_contract()) == []
    # « abc » relève de SCH-002, pas de BUS-001.
    assert check_quantity(row(quantity="abc"), make_contract()) == []


# --- BUS-002 : total -------------------------------------------------------------


def test_total_matching_quantity_times_price_is_accepted() -> None:
    assert check_totals(row(), make_contract()) == []


def test_total_within_one_cent_is_tolerated() -> None:
    assert check_totals(row(total_amount="20.01"), make_contract()) == []


def test_total_off_by_more_than_one_cent_gives_bus002() -> None:
    violations = check_totals(row(total_amount="21.00"), make_contract())
    assert [(v.rule_id, v.column) for v in violations] == [("BUS-002", "total_amount")]


def test_total_is_not_compared_when_an_operand_is_malformed() -> None:
    """Un prix mal formé (virgule) empêche la comparaison : FMT-002 le signale déjà."""
    assert check_totals(row(unit_price="10,00", total_amount="999.00"), make_contract()) == []


# --- BUS-003 : dates -------------------------------------------------------------


def test_delivery_before_order_gives_bus003() -> None:
    violations = check_delivery_order(row(delivery_date="2026-01-09"), make_contract())
    assert [(v.rule_id, v.column) for v in violations] == [("BUS-003", "delivery_date")]


def test_same_day_delivery_is_accepted() -> None:
    assert check_delivery_order(row(delivery_date="2026-01-10"), make_contract()) == []


def test_blank_or_invalid_dates_are_not_compared() -> None:
    assert check_delivery_order(row(delivery_date=""), make_contract()) == []
    assert check_delivery_order(row(order_date="31/02/2026"), make_contract()) == []


# --- BUS-004 / BUS-005 : référentiels --------------------------------------------


def contract_with_reference() -> SourceContract:
    return make_contract(
        references=[{"column": "customer_id", "source": "customers", "rule_id": "BUS-004"}]
    )


def test_unknown_reference_gives_bus004_with_reference_name() -> None:
    refs = {"customers": frozenset({"CUS-1"})}
    violations = check_references(row(customer_id="CUS-9"), contract_with_reference(), refs)
    assert [(v.rule_id, v.value) for v in violations] == [("BUS-004", "CUS-9")]
    assert "customers" in violations[0].message


def test_known_and_blank_references_are_accepted() -> None:
    refs = {"customers": frozenset({"CUS-1"})}
    assert check_references(row(), contract_with_reference(), refs) == []
    assert check_references(row(customer_id=""), contract_with_reference(), refs) == []


def test_missing_reference_source_stops_the_run() -> None:
    """Sans référentiel, tout serait signalé à tort : l'exécution doit échouer clairement."""
    with pytest.raises(MissingReferenceError, match="customers"):
        check_references(row(), contract_with_reference(), {})


def test_product_reference_uses_bus005() -> None:
    contract = make_contract(
        references=[{"column": "customer_id", "source": "products", "rule_id": "BUS-005"}]
    )
    violations = check_references(row(customer_id="PRD-9"), contract, {"products": frozenset()})
    assert [v.rule_id for v in violations] == ["BUS-005"]


def test_reference_keys_are_stripped_and_need_a_single_column_key() -> None:
    customers = make_contract(name="customers", key=["order_id"])
    assert collect_reference_keys(frame({"order_id": [" A ", ""]}), customers) == frozenset({"A"})
    composite = make_contract(name="x", key=["order_id", "customer_id"])
    with pytest.raises(ValueError, match="clé d'une colonne"):
        collect_reference_keys(frame({"order_id": ["A"]}), composite)


# --- BUS-006 : bornes du prix ----------------------------------------------------


@pytest.mark.parametrize("price", ["1.00", "5000.00", "10.00"])
def test_prices_within_inclusive_bounds_are_accepted(price: str) -> None:
    assert check_price_bounds(row(unit_price=price), make_contract()) == []


@pytest.mark.parametrize("price", ["0.99", "5000.01", "7500.00"])
def test_prices_outside_bounds_give_bus006_warning(price: str) -> None:
    violations = check_price_bounds(row(unit_price=price), make_contract())
    assert [v.rule_id for v in violations] == ["BUS-006"]
    assert violations[0].severity == "warning"


# --- Déclaration des rôles dans le contrat ---------------------------------------


def test_role_citing_unknown_column_is_rejected() -> None:
    with pytest.raises(ValidationError, match="absentes du contrat"):
        make_contract(business={"quantity": "inconnue"})


def test_reference_rule_id_must_be_bus004_or_bus005() -> None:
    with pytest.raises(ValidationError):
        make_contract(references=[{"column": "customer_id", "source": "x", "rule_id": "BUS-001"}])


# --- Intégration : les quinze règles ---------------------------------------------


def expected_tuples(report: dict[str, Any], path_key: str) -> set[tuple[str, Any, Any, Any]]:
    entries = report["files"][path_key]["anomalies"]
    return {(e["rule_id"], e["line"], e["column"], e["value"]) for e in entries}


def actual_tuples(violations: list[Violation]) -> set[tuple[str, Any, Any, Any]]:
    return {(v.rule_id, v.line, v.column, v.value) for v in violations}


@pytest.fixture(scope="module")
def all_contracts() -> dict[str, SourceContract]:
    return load_contracts(REPO_ROOT / "config" / "sources")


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
def test_all_injected_anomalies_are_detected_and_nothing_else(
    relative: str,
    source: str,
    all_contracts: dict[str, SourceContract],
    references: dict[str, frozenset[str]],
) -> None:
    """Critère 1 : détection de 100 % des anomalies injectées, aucun faux positif."""
    report = json.loads((SAMPLES / "expected" / "anomalies.json").read_text(encoding="utf-8"))
    result = ingest_csv(SAMPLES / relative, all_contracts[source])
    violations = run_rules(result, all_contracts[source], references=references)
    assert actual_tuples(violations) == expected_tuples(report, relative)


def test_every_rule_identifier_is_exercised_by_the_samples(
    all_contracts: dict[str, SourceContract],
    references: dict[str, frozenset[str]],
) -> None:
    """Chaque règle du catalogue doit être déclenchée au moins une fois par les jeux fictifs."""
    fired: set[str] = set()
    for relative, source in [
        ("dirty/orders.csv", "orders"),
        ("dirty/orders_missing_column.csv", "orders"),
        ("dirty/customers.csv", "customers"),
        ("dirty/products.csv", "products"),
    ]:
        result = ingest_csv(SAMPLES / relative, all_contracts[source])
        fired |= {
            v.rule_id for v in run_rules(result, all_contracts[source], references=references)
        }
    assert fired == set(RULE_SEVERITY)


def test_orders_without_references_fail_loudly(all_contracts: dict[str, SourceContract]) -> None:
    result = ingest_csv(SAMPLES / "clean" / "orders.csv", all_contracts["orders"])
    with pytest.raises(MissingReferenceError):
        run_rules(result, all_contracts["orders"])
