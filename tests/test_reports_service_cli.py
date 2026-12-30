"""Tests des rapports, du service applicatif et de la ligne de commande.

Couvre les critères 2 (chaque anomalie est complète), 3 (reproductibilité),
4 (empreinte du source), 6 (codes de sortie) et 7 (messages clairs, sans trace).
"""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from data_quality import service
from data_quality.cli import app
from data_quality.config import load_contracts
from data_quality.reporting.html_report import render_html
from data_quality.reporting.json_report import build_json_report
from data_quality.reporting.summary import CheckResult, counts_by_rule, status_from
from data_quality.rules.base import Violation
from data_quality.rules.engine import run_rules

REPO_ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = REPO_ROOT / "config" / "sources"
SAMPLES = REPO_ROOT / "data" / "samples"


def violation(rule_id: str = "MIS-002", line: int | None = 2) -> Violation:
    return Violation(rule_id=rule_id, line=line, column="c", value="v", message="m")


# --- Statut et compteurs ---------------------------------------------------------


def test_status_is_rejected_if_any_error() -> None:
    assert status_from([violation("MIS-002"), violation("MIS-001")]) == "REJECTED"


def test_status_is_passed_with_warnings_when_only_warnings() -> None:
    assert status_from([violation("MIS-002")]) == "PASSED_WITH_WARNINGS"


def test_status_is_passed_without_anomalies() -> None:
    assert status_from([]) == "PASSED"


def test_counts_by_rule_are_sorted() -> None:
    counts = counts_by_rule([violation("SCH-002"), violation("DUP-001"), violation("SCH-002")])
    assert list(counts) == ["DUP-001", "SCH-002"] and counts["SCH-002"] == 2


# --- Rapport JSON ----------------------------------------------------------------


def make_result(violations: list[Violation] | None = None, accepted: bool = False) -> CheckResult:
    return CheckResult(
        source="orders",
        file_name="orders.csv",
        file_path=Path("orders.csv"),
        sha256="abc",
        violations=violations or [],
        accepted=accepted,
    )


def test_json_report_structure_and_no_timestamp() -> None:
    report = build_json_report(make_result([violation("MIS-001")]))
    assert report["status"] == "REJECTED"
    assert report["counts"]["by_severity"] == {"error": 1, "warning": 0, "info": 0}
    assert set(report["anomalies"][0]) == {
        "rule_id",
        "severity",
        "line",
        "column",
        "value",
        "message",
    }
    assert "date" not in json.dumps(report) and "checked_at" not in report


def test_json_report_is_identical_for_identical_inputs() -> None:
    first = build_json_report(make_result([violation()]))
    second = build_json_report(make_result([violation()]))
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


# --- Rapport HTML ----------------------------------------------------------------


def test_html_escapes_values_coming_from_the_csv() -> None:
    """Une valeur hostile dans le CSV ne doit pas devenir du balisage exécutable."""
    hostile = Violation(
        rule_id="FMT-003", line=2, column="email", value="<script>alert(1)</script>", message="m"
    )
    html = render_html(make_result([hostile]))
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_html_shows_french_status_and_dark_theme_support() -> None:
    html = render_html(make_result([violation("MIS-001")]))
    assert "Rejeté" in html
    assert "prefers-color-scheme: dark" in html


def test_html_states_when_nothing_is_wrong() -> None:
    assert "Aucune anomalie." in render_html(make_result([]))


# --- Service ---------------------------------------------------------------------


@pytest.fixture(scope="module")
def contracts() -> dict[str, object]:
    return dict(load_contracts(CONTRACTS))


def run(
    tmp_path: Path,
    file_path: Path,
    source: str,
    contracts: dict[str, object],
    accept: bool = False,
) -> service.CheckOutcome:
    refs = {
        "customers": SAMPLES / "clean" / "customers.csv",
        "products": SAMPLES / "clean" / "products.csv",
    }
    return service.run_check(
        file_path=file_path,
        contract=contracts[source],  # type: ignore[arg-type]
        contracts=contracts,  # type: ignore[arg-type]
        reference_paths=refs,
        state_dir=tmp_path / "state",
        out_dir=tmp_path / "out",
        accept=accept,
    )


def test_clean_file_passes_and_writes_both_reports(
    tmp_path: Path, contracts: dict[str, object]
) -> None:
    outcome = run(tmp_path, SAMPLES / "clean" / "orders.csv", "orders", contracts)
    assert outcome.result.status == "PASSED"
    assert (outcome.report_dir / "report.json").is_file()
    assert (outcome.report_dir / "report.html").is_file()


def test_dirty_file_is_rejected_and_logged(tmp_path: Path, contracts: dict[str, object]) -> None:
    outcome = run(tmp_path, SAMPLES / "dirty" / "orders.csv", "orders", contracts)
    assert outcome.result.status == "REJECTED"
    runs = service.load_runs(tmp_path / "state" / "runs.json")
    assert runs[-1]["status"] == "REJECTED" and runs[-1]["run_id"] == outcome.run_id


