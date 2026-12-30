"""Règles de valeurs manquantes : MIS-001 et MIS-002.

- MIS-001 : cellule vide dans une colonne obligatoire (erreur).
- MIS-002 : cellule vide dans une colonne facultative (avertissement).

Une cellule composée uniquement d'espaces est considérée comme vide.
"""

from __future__ import annotations

import pandas as pd

from data_quality.models import SourceContract
from data_quality.rules.base import Violation, data_line


def check_missing(frame: pd.DataFrame, contract: SourceContract) -> list[Violation]:
    """Signale chaque cellule vide, avec la règle selon que la colonne est obligatoire ou non."""
    violations: list[Violation] = []
    for spec in contract.columns:
        # Une colonne absente est signalée par SCH-001 ; il n'y a rien à lire ici.
        if spec.name not in frame.columns:
            continue
        rule_id = "MIS-001" if spec.required else "MIS-002"
        kind = "obligatoire" if spec.required else "facultative"
        for index, raw in frame[spec.name].items():
            if str(raw).strip() != "":
                continue
            violations.append(
                Violation(
                    rule_id=rule_id,
                    line=data_line(index),
                    column=spec.name,
                    value=str(raw),
                    message=f"valeur manquante dans la colonne {kind} « {spec.name} »",
                )
            )
    return violations
