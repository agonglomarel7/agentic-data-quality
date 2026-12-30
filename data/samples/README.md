# Jeux de données fictifs

Données entièrement fictives, générées par `src/data_quality/synthetic.py`. Aucune donnée réelle ne doit figurer ici.

## Contenu

| Fichier | Rôle |
|---|---|
| `clean/*.csv` | Jeu propre : aucune anomalie attendue |
| `dirty/*.csv` | Jeu dégradé : anomalies injectées volontairement |
| `expected/anomalies.json` | Liste exacte des anomalies attendues, par fichier, avec ligne, colonne et valeur |

Numéros de ligne : ligne 1 = en-tête, comme décrit dans `docs/requirements.md` (section 5.4).

## Régénération

```bash
.venv/bin/python -m data_quality.synthetic --out data/samples --seed 42
```

Une même graine produit les mêmes octets. Un test vérifie que les fichiers versionnés restent reproductibles.