def test_same_input_gives_same_report(tmp_path: Path, contracts: dict[str, object]) -> None:
    """Critère 3 : deux exécutions identiques produisent des rapports identiques."""
    first = run(tmp_path / "a", SAMPLES / "dirty" / "orders.csv", "orders", contracts)
    second = run(tmp_path / "b", SAMPLES / "dirty" / "orders.csv", "orders", contracts)
    assert (first.report_dir / "report.json").read_bytes() == (
        second.report_dir / "report.json"
    ).read_bytes()


def test_accepted_clean_file_is_recorded_and_then_flagged_on_recheck(
    tmp_path: Path, contracts: dict[str, object]
) -> None:
    """Un fichier accepté entre dans l'historique ; le revérifier signale ses clés (DUP-002)."""
    first = run(tmp_path, SAMPLES / "clean" / "orders.csv", "orders", contracts, accept=True)
    assert first.result.accepted is True
    again = run(tmp_path, SAMPLES / "clean" / "orders.csv", "orders", contracts)
    assert again.result.status == "REJECTED"
    assert any(v.rule_id == "DUP-002" for v in again.result.violations)


def test_rejected_file_is_never_recorded(tmp_path: Path, contracts: dict[str, object]) -> None:
    outcome = run(tmp_path, SAMPLES / "dirty" / "orders.csv", "orders", contracts, accept=True)
    assert outcome.result.accepted is False
    assert not (tmp_path / "state" / "history.json").exists()


def test_file_changed_during_check_is_rejected(
    tmp_path: Path, contracts: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Critère 4 : si le fichier change pendant l'analyse, le résultat est refusé."""
    source = tmp_path / "orders.csv"
    source.write_bytes((SAMPLES / "clean" / "orders.csv").read_bytes())
    real_run_rules = run_rules

    def run_rules_then_modify(*args: object, **kwargs: object) -> object:
        # Simule une écriture dans le fichier source pendant l'analyse.
        outcome = real_run_rules(*args, **kwargs)  # type: ignore[arg-type]
        with source.open("ab") as handle:
            handle.write(b"ORD-999999,2026-01-01,CUS-0001,PRD-001,1,1.00,1.00,2026-01-02\n")
        return outcome

    monkeypatch.setattr("data_quality.service.run_rules", run_rules_then_modify)
    with pytest.raises(service.IntegrityError):
        run(tmp_path, source, "orders", contracts)


# --- Ligne de commande -----------------------------------------------------------


runner = CliRunner()


def cli_args(file: Path, source: str, tmp_path: Path, *extra: str) -> list[str]:
    return [
        "check",
        str(file),
        "--source",
        source,
        "--contracts",
        str(CONTRACTS),
        "--out",
        str(tmp_path / "out"),
        "--state",
        str(tmp_path / "state"),
        *extra,
    ]


REFS = [
    "--reference",
    f"customers={SAMPLES / 'clean' / 'customers.csv'}",
    "--reference",
    f"products={SAMPLES / 'clean' / 'products.csv'}",
]


def test_cli_exit_0_for_conforming_file(tmp_path: Path) -> None:
    result = runner.invoke(
        app, cli_args(SAMPLES / "clean" / "orders.csv", "orders", tmp_path, *REFS)
    )
    assert result.exit_code == 0, result.output
    assert "Statut : PASSED" in result.output


def test_cli_exit_1_for_rejected_file(tmp_path: Path) -> None:
    result = runner.invoke(
        app, cli_args(SAMPLES / "dirty" / "orders.csv", "orders", tmp_path, *REFS)
    )
    assert result.exit_code == 1, result.output
    assert "Statut : REJECTED" in result.output


def test_cli_exit_2_for_empty_file_with_clear_message(tmp_path: Path) -> None:
    empty = tmp_path / "vide.csv"
    empty.write_bytes(b"")
    result = runner.invoke(app, cli_args(empty, "orders", tmp_path, *REFS))
    assert result.exit_code == 2
    assert "fichier vide" in result.output
    assert "Traceback" not in result.output


def test_cli_exit_2_for_missing_reference_with_hint(tmp_path: Path) -> None:
    result = runner.invoke(app, cli_args(SAMPLES / "clean" / "orders.csv", "orders", tmp_path))
    assert result.exit_code == 2
    assert "--reference" in result.output


def test_cli_exit_2_for_unknown_source(tmp_path: Path) -> None:
    result = runner.invoke(app, cli_args(SAMPLES / "clean" / "orders.csv", "inconnue", tmp_path))
    assert result.exit_code == 2
    assert "source inconnue" in result.output


def test_cli_rejects_malformed_reference_option(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        cli_args(SAMPLES / "clean" / "orders.csv", "orders", tmp_path, "--reference", "sans-egal"),
    )
    assert result.exit_code == 2
    assert "NOM=CHEMIN" in result.output


def test_cli_history_lists_runs(tmp_path: Path) -> None:
    runner.invoke(app, cli_args(SAMPLES / "dirty" / "orders.csv", "orders", tmp_path, *REFS))
    result = runner.invoke(app, ["history", "--state", str(tmp_path / "state")])
    assert result.exit_code == 0
    assert "REJECTED" in result.output and "orders.csv" in result.output


def test_cli_history_when_empty(tmp_path: Path) -> None:
    result = runner.invoke(app, ["history", "--state", str(tmp_path / "vide")])
    assert result.exit_code == 0
    assert "Aucune exécution" in result.output
