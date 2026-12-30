"""Règles de format : FMT-001 (dates), FMT-002 (nombres mal écrits), FMT-003 (e-mails).

- FMT-001 : date absente du format AAAA-MM-JJ ou qui n'existe pas (erreur).
- FMT-002 : nombre écrit avec une virgule ou des espaces (erreur).
- FMT-003 : adresse e-mail mal formée (avertissement).

Les cellules vides sont ignorées : elles relèvent de MIS-001 / MIS-002.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Final

import pandas as pd

from data_quality.models import SourceContract
from data_quality.rules.base import Violation, data_line
from data_quality.rules.schema import DECIMAL_PATTERN, INTEGER_PATTERN, NUMBER_LIKE_PATTERN

ISO_DATE_PATTERN: Final = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Forme minimale d'une adresse : un @, un domaine avec au moins un point, sans espace.
EMAIL_PATTERN: Final = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_valid_iso_date(text: str) -> bool:
    """Vrai si le texte est une date réelle au format AAAA-MM-JJ."""
    if not ISO_DATE_PATTERN.match(text):
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        # Par exemple 2026-02-31 : le format est bon, mais la date n'existe pas.
        return False
    return True


def check_dates(frame: pd.DataFrame, contract: SourceContract) -> list[Violation]:
    """FMT-001 : signale les dates qui ne sont pas valides au format ISO."""
    violations: list[Violation] = []
    for spec in contract.columns:
        if spec.type != "date" or spec.name not in frame.columns:
            continue
        for index, raw in frame[spec.name].items():
            text = str(raw).strip()
            if text == "" or is_valid_iso_date(text):
                continue
            violations.append(
                Violation(
                    rule_id="FMT-001",
                    line=data_line(index),
                    column=spec.name,
                    value=str(raw),
                    message=f"date invalide ou hors format AAAA-MM-JJ : « {text} »",
                )
            )
    return violations


def check_number_format(frame: pd.DataFrame, contract: SourceContract) -> list[Violation]:
    """FMT-002 : signale les nombres qui ressemblent à un nombre mais sont mal écrits."""
    violations: list[Violation] = []
    for spec in contract.columns:
        if spec.type not in ("integer", "decimal") or spec.name not in frame.columns:
            continue
        pattern = INTEGER_PATTERN if spec.type == "integer" else DECIMAL_PATTERN
        for index, raw in frame[spec.name].items():
            text = str(raw).strip()
            # Forme correcte, vide, ou sans forme numérique (laissé à SCH-002) : rien à faire.
            if text == "" or pattern.match(text) or not NUMBER_LIKE_PATTERN.match(text):
                continue
            violations.append(
                Violation(
                    rule_id="FMT-002",
                    line=data_line(index),
                    column=spec.name,
                    value=str(raw),
                    message=f"nombre mal formé : « {text} » (attendu : chiffres et point décimal)",
                )
            )
    return violations


def check_emails(frame: pd.DataFrame, contract: SourceContract) -> list[Violation]:
    """FMT-003 : signale les adresses e-mail mal formées (avertissement)."""
    violations: list[Violation] = []
    for spec in contract.columns:
        if spec.type != "email" or spec.name not in frame.columns:
            continue
        for index, raw in frame[spec.name].items():
            text = str(raw).strip()
            if text == "" or EMAIL_PATTERN.match(text):
                continue
            violations.append(
                Violation(
                    rule_id="FMT-003",
                    line=data_line(index),
                    column=spec.name,
                    value=str(raw),
                    message=f"adresse e-mail invalide : « {text} »",
                )
            )
    return violations
