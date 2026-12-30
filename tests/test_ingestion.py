"""Tests de l'ingestion : lecture brute, empreinte et cas d'erreur."""

import hashlib
from pathlib import Path

import pytest

from data_quality.config import load_contracts
from data_quality.ingestion import IngestionError, compute_sha256, ingest_csv
from data_quality.models import SourceContract

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "data" / "samples"


@pytest.fixture(scope="module")
def contracts() -> dict[str, SourceContract]:
    """Charge une fois les contrats versionnés pour tous les tests du module."""
    return load_contracts(REPO_ROOT / "config" / "sources")


def orders_contract(contracts: dict[str, SourceContract]) -> SourceContract:
    return contracts["orders"]


def test_clean_orders_are_read_as_raw_strings(contracts: dict[str, SourceContract]) -> None:
    result = ingest_csv(SAMPLES / "clean" / "orders.csv", orders_contract(contracts))
    assert len(result.frame) == 2000
    assert result.missing_columns == ()
    # Toutes les valeurs doivent rester du texte : c'est aux règles de typer les valeurs.
    assert all(isinstance(value, str) for value in result.frame.iloc[0])
    assert result.frame.iloc[0]["order_id"] == "ORD-000001"


def test_sha256_matches_independent_computation(contracts: dict[str, SourceContract]) -> None:
    path = SAMPLES / "dirty" / "orders.csv"
    result = ingest_csv(path, orders_contract(contracts))
    assert result.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert compute_sha256(path) == result.sha256


def test_source_file_is_not_modified(contracts: dict[str, SourceContract], tmp_path: Path) -> None:
    """L'ingestion ne doit jamais écrire dans le fichier source."""
    source = tmp_path / "orders.csv"
    source.write_bytes((SAMPLES / "dirty" / "orders.csv").read_bytes())
    before = source.read_bytes()
    ingest_csv(source, orders_contract(contracts))
    assert source.read_bytes() == before


def test_empty_cells_stay_empty_strings(
    contracts: dict[str, SourceContract], tmp_path: Path
) -> None:
    path = tmp_path / "orders.csv"
    path.write_text(
        "order_id,order_date,customer_id,product_id,quantity,unit_price,total_amount,delivery_date\n"
        "ORD-1,2026-01-02,,PRD-1,2,1.00,2.00,\n",
        encoding="utf-8",
    )
    frame = ingest_csv(path, orders_contract(contracts)).frame
    assert frame.iloc[0]["customer_id"] == ""
    assert frame.iloc[0]["delivery_date"] == ""


def test_decimal_comma_is_kept_as_written(contracts: dict[str, SourceContract]) -> None:
    """Un montant mal formé doit arriver tel quel aux règles, pour produire FMT-002."""
    result = ingest_csv(SAMPLES / "dirty" / "orders.csv", orders_contract(contracts))
    assert any("," in value for value in result.frame["unit_price"])


def test_missing_column_is_reported_not_raised(contracts: dict[str, SourceContract]) -> None:
    """Une colonne absente est signalée au rapport (SCH-001), elle ne bloque pas la lecture."""
    result = ingest_csv(SAMPLES / "dirty" / "orders_missing_column.csv", orders_contract(contracts))
    assert result.missing_columns == ("total_amount",)
    assert "total_amount" not in result.frame.columns


def test_empty_file_is_rejected(contracts: dict[str, SourceContract], tmp_path: Path) -> None:
    path = tmp_path / "vide.csv"
    path.write_bytes(b"")
    with pytest.raises(IngestionError, match="fichier vide"):
        ingest_csv(path, orders_contract(contracts))


def test_whitespace_only_file_is_rejected(
    contracts: dict[str, SourceContract], tmp_path: Path
) -> None:
    path = tmp_path / "blancs.csv"
    path.write_bytes(b"   \n\n  ")
    with pytest.raises(IngestionError, match="fichier vide"):
        ingest_csv(path, orders_contract(contracts))


def test_missing_file_is_rejected(contracts: dict[str, SourceContract], tmp_path: Path) -> None:
    with pytest.raises(IngestionError, match="introuvable"):
        ingest_csv(tmp_path / "absent.csv", orders_contract(contracts))


def test_wrong_encoding_is_reported_clearly(
    contracts: dict[str, SourceContract], tmp_path: Path
) -> None:
    """Un fichier latin-1 lu comme UTF-8 doit donner un message clair, sans trace brute."""
    path = tmp_path / "latin.csv"
    path.write_bytes("order_id,customer_id\nORD-1,Hélène\n".encode("latin-1"))
    contract = contracts["customers"].model_copy(update={"encoding": "utf-8"})
    with pytest.raises(IngestionError, match="encodage utf-8 invalide"):
        ingest_csv(path, contract)


def test_utf8_bom_is_removed_from_header(
    contracts: dict[str, SourceContract], tmp_path: Path
) -> None:
    """Le BOM ajouté par certains outils ne doit pas renommer la première colonne."""
    path = tmp_path / "bom.csv"
    path.write_bytes(
        "\ufeffcustomer_id,name,email,country\nCUS-1,Ana,ana@example.com,FR\n".encode()
    )
    result = ingest_csv(path, contracts["customers"])
    assert result.frame.columns[0] == "customer_id"
    assert result.missing_columns == ()


def test_duplicate_header_is_rejected(contracts: dict[str, SourceContract], tmp_path: Path) -> None:
    path = tmp_path / "doublon.csv"
    path.write_text("customer_id,customer_id,name\nCUS-1,CUS-1,Ana\n", encoding="utf-8")
    with pytest.raises(IngestionError, match="en double"):
        ingest_csv(path, contracts["customers"])


def test_separator_comes_from_contract(
    contracts: dict[str, SourceContract], tmp_path: Path
) -> None:
    path = tmp_path / "semicolon.csv"
    path.write_text("customer_id;name\nCUS-1;Ana\n", encoding="utf-8")
    contract = contracts["customers"].model_copy(update={"separator": ";"})
    result = ingest_csv(path, contract)
    assert list(result.frame.columns) == ["customer_id", "name"]
    assert result.frame.iloc[0]["name"] == "Ana"


def test_row_numbering_matches_physical_lines(contracts: dict[str, SourceContract]) -> None:
    """Le premier index de données correspond à la ligne 2 du fichier (l'en-tête est la ligne 1)."""
    result = ingest_csv(SAMPLES / "dirty" / "customers.csv", contracts["customers"])
    # Le client sans nom est ligne 56 dans expected/anomalies.json : index 54 côté DataFrame.
    assert result.frame.iloc[54]["name"] == ""
