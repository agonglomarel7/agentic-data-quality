"""Moteur d'exécution des règles sur une source ingérée.

Le moteur appelle chaque famille de règles, puis trie les anomalies de façon
stable : deux exécutions sur les mêmes données donnent exactement la même liste.
"""

from __future__ import annotations

from data_quality.ingestion import IngestionResult
from data_quality.models import SourceContract
from data_quality.rules.base import Violation
from data_quality.rules.missing import check_missing
from data_quality.rules.schema import check_structure, check_types


def run_rules(result: IngestionResult, contract: SourceContract) -> list[Violation]:
    """Exécute les règles disponibles et renvoie les anomalies triées.

    Les règles à venir (FMT, DUP, BUS) s'ajouteront ici, sans changer l'appelant.
    """
    violations = [
        *check_structure(result.missing_columns, contract),
        *check_types(result.frame, contract),
        *check_missing(result.frame, contract),
    ]
    # Tri par ligne (anomalies de fichier en premier), puis règle, puis colonne.
    return sorted(violations, key=lambda v: (v.line or 0, v.rule_id, v.column or ""))
