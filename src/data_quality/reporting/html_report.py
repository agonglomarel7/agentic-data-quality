"""Rapport HTML d'une vérification, généré avec Jinja2.

L'échappement automatique de Jinja2 est activé : une valeur venant d'un CSV ne
peut pas injecter de balisage ni de script dans le rapport.
"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape

from data_quality.reporting.summary import CheckResult, counts_by_rule, counts_by_severity

_TEMPLATES = Environment(
    loader=PackageLoader("data_quality.reporting", "templates"),
    # Échappement activé pour tous les modèles HTML.
    autoescape=select_autoescape(["html", "j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)

# Libellés français des statuts, affichés dans le rapport.
STATUS_LABELS = {
    "PASSED": "Conforme",
    "PASSED_WITH_WARNINGS": "Conforme avec avertissements",
    "REJECTED": "Rejeté",
}


def render_html(result: CheckResult) -> str:
    """Produit le HTML du rapport pour une vérification."""
    template = _TEMPLATES.get_template("report.html.j2")
    return template.render(
        result=result,
        status=result.status,
        status_label=STATUS_LABELS[result.status],
        by_severity=counts_by_severity(result.violations),
        by_rule=counts_by_rule(result.violations),
    )


def write_html_report(result: CheckResult, path: Path) -> None:
    """Écrit le rapport HTML sur disque."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(result), encoding="utf-8")
