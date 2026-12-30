"""Tests de fumée du paquet : vérifie que l'environnement est opérationnel."""

import data_quality


def test_package_exposes_version() -> None:
    assert data_quality.__version__ == "0.1.0"
