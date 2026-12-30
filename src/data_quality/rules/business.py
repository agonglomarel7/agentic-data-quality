"""Règles métier : BUS-001 à BUS-006.

- BUS-001 : quantité inférieure ou égale à zéro (erreur).
- BUS-002 : montant total différent de quantité × prix unitaire, tolérance 0,01 € (erreur).
- BUS-003 : date de livraison antérieure à la date de commande (erreur).
- BUS-004 / BUS-005 : client ou produit absent de son référentiel (erreur).
- BUS-006 : prix unitaire hors des bornes configurées (avertissement).

Chaque règle ne s'exécute que si les colonnes qu'elle utilise sont déclarées dans
le contrat (bloc ``business`` ou ``references``) et présentes dans le fichier.
Une valeur vide ou mal formée n'est pas évaluée : elle relève d'une autre règle.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from decimal import Decimal
from typing import Final

import pandas as pd

from data_quality.models import SourceContract
from data_quality.rules.base import Violation, data_line
from data_quality.rules.format import is_valid_iso_date
from data_quality.rules.schema import DECIMAL_PATTERN, INTEGER_PATTERN

# Écart toléré entre le montant déclaré et le calcul, en euros (cahier des charges, BUS-002).
AMOUNT_TOLERANCE: Final = Decimal("0.01")


class MissingReferenceError(Exception):
    """Un référentiel nécessaire aux règles BUS-004 / BUS-005 n'a pas été fourni."""


def parse_number(text: str) -> Decimal | None:
    """Convertit un texte en nombre, ou renvoie ``None`` s'il n'est pas un nombre bien écrit."""
    stripped = text.strip()
    if INTEGER_PATTERN.match(stripped) or DECIMAL_PATTERN.match(stripped):
        return Decimal(stripped)
    return None


def _present(frame: pd.DataFrame, column: str | None) -> bool:
    """Vrai si la colonne est déclarée (rôle renseigné) et présente dans le fichier."""
    return column is not None and column in frame.columns


def check_quantity(frame: pd.DataFrame, contract: SourceContract) -> list[Violation]:
    """BUS-001 : signale les quantités nulles ou négatives."""
    column = contract.business.quantity
    if not _present(frame, column):
        return []
    violations: list[Violation] = []
    assert column is not None  # garanti par _present
    for index, raw in frame[column].items():
        number = parse_number(str(raw))
        # Une quantité absente ou mal formée relève de MIS-001 ou SCH-002.
        if number is None or number > 0:
            continue
        violations.append(
            Violation(
                rule_id="BUS-001",
                line=data_line(index),
                column=column,
                value=str(raw),
                message=f"quantité inférieure ou égale à zéro : {raw.strip()}",
            )
        )
    return violations


def check_totals(frame: pd.DataFrame, contract: SourceContract) -> list[Violation]:
    """BUS-002 : compare le montant déclaré à quantité × prix unitaire."""
    roles = contract.business
    if not all(
        _present(frame, column) for column in (roles.quantity, roles.unit_price, roles.total)
    ):
        return []
    assert roles.quantity and roles.unit_price and roles.total  # garanti ci-dessus
    violations: list[Violation] = []
    for index in frame.index:
        quantity = parse_number(str(frame.at[index, roles.quantity]))
        unit_price = parse_number(str(frame.at[index, roles.unit_price]))
        raw_total = str(frame.at[index, roles.total])
        total = parse_number(raw_total)
        # Un des trois nombres est invalide : la comparaison n'a pas de sens.
        if quantity is None or unit_price is None or total is None:
            continue
        expected = quantity * unit_price
        if abs(total - expected) > AMOUNT_TOLERANCE:
            violations.append(
                Violation(
                    rule_id="BUS-002",
                    line=data_line(index),
                    column=roles.total,
                    value=raw_total,
                    message=(
                        f"montant {raw_total.strip()} différent de quantité × prix ({expected:.2f})"
                    ),
                )
            )
    return violations


def check_delivery_order(frame: pd.DataFrame, contract: SourceContract) -> list[Violation]:
    """BUS-003 : signale une livraison antérieure à la commande."""
    roles = contract.business
    if not all(_present(frame, column) for column in (roles.order_date, roles.delivery_date)):
        return []
    assert roles.order_date and roles.delivery_date  # garanti ci-dessus
    violations: list[Violation] = []
    for index in frame.index:
        order_text = str(frame.at[index, roles.order_date]).strip()
        delivery_text = str(frame.at[index, roles.delivery_date]).strip()
        # Date vide ou invalide : laissée à MIS-002 / FMT-001.
        if not (is_valid_iso_date(order_text) and is_valid_iso_date(delivery_text)):
            continue
        if delivery_text < order_text:  # dates ISO : l'ordre lexicographique est chronologique
            violations.append(
                Violation(
                    rule_id="BUS-003",
                    line=data_line(index),
                    column=roles.delivery_date,
                    value=str(frame.at[index, roles.delivery_date]),
                    message=f"livraison {delivery_text} antérieure à la commande {order_text}",
                )
            )
    return violations


def collect_reference_keys(frame: pd.DataFrame, contract: SourceContract) -> frozenset[str]:
    """Extrait les valeurs de clé d'un référentiel, pour servir de liste de valeurs valides.

    Le référentiel doit avoir une clé simple (une colonne) pour être cité par BUS-004 ou BUS-005.
    """
    if len(contract.key) != 1:
        raise ValueError(f"le référentiel « {contract.name} » doit avoir une clé d'une colonne")
    column = contract.key[0]
    return frozenset(str(raw).strip() for raw in frame[column] if str(raw).strip() != "")


def check_references(
    frame: pd.DataFrame,
    contract: SourceContract,
    references: Mapping[str, Collection[str]],
) -> list[Violation]:
    """BUS-004 / BUS-005 : signale les valeurs absentes de leur référentiel."""
    violations: list[Violation] = []
    for reference in contract.references:
        if reference.source not in references:
            raise MissingReferenceError(
                f"référentiel « {reference.source} » non fourni pour la règle {reference.rule_id}"
            )
        known = set(references[reference.source])
        if not _present(frame, reference.column):
            continue
        for index, raw in frame[reference.column].items():
            text = str(raw).strip()
            # Une valeur vide relève de MIS-001 ; elle n'est pas comparée au référentiel.
            if text == "" or text in known:
                continue
            violations.append(
                Violation(
                    rule_id=reference.rule_id,
                    line=data_line(index),
                    column=reference.column,
                    value=str(raw),
                    message=f"identifiant absent du référentiel « {reference.source} » : {text}",
                )
            )
    return violations


def check_price_bounds(frame: pd.DataFrame, contract: SourceContract) -> list[Violation]:
    """BUS-006 : avertit si le prix unitaire sort des bornes déclarées (bornes incluses)."""
    column = contract.business.unit_price
    if not _present(frame, column):
        return []
    assert column is not None  # garanti par _present
    spec = contract.column(column)
    if spec.min_value is None and spec.max_value is None:
        return []

    violations: list[Violation] = []
    for index, raw in frame[column].items():
        number = parse_number(str(raw))
        if number is None:
            continue
        below = spec.min_value is not None and number < spec.min_value
        above = spec.max_value is not None and number > spec.max_value
        if below or above:
            bounds = f"[{spec.min_value or '-∞'} ; {spec.max_value or '+∞'}]"
            violations.append(
                Violation(
                    rule_id="BUS-006",
                    line=data_line(index),
                    column=column,
                    value=str(raw),
                    message=f"prix unitaire {raw.strip()} hors des bornes {bounds}",
                )
            )
    return violations
