"""Chargement des contrats de données depuis les fichiers YAML.

Chaque source a son fichier dans ``config/sources/`` (par exemple ``orders.yaml``).
Toute erreur de configuration est signalée par :class:`ContractError`, avec un
message en français qui indique le fichier fautif.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from data_quality.models import SourceContract

# Dossier par défaut des contrats, relatif à la racine du projet.
DEFAULT_CONTRACTS_DIR = Path("config") / "sources"


class ContractError(Exception):
    """Un contrat est absent, mal formé ou incohérent."""


def load_contract(path: Path) -> SourceContract:
    """Charge et valide un contrat depuis un fichier YAML."""
    if not path.is_file():
        raise ContractError(f"contrat introuvable : {path}")

    try:
        content: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ContractError(f"YAML invalide dans {path.name} : {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ContractError(f"{path.name} n'est pas encodé en UTF-8") from exc

    # Un fichier vide ou une liste à la racine ne décrit pas un contrat.
    if not isinstance(content, dict):
        raise ContractError(f"{path.name} doit contenir un objet YAML à la racine")

    try:
        return SourceContract.model_validate(content)
    except ValidationError as exc:
        # On ne garde que le premier message : il suffit pour corriger le fichier.
        first = exc.errors()[0]
        location = ".".join(str(part) for part in first["loc"]) or "contrat"
        raise ContractError(f"{path.name} : {location} : {first['msg']}") from exc


def load_contracts(directory: Path = DEFAULT_CONTRACTS_DIR) -> dict[str, SourceContract]:
    """Charge tous les contrats d'un dossier, indexés par nom de source."""
    if not directory.is_dir():
        raise ContractError(f"dossier de contrats introuvable : {directory}")

    contracts: dict[str, SourceContract] = {}
    # Tri pour un ordre de chargement stable, donc des messages d'erreur reproductibles.
    for path in sorted(directory.glob("*.yaml")):
        contract = load_contract(path)
        if contract.name in contracts:
            raise ContractError(f"nom de source en double : « {contract.name} » ({path.name})")
        contracts[contract.name] = contract
    return contracts
