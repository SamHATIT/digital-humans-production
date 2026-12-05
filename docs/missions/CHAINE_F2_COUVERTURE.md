# Mission F2 — Un calcul de couverture qui dit vrai : inventaire, référentiel officiel, citations

Rédigée le 05/12/2026 après l'essai de bout en bout (exécution 196). Accord de Sam le 05/12. À lancer après F1 (la
version en vigueur et les entrées complètes en sont des prérequis). Constats : n° 6, 7, 8, 18 de
`/root/workspace/essai-anthropic-20261205/CONSTATS_ESSAI_20261205.md`. Même cadre que F1 §0 (budget Anthropic : 1 $).

## 1. Les défauts, mesurés le 05/12
- `agents/roles/salesforce_research_analyst.py` (validation programmatique) : objets cherchés dans `data_model`
  seulement ; métadonnées Agentforce (`GenAiPromptTemplate`, `AiAuthoringBundle`…) déclarées « manquantes » alors que
  Marcus les décrit dans `automation_design` ; automatisations comparées **mot à mot** (phrases d'Olivia contre noms de
  flows) → 0 %. Score 73 % puis 74,8 % après une révision qui avait tout ajouté ; recalcul à la main sur le livrable réel :
  97 % (seuil 95 %).
- Les fusions déclarées par Marcus (décision AD-06) sont lues comme des manques ; la révision a alors réintroduit les deux
  métadonnées fusionnées.
- `emma/fix_instructions` affirme l'absence d'éléments présents (vue tronquée — traitée par F1) et classe en priorité
  basse une exigence obligatoire (Agent Script, BR-018).

## 2. Objectifs
**F2.1 — Référentiel officiel.** Index construit depuis le coffre (`/root/workspace/coffre-sf/coffre`, lecture seule) :
objets standard (`object-reference--*`, 2 001 fiches) et types de métadonnées (`api-metadata--*`, 918 fiches ; rapport de
couverture `metadata-coverage-report--*`), nom exact avec la casse tirée du titre de chaque fiche. Complété, quand le
projet a une org, par ses objets personnalisés et de paquets (lecture seule). Régénérable, versionné avec le coffre.

**F2.2 — Inventaire de la conception, par script.** Construit depuis les sections de Marcus, le type déduit de la section
(`flows` → Flow, `prompt_templates` → GenAiPromptTemplate, sujets de l'agent → GenAiPlugin, `custom_objects` →
CustomObject, etc.), sans demander à Marcus de l'écrire. Seul ajout côté Marcus : un champ `remplace` dans ses décisions
d'architecture pour les fusions et renommages (quelques jetons). Les objets standard cités sans modification sont listés à
part et ne sont pas des manques.

**F2.3 — Besoins typés côté Olivia.** Chaque besoin porte le type attendu sous le même nom officiel (un mot par besoin).

**F2.4 — Comparaison déterministe.** Type à type, nom à nom, après normalisation sur le référentiel ; les fusions déclarées
valent correspondance ; un nom absent du référentiel est une **erreur signalée**, pas un manque. Le score reste
programmatique et reproductible (même entrée → même score).

**F2.5 — Le modèle pour lever les faux écarts, avec citation.** Pour chaque manque restant, Emma cite le passage exact de la
conception qui le couvre, ou le confirme manquant. Un « présent » sans citation retrouvée **telle quelle** dans le texte
(vérifié par script) est refusé. Le modèle ne peut qu'enlever des faux écarts prouvés, jamais monter la note par jugement.
Priorité d'un écart = priorité de l'exigence d'origine (une exigence MUST ne produit pas d'écart « low »).

## 3. Preuves exigées
Rejeu sur les conceptions sauvegardées de l'exécution 196 (avant révision, id 1217 ; après, id 1222) : scores attendus
proches du recalcul du 05/12 (≥ 95 %), liste des écarts restants relue une par une dans le rapport (vrais / faux), aucune
fusion AD-06 comptée comme manque. Contrôle négatif : une conception dont on retire `DH_Draft_Reply` fait apparaître ce
manque. Tests rouges d'abord ; suite complète.

## 4. Hors périmètre
Routeur par tâche (F3), interface, savoir-faire validé.

## 5. Rapport
`docs/missions/RAPPORT_CHAINE_F2.md`, même plan que F1.
