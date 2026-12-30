"""Génération de jeux de données fictifs avec anomalies attendues.

Le module produit :
- des fichiers propres (``clean/``), sans aucune anomalie ;
- des fichiers dégradés (``dirty/``), avec des anomalies injectées ;
- un fichier ``expected/anomalies.json`` listant chaque anomalie injectée.

La génération est déterministe : une même graine donne les mêmes octets.
Le module n'utilise que la bibliothèque standard.

Usage : ``python -m data_quality.synthetic --out data/samples --seed 42``
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import unicodedata
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

DEFAULT_SEED: Final = 42
DEFAULT_ORDER_COUNT: Final = 2000
MIN_ORDER_COUNT: Final = 100
PRODUCT_COUNT: Final = 50
START_DATE: Final = date(2026, 1, 1)
DATE_SPAN_DAYS: Final = 180

CUSTOMER_COLUMNS: Final = ["customer_id", "name", "email", "country"]
PRODUCT_COLUMNS: Final = ["product_id", "label", "category", "unit_price"]
ORDER_COLUMNS: Final = [
    "order_id",
    "order_date",
    "customer_id",
    "product_id",
    "quantity",
    "unit_price",
    "total_amount",
    "delivery_date",
]

# Sévérité de chaque règle, telle que définie dans docs/requirements.md (section 5.3).
SEVERITY: Final[dict[str, str]] = {
    "SCH-001": "error",
    "SCH-002": "error",
    "MIS-001": "error",
    "MIS-002": "warning",
    "DUP-001": "error",
    "DUP-002": "error",
    "FMT-001": "error",
    "FMT-002": "error",
    "FMT-003": "warning",
    "BUS-001": "error",
    "BUS-002": "error",
    "BUS-003": "error",
    "BUS-004": "error",
    "BUS-005": "error",
    "BUS-006": "warning",
}

FIRST_NAMES: Final = [
    "Amelie",
    "Louis",
    "Sofia",
    "Mehdi",
    "Clara",
    "Hugo",
    "Hélène",
    "Lucas",
    "Emma",
    "Omar",
]
LAST_NAMES: Final = [
    "Martin",
    "Bernard",
    "Durand",
    "Petit",
    "Robert",
    "Moreau",
    "Simon",
    "Laurent",
    "Roux",
]
COUNTRIES: Final = ["FR", "BE", "CH", "CA", "DE", "ES", "IT"]
CATEGORIES: Final = ["Informatique", "Bureautique", "Mobilier", "Papeterie"]

Row = dict[str, str]
# Anomalie brute : (règle, index de ligne 0-based ou None, colonne ou None, valeur ou None).
RawAnomaly = tuple[str, int | None, str | None, str | None]
# Une mutation modifie une ligne en place et renvoie (colonne, valeur) de l'anomalie.
Mutator = Callable[[Row], tuple[str, str]]


@dataclass
class Dataset:
    """Un fichier à écrire, avec les anomalies attendues qu'il contient."""

    name: str
    path: str
    columns: list[str]
    rows: list[Row]
    anomalies: list[RawAnomaly] = field(default_factory=list)


# --- Outils de valeurs ----------------------------------------------------------


def money(cents: int) -> str:
    """Formate un montant en centimes au format ``12.34`` (le signe moins est accepté)."""
    sign = "-" if cents < 0 else ""
    absolute = abs(cents)
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"


def to_cents(value: str) -> int:
    """Convertit une valeur monétaire valide en centimes entiers."""
    return int(Decimal(value) * 100)


