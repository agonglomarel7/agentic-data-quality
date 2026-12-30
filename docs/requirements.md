# Agentic Data Quality Assistant : spécification

Statut : version 1.0 du cahier des charges, validée par le métier.
Langue du document : français.

## 1. Contexte et problème

Une entreprise reçoit chaque jour des fichiers CSV provenant de plusieurs systèmes. Ces fichiers contiennent régulièrement des doublons, des valeurs manquantes, des formats incohérents et des anomalies métier. Ces défauts faussent les tableaux de bord, la facturation et les stocks.

Le contrôle est aujourd'hui manuel : il est lent, difficile à reproduire et ne laisse aucune trace.

**Objectif :** une application Python qui contrôle la qualité des fichiers CSV, produit un rapport d'anomalies, propose des corrections validées par un humain et conserve un historique des exécutions.

## 2. Utilisateurs

| Utilisateur | Besoin principal |
|---|---|
| Analyste / gestionnaire de données | Déposer un fichier, lire le rapport, valider les corrections |
| Ingénieur data | Lancer le contrôle en ligne de commande, exploiter le code de sortie et le JSON |
| Responsable métier | Définir les règles, suivre le statut global |
| Producteur des données | Recevoir la liste précise des lignes à corriger |

## 3. Périmètre

### 3.1 Inclus dans la version 1

- Import de fichiers CSV, avec encodage et séparateur configurés ou détectés.
- Contrat de données par source, au format YAML : colonnes, types, colonnes obligatoires, clés uniques, formats, bornes, règles croisées.
- Contrôles :
  - schéma (colonnes présentes, types) ;
  - valeurs manquantes ;
  - doublons exacts et doublons par clé métier ;
  - formats (date, montant, adresse e-mail) ;
  - règles métier (voir section 5).
- Rapport au format JSON et HTML : statut global, compteurs par règle et par sévérité, ligne, colonne, valeur et message pour chaque anomalie.
- Propositions de correction (ancienne valeur, nouvelle valeur, raison), acceptées ou rejetées une à une par l'utilisateur. Les corrections validées sont appliquées à un **nouveau** fichier, accompagné d'un journal des modifications. Le fichier source n'est jamais modifié.
- Interface en ligne de commande (CLI).
- Interface web : dépôt de fichiers, consultation des rapports, validation des corrections, téléchargement des résultats.
- Interface bilingue français / anglais, avec commutation dans l'application.
- Thème clair et thème sombre.
- Générateur de données fictives avec anomalies injectées et liste des anomalies attendues.
- Historique des exécutions stocké dans des fichiers JSON (pas de base de données).
- Règles de qualité relatives aux relations entre fichiers successifs (doublons par clé métier, y compris entre fichiers de jours différents).

### 3.2 Version 2 (optionnelle, hors livraison v1.0)

- Assistant LLM : synthèse en langage naturel, causes probables, suggestions de règles et de corrections.
- Tendances dans le temps et détection statistique d'anomalies.

### 3.3 Hors périmètre

- Base de données.
- Authentification et gestion des droits utilisateurs.
- Planification automatique des exécutions.
- Connecteurs vers les systèmes sources.
- Très gros volumes (au-delà de 100 000 lignes par fichier).

## 4. Contraintes techniques

### 4.1 Langages et outils

- Python 3.12 au minimum ; la CI teste 3.12 et 3.14.
- Bibliothèques : pandas (traitement), Pydantic (configuration et modèles), Typer (CLI), Streamlit (interface web), Jinja2 (rapport HTML), pytest (tests), Ruff (lint et format), mypy (types).
- Environnement : `venv` et `pyproject.toml`.

### 4.2 Conventions de code

- Code, noms d'identifiants et API en anglais.
- Commentaires de code en français.
- Messages destinés à l'utilisateur : traduits (français par défaut, anglais disponible).

### 4.3 Performance

- 100 000 lignes traitées en moins de 30 secondes sur un poste de développement standard.

### 4.4 Intégrité et reproductibilité

- Le fichier source n'est jamais modifié ; son empreinte (SHA-256) est vérifiée avant et après exécution.
- Deux exécutions sur les mêmes entrées produisent les mêmes anomalies, dans le même ordre.

### 4.5 Sécurité

- Le contenu des CSV est traité comme non fiable.
- Échappement de toutes les valeurs affichées dans le rapport HTML.
- Neutralisation des formules (`=`, `+`, `-`, `@` en début de cellule) dans les CSV exportés.
- Aucune clé API dans le dépôt ; configuration par variables d'environnement.

