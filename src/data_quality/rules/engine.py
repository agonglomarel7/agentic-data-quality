"""Moteur d'exécution des règles sur une source ingérée.

Le moteur appelle chaque famille de règles, puis trie les anomalies de façon
stable : deux exécutions sur les mêmes données donnent exactement la même liste.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

from data_quality.ingestion import IngestionResult
from data_quality.models import SourceContract
from data_quality.rules.base import Violation
from data_quality.rules.business import (
    check_delivery_order,
    check_price_bounds,
    check_quantity,
    check_references,
    check_totals,
)
from data_quality.rules.duplicates import (
    check_exact_duplicates,
    check_history_duplicates,
    check_key_duplicates,
)
from data_quality.rules.format import check_dates, check_emails, check_number_format
from data_quality.rules.missing import check_missing
from data_quality.rules.schema import check_structure, check_types


def run_rules(
    result: IngestionResult,
    contract: SourceContract,
    known_keys: Collection[str] | None = None,
    references: Mapping[str, Collection[str]] | None = None,
) -> list[Violation]:
    """Exécute toutes les règles et renvoie les anomalies triées.

    ``known_keys`` : clés déjà présentes dans l'historique des fichiers acceptés.
    ``references`` : valeurs de clé des référentiels cités par le contrat (BUS-004, BUS-005).
    Si le contrat cite un référentiel absent de ce mapping, une erreur est levée.
    """
    frame = result.frame

    # Les doublons sont enchaînés : une ligne déjà signalée n'est pas signalée une seconde fois.
    exact, exact_rows = check_exact_duplicates(frame)
    in_file, in_file_rows = check_key_duplicates(frame, contract, skip=exact_rows)
    history = check_history_duplicates(frame, contract, known_keys, skip=exact_rows | in_file_rows)

    violations = [
        *check_structure(result.missing_columns, contract),
        *check_types(frame, contract),
        *check_missing(frame, contract),
        *check_dates(frame, contract),
        *check_number_format(frame, contract),
        *check_emails(frame, contract),
        *exact,
        *in_file,
        *history,
        *check_quantity(frame, contract),
        *check_totals(frame, contract),
        *check_delivery_order(frame, contract),
        *check_references(frame, contract, references or {}),
        *check_price_bounds(frame, contract),
    ]
    # Tri par ligne (anomalies de fichier en premier), puis règle, puis colonne.
    return sorted(violations, key=lambda v: (v.line or 0, v.rule_id, v.column or ""))
