"""Tests du générateur de jeux fictifs et de la liste d'anomalies attendues."""

import csv
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from data_quality.synthetic import SEVERITY, generate

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = REPO_ROOT / "data" / "samples"


def read_rows(path: Path) -> list[dict[str, str]]:
    """Lit un CSV en lignes de données (l'en-tête est utilisé pour les clés)."""
    # newline="" laisse le module csv gérer les retours à la ligne des valeurs entre guillemets.
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any]]:
    """Génère une seule fois le jeu de 2 000 commandes pour tous les tests du module."""
    # Un dossier temporaire par module : aucun fichier n'est écrit dans data/samples.
    out_dir = tmp_path_factory.mktemp("samples")
    report = generate(out_dir, seed=42, order_count=2000)
    return out_dir, report


def test_generation_is_deterministic(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    generate(first, seed=7, order_count=300)
    generate(second, seed=7, order_count=300)

    files = sorted(path.relative_to(first) for path in first.rglob("*") if path.is_file())
    assert files, "aucun fichier généré"
    for relative in files:
        assert (first / relative).read_bytes() == (second / relative).read_bytes(), relative


def test_committed_samples_match_generator(tmp_path: Path) -> None:
    """Les fichiers versionnés doivent rester reproductibles à partir de la graine."""
    generate(tmp_path, seed=42, order_count=2000)

    # La notice README.md n'est pas générée : on ne compare que les fichiers produits.
    committed = sorted(
        path.relative_to(SAMPLES_DIR)
        for path in SAMPLES_DIR.rglob("*")
        if path.is_file() and path.name != "README.md"
    )
    regenerated = sorted(
        path.relative_to(tmp_path) for path in tmp_path.rglob("*") if path.is_file()
    )
    assert committed == regenerated
    for relative in committed:
        assert (SAMPLES_DIR / relative).read_bytes() == (tmp_path / relative).read_bytes(), relative


def test_clean_orders_respect_business_rules(generated: tuple[Path, dict[str, Any]]) -> None:
    """Vérifie, sur le jeu propre, les invariants que les règles BUS-* doivent faire respecter."""
    out_dir, _ = generated
    customers = {row["customer_id"] for row in read_rows(out_dir / "clean" / "customers.csv")}
    products = {row["product_id"] for row in read_rows(out_dir / "clean" / "products.csv")}

    for row in read_rows(out_dir / "clean" / "orders.csv"):
        quantity = int(row["quantity"])
        assert quantity > 0
        assert Decimal(row["total_amount"]) == quantity * Decimal(row["unit_price"])
        assert date_order_before(row["order_date"], row["delivery_date"])
        assert row["customer_id"] in customers
        assert row["product_id"] in products
        assert all(row[column] for column in row), row


def date_order_before(order_date: str, delivery_date: str) -> bool:
    return order_date <= delivery_date  # dates ISO : comparaison lexicographique valide


def test_clean_files_have_no_expected_anomalies(generated: tuple[Path, dict[str, Any]]) -> None:
    _, report = generated
    for path, entry in report["files"].items():
        if path.startswith("clean/"):
            assert entry["anomalies"] == [], path


def test_every_rule_is_covered_by_a_dirty_file(generated: tuple[Path, dict[str, Any]]) -> None:
    _, report = generated
    covered = {
        anomaly["rule_id"]
        for path, entry in report["files"].items()
        if path.startswith("dirty/")
        for anomaly in entry["anomalies"]
    }
    assert covered == set(SEVERITY), f"règles non couvertes : {set(SEVERITY) - covered}"


def test_expected_severities_match_specification(generated: tuple[Path, dict[str, Any]]) -> None:
    _, report = generated
    for entry in report["files"].values():
        for anomaly in entry["anomalies"]:
            assert anomaly["severity"] == SEVERITY[anomaly["rule_id"]]


def test_expected_anomalies_point_to_the_injected_values(
    generated: tuple[Path, dict[str, Any]],
) -> None:
    """Chaque anomalie attendue doit correspondre à la valeur réelle de sa ligne."""
    out_dir, report = generated
    for path, entry in report["files"].items():
        if entry["anomalies"] == []:
            continue
        rows = read_rows(out_dir / path)
        for anomaly in entry["anomalies"]:
            if anomaly["line"] is None:
                # Anomalie de niveau fichier : la colonne doit être absente de l'en-tête.
                assert anomaly["column"] not in rows[0], path
                continue
            index = anomaly["line"] - 2  # ligne 1 = en-tête
            row = rows[index]
            if anomaly["column"] is None:
                # Doublon exact : la ligne doit être identique à une ligne précédente.
                assert row in rows[:index], path
            else:
                assert row[anomaly["column"]] == anomaly["value"], (path, anomaly)


def test_dirty_orders_missing_total_column_is_the_only_schema_error(
    generated: tuple[Path, dict[str, Any]],
) -> None:
    _, report = generated
    entry = report["files"]["dirty/orders_missing_column.csv"]
    assert [a["rule_id"] for a in entry["anomalies"]] == ["SCH-001"]
    assert entry["anomalies"][0]["column"] == "total_amount"


def test_expected_file_is_valid_json(generated: tuple[Path, dict[str, Any]]) -> None:
    out_dir, _ = generated
    parsed = json.loads((out_dir / "expected" / "anomalies.json").read_text(encoding="utf-8"))
    assert parsed["seed"] == 42
    assert parsed["order_count"] == 2000


def test_order_count_below_minimum_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        generate(tmp_path, order_count=10)
