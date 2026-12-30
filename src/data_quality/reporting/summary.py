"""Résultat d'une vérification et calcul du statut global.

Le statut est déduit des anomalies seules, selon le cahier des charges (section 5.1) :
- ``REJECTED`` : au moins une erreur bloquante ;
- ``PASSED_WITH_WARNINGS`` : seulement des avertissements ;
- ``PASSED`` : aucune anomalie bloquante ni avertissement.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from data_quality.rules.base import Severity, Violation

Status = Literal["PASSED", "PASSED_WITH_WARNINGS", "REJECTED"]


@dataclass(frozen=True)
class CheckResult:
    """Tout ce qui décrit une vérification : entrée, anomalies, statut et empreintes."""

    source: str
    file_name: str
    file_path: Path
    # Empreinte du fichier avant et après le contrôle : elles doivent être identiques.
    sha256: str
    violations: list[Violation] = field(default_factory=list)
    # Vrai si l'utilisateur a demandé l'enregistrement dans l'historique des clés.
    accepted: bool = False

    @property
    def status(self) -> Status:
        return status_from(self.violations)

    @property
    def error_count(self) -> int:
        return sum(1 for violation in self.violations if violation.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for violation in self.violations if violation.severity == "warning")


def status_from(violations: list[Violation]) -> Status:
    """Calcule le statut global à partir des anomalies."""
    severities = {violation.severity for violation in violations}
    if "error" in severities:
        return "REJECTED"
    if "warning" in severities:
        return "PASSED_WITH_WARNINGS"
    return "PASSED"


def counts_by_severity(violations: list[Violation]) -> dict[Severity, int]:
    """Nombre d'anomalies par sévérité, toujours les trois clés présentes."""
    counter = Counter(violation.severity for violation in violations)
    return {severity: counter.get(severity, 0) for severity in ("error", "warning", "info")}


def counts_by_rule(violations: list[Violation]) -> dict[str, int]:
    """Nombre d'anomalies par identifiant de règle, trié pour un rendu stable."""
    counter = Counter(violation.rule_id for violation in violations)
    return dict(sorted(counter.items()))
