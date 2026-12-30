"""Règles de doublons : DUP-001 (ligne exacte), DUP-002 (clé métier).

- DUP-001 : une ligne identique à une ligne précédente du fichier (erreur).
- DUP-002 : une clé métier déjà vue plus haut dans le fichier, ou déjà présente
  dans l'historique des fichiers acceptés (erreur).

Règles de précédence (cahier des charges, section 5.4) :
- la première occurrence d'une clé n'est jamais signalée ;
- une ligne déjà signalée par DUP-001 n'est pas aussi signalée par DUP-002.

Chaque fonction renvoie aussi les index des lignes signalées, pour que la
règle suivante puisse les ignorer.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator

import pandas as pd

from data_quality.models import SourceContract
from data_quality.rules.base import Violation, data_line, encode_key


def check_exact_duplicates(frame: pd.DataFrame) -> tuple[list[Violation], set[int]]:
    """DUP-001 : signale chaque ligne identique à une ligne qui la précède."""
    # keep="first" : la première occurrence est gardée, les suivantes sont des doublons.
    mask = frame.duplicated(keep="first")
    flagged = {int(index) for index in frame.index[mask]}
    violations = [
        Violation(
            rule_id="DUP-001",
            line=data_line(index),
            column=None,
            value=None,
            message="ligne identique à une ligne précédente du fichier",
        )
        for index in sorted(flagged)
    ]
    return violations, flagged


def _iter_complete_keys(frame: pd.DataFrame, key: list[str]) -> Iterator[tuple[int, list[str]]]:
    """Parcourt les lignes dont la clé est complète, en renvoyant leur index et leurs valeurs."""
    columns = [frame[name] for name in key]
    for index, *values in zip(frame.index, *columns, strict=True):
        texts = [str(value) for value in values]
        # Une clé incomplète relève de MIS-001 ; elle ne peut pas être comparée.
        if any(text.strip() == "" for text in texts):
            continue
        yield int(index), texts


def _key_column_label(key: list[str]) -> str:
    """Nom de colonne affiché pour une clé : le nom seul, ou la liste des colonnes."""
    return key[0] if len(key) == 1 else " + ".join(key)


def check_key_duplicates(
    frame: pd.DataFrame,
    contract: SourceContract,
    skip: set[int],
) -> tuple[list[Violation], set[int]]:
    """DUP-002 : signale chaque clé déjà vue plus haut dans le même fichier."""
    if not contract.key or any(name not in frame.columns for name in contract.key):
        return [], set()

    seen: set[str] = set()
    violations: list[Violation] = []
    flagged: set[int] = set()
    for index, texts in _iter_complete_keys(frame, contract.key):
        encoded = encode_key(texts)
        # Toute clé est mémorisée, même si la ligne est ignorée : elle reste une « première vue ».
        if encoded in seen and index not in skip:
            flagged.add(index)
            violations.append(
                Violation(
                    rule_id="DUP-002",
                    line=data_line(index),
                    column=_key_column_label(contract.key),
                    value=" | ".join(texts),
                    message="clé métier déjà présente plus haut dans le fichier",
                )
            )
        seen.add(encoded)
    return violations, flagged


def check_history_duplicates(
    frame: pd.DataFrame,
    contract: SourceContract,
    known_keys: Collection[str] | None,
    skip: set[int],
) -> list[Violation]:
    """DUP-002 : signale chaque clé déjà présente dans l'historique des fichiers acceptés."""
    # Sans historique, ou si le contrat ne compare pas à l'historique, il n'y a rien à faire.
    if known_keys is None or not contract.check_history or not contract.key:
        return []
    if any(name not in frame.columns for name in contract.key):
        return []

    violations: list[Violation] = []
    for index, texts in _iter_complete_keys(frame, contract.key):
        if encode_key(texts) in known_keys and index not in skip:
            violations.append(
                Violation(
                    rule_id="DUP-002",
                    line=data_line(index),
                    column=_key_column_label(contract.key),
                    value=" | ".join(texts),
                    message="clé métier déjà présente dans un fichier précédent accepté",
                )
            )
    return violations
