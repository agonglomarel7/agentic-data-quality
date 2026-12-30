"""Rapport JSON d'une vérification.

Le rapport ne contient aucun horodatage : deux exécutions sur les mêmes données
produisent exactement le même fichier. La date d'exécution est dans le journal.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from data_quality.reporting.summary import CheckResult, counts_by_rule, counts_by_severity

# Version du format de rapport : à incrémenter si la structure change.
REPORT_SCHEMA_VERSION = 1


def build_json_report(result: CheckResult) -> dict[str, Any]:
    """Construit la structure du rapport, prête à être sérialisée."""
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "source": result.source,
        "file": result.file_name,
        "sha256": result.sha256,
        "status": result.status,
        "accepted": result.accepted,
        "counts": {
            "by_severity": counts_by_severity(result.violations),
            "by_rule": counts_by_rule(result.violations),
        },
        "anomalies": [violation.to_dict() for violation in result.violations],
    }


def write_json_report(result: CheckResult, path: Path) -> None:
    """Écrit le rapport JSON avec une indentation stable et des accents lisibles."""
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(build_json_report(result), ensure_ascii=False, indent=2)
    path.write_text(content + "\n", encoding="utf-8")
