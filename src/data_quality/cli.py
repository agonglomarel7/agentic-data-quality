"""Ligne de commande ``dq`` : contrôle d'un fichier et consultation de l'historique.

Codes de sortie (critère 6 du cahier des charges) :
- 0 : fichier conforme, avec ou sans avertissements ;
- 1 : au moins une erreur bloquante ;
- 2 : erreur d'exécution (fichier illisible, contrat invalide, référentiel manquant...).

Les erreurs sont affichées sur la sortie d'erreur, sans trace Python.
"""

from __future__ import annotations

from pathlib import Path

import typer

from data_quality.config import DEFAULT_CONTRACTS_DIR, ContractError, load_contracts
from data_quality.history import HistoryError
from data_quality.ingestion import IngestionError
from data_quality.rules.business import MissingReferenceError
from data_quality.service import RUNS_FILE as RUNS_FILENAME
from data_quality.service import IntegrityError, load_runs, run_check

EXIT_OK = 0
EXIT_REJECTED = 1
EXIT_ERROR = 2

app = typer.Typer(
    add_completion=False,
    help="Contrôle de qualité de fichiers CSV et génération de rapports d'anomalies.",
    no_args_is_help=True,
)


def _parse_references(items: list[str]) -> dict[str, Path]:
    """Lit les options ``--reference NOM=CHEMIN`` en dictionnaire."""
    parsed: dict[str, Path] = {}
    for item in items:
        name, sep, raw_path = item.partition("=")
        if not sep or not name or not raw_path:
            raise ValueError(f"référentiel mal écrit : « {item} » (attendu : NOM=CHEMIN)")
        parsed[name.strip()] = Path(raw_path)
    return parsed


@app.command()
def check(
    file: Path = typer.Argument(..., help="Fichier CSV à contrôler."),
    source: str = typer.Option(..., "--source", "-s", help="Nom de la source (contrat)."),
    reference: list[str] | None = typer.Option(
        None, "--reference", "-r", help="Référentiel au format NOM=CHEMIN (répétable)."
    ),
    contracts_dir: Path = typer.Option(
        DEFAULT_CONTRACTS_DIR, "--contracts", help="Dossier des contrats."
    ),
    out_dir: Path = typer.Option(Path("reports"), "--out", help="Dossier des rapports."),
    state_dir: Path = typer.Option(
        Path("state"), "--state", help="Dossier de l'historique et du journal."
    ),
    accept: bool = typer.Option(
        False, "--accept", help="Enregistrer les clés dans l'historique si le fichier est accepté."
    ),
) -> None:
    """Contrôle un fichier CSV selon le contrat de sa source."""
    try:
        contracts = load_contracts(contracts_dir)
        if source not in contracts:
            available = ", ".join(sorted(contracts)) or "aucune"
            raise ValueError(f"source inconnue : « {source} » (sources disponibles : {available})")
        outcome = run_check(
            file_path=file,
            contract=contracts[source],
            contracts=contracts,
            reference_paths=_parse_references(reference or []),
            state_dir=state_dir,
            out_dir=out_dir,
            accept=accept,
        )
    except MissingReferenceError as exc:
        typer.echo(f"Erreur : {exc}", err=True)
        typer.echo("Indiquez le fichier du référentiel avec --reference NOM=CHEMIN.", err=True)
        raise typer.Exit(EXIT_ERROR) from exc
    except (
        ContractError,
        IngestionError,
        HistoryError,
        IntegrityError,
        ValueError,
        OSError,
    ) as exc:
        typer.echo(f"Erreur : {exc}", err=True)
        raise typer.Exit(EXIT_ERROR) from exc

    result = outcome.result
    typer.echo(f"Fichier : {result.file_name} (source : {result.source})")
    typer.echo(f"Statut : {result.status}")
    typer.echo(f"Erreurs : {result.error_count} · Avertissements : {result.warning_count}")
    if accept:
        typer.echo(
            "Historique : clés enregistrées."
            if result.accepted
            else "Historique : non enregistré (fichier rejeté ou contrat sans historique)."
        )
    typer.echo(f"Rapport : {outcome.report_dir / 'report.html'}")
    raise typer.Exit(EXIT_REJECTED if result.status == "REJECTED" else EXIT_OK)


@app.command()
def history(
    state_dir: Path = typer.Option(
        Path("state"), "--state", help="Dossier de l'historique et du journal."
    ),
    limit: int = typer.Option(20, "--limit", "-n", min=1, help="Nombre d'exécutions à afficher."),
) -> None:
    """Affiche les dernières exécutions, les plus récentes en dernier."""
    try:
        runs = load_runs(state_dir / RUNS_FILENAME)
    except (ValueError, OSError) as exc:
        typer.echo(f"Erreur : journal illisible ({exc})", err=True)
        raise typer.Exit(EXIT_ERROR) from exc

    if not runs:
        typer.echo("Aucune exécution enregistrée.")
        raise typer.Exit(EXIT_OK)

    for run in runs[-limit:]:
        accepted = "oui" if run["accepted"] else "non"
        typer.echo(
            f"{run['checked_at']}  {run['status']:<22} "
            f"E={run['errors']} A={run['warnings']}  {run['source']}  {run['file']}  "
            f"acceptée={accepted}  {run['run_id']}"
        )
    raise typer.Exit(EXIT_OK)


def main() -> None:
    """Point d'entrée de la commande ``dq``."""
    app()


if __name__ == "__main__":
    main()