def ascii_slug(text: str) -> str:
    """Retire les accents pour produire une partie d'adresse e-mail."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()


# --- Jeux propres ---------------------------------------------------------------


def build_customers(rng: random.Random, count: int) -> list[Row]:
    rows: list[Row] = []
    for index in range(1, count + 1):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        rows.append(
            {
                "customer_id": f"CUS-{index:04d}",
                "name": f"{first} {last}",
                "email": f"{ascii_slug(first)}.{ascii_slug(last)}{index}@example.com",
                "country": rng.choice(COUNTRIES),
            }
        )
    return rows


def build_products(rng: random.Random) -> tuple[list[Row], list[tuple[str, int]]]:
    """Renvoie les lignes du fichier produits et la liste (identifiant, prix en centimes)."""
    rows: list[Row] = []
    prices: list[tuple[str, int]] = []
    for index in range(1, PRODUCT_COUNT + 1):
        product_id = f"PRD-{index:03d}"
        cents = rng.randint(100, 499900)  # de 1,00 € à 4 999,00 €, dans les bornes de BUS-006
        rows.append(
            {
                "product_id": product_id,
                "label": f"Produit {index:03d}",
                "category": rng.choice(CATEGORIES),
                "unit_price": money(cents),
            }
        )
        prices.append((product_id, cents))
    return rows, prices


def build_orders(
    rng: random.Random,
    count: int,
    customer_ids: list[str],
    prices: list[tuple[str, int]],
) -> list[Row]:
    rows: list[Row] = []
    for index in range(1, count + 1):
        order_date = START_DATE + timedelta(days=rng.randrange(DATE_SPAN_DAYS))
        delivery_date = order_date + timedelta(days=rng.randint(1, 14))
        product_id, cents = rng.choice(prices)
        quantity = rng.randint(1, 20)
        rows.append(
            {
                "order_id": f"ORD-{index:06d}",
                "order_date": order_date.isoformat(),
                "customer_id": rng.choice(customer_ids),
                "product_id": product_id,
                "quantity": str(quantity),
                "unit_price": money(cents),
                "total_amount": money(quantity * cents),
                "delivery_date": delivery_date.isoformat(),
            }
        )
    return rows


# --- Mutations : une anomalie par mutation --------------------------------------


def blank_customer_id(row: Row) -> tuple[str, str]:
    row["customer_id"] = ""
    return "customer_id", ""


def blank_delivery_date(row: Row) -> tuple[str, str]:
    row["delivery_date"] = ""
    return "delivery_date", ""


def invalid_order_date(row: Row) -> tuple[str, str]:
    row["order_date"] = "31/02/2026"
    return "order_date", row["order_date"]


def decimal_comma_unit_price(row: Row) -> tuple[str, str]:
    row["unit_price"] = row["unit_price"].replace(".", ",")
    return "unit_price", row["unit_price"]


def text_quantity(row: Row) -> tuple[str, str]:
    row["quantity"] = "abc"
    return "quantity", row["quantity"]


def zero_quantity(row: Row) -> tuple[str, str]:
    row["quantity"] = "0"
    row["total_amount"] = money(0)
    return "quantity", row["quantity"]


def negative_quantity(row: Row) -> tuple[str, str]:
    quantity = -3
    row["quantity"] = str(quantity)
    row["total_amount"] = money(quantity * to_cents(row["unit_price"]))
    return "quantity", row["quantity"]


def wrong_total(row: Row) -> tuple[str, str]:
    row["total_amount"] = money(to_cents(row["total_amount"]) + 100)  # écart de 1,00 €
    return "total_amount", row["total_amount"]


def delivery_before_order(row: Row) -> tuple[str, str]:
    previous_day = date.fromisoformat(row["order_date"]) - timedelta(days=1)
    row["delivery_date"] = previous_day.isoformat()
    return "delivery_date", row["delivery_date"]


def unknown_customer(row: Row) -> tuple[str, str]:
    row["customer_id"] = "CUS-9999"
    return "customer_id", row["customer_id"]


def unknown_product(row: Row) -> tuple[str, str]:
    row["product_id"] = "PRD-999"
    return "product_id", row["product_id"]


def unit_price_out_of_bounds(row: Row) -> tuple[str, str]:
    row["unit_price"] = "7500.00"
    row["total_amount"] = money(int(row["quantity"]) * to_cents(row["unit_price"]))
    return "unit_price", row["unit_price"]


# Chaque couple (règle, mutation) est appliqué à une ligne distincte.
ORDER_MUTATIONS: Final[list[tuple[str, Mutator]]] = [
    ("MIS-001", blank_customer_id),
    ("MIS-002", blank_delivery_date),
    ("FMT-001", invalid_order_date),
    ("FMT-002", decimal_comma_unit_price),
    ("SCH-002", text_quantity),
    ("BUS-001", zero_quantity),
    ("BUS-001", negative_quantity),
    ("BUS-002", wrong_total),
    ("BUS-003", delivery_before_order),
    ("BUS-004", unknown_customer),
    ("BUS-005", unknown_product),
    ("BUS-006", unit_price_out_of_bounds),
]


def invalid_email(row: Row) -> tuple[str, str]:
    row["email"] = "jean.dupont(at)example"
    return "email", row["email"]


def blank_name(row: Row) -> tuple[str, str]:
    row["name"] = ""
    return "name", ""


def invalid_price(row: Row) -> tuple[str, str]:
    row["unit_price"] = "n/a"
    return "unit_price", row["unit_price"]


def blank_label(row: Row) -> tuple[str, str]:
    row["label"] = ""
    return "label", ""


# --- Jeux dégradés --------------------------------------------------------------


def dirty_customers(rng: random.Random, clean: list[Row]) -> Dataset:
    rows = deepcopy(clean)
    picked = rng.sample(range(len(rows)), 3)
    anomalies: list[RawAnomaly] = []

    column, value = invalid_email(rows[picked[0]])
    anomalies.append(("FMT-003", picked[0], column, value))
    column, value = blank_name(rows[picked[1]])
    anomalies.append(("MIS-001", picked[1], column, value))

    source = rows[picked[2]]
    duplicate = dict(source, name="Doublon Client")
    rows.append(duplicate)
    anomalies.append(("DUP-002", len(rows) - 1, "customer_id", source["customer_id"]))

    return Dataset("customers", "dirty/customers.csv", CUSTOMER_COLUMNS, rows, anomalies)


def dirty_products(rng: random.Random, clean: list[Row]) -> Dataset:
    rows = deepcopy(clean)
    picked = rng.sample(range(len(rows)), 2)
    anomalies: list[RawAnomaly] = []

    column, value = invalid_price(rows[picked[0]])
    anomalies.append(("SCH-002", picked[0], column, value))
    column, value = blank_label(rows[picked[1]])
    anomalies.append(("MIS-001", picked[1], column, value))

    return Dataset("products", "dirty/products.csv", PRODUCT_COLUMNS, rows, anomalies)


def dirty_orders(rng: random.Random, clean: list[Row]) -> Dataset:
    rows = deepcopy(clean)
    picked = rng.sample(range(len(rows)), len(ORDER_MUTATIONS))
    untouched = sorted(set(range(len(rows))) - set(picked))
    exact_source, key_source = rng.sample(untouched, 2)
    anomalies: list[RawAnomaly] = []

    for (rule_id, mutate), index in zip(ORDER_MUTATIONS, picked, strict=True):
        column, value = mutate(rows[index])
        anomalies.append((rule_id, index, column, value))

    # Doublon exact : copie identique, signalée par DUP-001 seulement.
    rows.append(dict(rows[exact_source]))
    anomalies.append(("DUP-001", len(rows) - 1, None, None))

    # Doublon de clé métier : même order_id, client différent.
    source = rows[key_source]
    other_customer = "CUS-0002" if source["customer_id"] == "CUS-0001" else "CUS-0001"
    rows.append(dict(source, customer_id=other_customer))
    anomalies.append(("DUP-002", len(rows) - 1, "order_id", source["order_id"]))

    return Dataset("orders", "dirty/orders.csv", ORDER_COLUMNS, rows, anomalies)


def dirty_orders_missing_column(clean: list[Row]) -> Dataset:
    columns = [column for column in ORDER_COLUMNS if column != "total_amount"]
    rows = [{key: value for key, value in row.items() if key != "total_amount"} for row in clean]
    anomalies: list[RawAnomaly] = [("SCH-001", None, "total_amount", None)]
    return Dataset("orders", "dirty/orders_missing_column.csv", columns, rows, anomalies)


# --- Écriture -------------------------------------------------------------------


def write_csv(path: Path, columns: list[str], rows: list[Row]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def to_report(anomalies: list[RawAnomaly]) -> list[dict[str, Any]]:
    """Convertit les anomalies brutes en entrées lisibles, triées de façon stable."""
    items: list[dict[str, Any]] = [
        {
            "rule_id": rule_id,
            "severity": SEVERITY[rule_id],
            "line": None if index is None else index + 2,
            "column": column,
            "value": value,
        }
        for rule_id, index, column, value in anomalies
    ]
    return sorted(
        items, key=lambda item: (item["line"] or 0, item["rule_id"], item["column"] or "")
    )


def generate(
    out_dir: Path,
    seed: int = DEFAULT_SEED,
    order_count: int = DEFAULT_ORDER_COUNT,
) -> dict[str, Any]:
    """Écrit les jeux propres, dégradés et la liste attendue ; renvoie cette liste."""
    if order_count < MIN_ORDER_COUNT:
        raise ValueError(f"order_count doit être au moins {MIN_ORDER_COUNT}")

    rng = random.Random(seed)
    customers = build_customers(rng, max(50, order_count // 10))
    products, prices = build_products(rng)
    orders = build_orders(rng, order_count, [row["customer_id"] for row in customers], prices)

    datasets = [
        Dataset("customers", "clean/customers.csv", CUSTOMER_COLUMNS, customers),
        Dataset("products", "clean/products.csv", PRODUCT_COLUMNS, products),
        Dataset("orders", "clean/orders.csv", ORDER_COLUMNS, orders),
        dirty_customers(rng, customers),
        dirty_products(rng, products),
        dirty_orders(rng, orders),
        dirty_orders_missing_column(orders),
    ]

    for dataset in datasets:
        write_csv(out_dir / dataset.path, dataset.columns, dataset.rows)

    report: dict[str, Any] = {
        "seed": seed,
        "order_count": order_count,
        "files": {
            dataset.path: {"dataset": dataset.name, "anomalies": to_report(dataset.anomalies)}
            for dataset in datasets
        },
    }
    expected_path = out_dir / "expected" / "anomalies.json"
    expected_path.parent.mkdir(parents=True, exist_ok=True)
    expected_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Génère des jeux de données fictifs.")
    parser.add_argument("--out", type=Path, default=Path("data/samples"), help="dossier de sortie")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="graine aléatoire")
    parser.add_argument(
        "--orders", type=int, default=DEFAULT_ORDER_COUNT, help="nombre de commandes"
    )
    args = parser.parse_args(argv)

    report = generate(args.out, seed=args.seed, order_count=args.orders)
    total = sum(len(entry["anomalies"]) for entry in report["files"].values())
    print(f"{total} anomalies injectées ; fichiers écrits dans {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
