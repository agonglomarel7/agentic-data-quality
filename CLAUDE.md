# CLAUDE.md : consignes du projet

Application Python de contrôle de qualité de fichiers CSV. Le cahier des charges est dans `docs/requirements.md` : relisez-le avant toute décision de périmètre.

## Langue

- Code, identifiants, API, noms de fichiers et de tests : **anglais**.
- Commentaires de code et docstrings : **français**.
- Messages destinés à l'utilisateur (CLI, interface) : traduits, français par défaut, anglais disponible.
- Réponses dans la conversation : français.

## Commandes

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

pytest                       # tests, avec couverture : pytest --cov
ruff check .                 # lint
ruff format .                # formatage
mypy                         # vérification de types (mode strict)
```

Une tâche n'est terminée que si `ruff check`, `ruff format --check`, `mypy` et `pytest` passent.

## Structure

- `src/data_quality/` : paquet applicatif (`src` layout).
- `tests/` : tests automatisés, un fichier par module testé.
- `docs/` : cahier des charges et documentation.
- `config/sources/` : contrats YAML par source (étape 5).
- `data/samples/` : jeux de données **fictifs** uniquement (étape 4).

## Règles de développement

- Le moteur de règles reste déterministe. Le LLM (version 2) ne doit jamais être requis pour produire un rapport.
- Le fichier source n'est jamais modifié. Les corrections vont dans un nouveau fichier.
- Pas de données réelles, ni dans le dépôt ni dans les tests.
- Aucune clé API, aucun secret dans le dépôt. Configuration par variables d'environnement.
- Identifiants de règles stables (`SCH-001`, `DUP-002`, ...) : ne jamais réutiliser un identifiant avec un autre sens.
- Tests : chaque règle a au moins un cas qui déclenche l'anomalie et un cas qui ne la déclenche pas.
- Les valeurs affichées dans le HTML sont échappées ; les CSV exportés neutralisent les formules.
- Pas de dépendance ajoutée sans la mentionner dans le message de commit.

## Git

- Branche par étape ou par sujet, à partir de `main`. Pas de commit direct sur `main`.
- Messages de commit en français, à l'impératif ou au passé simple court (`docs: rédige le README`).
- Ne committer que sur demande explicite de l'utilisateur.
