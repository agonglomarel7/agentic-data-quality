"""Lecture des fichiers CSV selon leur contrat.

L'ingestion ne valide pas le contenu : elle lit toutes les valeurs comme du
texte brut, pour que les règles de qualité voient exactement ce qui est dans
le fichier (un ``abc`` dans une colonne numérique doit produire SCH-002, pas
une erreur de lecture). Elle calcule aussi l'empreinte SHA-256 du fichier,
pour prouver que la source n'a pas été modifiée.

Convention de numérotation : l'index de chaque ligne du DataFrame correspond à
la ligne physique du fichier moins deux (la ligne 1 est l'en-tête).
"""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from data_quality.models import SourceContract


class IngestionError(Exception):
    """Le fichier ne peut pas être lu : absent, vide, mal encodé ou mal structuré."""


@dataclass(frozen=True)
class IngestionResult:
    """Résultat de la lecture d'un fichier."""

    source: str
    path: Path
    # Empreinte du fichier d'origine, calculée avant tout traitement.
    sha256: str
    # Toutes les valeurs sont des chaînes ; les lignes vides sont conservées.
    frame: pd.DataFrame
    # Colonnes du contrat absentes de l'en-tête : elles seront signalées par SCH-001.
    missing_columns: tuple[str, ...]


def compute_sha256(path: Path) -> str:
    """Calcule l'empreinte SHA-256 d'un fichier, par blocs pour limiter la mémoire."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        # Lecture par blocs de 1 Mio : un fichier de plusieurs centaines de Mo reste gérable.
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def ingest_csv(path: Path, contract: SourceContract) -> IngestionResult:
    """Lit un fichier CSV selon son contrat et renvoie les données brutes."""
    if not path.is_file():
        raise IngestionError(f"fichier introuvable : {path}")

    sha256 = compute_sha256(path)
    raw = path.read_bytes()
    if not raw.strip():
        raise IngestionError(f"fichier vide : {path.name}")

    try:
        text = raw.decode(contract.encoding)
    except UnicodeDecodeError as exc:
        raise IngestionError(
            f"{path.name} : encodage {contract.encoding} invalide "
            f"(octet {exc.start} de la position lue) ; vérifiez l'encodage de la source"
        ) from exc
    # Retire la marque d'ordre des octets (BOM) éventuelle, fréquente avec Excel.
    text = text.removeprefix("\ufeff")

    # Les doublons d'en-tête doivent être détectés ici : pandas renomme silencieusement
    # « x » en « x.1 », ce qui ferait disparaître l'information.
    header = next(csv.reader(io.StringIO(text), delimiter=contract.separator), [])
    if not header or header == [""]:
        raise IngestionError(f"{path.name} : aucun en-tête trouvé")
    duplicated = sorted({name for name in header if header.count(name) > 1})
    if duplicated:
        names = ", ".join(duplicated)
        raise IngestionError(f"{path.name} : colonnes en double dans l'en-tête : {names}")

    try:
        frame = pd.read_csv(
            io.StringIO(text),
            sep=contract.separator,
            dtype=str,
            # Une chaîne vide reste une chaîne vide : c'est aux règles de décider.
            keep_default_na=False,
            na_filter=False,
            # Conserver les lignes vides pour que la numérotation reste exacte.
            skip_blank_lines=False,
        )
    except pd.errors.EmptyDataError as exc:
        raise IngestionError(f"{path.name} : aucun en-tête trouvé") from exc
    except pd.errors.ParserError as exc:
        raise IngestionError(f"{path.name} : structure CSV invalide ({exc})") from exc

    duplicated = sorted(
        {str(name) for name in frame.columns if list(frame.columns).count(name) > 1}
    )
    if duplicated:
        raise IngestionError(
            f"{path.name} : colonnes en double dans l'en-tête : {', '.join(duplicated)}"
        )

    missing = tuple(spec.name for spec in contract.columns if spec.name not in frame.columns)
    return IngestionResult(
        source=contract.name,
        path=path,
        sha256=sha256,
        frame=frame,
        missing_columns=missing,
    )
