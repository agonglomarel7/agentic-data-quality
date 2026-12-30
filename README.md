# Agentic Data Quality Assistant

Application Python qui contrôle la qualité de fichiers CSV et produit un rapport d'anomalies. Elle détecte les doublons, les valeurs manquantes, les formats incohérents et les anomalies métier, puis propose des corrections que l'utilisateur valide.

> **Statut :** en cours de développement. La version 1.0 est en préparation. Le périmètre est décrit dans [`docs/requirements.md`](docs/requirements.md).

## Fonctionnalités prévues (v1.0)

- Contrat de données par source, au format YAML (colonnes, types, clés, formats, bornes, règles croisées).
- Contrôles : schéma, valeurs manquantes, doublons (exacts et par clé métier, y compris entre fichiers successifs), formats, règles métier.
- Rapport JSON et HTML : statut global, anomalies détaillées (règle, sévérité, ligne, colonne, valeur, message).
- Corrections proposées, validées une à une, appliquées à un nouveau fichier avec journal. Le fichier source n'est jamais modifié.
- Interface en ligne de commande et interface web (Streamlit).
- Interface en français ou en anglais, thème clair ou sombre.
- Générateur de données fictives avec anomalies attendues, pour les tests.
- Assistant LLM optionnel en version 2 (désactivable, sans clé API, aucune correction automatique).

## Démarrage rapide

Prérequis : Python 3.12 ou supérieur.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Les commandes de contrôle qualité sont décrites dans [`CLAUDE.md`](CLAUDE.md).

## Structure du dépôt

```
docs/        Cahier des charges et documentation
src/         Code de l'application (paquet data_quality)
tests/       Tests automatisés
config/      Contrats de données par source (à venir)
data/        Jeux de données fictifs (à venir)
```

## Documentation

- [Cahier des charges](docs/requirements.md)
- [Consignes pour Claude Code](CLAUDE.md)

## Licence

À définir.
