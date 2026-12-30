"""Fixtures partagées entre les modules de tests."""

from pathlib import Path

import pytest

from data_quality.config import load_contracts
from data_quality.ingestion import ingest_csv
from data_quality.rules.business import collect_reference_keys

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def references() -> dict[str, frozenset[str]]:
    """Valeurs de clé des référentiels propres (clients, produits), pour BUS-004 et BUS-005."""
    # Calculé une seule fois par session : la lecture des deux fichiers est rapide mais répétée.
    contracts = load_contracts(REPO_ROOT / "config" / "sources")
    samples = REPO_ROOT / "data" / "samples" / "clean"
    return {
        name: collect_reference_keys(
            ingest_csv(samples / f"{name}.csv", contracts[name]).frame, contracts[name]
        )
        for name in ("customers", "products")
    }
