"""Socle commun des règles de qualité : format d'une anomalie et sévérités.

Chaque règle renvoie une liste de :class:`Violation`. La sévérité ne dépend pas
de la règle qui s'exécute : elle est fixée une seule fois ici, d'après le
cahier des charges (section 5.3).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal

Severity = Literal["error", "warning", "info"]

# Sévérité de chaque identifiant de règle. Un identifiant ne change jamais de sens.
RULE_SEVERITY: Final[dict[str, Severity]] = {
    "SCH-001": "error",
    "SCH-002": "error",
    "MIS-001": "error",
    "MIS-002": "warning",
    "DUP-001": "error",
    "DUP-002": "error",
    "FMT-001": "error",
    "FMT-002": "error",
    "FMT-003": "warning",
    "BUS-001": "error",
    "BUS-002": "error",
    "BUS-003": "error",
    "BUS-004": "error",
    "BUS-005": "error",
    "BUS-006": "warning",
}


@dataclass(frozen=True)
class Violation:
    """Une anomalie détectée par une règle."""

    rule_id: str
    # Ligne physique du fichier (l'en-tête est la ligne 1) ; None pour une anomalie de fichier.
    line: int | None
    # Colonne concernée ; None si l'anomalie porte sur la ligne entière.
    column: str | None
    # Valeur telle qu'elle figure dans le fichier.
    value: str | None
    message: str

    @property
    def severity(self) -> Severity:
        """Sévérité déduite de l'identifiant de la règle."""
        return RULE_SEVERITY[self.rule_id]

    def to_dict(self) -> dict[str, Any]:
        """Représentation sérialisable, dans le format du rapport JSON."""
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "line": self.line,
            "column": self.column,
            "value": self.value,
            "message": self.message,
        }


def data_line(index: Any) -> int:
    """Convertit l'index d'une ligne du DataFrame en numéro de ligne physique.

    L'index 0 correspond à la ligne 2 : la ligne 1 est l'en-tête.
    """
    return int(index) + 2


# Séparateur de champs dans une clé composite : caractère de contrôle, absent des CSV usuels.
KEY_SEPARATOR: Final = "\x1f"


def encode_key(values: Sequence[str]) -> str:
    """Encode les valeurs d'une clé métier en une chaîne comparable.

    Les espaces de début et de fin sont ignorés : « ORD-1 » et « ORD-1 » sont la même clé.
    """
    return KEY_SEPARATOR.join(value.strip() for value in values)