### 4.6 Assistant LLM (version 2)

- Désactivable ; l'application fonctionne entièrement sans clé API.
- Modèle : `claude-haiku-5-5` (le plus économique de la famille Claude 5).
- Envoi uniquement d'agrégats et d'un échantillon masqué ; jamais le fichier complet.
- Sortie structurée, validée avant utilisation.
- Aucune correction appliquée automatiquement par le LLM.
- Tests avec un client simulé ; aucun appel réseau dans la CI.

### 4.7 Open source

- Dépôt GitHub public : https://github.com/agonglomarel7/agentic-data-quality
- Aucune donnée réelle dans le dépôt : uniquement des données fictives.

## 5. Règles de qualité

### 5.1 Sévérité et statut

| Sévérité | Effet sur le statut |
|---|---|
| Erreur | Bloque le fichier : statut `REJECTED` |
| Avertissement | N'empêche pas le traitement : statut `PASSED_WITH_WARNINGS` |
| Information | Aucun effet sur le statut |

Statut global : `PASSED` si aucune anomalie, `PASSED_WITH_WARNINGS` si seulement des avertissements, `REJECTED` s'il existe au moins une erreur.

Le code de sortie de la CLI suit le critère 6 (section 7).

### 5.2 Modèle de données de référence (ventes fictives)

Trois sources, chacune avec son contrat YAML :

- **orders** : `order_id` (clé unique), `order_date`, `customer_id`, `product_id`, `quantity`, `unit_price`, `total_amount`, `delivery_date` (facultative).
- **customers** : `customer_id` (clé unique), `name`, `email`, `country`.
- **products** : `product_id` (clé unique), `label`, `category`, `unit_price`.

Devise : euro (€), séparateur décimal `.`, dates au format ISO 8601 (`AAAA-MM-JJ`).

### 5.3 Règles

| Identifiant | Règle | Sévérité |
|---|---|---|
| SCH-001 | Colonne obligatoire absente | Erreur |
| SCH-002 | Type de valeur invalide | Erreur |
| MIS-001 | Valeur manquante dans une colonne obligatoire | Erreur |
| MIS-002 | Valeur manquante dans une colonne facultative | Avertissement |
| DUP-001 | Doublon exact de ligne | Erreur |
| DUP-002 | Clé métier dupliquée (dans le fichier ou avec un fichier précédent) | Erreur |
| FMT-001 | Date invalide ou hors format ISO | Erreur |
| FMT-002 | Montant mal formé | Erreur |
| FMT-003 | Adresse e-mail invalide | Avertissement |
| BUS-001 | Quantité inférieure ou égale à zéro | Erreur |
| BUS-002 | `total_amount` différent de `quantity` × `unit_price` (tolérance de 0,01 €) | Erreur |
| BUS-003 | `delivery_date` antérieure à `order_date` | Erreur |
| BUS-004 | `customer_id` absent de `customers` | Erreur |
| BUS-005 | `product_id` absent de `products` | Erreur |
| BUS-006 | Prix unitaire hors bornes configurées | Avertissement |

Les identifiants de règles sont stables : un identifiant ne change jamais de sens.

### 5.4 Précisions d'interprétation

Ces précisions s'appliquent à toutes les règles ; elles évitent de signaler deux fois une même cause.

