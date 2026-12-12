# UC-001-01 dans la section 3 de 198 — extraits côte à côte (mission Qwen4, 12/12/2026)

Même UC en entrée (« Consulter et rechercher le catalogue produits depuis le portail partenaire », BR-001) pour les
quatre sorties. Extraits produits par script (début de la fiche, coupé à 1 400 caractères), sans retouche. Longueur
totale de la fiche entre parenthèses.

## Inkling 2 Mini (medium) — rejeu du 09/12, plafond 1 (4350 caractères)

```markdown
**Batch** : 1/5 (UC-001-01 à UC-007-03 — 20 Use Cases sur 95)

## Introduction

Ce document présente les spécifications des Use Cases du batch 1/5 du projet Vauclerc Thermique — Réseau installateurs. Il couvre les domaines suivants : catalogue partenaire (UC-001), prix de base et remises négociées (UC-002), disponibilité par entrepôt (UC-003), commandes en ligne et récurrentes (UC-004), suivi des commandes et livraisons (UC-005), configuration de devis multi-équipements (UC-006) et approbation des remises (UC-007).

Chaque Use Case est structuré selon un format normalisé : identifiant, titre, contexte métier, acteurs, préconditions et postconditions, flux principal (étapes numérotées), flux alternatifs, règles métier appliquées, objets Salesforce impliqués et agent désigné. Les noms d'API, champs `api_name`, classes, composants et identifiants techniques restent en anglais conformément aux conventions du projet.

**Note de portée** : ce batch couvre uniquement les Use Cases 1 à 20 (UC-001-01 à UC-007-03). Les Use Cases restants (21 à 95) seront couverts dans les batches suivants.

---

## UC-001-01 — Consulter et rechercher le catalogue produits depuis le portail partenaire

**Description et contexte métier** : Le partenaire (installateur ou distributeur) se connecte au portail Experience Cloud et consulte le catalogue produits de Vauclerc Thermique. Le catalogue doit afficher 
[…]
```

## Qwen4-35B-A3B (low) — rejeu du 12/12, plafond 1 (5737 caractères)

```markdown
## UC-001-01 — Consulter et rechercher le catalogue produits depuis le portail partenaire

### Description et contexte métier

Le partenaire (installateur ou distributeur) doit pouvoir consulter de manière autonome le catalogue Vauclerc Thermique depuis le portail Experience Cloud, sans l'intermédiation d'un commercial. Le catalogue regroupe environ 3 500 références réparties en trois catégories : Machines, Pièces détachées et Accessoires. Cette consultation en libre-service est un prérequis de la stratégie d'adoption du canal en ligne (objectif de 70 % de commandes installateurs passées en ligne — voir UC-004-04) : un partenaire qui ne trouve pas ou facilement une référence ne commande pas en ligne.

Le cas d'utilisation met en œuvre le principe de **visibilité contrôlée** : seules les produits à la fois actifs (`IsActive = true`) et explicitement publiés sur le portail (`Visible_Portail__c = true`) sont exposés. Cette règle protège les références non commercialisées auprès du réseau et les données tarifaires non contractualisées.

### Acteurs

- **Principal** : Installateur / Distributeur (utilisateur Experience Cloud).
- **Secondaires** : Administrateur catalogue (publication des références), Système (pagination et filtrage serveur).

### Préconditions

- L'utilisateur dispose d'un compte Experience Cloud actif et d'une licence communautaire attribuée.
- Le jeu de données pr
[…]
```

## Qwen4-35B-A3B (high) — rejeu du 12/12, plafond 4 (5399 caractères)

```markdown
### UC-001-01 — Consulter et rechercher le catalogue produits depuis le portail partenaire

**Description et contexte métier**

Le partenaire installateur ou distributeur doit pouvoir consulter l'intégralité du catalogue Vauclerc Thermique (environ 3 500 références réparties en Machines, Pièces détachées et Accessoires) depuis le portail Experience Cloud, de manière fluide et sans passer par un commercial. Ce cas d'utilisation constitue le point d'entrée du parcours d'achat B2B : il conditionne la découverte produit, la consultation tarifaire (UC-002-03) et la mise au panier (UC-004-01). Le catalogue est exposé avec une pagination côté serveur afin de garantir les performances sur un volume de 3 500 références et d'éviter tout traitement côté client de grande taille.

**Acteurs**

- **Installateur / Distributeur** — utilisateur Experience Cloud, profil « Partenaire », acteur principal.
- **Administrateur catalogue (back-office)** — alimente et publie les références ; acteur secondaire, hors périmètre de ce cas.

**Préconditions**

1. Le partenaire dispose d'un utilisateur Experience Cloud actif, rattaché à un `Account` de type partenaire.
2. Le partenaire dispose du jeu de permissions `Partner_Catalog_Access` (accès aux objets `Product2`, `ProductCategory`, `ProductCategoryProduct` en lecture, selon les règles de partage).
3. Le catalogue de référence est chargé et publié : `Pr
[…]
```

## Anthropic (Opus 5.5) — exécution 198 du 07/12, lot 1 (réponse lue dans dh_ui_parallele, copie) (3575 caractères)

```markdown
## Lot 1 — UC-001-01 à UC-007-03

---

### UC-001-01 — Consulter et rechercher le catalogue produits depuis le portail partenaire

| Élément | Détail |
|---|---|
| Exigence parente | BR-001 |
| Acteur principal | Installateur / Distributeur (utilisateur Experience Cloud) |
| Déclencheur | Le partenaire se connecte au portail et ouvre la page Catalogue |
| Automatisation | Apex |
| Agent responsable | **Zara** (LWC) — contributeurs : Diego (contrôleur Apex), Raj (permissions) |

**Description et contexte métier**
Le catalogue compte environ 3 500 références : machines, pièces détachées et accessoires. Les partenaires doivent trouver rapidement une référence, en particulier par son code produit, sans appeler le service commercial. Ce cas d'utilisation est le point d'entrée du parcours partenaire. Il conditionne l'adoption du portail.

**Préconditions**
- Le partenaire dispose d'un utilisateur Experience Cloud actif rattaché à un compte partenaire.
- Le jeu d'autorisations `Partner_Catalog_Access` est attribué à l'utilisateur.
- Les produits sont catégorisés (`ProductCategory` / `ProductCategoryProduct`) et le champ `Type_Article__c` est renseigné.

**Postconditions**
- Le partenaire visualise uniquement les produits actifs et visibles sur le portail.
- La fiche détaillée du produit sélectionné est affichée.
- Aucune donnée n'est modifiée (cas de consultation).

**Flux principal**
[…]
```
