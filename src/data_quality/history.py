"""Historique des clés métier des fichiers acceptés, pour détecter les doublons entre jours.

L'historique est un fichier JSON, par source, avec la liste des clés déjà acceptées :

    {"version": 1, "sources": {"orders": ["ORD-000001", ...]}}

Seuls les fichiers sans erreur y sont ajoutés (cahier des charges, section 5.4).
Les clés composites sont encodées par :func:`data_quality.rules.base.encode_key`.
"""

from __future__ import annotations

import json
from collections.abc import Collection
from pathlib import Path
from typing import Any

import pandas as pd

from data_quality.models import SourceContract
from data_quality.rules.base import Violation, encode_key

HISTORY_VERSION = 1


class HistoryError(Exception):
    """Le fichier d'historique est illisible ou ne respecte pas le format attendu."""


def load_history(path: Path) -> dict[str, set[str]]:
    """Charge l'historique ; un fichier absent donne un historique vide."""
    if not path.exists():
        return {}
    try:
        content: Any = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HistoryError(f"historique illisible : {path}") from exc

    if not isinstance(content, dict) or content.get("version") != HISTORY_VERSION:
        raise HistoryError(f"version d'historique non prise en charge : {path}")
    sources = content.get("sources")
    if not isinstance(sources, dict):
        raise HistoryError(f"champ « sources » manquant dans l'historique : {path}")

    history: dict[str, set[str]] = {}
    for name, keys in sources.items():
        if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
            raise HistoryError(f"clés invalides pour la source « {name} » : {path}")
        history[str(name)] = set(keys)
    return history


def save_history(path: Path, history: dict[str, set[str]]) -> None:
    """Écrit l'historique trié, pour que le fichier soit identique d'une exécution à l'autre."""
    payload = {
        "version": HISTORY_VERSION,
        "sources": {name: sorted(keys) for name, keys in sorted(history.items())},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def record_if_accepted(
    history: dict[str, set[str]],
    frame: pd.DataFrame,
    contract: SourceContract,
    violations: Collection[Violation],
) -> bool:
    """Ajoute les clés du fichier à l'historique, seulement s'il est accepté.

    Renvoie ``True`` si les clés ont été enregistrées. Un fichier avec au moins une
    erreur n'est pas enregistré, pour qu'une version corrigée ne soit pas signalée
    comme doublon de sa propre version rejetée.
    """
    if not contract.check_history or not contract.key:
        return False
    if any(violation.severity == "error" for violation in violations):
        return False
    if any(name not in frame.columns for name in contract.key):
        return False

    keys = history.setdefault(contract.name, set())
    for values in frame[contract.key].itertuples(index=False, name=None):
        texts = [str(value) for value in values]
        # Une clé incomplète n'est pas enregistrée : elle ne peut pas identifier une commande.
        if all(text.strip() for text in texts):
            keys.add(encode_key(texts))
    return True
