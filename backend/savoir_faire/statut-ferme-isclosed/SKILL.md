---
name: statut-ferme-isclosed
description: 'Tester IsClosed plutôt qu''un libellé de statut. À charger pour : architect (design, patch,
  fix_gaps) quand la tâche touche validation_rules, validation rule, règle de validation.'
license: propriétaire Samhatit Consulting
metadata:
  version: '1'
  statut: admise
  agents: architect
  modes: design,patch,fix_gaps
  mots_cles: validation_rules,validation rule,règle de validation
  impact: normal
  origine: constat_client · exécution 196 · livrable 1222
  validateur: modele
  modele_validateur: claude-opus-5-5
  source_officielle: object-reference--object-casestatus.md
  non_regression: ameliore sur ['1222', '1128', '697']
  admise_le: '2026-12-05T23:14:31+00:00'
---
# Tester IsClosed plutôt qu'un libellé de statut

## Règle
Dans une règle de validation ou un flow qui réagit à la fermeture d'un Case, tester le champ booléen IsClosed (par exemple ISCHANGED(IsClosed) && IsClosed) plutôt qu'une valeur de la liste Status (ISPICKVAL(Status, 'Closed')) : les valeurs de statut sont propres à chaque org, souvent traduites, et plusieurs valeurs peuvent représenter un Case fermé.

## Pourquoi
Une valeur de statut renommée, traduite ou ajoutée rend la règle inopérante sans erreur visible : la requête se ferme sans que la règle se déclenche.

## Source officielle (coffre Salesforce, `object-reference--object-casestatus.md`)
> Multiple case status values can represent a closed Case.

## Origine
constat_client — exécution 196, livrable 1222.
Le dossier complet (validation, non-régression) est dans `references/dossier.json`.
