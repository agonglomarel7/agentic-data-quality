"""Modèles de données du contrat : description attendue d'une source CSV.

Un contrat décrit les colonnes (type, obligatoire, bornes), la clé métier et
le séparateur d'une source. Il est chargé depuis un fichier YAML (voir
``config.py``) et validé ici par Pydantic.
"""

from __future__ import annotations

import codecs
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Types de colonnes reconnus. La vérification de chaque valeur est faite plus tard,
# par les règles de qualité (SCH-002, FMT-*) ; le contrat ne fait que nommer le type.
ColumnType = Literal["string", "integer", "decimal", "date", "email"]


class ColumnSpec(BaseModel):
    """Description d'une colonne attendue dans le fichier."""

    # extra="forbid" : une faute de frappe dans le YAML est signalée au lieu d'être ignorée.
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    type: ColumnType
    # Une colonne obligatoire absente du fichier produit une anomalie SCH-001.
    required: bool = True
    # Bornes facultatives, utilisées par la règle BUS-006 (avertissement hors bornes).
    min_value: Decimal | None = None
    max_value: Decimal | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> ColumnSpec:
        """Vérifie que les bornes sont cohérentes et réservées aux types numériques."""
        # Une borne minimale ne peut pas dépasser la borne maximale.
        if (
            self.min_value is not None
            and self.max_value is not None
            and self.min_value > self.max_value
        ):
            raise ValueError(f"colonne « {self.name} » : min_value dépasse max_value")
        # Les bornes n'ont de sens que pour les types numériques.
        has_bounds = self.min_value is not None or self.max_value is not None
        if has_bounds and self.type not in ("integer", "decimal"):
            raise ValueError(f"colonne « {self.name} » : bornes réservées aux types numériques")
        return self


class SourceContract(BaseModel):
    """Contrat complet d'une source : format du fichier, clé métier et colonnes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    description: str = ""
    encoding: str = "utf-8"
    # Un seul caractère : virgule, point-virgule, tabulation...
    separator: str = Field(default=",", min_length=1, max_length=1)
    # Colonnes formant la clé métier, utilisée par les doublons (DUP-002).
    key: list[str] = Field(default_factory=list)
    # Si vrai, DUP-002 compare aussi la clé à l'historique des fichiers acceptés.
    # Désactivé par défaut : un référentiel renvoyé en entier serait sinon rejeté chaque jour.
    check_history: bool = False
    columns: list[ColumnSpec] = Field(min_length=1)

    @field_validator("encoding")
    @classmethod
    def _check_encoding(cls, value: str) -> str:
        """Refuse un nom d'encodage inconnu de Python."""
        try:
            codecs.lookup(value)
        except LookupError as exc:
            raise ValueError(f"encodage inconnu : « {value} »") from exc
        return value

    @model_validator(mode="after")
    def _check_structure(self) -> SourceContract:
        """Vérifie l'unicité des colonnes et l'existence des colonnes de la clé."""
        names = [column.name for column in self.columns]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise ValueError(f"colonnes en double : {', '.join(duplicates)}")

        unknown_key = [name for name in self.key if name not in names]
        if unknown_key:
            raise ValueError(f"colonnes de clé absentes du contrat : {', '.join(unknown_key)}")
        return self

    def column(self, name: str) -> ColumnSpec:
        """Renvoie la description d'une colonne par son nom."""
        for spec in self.columns:
            if spec.name == name:
                return spec
        raise KeyError(name)
