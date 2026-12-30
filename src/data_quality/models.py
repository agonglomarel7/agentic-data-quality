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


class BusinessRoles(BaseModel):
    """Colonnes jouant un rôle métier : elles activent les règles BUS-* correspondantes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Chaque rôle est facultatif : une règle sans colonne déclarée n'est pas exécutée.
    quantity: str | None = None
    unit_price: str | None = None
    total: str | None = None
    order_date: str | None = None
    delivery_date: str | None = None


class ReferenceSpec(BaseModel):
    """Lien vers un référentiel : la colonne doit exister dans la clé de la source citée."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    column: str = Field(min_length=1)
    # Nom de la source référentielle, telle qu'indiquée dans son contrat.
    source: str = Field(min_length=1)
    # BUS-004 pour un client, BUS-005 pour un produit : le choix est explicite dans le contrat.
    rule_id: Literal["BUS-004", "BUS-005"]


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
    # Colonnes à rôle métier (quantité, montant, dates...), pour les règles BUS-*.
    business: BusinessRoles = Field(default_factory=BusinessRoles)
    # Liens vers les référentiels, pour BUS-004 et BUS-005.
    references: list[ReferenceSpec] = Field(default_factory=list)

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

        # Toute colonne citée par un rôle ou une référence doit exister dans le contrat.
        cited = {
            name
            for name in (
                self.business.quantity,
                self.business.unit_price,
                self.business.total,
                self.business.order_date,
                self.business.delivery_date,
                *(reference.column for reference in self.references),
            )
            if name is not None
        }
        unknown_cited = sorted(name for name in cited if name not in names)
        if unknown_cited:
            raise ValueError(f"colonnes citées absentes du contrat : {', '.join(unknown_cited)}")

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
