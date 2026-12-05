# Mission F5 — Worker et reprise robustes, experts en parallèle, gabarit SDS en français

Rédigée le 05/12/2026, accord de Sam le 05/12 (« ok, bonne idée, vas-y »). Lancée par enchaînement automatique après F4,
dans la même branche `ui/interface-adaptative` (`/root/workspace/wt-ui-adaptative`) : les fichiers recoupent ceux de F1.
Même cadre que F1 §0. Budget Anthropic : 2 $ au plus (passage réel final limité) ; le reste sur Bolt / Inkling ou simulé.

## 0. Avant tout : re-mesurer le backlog
Le backlog `docs/BACKLOG_GOLIVE_2026-10-01.md` n'est plus à jour depuis le 30/09 et plusieurs vagues sont passées
(voir `CHANGELOG.md`, rapports `docs/missions/RAPPORT_VAGUE*`, F1 à F4 de cette nuit). Pour chaque point ci-dessous,
établis d'abord son statut réel dans le code de la branche (règle 4 : mesurer, ne pas reprendre le document). Un point
déjà corrigé est noté comme tel, preuve à l'appui, et n'est pas retravaillé. Mets à jour le backlog à la fin.

## 1. Points
- **CAL-01** `worker.py` : `job_timeout` constante globale (passée à 21 600 pour la calibration) — la rendre configurable
  par type de tâche, avec une valeur par défaut raisonnable et documentée.
- **CAL-02** Une exécution tuée par le délai reste `RUNNING` sans erreur visible : la marquer en échec, avec le motif,
  une alerte admin et un message au client.
- **CAL-03 / CAL-04 / CAL-05** Reprise : `/execute/{id}/resume` ne connaît qu'une phase pour une exécution FAILED ;
  transitions de la machine à états refusées à la reprise ; jobs d'une exécution FAILED traités en fantômes. Reprise depuis
  la dernière phase terminée (`last_completed_phase`), jamais un `resume_from` inconnu rejoué depuis le début (règle 6 :
  une valeur inconnue est refusée).
- **CAL-07** Les reprises enfilent toujours sur la file `digital-humans` : utiliser la file de l'environnement (le studio de
  test a sa propre file `dh-ui`).
- **CAL-11 (haute)** Au démarrage, chaque worker marque FAILED toutes les exécutions RUNNING : ne toucher qu'aux exécutions
  réellement orphelines (job absent de la file, battement de cœur expiré), jamais à celles d'un autre worker ou d'un job
  vivant ; ne jamais relancer et refacturer un SDS automatiquement (revue du comité du 20/11).
- **CAL-10** Experts de la phase 4 (Elena, Jordan, Aisha, Lucas) en parallèle plutôt qu'en série, avec un plafond de
  concurrence configurable et un échec isolé par expert (un expert en échec ne fait pas tomber les autres ; il est dit).
- **GL-12** Gabarit SDS (`tools/templates/sds_shell.html.j2` et partiels, ou leur emplacement actuel) : phrases fixes en
  anglais (« Olivia produced N… ») → selon la langue du projet, français par défaut ; mêmes données.
- **GL-26** Persona : Olivia se présente comme « Project Manager senior » ; c'est Sophie. Corriger le prompt et ajouter un
  test qui vérifie le rôle annoncé de chaque agent contre `agents_registry.yaml`.

## 2. Preuves exigées
Tests rouges d'abord pour chaque point traité ; scénarios réels sur l'environnement de test : délai dépassé simulé →
exécution en échec avec motif ; redémarrage du worker pendant une exécution vivante → elle n'est pas marquée FAILED ;
reprise d'une exécution FAILED depuis sa dernière phase ; phase 4 en parallèle (durée mesurée avant / après sur Bolt) ;
SDS régénéré depuis les données de l'exécution 196 avec les phrases fixes en français. Suite complète comparée à la
référence.

## 3. Rapport
`docs/missions/RAPPORT_F5_WORKER.md` : statut re-mesuré de chaque point, fait (preuve exécutée), non confirmé, ouvert,
non fait et pourquoi, décisions prises seul, erreurs, coût Anthropic ; backlog mis à jour.
