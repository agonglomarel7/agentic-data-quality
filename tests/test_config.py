"""Tests du chargement et de la validation des contrats YAML."""

from pathlib import Path

import pytest

from data_quality.config import DEFAULT_CONTRACTS_DIR, ContractError, load_contract, load_contracts
from data_quality.models import SourceContract

REPO_ROOT = Path(__file__).resolve().parents[1]


def write_yaml(directory: Path, name: str, content: str) -> Path:
    """Écrit un fichier YAML de test et renvoie son chemin."""
    path = directory / name
    path.write_text(content, encoding="utf-8")
    return path


def test_committed_contracts_are_valid() -> None:
    """Les contrats versionnés doivent tous se charger sans erreur."""
    contracts = load_contracts(REPO_ROOT / DEFAULT_CONTRACTS_DIR)
    assert set(contracts) == {"orders", "customers", "products"}
    assert contracts["orders"].key == ["order_id"]
    assert contracts["orders"].column("unit_price").max_value is not None


def test_optional_column_is_flagged_as_not_required() -> None:
    contracts = load_contracts(REPO_ROOT / DEFAULT_CONTRACTS_DIR)
    assert contracts["orders"].column("delivery_date").required is False
    assert contracts["orders"].column("order_id").required is True


def test_valid_minimal_contract(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "minimal.yaml",
        "name: minimal\ncolumns:\n  - name: id\n    type: string\n",
    )
    contract = load_contract(path)
    assert isinstance(contract, SourceContract)
    # Les valeurs par défaut doivent s'appliquer.
    assert contract.separator == ","
    assert contract.encoding == "utf-8"
    assert contract.key == []


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    """Une faute de frappe dans le YAML doit être signalée, pas ignorée."""
    path = write_yaml(
        tmp_path,
        "typo.yaml",
        "name: typo\nseparateur: ';'\ncolumns:\n  - name: id\n    type: string\n",
    )
    with pytest.raises(ContractError, match="separateur"):
        load_contract(path)


def test_unknown_column_type_is_rejected(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "badtype.yaml",
        "name: badtype\ncolumns:\n  - name: id\n    type: float\n",
    )
    with pytest.raises(ContractError, match="type"):
        load_contract(path)


def test_duplicate_column_names_are_rejected(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "dup.yaml",
        "name: dup\ncolumns:\n  - name: id\n    type: string\n  - name: id\n    type: string\n",
    )
    with pytest.raises(ContractError, match="en double"):
        load_contract(path)


def test_key_must_reference_existing_column(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "badkey.yaml",
        "name: badkey\nkey: [absent]\ncolumns:\n  - name: id\n    type: string\n",
    )
    with pytest.raises(ContractError, match="clés? absentes|absentes du contrat"):
        load_contract(path)


def test_bounds_require_numeric_type(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "bounds.yaml",
        "name: bounds\ncolumns:\n  - name: label\n    type: string\n    min_value: 1\n",
    )
    with pytest.raises(ContractError, match="numériques"):
        load_contract(path)


def test_min_above_max_is_rejected(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "minmax.yaml",
        "name: minmax\ncolumns:\n  - name: amount\n    type: decimal\n"
        "    min_value: 10\n    max_value: 1\n",
    )
    with pytest.raises(ContractError, match="min_value"):
        load_contract(path)


def test_unknown_encoding_is_rejected(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "enc.yaml",
        "name: enc\nencoding: nimporte-quoi\ncolumns:\n  - name: id\n    type: string\n",
    )
    with pytest.raises(ContractError, match="encodage inconnu"):
        load_contract(path)


def test_separator_must_be_one_character(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path,
        "sep.yaml",
        "name: sep\nseparator: '::'\ncolumns:\n  - name: id\n    type: string\n",
    )
    with pytest.raises(ContractError, match="separator"):
        load_contract(path)


def test_invalid_yaml_is_reported_with_file_name(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, "broken.yaml", "name: [non fermé\n")
    with pytest.raises(ContractError, match="broken.yaml"):
        load_contract(path)


def test_non_mapping_root_is_rejected(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, "list.yaml", "- un\n- deux\n")
    with pytest.raises(ContractError, match="objet YAML"):
        load_contract(path)


def test_missing_contract_file_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="introuvable"):
        load_contract(tmp_path / "absent.yaml")


def test_missing_contracts_directory_is_reported(tmp_path: Path) -> None:
    with pytest.raises(ContractError, match="dossier de contrats introuvable"):
        load_contracts(tmp_path / "absent")


def test_duplicate_source_names_are_rejected(tmp_path: Path) -> None:
    body = "name: same\ncolumns:\n  - name: id\n    type: string\n"
    write_yaml(tmp_path, "a.yaml", body)
    write_yaml(tmp_path, "b.yaml", body)
    with pytest.raises(ContractError, match="en double"):
        load_contracts(tmp_path)
