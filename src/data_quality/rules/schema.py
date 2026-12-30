"""Règles de structure et de type : SCH-001 et SCH-002.

- SCH-001 : colonne obligatoire absente de l'en-tête.
- SCH-002 : valeur qui n'a pas la forme d'un nombre dans une colonne numérique.

Une valeur qui ressemble à un nombre mal écrit (``12,50``) n'est pas signalée
ici : elle relève de FMT-002 (voir cahier des charges, section 5.4).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final

import pandas as pd

from data_quality.models import SourceContract
from data_quality.rules.base import Violation, data_line

# Forme attendue d'un entier ou d'un décimal écrit avec un point.
INTEGER_PATTERN: Final = re.compile(r"^[+-]?\d+$")
DECIMAL_PATTERN: Final = re.compile(r"^[+-]?\d+(\.\d+)?$")
# Texte qui ressemble à un nombre, même mal écrit : virgule, espaces, plusieurs points.
NUMBER_LIKE_PATTERN: Final = re.compile(r"^[+-]?[\d\s.,]*\d[\d\s.,]*$")


def check_structure(missing_columns: Sequence[str], contract: SourceContract) -> list[Violation]:
    """SCH-001 : signale chaque colonne obligatoire absente du fichier."""
    violations: list[Violation] = []
    for name in missing_columns:
        # Une colonne facultative absente n'est pas une erreur.
        if not contract.column(name).required:
            continue
        violations.append(
            Violation(
                rule_id="SCH-001",
                line=None,
                column=name,
                value=None,
                message=f"colonne obligatoire absente : « {name} »",
            )
        )
    return violations


def check_types(frame: pd.DataFrame, contract: SourceContract) -> list[Violation]:
    """SCH-002 : signale les valeurs sans forme numérique dans les colonnes integer et decimal."""
    violations: list[Violation] = []
    for spec in contract.columns:
        # Seuls les types numériques sont vérifiés ici ; les autres types relèvent de FMT-*.
        if spec.type not in ("integer", "decimal") or spec.name not in frame.columns:
            continue
        pattern = INTEGER_PATTERN if spec.type == "integer" else DECIMAL_PATTERN
        for index, raw in frame[spec.name].items():
            text = str(raw).strip()
            # Une cellule vide est traitée par MIS-001 / MIS-002, pas ici.
            if text == "" or pattern.match(text):
                continue
            # Un nombre mal écrit (virgule, espaces) est laissé à FMT-002.
            if NUMBER_LIKE_PATTERN.match(text):
                continue
            violations.append(
                Violation(
                    rule_id="SCH-002",
                    line=data_line(index),
                    column=spec.name,
                    value=str(raw),
                    message=f"valeur non numérique dans la colonne {spec.type} « {spec.name} »",
                )
            )
    return violations