- **Doublon exact** : une ligne identique à une autre est signalée par `DUP-001` uniquement, pas aussi par `DUP-002`.
- **Valeur vide ou invalide** : une règle qui dépend d'une valeur n'est pas évaluée si cette valeur est vide ou invalide. Elle est signalée par `MIS-001`, `FMT-001` ou `SCH-002` à la place. Exemples : `BUS-004` ignore un `customer_id` vide ; `BUS-002` et `BUS-006` ignorent un montant mal formé ; `BUS-003` ignore une date invalide.
- **Bornes par défaut de `BUS-006`** : 1,00 € à 5 000,00 € pour le prix unitaire. Elles sont modifiables dans la configuration.
- **Numéro de ligne** : ligne physique du fichier, l'en-tête étant la ligne 1.
- **Jeu de référence** : les fichiers fictifs et la liste des anomalies attendues sont générés et stockés dans `data/samples/`.
- **SCH-002 contre FMT-002** : `SCH-002` ne porte que sur une valeur qui n'a pas du tout la forme d'un nombre (par exemple `abc` ou `n/a`) dans une colonne `integer` ou `decimal`. Une valeur qui ressemble à un nombre mal écrit (par exemple `12,50` ou `1 000`) relève de `FMT-002`, pas de `SCH-002`.
- **Colonne facultative absente** : elle ne produit aucune anomalie. Seule une colonne obligatoire absente produit `SCH-001`.
- **Doublons entre fichiers** : `DUP-002` compare la clé métier à l'historique seulement pour les sources dont le contrat active `check_history` (les commandes, en V1). Les référentiels clients et produits ne sont contrôlés qu'à l'intérieur de leur fichier, car ils peuvent être renvoyés en entier chaque jour.
- **Historique accepté** : seules les clés des fichiers acceptés (aucune erreur) sont mémorisées. Un fichier rejeté n'alimente pas l'historique, afin qu'une correction puisse être renvoyée sans faux doublon.
- **Premier exemplaire** : dans un fichier, la première occurrence d'une clé n'est jamais signalée ; seules les suivantes le sont.
- **Rôles métier** : les règles BUS-001 à BUS-003 et BUS-006 ne s'appliquent qu'aux colonnes déclarées dans le bloc `business` du contrat (quantité, prix unitaire, montant total, date de commande, date de livraison). Une règle dont une colonne n'est pas déclarée ou absente du fichier n'est pas exécutée : l'absence de la colonne est déjà signalée par SCH-001.
- **Référentiels** : BUS-004 et BUS-005 vérifient qu'une valeur existe dans la clé d'une autre source, déclarée dans `references` du contrat. Le référentiel doit être fourni à l'exécution ; à défaut, l'exécution s'arrête avec une erreur explicite plutôt que de signaler à tort toutes les lignes.
- **Bornes de BUS-006** : bornes incluses (un prix égal à une borne est valide).

### 5.5 Exécution, rapports et historique

- **Acceptation explicite** : un fichier n'entre dans l'historique des clés que si l'utilisateur le demande (`dq check --accept`) et qu'il n'a aucune erreur. Sans cela, revérifier un fichier déjà accepté le signalerait comme doublon de lui-même.
- **Rapports** : chaque exécution écrit un dossier `reports/<identifiant>/` contenant `report.json` (sans horodatage, donc reproductible) et `report.html` (échappé, thème clair et sombre).
- **Journal** : `state/runs.json` garde la date, la source, l'empreinte, le statut et les compteurs de chaque exécution. La commande `dq history` les affiche.
- **Codes de sortie** : 0 conforme (avertissements compris), 1 au moins une erreur, 2 erreur d'exécution.

## 6. Parcours utilisateur principaux

1. **Contrôle en CLI** : `dq check <fichier> --source orders` produit le rapport JSON et HTML, puis renvoie le code de sortie.
2. **Contrôle en interface web** : dépôt du fichier, choix de la source, affichage du rapport, filtrage par règle ou sévérité.
3. **Validation des corrections** : pour chaque proposition, l'utilisateur accepte ou rejette. Il génère ensuite un fichier corrigé et son journal.
4. **Consultation de l'historique** : liste des exécutions passées avec statut et date.

## 7. Critères d'acceptation

1. Sur les jeux fictifs, 100 % des anomalies injectées sont détectées, sans faux positif sur le jeu propre.
2. Chaque anomalie indique la règle, la sévérité, la ligne, la colonne, la valeur et le message.
3. Deux exécutions identiques produisent des résultats identiques.
4. L'empreinte SHA-256 du fichier source est identique avant et après exécution.
5. Seules les corrections validées figurent dans le fichier exporté et dans le journal.
6. CLI : code 0 (aucune erreur), 1 (au moins une erreur bloquante), 2 (erreur d'exécution). Les avertissements seuls donnent 0.
7. Fichier vide, colonne absente ou encodage incorrect : message clair, sans trace brute.
8. L'application fonctionne sans clé API ; une panne du LLM n'empêche pas la production du rapport.
9. Ajouter une source ou modifier un seuil ne demande que de la configuration, sans modifier le code.
10. 100 000 lignes traitées en moins de 30 secondes.
11. CI verte (lint, types, tests) ; couverture du moteur de règles ≥ 85 %.
12. Interface disponible en français et en anglais, avec thème clair et thème sombre.

## 8. Points ouverts

- Interprétation retenue pour la décision 4 : les erreurs bloquent, les avertissements non.
- Le modèle `claude-haiku-5-5` est tarifé à 0,10 $ par million de tokens en entrée et 0,50 $ en sortie. Le budget mensuel reste à fixer pour la version 2.
