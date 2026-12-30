"""Service applicatif : enchaîne lecture, règles, historique, rapports et journal.

La CLI et l'interface web appellent ce module ; il ne contient aucune logique
de règle ni d'affichage.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from data_quality.history import load_history, record_if_accepted, save_history
from data_quality.ingestion import compute_sha256, ingest_csv
from data_quality.models import SourceContract
from data_quality.reporting.html_report import write_html_report
from data_quality.reporting.json_report import write_json_report
from data_quality.reporting.summary import CheckResult
from data_quality.rules.business import collect_reference_keys
from data_quality.rules.engine import run_rules

HISTORY_FILE = "history.json"
RUNS_FILE = "runs.json"


class IntegrityError(Exception):
    """Le fichier source a changé pendant le contrôle : le résultat ne peut pas être fiable."""


@dataclass(frozen=True)
class CheckOutcome:
    """Résultat d'une exécution, avec l'emplacement de ses rapports."""

    result: CheckResult
    run_id: str
    report_dir: Path


def load_runs(path: Path) -> list[dict[str, Any]]:
    """Charge le journal des exécutions ; absent, il est vide."""
    if not path.exists():
        return []
    return list(json.loads(path.read_text(encoding="utf-8")))


def _save_runs(path: Path, runs: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(runs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_check(
    *,
    file_path: Path,
    contract: SourceContract,
    contracts: dict[str, SourceContract],
    reference_paths: dict[str, Path],
    state_dir: Path,
    out_dir: Path,
    accept: bool = False,
    now: datetime | None = None,
) -> CheckOutcome:
    """Contrôle un fichier, écrit ses rapports et met à jour l'état si demandé.

    ``reference_paths`` : fichiers des référentiels cités par le contrat, par nom de source.
    ``accept`` : si vrai et sans erreur, les clés sont ajoutées à l'historique.
    """
    ingested = ingest_csv(file_path, contract)

    # Seuls les référentiels fournis sont lus ; un absent sera signalé par la règle.
    references: dict[str, frozenset[str]] = {}
    for reference in contract.references:
        path = reference_paths.get(reference.source)
        if path is None:
            continue
        ref_contract = contracts[reference.source]
        references[reference.source] = collect_reference_keys(
            ingest_csv(path, ref_contract).frame, ref_contract
        )

    history_path = state_dir / HISTORY_FILE
    history = load_history(history_path)
    known_keys = history.get(contract.name) if contract.check_history else None

    violations = run_rules(ingested, contract, known_keys=known_keys, references=references)

    # Le fichier source ne doit pas avoir changé pendant l'analyse.
    if compute_sha256(file_path) != ingested.sha256:
        raise IntegrityError(f"le fichier a été modifié pendant le contrôle : {file_path.name}")

    result = CheckResult(
        source=contract.name,
        file_name=file_path.name,
        file_path=file_path,
        sha256=ingested.sha256,
        violations=violations,
    )

    if accept and record_if_accepted(history, ingested.frame, contract, violations):
        save_history(history_path, history)
        result = replace(result, accepted=True)

    moment = now or datetime.now(UTC)
    run_id = f"{moment:%Y%m%d-%H%M%S}-{ingested.sha256[:8]}"
    report_dir = out_dir / run_id
    write_json_report(result, report_dir / "report.json")
    write_html_report(result, report_dir / "report.html")

    runs_path = state_dir / RUNS_FILE
    runs = load_runs(runs_path)
    runs.append(
        {
            "run_id": run_id,
            "checked_at": moment.isoformat(timespec="seconds"),
            "source": contract.name,
            "file": file_path.name,
            "sha256": ingested.sha256,
            "status": result.status,
            "errors": result.error_count,
            "warnings": result.warning_count,
            "accepted": result.accepted,
            "report_dir": str(report_dir),
        }
    )
    _save_runs(runs_path, runs)

    return CheckOutcome(result=result, run_id=run_id, report_dir=report_dir)
