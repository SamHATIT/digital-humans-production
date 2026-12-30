# Changelog — Digital Humans Production

All notable changes to this project are documented in this file.
Format: [ID] Description | Commit | Date

---

## 2026-12-30 — SDS : finitions relevées sur la 207

Branche `correctifs/sds-finition-20261230`. SDS complet d'un seul trait : 7,1/10, aucune erreur bloquante, 4 804 crédits.

- **Plan** — décision de mise en service, puis mise en production, puis ce qui se contrôle ou se charge en production ; rien de ce qui
  précède n'attend ce qui suit. Une revue ne vaut plus quelques secondes (0,25 jour au moins).
- **Section 1.2** — des objectifs écrits un par ligne, sans puce, n'y figuraient pas.
- **Section 10.4** — plus de JSON brut. Une note interne recopiée par Marcus est retirée de la traçabilité.

## 2026-12-29 — Ouvrir le SDS sans le BUILD

Branche `correctifs/build-ferme-20261229`. Trouvé en répétant la mise en production sur une copie.

- **`DH_BUILD_ENABLED=false`** ferme le BUILD partout : routes, traitement de fond, achat du palier Team, bouton du projet. Aucun
  réglage ne le permettait en profil `cloud`. Absent, rien ne change ; illisible, fermé et dit.
- **Progression** — une exécution au BUILD mis en pause répondait 500.
- **Fichiers publiés par mégarde** — cinq SDS d'essai et un rapport de session de 2025 étaient servis par l'application.
- **Migration 040** — son annulation aurait ramené le Free de 300 à 50 crédits par jour.

## 2026-12-29 — SDS : ce que la 206 montrait encore

Branche `correctifs/sds-derniers-20261229`. SDS de la 206 : 7,3/10, une erreur bloquante, neuf majeures. Vérifié sur ses livrables,
sans appel payant.

- **Données réelles** — le chargement précédait la recette, qui s'appuyait dessus. Il devient l'essai, dit comme tel ; les données
  réelles se chargent après la mise en production, dans une tâche à elles.
- **Dépendances** (`wbs_dependances.py`) — 15 tâches de construction sur 49 n'en avaient aucune. Le code relie les prérequis nommés à la
  tâche qui les crée, sans boucle ni attente d'une phase livrée plus tard. 206 : 89 liens ; 205 : 70.
- **Inventaire de déploiement** (`inventaire_deploiement.py`) — complété d'après la conception et le WBS : trois règles manquaient.
- **Org hors production** — une Developer Edition ou une sandbox est annoncée au test de connexion, dans la section 5 et à Marcus,
  qui reçoit aussi l'édition lue.
- **Affichage** — plus de « None » ; « COUVERTURE SUFFISANTE » au lieu de « APPROUVÉ », avec le nombre de points à trancher.

## 2026-12-29 — SDS : une org qui contient déjà quelque chose

Branche `correctifs/sds-org-existante-20261229`. Trouvé au lancement de la 206, sur l'org qui porte déjà l'application de la 205.

- **La conception ignorait l'état des lieux** — calculé puis jamais transmis au prompt. Marcus reçoit maintenant l'existant et ses
  règles : préserver, réutiliser à propos, ne reprendre aucun nom, dire l'effet sur les réglages partagés.
- **Lecture de l'org** (`inventaire_org.py`) — objets et champs, automatisations, déclencheurs, classes, règles, droits, pages,
  rapports, partage, valeurs de listes. Avant : le nom des objets et cinq objets standard. Une lecture en échec est dite « non lue ».
- **Type de projet** — le choix du cadrage n'était pas enregistré ; les agents lisaient toujours « aucune org existante ». Un projet
  déclaré neuf dont l'org est déjà construite passe en « existing ». Les champs d'exemple d'une Developer Edition neuve ne comptent pas.
- **Section 5** — vide pour une org existante ; elle liste ce qui a été lu, sans passer par le modèle.
- **WBS arrêté à tort (206)** — un écart de Jordan qui citait un flow partait au lot des automatisations, où sa tâche était à la fois
  exigée et refusée. Il va maintenant à la passe de Jordan. Une tâche de Jordan dans un lot est retirée par le code, dite au journal et
  dans les métadonnées, au lieu d'être redemandée puis d'arrêter tout le SDS. Le contrôle des écarts reste le juge final.
- Essai réel en lecture seule : 3 objets, 9 automatisations, 2 déclencheurs, 10 règles, 10 classes ; 80 secondes, rien en échec.

## 2026-12-29 — SDS : cohérence finale, mise en production, données personnelles

Branche `correctifs/sds-coherence-20261229`. Contrôle qualité du SDS de la 205 : 7,0/10, dix erreurs majeures.

- **Passe de cohérence** (`passe_coherence.py`) — un appel relit le document assemblé et rend des corrections ponctuelles : extrait,
  remplacement, preuve citée, étapes des tests comprises. Le code vérifie et applique ; il refuse sans preuve, à un endroit ambigu ou sur un identifiant. La
  conception et les cas d'usage, validés par le client, ne changent pas : une contradiction devient une question (section 8.3).
  Une panne laisse le SDS intact et se dit. `DH_PASSE_COHERENCE=off` la coupe.
- **Coût** — essayée sur la 205 avec Opus 5.6 : 476 crédits, 40 corrections prouvées, 9 questions. Comprise dans l'estimation et
  dans l'accord Opus (part fixe et part par cas d'usage), à recaler au prochain SDS complet.
- **Faux fait** — le registre du projet lisait « remplacement d'une ligne » comme une fusion d'objets ; trois agents l'ont repris.
  Nos numéros de livrables n'apparaissent plus dans le document.
- **WBS** (`mise_en_production.py`) — recette validée, puis mise en production, puis données réelles. Le BUILD ne la dit pas faite.
- **Données personnelles et authentification** — demandées à Marcus, affichées en 6.5 ; leur absence se dit.
- **Packs de crédits** — un pack acheté avant le 28 expirait le 28 du mois, et non au même jour un an plus tard.
- **Rendu** — parent et enfant à l'endroit, plus de tableau vide, charge des écarts rapprochée de la charge planifiée.

## 2026-12-28 — BUILD : l'org est réglée avant d'y activer quoi que ce soit

Branche `correctifs/build-reglages-org-20261228`, module `reglages_org.py`. BUILD 205 : alertes de 7 h envoyées à 16 h.

- **Fuseau** — celui de la conception, sinon celui de l'administrateur connecté, posé avant la première phase : une
  automatisation planifiée garde l'heure de l'org au jour de son activation.
- **Erreurs d'automatisation et d'Apex** — envoyées à l'adresse fournie par le client, modifiable ensuite dans Salesforce.
- **Groupe créé et resté vide** — reçoit l'administrateur connecté.
- **Org déjà en service** — jamais modifiée : l'écart est noté « à faire par le client ». Un réglage en échec empêche de dire
  le BUILD réussi.

## 2026-12-28 — BUILD : les tests Apex tournent dans l'org avant de dire « réussi » (B14, B15)

Branche `correctifs/build-tests-executes-20261228`. BUILD 205 : 32 tests rouges sur 52, tâches affichées « terminées ».

- **Diego écrit ses tests en connaissant les règles** — une tâche de test reçoit les règles de validation, les ensembles
  d'autorisations et les flows du WBS, et le code à tester. Il les écrivait en phase 2 sans savoir ce qu'ajoutent les phases 4 et 5.
- **Contrôle de fin de BUILD** — les classes de test livrées sont lancées dans l'org, avec la couverture (75 % au moins, sur nos
  seules classes), les classes qu'aucun test n'exécute et l'état des automatisations. Sinon, le BUILD n'est pas réussi.
- **Un test rouge revient à Diego** — trois corrections au plus par classe. Refusées sans déploiement : un test supprimé, une
  vérification en moins, `SeeAllData`, un code inchangé, une classe étrangère au BUILD. Un changement du code de production
  repasse devant Elena.
- **`scripts/controler_build.py`** — le même contrôle sur un BUILD fini, sans crédit ; `--corriger` pour les corrections.

## 2026-12-25 — BUILD : une phase converge, une relance ne repaie plus tout, banc de rejeu

Branche `correctifs/build-convergence-20261225`. BUILD 205, phase 5, arrêt de 20 h 34 sur un seul défaut.

- **Relance** — les lots d'une phase refusée sont gardés : ils sont relus, et seul un lot visé est refait.
- **Règle de Sam (20 h 37)** — une phase acceptée par Elena n'est plus relue par elle ; les corrections demandées par
  Salesforce sont jugées par Salesforce et par nos contrôles gratuits.
- **Reprise d'un lot** — ce qui n'était pas visé et n'est pas rendu est gardé ; un lot ne redéfinit plus le composant d'un
  autre ; il ne reçoit que ses remarques, puces ou numéros.
- **Contrôles gratuits** (`coherence_droits`) — permission exigée mais absente ou accordée à personne, page jamais activée,
  application inventée, dossier non partagé. Ils n'usent pas les essais d'Elena.
- **Application** — deux tâches qui la complètent sont réunies : l'activation d'une page par Raj était jetée.
- **Banc de rejeu (B13)** — les 44 vraies réponses de la 205 dans les tests, et `scripts/rejeu_build_a_blanc.py` pour la
  validation à blanc par Salesforce.

## 2026-12-25 — BUILD : une reprise vise le bon lot, Salesforce garde ses essais

Branche `correctifs/build-reprise-ciblee-20261225`. BUILD 205, phase 5.

- **`plan.json`** — Elena y vise une opération de Raj ; le composant est dans sa phrase. Non reconnu, il faisait refaire les
  treize lots pour un seul nom faux. Seuls les défauts bloquants font refaire un lot, plus les avertissements.
- **Les lots de Raj se voient** — chacun reçoit ce que les autres tâches de la phase ont produit (noms, partages, colonnes
  des rapports). Deux lots peuvent compléter le même objet ; une tâche peut ajouter à un ensemble d'autorisations un
  onglet, une application ou une permission personnalisée (nouvelle).
- **Pages activées** — le modèle montre l'activation, sans laquelle une page déployée n'est vue de personne.
- **Deux compteurs** — trois essais pour Elena, cinq pour Salesforce, qui ne signale qu’une erreur par composant. Un compteur commun ne laissait plus d'essai pour
  corriger un refus de Salesforce après deux remarques d'Elena.

## 2026-12-25 — BUILD de la 205, phase 5 : droits, vues, pages, tableau de bord

Même branche. Phases 1 à 4 déployées pour de vrai. Phase 5 arrêtée par la limite de dépense de l'espace API ; les réponses
réelles de Raj, reprises à blanc, sont acceptées par Salesforce avec ces correctifs.

- **Objet redéfini par supposition** — pour régler le partage, Raj rendait un objet complet aux valeurs supposées : le
  numéro automatique devenait du texte. La définition de la phase 1 fait foi, le fichier n'apporte que le reste.
- **Onglets et application perdus** — un ensemble d'autorisations complété par une autre tâche perdait ses onglets et la
  visibilité de l'application. Ils sont réunis ; les droits, eux, ne viennent que d'un lot.
- **Flows en brouillon** — six sur neuf, « prêts à activer », et aucune étape n'active : un flow livré est actif.
- **Vues** : colonnes système (`OwnerId` → `OWNER.ALIAS`). **Tableau de bord** : axe automatique. **Pages** : tri par défaut
  des listes associées, propriétés obligatoires dites à Raj.

## 2026-12-25 — Les agents reçoivent les vraies signatures Apex

Branche `correctifs/build-signatures-20261225`. Le contexte donnait `getAvailablePieces()` sans paramètre et taisait les
méthodes qui rendent une liste : les tests appelaient des signatures inventées, une reprise de phase à chaque BUILD
(205, deux passages). Signature complète désormais, annotation `@AuraEnabled` comprise, pour Diego, Zara et Raj.

## 2026-12-25 — BUILD de la 205, phase 2 : une clause déplacée, un cumul créé trop tard

Branche `correctifs/build-phase2-20261225`. Phase 1 déployée pour de vrai ; phase 2 refusée par Salesforce.

- **`WITH USER_MODE ALL ROWS`** — Diego l'écrivait juste, notre nettoyage déplaçait la clause après `ALL ROWS` : il ne
  pouvait pas corriger. Une clause déjà à sa place n'est plus touchée.
- **Formules et cumuls en phase 1** (`dev_formula`) — créés en phase 4, ils manquaient au code de la phase 2.
- **Phase déployée, puis complétée** — à la reprise, seules les tâches ajoutées sont faites ; le reste de la phase n'est
  ni regénéré ni redéployé.
- **Avis d'Elena sur plusieurs fichiers** (« A.cls, B.cls ») — chacun est reconnu.

Vérifié à blanc sur l'org : le code réel de Diego (12 fichiers) et les quatre champs sont acceptés par Salesforce.

## 2026-12-24 — BUILD de la 205 : les remarques d'Elena arrivent, le plan de Raj n'est plus dénaturé

Branche `correctifs/build-phase1-20261224`. Le BUILD de la 205 s'est arrêté en phase 1 : 240 crédits, rien d'écrit
dans l'org. Constats exécutés sur les réponses réelles, puis en répétition sur Bolt avec validation à blanc par
Salesforce.

- **Boucle de correction** — l'avis d'Elena était lu à la racine du résultat, alors qu'il est sous
  `content.code_review` : remarques et consignes toujours vides, phases refaites à l'aveugle. Un lot refait
  recevait aussi son propre objet dans « Ne recréez pas » ; Elena refusait pour l'ordre des étapes d'un
  déploiement unique.
- **Traduction du plan** (`champs_metadonnees`) — formules écrites en simple texte, Master-Detail « obligatoire »,
  contrainte de suppression, unicité, identifiant externe, historique, filtres : traités. Ce qui ne peut pas être
  écrit est refusé avec la forme attendue, avant Elena. Fichiers XML de la phase 1 conservés.
- **Valeurs standard** — les valeurs existantes de l'org sont relues et gardées ; lecture impossible, refus.
- **Apex et LWC** — `WITH SECURITY_ENFORCED` refusé en API 68 : `WITH USER_MODE`. Déclencheurs rangés, `-meta.xml`
  écrits au déploiement. Un test Jest n'est plus jugé comme un composant.
- **Réponses de Raj** — seul le premier bloc JSON était lu, les composants des suivants disparaissaient sans un mot :
  tous sont lus, et un bloc illisible fait refaire le lot.
- **Fichier que le CLI ne sait pas convertir** — l'erreur revient à l'agent qui l'a écrit ; la phase s'arrêtait sans
  nouvel essai.
- **Reprise d'un lot** — l'agent reçoit la version refusée, qu'il devait corriger sans la voir. Un lot refait ne reçoit plus les remarques destinées aux autres : il recréait leurs
  composants. Suffixe de fichier manquant complété quand le dossier n'en admet qu'un.
- **Phase 5** — rapports, tableaux de bord, pages, actions, groupes et règles de partage : Raj reçoit un modèle accepté
  par Salesforce, joint aux seules tâches concernées. Régler le partage d'un objet déjà créé reprend sa définition
  complète (« Must specify a non-empty label »).
- **Vues** — format documenté en phase 5 ; un attribut refusé dit les noms acceptés.
- **Flows** — texte XML nu échappé, éléments de même type regroupés ; Raj reçoit un exemple de flow planifié avec
  notification, accepté par Salesforce à blanc, et les valeurs exactes attendues.
- **Contexte** — les agents suivants voient le type des champs et ceux en lecture seule ; droits : classes, onglets,
  applications ; vues : filtres et colonne du nom.

## 2026-12-24 — Essai 205 : accord sur la conservation des échanges, couverture lisible

Branche `correctifs/noms-et-accord-20261224`. Constats de l'essai de bout en bout (execution 205).

- **S9** — Sam a accepté Opus sans voir la notice de 30 jours, et la porte des cas d'usage, où se donne le
  second accord, ne l'affichait pas. Case « J'ai compris… » avant tout accord Opus (quatre écrans) ; Sonnet
  reste libre. Vérifié dans Chrome (17 contrôles), sauf la page de cadrage (test de branchement seulement).
  La case n'est pas enregistrée côté serveur.
- **Couverture** — deux faux manques (`ListView`, `CustomTab`) : onglets d'application et vues nommées dans
  la traçabilité n'étaient pas lus. Livrable 1352 rejoué hors ligne : 94,8 % → 100 %.
- **Porte d'architecture** — « 17 besoins sur 19, 2 à vérifier » en titre, note pondérée en détail.
- **Conception toujours présentée** (décision de Sam, 24/12) — l'approbation automatique à 95 % est retirée
  (trois endroits). Sous 70 %, la révision automatique reste.
- **WBS : chaque écart a sa tâche** — sur la 205, 5 écarts n'avaient aucune tâche (10 règles de validation,
  notification et groupe, contrôleur Apex) et le contrôle répondait « rien ne manque » ; les neuf WBS relus
  (195 à 205) ont tous des écarts non cités. Module `wbs_ecarts` : écart de développement cité par une tâche
  de son agent, sinon un complément, sinon arrêt nommé. Les écarts de Diego vont au lot Apex (ils partaient au
  lot des flows). Chaque lot reçoit les décisions de la conception (partie en cache). Essai gratuit sur Bolt,
  lot Apex de la 205 : 4 écarts sur 4 couverts, les quatre statuts bloquants repris.
- **WBS lisible** — « L4-008 », « PHASE-L4-01 » suivent la renumérotation dans les textes.
- **Studio** — « Word modifiable » attend la fin du SDS ; « juge_qualite » devient « Contrôle qualité ».

## 2026-12-23 — BUILD : essais réels des agents, un gel et des formats illisibles corrigés (B9, suite)

Branche `correctifs/apex-boucle-20261223`. Essais sur Bolt (Spark, gratuit) avec les tâches de la 204 ; exemples de flow validés à
blanc par Salesforce.

- Gel : `sanitize_apex_code` bouclait sans fin dès qu'une classe portait deux requêtes `WITH SECURITY_ENFORCED` sur des lignes
  différentes ; le BUILD restait figé jusqu'à son délai maximal. Réécrit, requête par requête. Il ne casse plus `for(;;)` ni les
  chaînes de caractères.
- Raj, phases 4 et 5 : le prompt liste les opérations et les dossiers que le déploiement sait écrire, donne la version d'API et un
  flow valide au lieu de « … ». Sur 10 tâches réelles : 10 réponses lisibles, 0 opération inconnue, 0 dossier inconnu.
- Un chemin que Salesforce ne reconnaît pas (`lightningPages/`…) revient à son auteur avant toute revue payée ; la table vient
  du registre du CLI (`app/data/dossiers_metadonnees.json`).
- Deux lots pour un même ensemble d'autorisations : le plus complet est gardé, plus le premier venu.
- Droits : un ensemble d'autorisations prévu en lecture seule recevait création et modification (le générateur lisait
  `allowCreate`, « oui » par défaut, Raj écrit `allow_create`). Un droit non accordé explicitement est maintenant refusé.
- Phase 6, Aisha : son prompt demandait un format que le code ne lisait pas, et ses fichiers n'étaient jamais chargés. Elle rend
  des CSV, des scripts et un plan d'étapes, contrôlé (colonnes, identifiant externe, aucun effacement) puis exécuté dans l'ordre ;
  une ligne refusée est un échec, qui lui revient. Toutes ses tâches vont en phase 6.
- Les champs créés par déploiement ne sont visibles de personne, administrateur compris (constaté sur `sandbox-build`) : un
  ensemble technique `DH_Chargement_Donnees` est attribué le temps du chargement, puis retiré.

## 2026-12-23 — BUILD, du WBS à l'org (B9, B5, B2) ; effacement et abonnement (L8) ; besoins et droits dans le SDS (S15)

Branche `correctifs/build-contenu-20261223`. Aucun appel payant ; validations à blanc sur les orgs Developer Edition.

- B9, contenu : seul le titre des tâches arrivait aux développeurs (330 tâches en base, 0 description). Spécification,
  critères et livrables du WBS sont enregistrés et transmis ; les tâches déjà créées sont complétées à la relance.
- B9, destinataire : documentation, recettes et campagnes de test reviennent à une personne (SKIPPED avec la raison), les
  déploiements sont faits par le BUILD. Mises en page, applications et rapports vont à Raj, en phase 5.
- B9, déploiement : `sf` partait hors d'un projet Salesforce, donc aucune phase 2, 3 ou 5 ne pouvait passer. Flows XML et
  permission sets JSON n'étaient jamais déployés. Un seul déploiement par phase, tout ou rien, validé à blanc (B5).
- B9, boucle : le marqueur `// FILE:` imposé à Raj est lu ; Elena voit les opérations ; une opération inconnue ou une erreur de
  Salesforce sur un composant revient à l'auteur de ce composant ; l'org est contrôlée avant le premier appel payé.
- B2 : BUILD d'une org connectée par OAuth, par une session `sf` temporaire à chaque phase ; trousseau du serveur intact.
  Commandes `sf` à exécutable doublé corrigées (récupération, scripts de données).
- B4, partiel : les tâches de l'agent Agentforce ne cassent plus la phase Apex et sont dites non construites. Leur publication
  demande un CLI plus récent que 2.113.6.
- L8 : effacer un compte arrête d'abord son abonnement Stripe ; Stripe injoignable = effacement partiel, alerté et repris.
- S15 : besoins du brief entiers en 1.2 ; matrice des droits par objet et par champ en 6.5.

## 2026-12-23 — BUILD : états du projet, santé du worker, journal long (B3)

Branche `correctifs/build-etats-20261223`. Aucun appel payant.

- Un BUILD réussi passe le projet à `BUILD_COMPLETED` ; il restait « en cours » pour toujours. Un BUILD refusé par la porte
  des droits clôt l'exécution au lieu de la laisser RUNNING.
- La relance d'un BUILD annulé (admise depuis D2) restait RUNNING après la fin du job : la machine d'états refusait l'entrée,
  donc la sortie. Elle passe par `queued`. Le motif d'un BUILD arrêté est écrit au journal, avec la phase.
- `/workers/health` : un worker occupé par un long appel est `busy` (200) si un de ses jobs bat ; sans battement, 503.
- Journal « tronqué à 48 Ko » : c'est `journald`, qui coupe toute ligne de plus de 49 152 octets. Le résultat du BUILD est
  écrit en parties numérotées (`app/utils/journal_long.py`).
- Interface : libellés des deux états du BUILD, bouton « Relancer le BUILD » après un échec ou une annulation.
- Sécurité : `GET /execute/{id}/budget` répondait sans connexion pour toute exécution ; réservé à son propriétaire.

## 2026-12-23 — Lecture de l'org, estimations recalées, Free à 300 (S5, S8, S12) et interface SDS (S6, S9, S14)

Branches `correctifs/sds-interface-20261223` et `correctifs/sds-org-estimations-20261223`. Aucun appel payant.

- S5 : l'état des lieux annonçait 0 objet et une édition inconnue : l'option `--sobject-type` n'existe pas et l'échec était
  ignoré. Commande corrigée (1 740 objets sur l'org de démonstration), édition lue dans `Organization`. Une lecture en échec
  est dite à Marcus et tracée, jamais rendue comme « 0 ». Marcus reçoit les objets personnalisés et le nombre d'objets standard.
- S8 : montants recalés sur la 204 (plus haut ratio pour le consentement, moyenne 203-204 pour l'en-tête), sans la relance au WBS.
- S12 : migration `040`, Free à 300 crédits par jour sur une base neuve ; aucun effet sur les bases actuelles.
- S6 : connexion de l'org dans le parcours de Sophie, facultative, formulaire partagé avec le formulaire détaillé.
- S14 : bouton « Word modifiable » dans l'écran SDS du studio. S9 : notice sur la conservation des échanges avec Opus 5.6,
  rattachée au modèle (`lib/noticesModeles.ts`) ; texte à valider par Sam.

## 2026-12-23 — Demandes de changement : les agents sont vraiment relancés, un échec se voit (S17)

Branche `correctifs/demande-changement-20261223`. Demande de Sam du 23/12/2026 (20 h 14). Aucun appel payant.

- Avant : Olivia recevait une clé refusée, les experts un mode inexistant, Marcus une conception à refaire sans aucun cas
  d'usage. Chaque échec n'était qu'un avertissement et la demande passait « completed » avec un SDS inchangé.
- Olivia reprend les cas des seules exigences touchées, à partir de leurs cas actuels ; l'état d'avant est gardé.
- Marcus corrige les sections touchées de la conception en vigueur (mode `patch`). Un changement d'écran passe par lui.
- Experts du SDS : mode et contexte de la phase 4. Diego, Zara et Raj ne sont pas lancés avant le BUILD, et c'est dit.
- Un agent en échec fait échouer la demande, avec la cause ; rien n'est enregistré. Le SDS de la nouvelle version est rendu
  depuis la base, comme celui du studio.
- Non refaits, et dit au client : la couverture et le WBS.

## 2026-12-23 — SDS, cas d'usage : un nom par objet, besoins nommés, nombre de cas au choix du client (S4, S7)

Branche `correctifs/sds-cas-usage-20261223`. Accord de Sam du 23/12/2026 (19 h 14). Aucun appel payant.

- S4 : `app/services/noms_cas_usage.py`. Les lots d'Olivia partent en parallèle et nommaient chacun les objets à leur façon.
  Une fois les cas enregistrés, les noms d'un même objet sont réunis partout (objets, besoins, champs, textes) : d'abord
  sans modèle (traductions), puis en un appel court à Olivia (`noms_objets`), qui ne peut réunir que des noms déjà employés.
  Refusés quoi qu'elle réponde : deux noms du même lot, un nom qui précise l'autre, aucun mot apparenté, autre suffixe.
- S4 : un besoin Salesforce sans nom est redemandé une fois ; ce qui reste est compté et tracé. Un nom choisi par Olivia
  (`proposed`) n'est pas exigé de Marcus : la couverture compare le type, comme avant.
- S7 : à la validation des exigences (studio et page dédiée), 1, 2 ou 3 cas par exigence, 2 par défaut, coût estimé pour
  chacun (`GET /execute/{id}/choix-cas-usage`). Le choix est tracé dans `validation_history` (aucune migration) et transmis
  à Olivia comme maximum. Hors de 1 à 3 : 422. Dépassement : rien n'est supprimé, c'est tracé.
- Sommaire du SDS : 9.9 et 9.10 n'apparaissent que si leur section existe.
- Code de repli mort retiré de l'agent d'Olivia (gabarits « 3-5 UCs » jamais atteints).

## 2026-12-23 — Visionneuse du SDS : le sommaire défile au lieu de blanchir la page

Signalé par Sam (19 h 12). Dans le cadre isolé, un lien `#section` prenait l'adresse du studio et quittait le SDS.
Le clic est traité dans le document (`frontend/src/lib/navigationDocument.ts`) ; vaut aussi pour les SDS déjà enregistrés.

## 2026-12-23 — SDS, conception : incohérences vues par script, logique des flows, gros projets (S2, S3, S15)

Branche `correctifs/sds-conception-20261223`. Accord de Sam du 23/12/2026 (18 h 16). Aucun appel payant.

- S2 : `app/services/controle_coherence.py` compare conception, reprise de données et WBS : nombre trop court pour sa valeur
  par défaut, règle à deux formules, champ rempli par la reprise mais jamais créé. Dit dans le rapport d'Emma (score
  inchangé), transmis à Marcus pour le WBS, montré en section 8.3 du SDS. Retrouvé aussi sur la 201 (TVA, `Legacy_Id__c`).
- S2 : le SDS précise ce que le score de couverture mesure et cite les comportements non réalisés (32 sur la 204).
- S15 : le SDS montre les étapes de chaque flow. Elles étaient dans la conception et dans les tâches du WBS ; seul le
  document ne les affichait pas.
- S3 : au-delà de 70 cas d'usage, la conception technique de Marcus part en deux appels ; en dessous, un appel coupé est
  refait en deux au lieu d'arrêter l'exécution (cas de la 202).
- Reste pour B4 : ordre de déploiement de l'agent, à traiter dans le WBS et le BUILD ensemble.

## 2026-12-23 — Tests stables (S10)

Branche `correctifs/tests-stables-20261223`. Accord de Sam du 23/12/2026 (16 h 48). Tests seulement.

- `test_vauclerc_b` [57] et [95] : échecs réguliers, pas instables. L'empreinte attendue datait d'avant deux
  changements voulus de l'entrée d'Elena (7f7a19c, ad54ed1) ; recalculée commit par commit, puis recalée.
- `test_wbs_passes` (tâche Jordan) : injection selon le rang d'appel, défini seulement en série → concurrence 1.
- `test_vauclerc_e` (appel synchrone en pause) : marge de 0,3 s, 9 échecs sur 12 → 3 s pour une pause de 4 s.
- `test_vauclerc_c` (lots en attente) : l'arrêt est daté quand l'agent le pose, et l'ordre des fils est imposé.
- `test_vague2_b_ops01` : limite fixe de 0,3 s (0,38 s mesuré) → limite mesurée sur la machine.
- `test_parallele_sds_boucles` (amorce du WBS) : lots de 50 ms, trop courts sur une machine chargée (échoue aussi sans la branche)
  → chaque lot dure jusqu'au départ du dernier.
## 2026-12-23 — BUILD : les remarques d'Elena arrivent, aucune tâche ne se perd (B1, B8), annulation et relance (D1, D2)

Branche `correctifs/build-boucle-20261223`. Accord de Sam du 23/12/2026 (16 h 48). D1, D2 et D3 viennent du duel
du 27/11 (`/root/duel/repo-inkling`, jamais fusionnés) et sont repris au lieu d'être réécrits.

- B1 (D3) : au nouvel essai, Diego et Zara reçoivent les remarques d'Elena et seuls les lots qui ont produit un
  fichier refusé sont refaits. Complété : Aisha les reçoit aussi.
- B8 : un test Apex sans classe correspondante garde son lot (il était écarté) ; toutes les tâches d'un lot
  parviennent à l'agent (seule la première partait) ; un lot sans résultat a un nouvel essai, puis la phase
  s'arrête en nommant les tâches (il était ignoré et ses tâches marquées terminées) ; la version refusée n'est plus
  représentée à Elena si sa correction échoue ; la réponse « hors périmètre » de Raj est conservée et ses tâches
  passent SKIPPED avec la raison, sans faire refaire une phase déployée à la reprise.
- D1 : une annulation demandée par l'utilisateur ferme l'exécution en CANCELLED même si le job est interrompu
  (conflit résolu : journal JSON de la mission F5).
- D2 : un BUILD en échec ou annulé peut être relancé ; refusé pendant un BUILD en cours ou sans SDS approuvé.
- Preuves : D1, D2, D3 rouges sur le studio (7 échecs) puis verts ; `test_b8_aucune_tache_perdue.py` rouge (14) puis
  vert ; 7 mutations détectées ; 217 tests voisins verts. Aucun BUILD réel lancé (coût API).

## 2026-12-23 — Relancer un SDS terminé à partir du WBS

Branche `feature/relance-wbs-sds-termine-20261223` (non poussée, non fusionnée). Décision de Sam du 23/12/2026 (15 h 51).

- Défaut : après le correctif du WBS (agent Agent Script, dc962d6), l'exécution 204 (SDS terminé, checkpoint
  `phase6_export`) ne pouvait pas refaire son WBS : « Rejouer l'acte » et `/retry` n'acceptent que FAILED /
  CANCELLED, `/resume` les portes et FAILED, `reprise_wbs_possible` refuse `phase6_export`. Restait une
  écriture à la main en base, ou une nouvelle exécution (tout refait, ~7 000 crédits).
- Correctif : `POST /execute/{id}/relancer-wbs`. Contrôle `relance_wbs_possible` : état `sds_complete` (aucun
  BUILD, rien en cours, aucune porte), checkpoint au-delà des écarts, conception en vigueur avec une analyse
  d'écarts postérieure (vérification partagée avec `reprise_wbs_possible`). Transition `sds_complete → queued`
  tracée (checkpoint d'avant, utilisateur), checkpoint remis à `phase3_4_gap`, puis la reprise `phase3_5` du
  16/12 : WBS de Marcus, experts, écriture du SDS. Refus : 409, raison dite, rien de changé. Studio : bouton
  « Relancer à partir du WBS » sur un SDS terminé, confirmation qui dit ce qui sera remplacé.
- Preuves : `tests/test_relance_wbs_sds_termine.py` rouge (10) puis vert (10), dont le parcours route → worker
  où seuls le WBS puis les experts partent, la double relance refusée et 5 états refusés sans changement ;
  mutations (contrôle d'état retiré : 6 échecs ; checkpoint non remis : 2 échecs, le worker refuse) ;
  `frontend/tests/relanceWbs.test.ts` (dont contrôle négatif, rouge par mutation) ; harnais Chromium
  `chk_relance_wbs.mjs` 7/7 ; 198 tests frontend verts ; `tsc` sans erreur.

## 2026-12-23 — WBS : l'agent Agent Script (Winter '27) a enfin ses tâches

Branche `correctifs/wbs-agent-script-20261223` (non poussée, non fusionnée). Décision de Sam du 23/12/2026 (14 h 59).

- Défaut (204) : WBS de 182 tâches sans construction de l'agent (bundle Agent Script, sous-agents, évaluation),
  relevé par le juge. Cause : la conception rend l'agent sous `automation_design.agents` (`subagents`) et ses
  métadonnées dans la liste typée `automation_design.metadata_components` ; `SPECS_ELEMENTS` ne lisait aucun de
  ces chemins (0 élément Agentforce, aucun lot, contrôle de complétude muet) — même famille que la 199.
- Correctif : agents et sous-agents lus ; tout composant typé IA (`Ai…`, `GenAi…`) inventorié où qu'il soit
  dans la conception ; composants IA de `metadata_components` au lot Agentforce, les autres à l'automatisation.
- Preuves : `tests/test_wbs_agent_script_204.py` (fixture : conception 1330 de la 204) rouge (5) puis vert (6) ;
  30 tests WBS existants verts (199 Agentforce, empreinte des lots inchangée).
## 2026-12-23 — Carte de consommation Opus : plus de rallonge par anticipation ; dépassement non facturé signalé

Branche `correctifs/carte-sans-anticipation-20261223` (non poussée, non fusionnée). Décision de Sam du 23/12/2026.

- Défaut (204) : deux rallonges de 1 112 crédits proposées puis acceptées après le second temps, alors que
  la consommation finale (4 521) est restée sous le montant accepté (5 219). Cause : la carte allumait l'alerte
  dès 80 % du montant consommé, par anticipation, même quand le reste à consommer tenait dans le montant.
- Correctif : la carte ne propose une rallonge que lorsqu'un appel est réellement mis en pause (montant
  insuffisant pour son coût probable) ; la proposition du second temps reste affichée. Le dépassement
  éventuel du dernier appel n'est pas facturé (option A du 21/12) et prévient désormais l'admin
  (`alerter_admin`, dédupliqué par ligne de crédit), pour que son coût reste visible.
- Preuves : `test_carte_sans_rallonge_a_la_porte.py` (dont le cas 204) et 3 cas de
  `test_ui_studio_chat_serveur.py` rouges avant, verts après ; `test_un_depassement_non_facture_previent_l_admin`
  vert, rouge si l'appel à l'alerte est retiré (mutation) ; 112 tests consentement/carte/pause/porte verts.
## 2026-12-23 — Coffre : notes de version lues par tous les agents, preview signalée

Branche `correctifs/coffre-notes-de-version-20261223` (non poussée, non fusionnée). Demande de Sam du 23/12/2026.

- Contexte : les notes de version Winter '27 (1 660 p.) et Spring '27 preview (960 p.) entrent dans le coffre
  (domaines `release-notes-winter27`, `release-notes-spring27-preview`), sur le Spark.
- Défaut : en mode `coffre` / `mixte`, `DOMAINES_PAR_AGENT` n'ouvrait les notes de version à aucun des 7 agents
  filtrés ; et l'extrait d'une fiche n'y dit pas sa version (une fiche Spring '27 aurait paru disponible).
  Le mode du studio (`coffre+rag`, `get_coffre_context`) n'a pas de filtre par agent et cite déjà la
  version : vérifié par exécution sur le vrai coffre le 23/12.
- Correctif : `release.?notes` ajouté au motif de chaque agent ; l'extrait d'une fiche en preview porte sa
  version dans son titre.
- Preuves : `tests/test_coffre_notes_de_version_tous_agents.py` rouge (14 + 1) puis vert (22, dont 7 contrôles
  négatifs) ; 52 tests coffre verts.

## 2026-12-23 — Consentement recalé sur Opus 5.6 (exécution 203) ; plus de rallonge par anticipation à la porte

Branche `correctifs/consentement-203-et-carte-20261223` (non poussée, non fusionnée). Décisions de Sam du 23/12/2026
(12 h 24). Aucune migration.

- **Recalage** : second temps (plus haut ratio) et en-tête de la porte (moyenne) sur l'exécution 203, seule servie par
  Opus et Sonnet 5.6 à ce jour. 76 UC : Emma 640, Marcus 2 518 (réel 639 et 2 514), + réserve du juge 1 322 = 4 480
  (avant : 5 704) ; en-tête 7 926 pour 7 903 réels (avant : 13 069). Une exécution plus coûteuse demandera une rallonge.
- **Écritures du cache à 1 h** comptées à leur tarif dans les estimations (`Jetons.ecrits_1h`) ; avant, toutes à 5 min.
- **Carte de consentement** : pas d'alerte d'anticipation (80 % du montant) tant que le second temps attend et que
  Sophie et Olivia ont fini — à la porte de la 203, elle proposait 400 crédits (1 178 / 1 403) acceptés inutilement.
  Une vraie pause au plafond allume toujours la carte.
- Preuves : `tests/test_carte_sans_rallonge_a_la_porte.py` rouge (1) puis vert, contrôles négatifs (Olivia en cours ;
  vraie pause) verts ; mutation (condition retirée) → échec ; tests du consentement, de la pause, de la porte et de
  la carte : 156 verts (constantes mises à jour : `test_consentement_ratio_mesure`, `test_deux_temps_1`,
  `test_porte_uc_2`).

## 2026-12-23 — Panneau Détail agrandissable (lecture, correction, validation des livrables)

Branche `feature/detail-plein-ecran-20261223` (non poussée, non fusionnée). Frontend seul, aucune migration.
Demande de Sam (23/12, 11 h 38), modèle : le panneau de document de Claude.

- Bouton « Agrandir le panneau » à côté de la croix : le Détail passe de 340 px à environ la moitié de l'écran
  (`min(1000px, 55vw)`) ; le fil reste visible et utilisable à gauche (on peut écrire à l'agent pendant la
  lecture) ; les tableaux redeviennent des tableaux (mode compact seulement en colonne). Échap ou le même bouton
  le remettent en colonne. Composant `CadreDetail` (PanneauDetail.tsx).
- Preuves : harnais Chromium `chk_detail_plein.mjs` (9 contrôles : largeurs, tableaux, fil non recouvert et
  saisissable, Échap, bouton), rouge (composant absent) puis vert ; mutation (compact gardé en large) → le
  contrôle des tableaux échoue ; `chk_detail_ecarts.mjs` toujours vert ; node 196/196 ; `tsc -b`.
  Journal et capture : `docs/missions/preuves-detail-large/`.
## 2026-12-23 — Agent fantôme du fil : livrable de lecture de l'org attribué à Marcus

Branche `correctifs/agent-fantome-asis-20261223` (non poussée, non fusionnée). Aucune migration.

- `_get_salesforce_metadata` enregistrait la lecture de l'org au nom de « system », clé absente du registre des
  agents : `agent_id` NULL et « Unknown agent » dans le fil (202, 203 ; livrable 1308). Enregistré désormais au nom
  de Marcus (`architect`) ; le lecteur (`like '%salesforce_metadata'`) le retrouve comme avant. Livrables déjà en
  base laissés tels quels (décision de Sam).
- Preuves : `tests/test_asis_livrable_attribue_a_marcus.py` rouge puis vert, contrôle négatif (« system » non
  résolu) ; 222 tests liés verts (lecture de l'org, état des lieux OAuth, couverture F2, orchestrateur).

## 2026-12-23 — Opus 5.6 et Sonnet 5.6 à la place des 5.5

Branche `correctifs/modeles-5-6-20261223` (non poussée, non fusionnée). Décision de Sam du 23/12/2026 (9 h 22).
**Migration 039** (tarifs crédits des 5.6) : appliquée à `dh_ui_correctifs` seulement ; **au studio, avant le code**.

- **Routage** : `claude-opus` → `claude-opus-5-6`, `claude-sonnet` → `claude-sonnet-5-6` (vérifiés par `GET /v1/models`
  avec la clé du studio, créés le 21/12). Même prix par jeton que les 5.5 (guide de migration d'Anthropic) : coût
  interne inchangé. Effort laissé au défaut d'Anthropic (medium sur les deux 5.6 ; Sonnet 5.5 était à high), décision
  de Sam. Rétention de 30 jours exigée par Opus 5.6 : acceptée par Sam, à dire aux clients.
- **Migration 039** : chaque 5.6 reprend la ligne `model_pricing` de son 5.5 (entrée, sortie, cache, paliers, opt-in
  d'Opus) ; lignes 5.5 gardées (retour arrière par le YAML). Exécutée sur `dh_ui_correctifs` : valeurs identiques ;
  aller-retour `downgrade 038` / `upgrade 039` exécuté.
- **Juge de qualité** : sans `DH_PORTE_QUALITE_MODELE`, il suit l'Opus du routage ; avant, « claude-opus-5-5 » en dur
  aurait fait refuser chaque revue après la bascule.
- **Lecture du cache** à 5 % de l'entrée pour les 5.6 (grille d'Anthropic), comme les 5.5.
- Montants du consentement : mesurés sur Opus 5.5, à recaler après la première exécution en 5.6 (décision de Sam).
- Preuves : `tests/test_modeles_5_6.py` rouge (6) puis vert (8) — requêtes réellement construites pour Opus et Sonnet
  5.6 sans `temperature`, `top_p`, `top_k`, `thinking`, `output_config` ni réponse pré-remplie ; juge rouge après la
  seule bascule du YAML, vert après correctif ; garde des tarifs (`test_modeles_routes_ont_un_tarif`) rouge puis vert ;
  débit réel des 5.6 au barème après 032 + 039 (`test_bareme_1`) ; mutation (039 sans colonnes de cache) → 2 échecs.

## 2026-12-21 — Consentement Opus au ratio mesuré, prochain appel à son coût probable, dépassement non facturé

Branche `correctifs/consentement-ratio-mesure-20261221` (non poussée, non fusionnée). Décisions de Sam du 21/12/2026
(11 h 09, 11 h 14, 11 h 19). Aucune migration.

- **Montant du second temps** : plus haut ratio coût / UC mesuré sur les exécutions **200 et 201** (Emma : 201,
  1 091 crédits pour 65 UC ; Marcus : 200, 2 734 pour 67), au lieu de 198 et 196 (+105 % à +150 % sur Emma, +58 % à
  +69 % sur Marcus). ≈ 58 crédits par UC au lieu de 99 ; 65 UC : 3 747 pour Emma et Marcus, plus la réserve du juge
  (inchangée, 1 322 au barème 032). Sur 185, 196, 198 et 199 (8 appels d'Emma, 7 de Marcus, contre 2 et 4 sur 200/201),
  ce montant est sous la demande mesurée d'Emma ou de Marcus (−12 % à −51 %) : une exécution comme elles demanderait
  une rallonge.
- **Plafond** : le prochain appel compte à son coût probable (plus fort appel réglé du même agent dans l'exécution,
  borne haute s'il n'y en a pas), comme les appels en vol depuis le 16/12 ; la pause et le supplément proposé partent
  de ce montant (`consentement_opus_service.estimation_probable`, routeur).
- **Dépassement non facturé** : au règlement, ce qui dépasse le montant Opus accepté (suppléments compris) n'est pas
  débité ; les jetons réels restent au journal, la note de la ligne dit le mesuré et le facturé
  (`credits_hors_montant`, `CreditService.settle`).
- **En-tête de la porte** : Emma, Marcus et le juge à la moyenne mesurée (200 + 201) ; erreur de X(N) sur la suite
  réelle : moins de 5 % (avant : +32,1 % / +29,6 %). Note de l'écran réécrite ; version de texte de la porte v6.
- Preuves : `tests/test_consentement_ratio_mesure.py` rouge (13 échecs) puis vert (21) ; mutations (routeur sans coût
  probable, règlement sans plafond) → les 2 tests visés échouent ; tests du consentement, de la pause et de la porte
  mis à jour (74 verts) ; node 196/196 ; `tsc -b`.

## 2026-12-20 — Porte « Revue des cas d'usage » après Olivia : coût estimé de la suite, élagage, second temps intégré

Branche `feature/porte-cas-usage-20261220` (non poussée, non fusionnée). Fiche : `docs/missions/MISSION_PORTE_CAS_USAGE.md` ;
rapport : `docs/missions/RAPPORT_PORTE_CAS_USAGE.md`. **Migration 038** (valeur d'enum `WAITING_USE_CASE_VALIDATION`,
colonne `executions.revue_cas_usage`) : appliquée à `dh_ui_correctifs` seulement ; **au studio, avant le code**.

- **Porte après Olivia**, active par défaut (`after_use_cases`) : Emma, Marcus et la suite attendent « Valider les cas
  d'usage », qui devient la vraie décision de la porte (`/resume`, `approve_use_cases`) ; avant, le bouton n'écrivait
  qu'au chat d'Olivia. Une exécution d'avant la porte continue comme avant. `70b5a3c` `f0abb13`
- **Coût en tête** : « N cas d'usage → environ X crédits pour la suite (Emma, Marcus, Elena, juge) », recalculé à chaque
  geste ; formule et erreur mesurées sur 200/201 (+32,1 % / +29,6 %, dues aux bornes du consentement pour Emma, Marcus
  et le juge ; parts mesurées à ±6 %) ; l'écran dit que l'estimation est prudente. `c093aa6` `454e9d2`
- **Gestes** : Retirer, Rétablir, Commenter, Fusionner avec… (Olivia rédige, accepter/refuser) ; proposition d'Olivia
  dans le chat (marqueur `]]>dh:proposition_uc`), acceptée ou refusée d'un clic. Identifiants stables, sources des
  fusions tracées, exigence sans cas à confirmer, journal des gestes ; Emma, Marcus, Elena, WBS et SDS ne lisent que
  les cas retenus. `c093aa6` `f0abb13` `0bb0f2d`
- **Second temps Opus à la porte** : un seul arrêt, montant sur la liste finale ; refus annoncé en nommant Emma, Marcus
  et le juge. **Carte de bascule** : « Olivia, puis Emma, Marcus et le juge de qualité passeront sur Sonnet. » (après
  une bascule, le juge juge sur Sonnet). `f0abb13` `0bb0f2d`
- Preuves : tests backend `test_porte_uc_1/2/3` rouges puis verts (30) ; node 196/196 ; `tsc -b`, `vite build` ;
  harnais Chromium 23/23 ; suite complète : avant 2 échecs connus / 2 592 passés, après 2 échecs connus / 2 622 passés.
- Tests : cache du palier par exécution vidé à chaque base de test recréée (fuite entre tests). `22b8b4f`

## 2026-12-19 — État des lieux : une org connectée est lue même si le projet est déclaré « greenfield »

Branche `correctifs/asis-org-connectee-20261219` (non poussée, non fusionnée). Aucune migration.

- Exécution 201 (projet 141, org connectée par OAuth) : la phase 3.0 suivait l'org (« mode existing »), mais
  `_get_salesforce_metadata` refusait encore sur le type déclaré (`greenfield_or_not_connected`) ; Marcus a fait
  l'état des lieux sur un état vide. Refus désormais sur la seule absence de connexion ; `org_presente()`
  (connectée ou utilisateur saisi) partagée avec la phase 3.0 (une org OAuth sans utilisateur saisi comptait
  comme vierge). Preuve : `tests/test_asis_org_connectee_greenfield.py` 2 rouges → 3 verts ; voisins 186 passés.

## 2026-12-19 (soir) — Mention IA sous la saisie ; org Salesforce à la création ; trois défauts d'interface

Branche `correctifs/parcours-org-mention-ia-20261219` (non poussée, non fusionnée). Fiche :
`docs/missions/MISSION_PARCOURS_ORG_MENTION_IA.md` ; rapport : `docs/missions/RAPPORT_PARCOURS_ORG_MENTION_IA.md`. Aucune migration.

- **Mention IA** (charte du 27/11, §2) : « <Prénom> est une IA et peut se tromper. » sous chaque zone de saisie d'agent
  (fil, Salle, Atelier, panneau du suivi, `/chat`, onglet chat du projet), au prénom du destinataire ; plusieurs agents
  mentionnés → « Les agents de Digital·Humans sont des IA et peuvent se tromper. » Bandeau AI Act inchangé. `1240d33`
- **Page de lancement** : « ≈ 0,11 $ · 3 à 5 minutes » et « ≈ 0,40 $ · 6 à 12 minutes » retirés ; le texte dit ce qui
  sera soumis en crédits (aucune estimation totale n'est calculée avant lancement). `5d70e63`
- **Réglages** : la fenêtre se rouvre sur la méthode des identifiants enregistrés, connectés ou non ; « Un secret est
  enregistré… » (jamais renvoyé, `sf_consumer_secret_saved`). `b10b791`
- **Test SFDX** : la vraie cause (sortie `--json`), CLI sans vérification de mise à jour ; « Cet utilisateur n'est pas
  connecté au CLI Salesforce du serveur. Utilisez plutôt la méthode OAuth. » `a06d37c`
- **Org à la création** : acte « Org Salesforce (facultatif) » du wizard (OAuth, « Tester la connexion », « Continuer
  sans org ») ; au lancement, projet créé, identifiants enregistrés et testés — échec → le SDS ne part pas, projet
  conservé ; `PUT /settings {sf_oauth_effacer}` pour « sans org » après un essai raté ; ni clé ni secret dans le
  brouillon (harnais Chromium, contrôle négatif). `55126e8`
- Suite complète : référence `c3b472d` `2 failed, 2575 passed` (les 2 `vauclerc_b` connus) → `55126e8`
  `2 failed, 2589 passed` (les mêmes ; +14 tests). Front : tests node 187/187, `tsc -b` 0, `vite build` construit.
  Aucun appel Anthropic, Stripe, Salesforce ni Spark.

## 2026-12-19 — Connexion OAuth sur My Domain ; état des lieux d'une org connectée par OAuth

Branche `correctifs/oauth-mydomain-asis-20261219` (non poussée, non fusionnée). Fiche :
`docs/missions/MISSION_OAUTH_MYDOMAIN_ASIS.md` ; rapport : `docs/missions/RAPPORT_OAUTH_MYDOMAIN_ASIS.md`. Aucune migration.

- **Jeton OAuth au My Domain** : le Client Credentials Flow demande son jeton à `https://<My Domain>/services/oauth2/token`
  (connexion de la modale, lecture de version, état des lieux), plus à login/test.salesforce.com. URL Lightning ou
  ancienne instance → erreur nommée (`UrlMyDomainRequise`, avec l'URL probable pour Lightning) ; hors Salesforce →
  refusée par `url_guard.valider_url_salesforce` (SEC-09, désormais aussi sur la route OAuth). Refus du jeton expliqué
  en français (Client Credentials Flow / Run As, domaine, clé ou secret), sans secret. `3fe25dd`
- **État des lieux d'une org OAuth** : jeton frais, `sf org login access-token` (jeton par `SF_ACCESS_TOKEN`), lectures
  sur l'alias `dh-asis-<projet>-<exécution>`, `sf org logout` garanti (`finally`, erreur ou annulation), CLI dans un
  `HOME` temporaire supprimé à la fin (trousseau `sf` du serveur intact). Org CLI inchangée ; org à jeton du wizard :
  « reconnectez votre org par OAuth ». `553ceab`
- **Modale Paramètres** : « URL My Domain de votre org (Setup → My Domain) », obligatoire en OAuth ; consigne External
  Client App / Client Credentials Flow / Run As. `5b332a1`
- BUILD et déploiement d'une org OAuth : analysés (tout passe par `sf` sur `sf_username`), mécanisme proposé, non codé.
- Suite complète : référence `7f5e4ec` `2 failed, 2542 passed` (les 2 `vauclerc_b` connus) → `5b332a1` `2 failed, 2575 passed`
  (les mêmes ; +33 tests).
  Aucun appel Anthropic, Stripe, Salesforce ni Spark.

## 2026-12-18 (soir) — Version d'une org connectée par OAuth/jeton ; PLATFORM STATE pour Sophie, Olivia, Marcus, Emma

Branche `correctifs/org-version-portees-20261218` (non poussée, non fusionnée). Fiche :
`docs/missions/MISSION_ORG_VERSION_PORTEES.md` ; rapport : `docs/missions/RAPPORT_ORG_VERSION_PORTEES.md`. Aucune migration.

- **Version d'une org connectée** lue par le chemin qui l'a connectée : `sf org display` si l'org est authentifiée
  dans `sf` ; sinon `GET {instance}/services/data/` avec l'identifiant stocké (jeton d'accès du wizard, ou Connected
  App → `client_credentials`), URL bornée (`url_guard`) ; aucun des deux → `VersionDeReferenceIntrouvable` avec les
  deux motifs, jamais le coffre. Avant : tout appel d'expert d'un projet connecté par OAuth ou jeton échouait.
- **État des lieux** d'une org hors `sf` : échec nommé (`org_non_authentifiee_dans_sf`) au lieu d'un état des lieux
  « réussi » à 0 objet. Authentification `sf` des orgs OAuth : proposée, non faite.
- **PLATFORM STATE** : portées par identifiant canonique du registre des agents (alias = table unique ; `research`
  ajouté à Emma). Sophie `short` ; Olivia, Marcus, Emma `design` (aucun bloc avant) ; inchangés pour les autres ;
  Lucas `aucune`, déclaré. Agent_type inconnu : signalé au journal et par un test d'énumération. Le chat reçoit la
  portée de son agent (intention écrite de G1 / lot B2). Effet sur la 200 : +57 102 caractères, ≈ 21 crédits en
  borne haute.
- Suite complète : référence `9922752` `2 failed, 2511 passed` (les 2 `vauclerc_b` connus ; `node_modules` installés)
  → `24189a9` `2 failed, 2542 passed` (les mêmes). Deux régressions introduites puis corrigées en cours de mission
  (`g6` rôles générés, `g1` test sans base). Aucun appel Anthropic, Stripe, Salesforce ni Spark.

## 2026-12-18 — Plus aucune version d'API Salesforce en dur

Branche `correctifs/versions-api-20261218` (non poussée, non fusionnée). Fiche : `docs/missions/MISSION_VERSIONS_API.md` ;
rapport : `docs/missions/RAPPORT_VERSIONS_API.md`. Aucune migration.

- **Source unique** `version_salesforce` (org connectée → sa version ; sinon dernière release du coffre, Winter '27 /
  68.0) pour le BUILD (`sfdx_service`, Flow de Raj, exécuteur d'agents), le déploiement (package.xml de Jordan, route
  de paquet) et l'état des lieux. `SF_API_VERSION` supprimé.
- **As-is** : la version lue par son `sf org display` est mémorisée et sert au BUILD (une seule lecture de l'org sur la
  chaîne, même processus, une heure) ; l'org vierge standard ne porte plus « Summer '26 / 67.0 ».
- **Jordan** transmet enfin l'exécution à `sf_admin_service` (avant : toujours la version du coffre).
- **Prompts** (gabarits YAML réellement lus) : Diego, Zara, Raj, Jordan reçoivent `$api_version` ; constantes Python
  mortes retirées ; Raj, règle 2 sans « API 59.0 », liste inchangée.
- **Seuils** d'ancienneté sourcés (coffre) : HIGH ≤ 40.0 (fixe), MEDIUM sous courante − 9 (relatif) ; META001 aussi.
- Garde-fou de test contre tout littéral de version d'API réintroduit.
- Suite complète : référence `95ce1ae` `3 failed, 2463 passed` (2 `vauclerc_b` connus + `pause_opus`, à délais) →
  `7ef0f83` `2 failed, 2511 passed` (les 2 `vauclerc_b` connus). Aucun appel Anthropic, Stripe, Salesforce ni Spark.

## 2026-12-16 — Plateforme Fontanel : RAG, brief, chat de Marcus, atelier, version Salesforce, Elena, reprises

Branche `correctifs/plateforme-fontanel-20261216` (non poussée, non fusionnée). Fiche :
`docs/missions/MISSION_PLATEFORME_FONTANEL.md` ; rapport : `docs/missions/RAPPORT_PLATEFORME_FONTANEL.md`.
**Migration 037** (`executions.revue_atelier`) : appliquée à `dh_ui_correctifs` seulement ; à appliquer au studio
AVANT le code.

- **RAG** : `get_client` / `get_collection` / `get_openai_client` sous verrou (concurrence d'ouverture de Chroma :
  « Could not connect to tenant default_tenant »).
- **Brief** : une seule source nommée (`brief_projet`) ; la 1.2 du SDS lit la liste numérotée ; chat de Sophie et
  reprise lisent le brief complet. Le brief n'était pas tronqué : il était lu dans le mauvais champ.
- **Chat de Marcus** : décisions d'architecture en premier et en entier (AD-07 à AD-10 manquaient) ; plafond 16 000.
- **Atelier** : les gestes sur les AD deviennent des annotations portées par la porte d'architecture (une seule liste) ;
  ailleurs, l'atelier dit que le geste est une remarque au chat.
- **Version Salesforce** : org connectée → sa version ; sinon la dernière release du coffre (Winter '27, API 68.0) ;
  source illisible → erreur nommée. Le YAML ne porte plus « Summer 26 / 67.0 ».
- **Elena** : un lot coupé à la limite de sortie est redécoupé récursivement ; un UC seul encore coupé arrête, nommé.
- **Reprises** : `retry-info` annonce le point de `/retry` ; une conception de Marcus en échec arrête l'exécution
  (`ConceptionNonProduiteError`) au lieu de continuer jusqu'au SDS.
- Suite complète : référence `378dda9` `4 failed, 2370 passed` (les 4 connus) → `94e2225` `3 failed, 2463 passed` (les 2 `vauclerc_b` connus + un test de chronologie, vert
  seul 3 sur 3 ; `f1_5` vert avec les `node_modules` du worktree).
  Aucun appel Anthropic, Stripe, Salesforce ni Spark.

## 2026-12-16 — WBS sans trou (classes groupées), reprise « WBS seul », plafond Opus sur le consommé

Branche `correctifs/wbs-reprise-20261216` (non poussée, non fusionnée). Fiche : `docs/missions/MISSION_WBS_REPRISE.md` ;
rapport : `docs/missions/RAPPORT_WBS_REPRISE.md` ; preuves : `docs/missions/preuves-wbs-reprise/`.

- **WBS** (`wbs_decoupe._scinder`) : une entrée de conception nommée « A / B / C » (noms d'API seulement) donne autant
  d'éléments à couvrir. Exécution 200 : les quatre classes ERP, nommées par les lots et le complément, étaient
  cherchées sous leur libellé composé → `WbsIncompletError` certain. Tests sur les sorties réelles de la 200.
- **Reprise `phase3_5`** (WBS seul) : checkpoint `phase3_4_gap` après les écarts quand la porte d'architecture a
  laissé passer la conception ; dérivée de l'état réel pour les exécutions d'avant (approbation `after_architecture`
  + écarts postérieurs). `/retry`, `/resume`, reprise automatique. La 200 reprendra au WBS sans appel Opus de Marcus.
- **Plafond Opus** : les appels en vol comptent au plus fort coût mesuré de l'agent, plus à leur réservation au
  max_tokens (200 : 1 234 retenus pour 874 consommés → pause d'Olivia à tort).
- **Libellés** : la pause dit le prénom (« d’Olivia », plus « de ba ») ; la carte ne dit plus « Marcus » en dur.
- Suite complète : référence `67b0b6c` `5 failed, 2334 passed` (4 connus + sonde RAG sous charge, verte seule) →
  `751cf92` `4 failed, 2369 passed` (les 4 connus). Frontend : node 159/159, `tsc` et `vite build` à 0. Aucun appel Anthropic ni Stripe, aucune génération sur le Spark ; aucune migration.

## 2026-12-15 — TVA par Stripe Tax sur les abonnements et les packs

Branche `credits/stripe-tax-20261215` (non poussée, non fusionnée). Fiche : `docs/missions/MISSION_STRIPE_TAX.md` ;
rapport : `docs/missions/RAPPORT_STRIPE_TAX.md` ; preuves : `docs/missions/preuves-stripe-tax/`.

- **Sessions payantes** (abonnement Pro/Team, packs) : `automatic_tax`, `tax_id_collection`,
  `billing_address_collection="required"`, `customer_update` adresse et nom (`stripe_service.parametres_tva`). Prix
  affichés HT, TVA calculée par Stripe Tax selon le pays du client. Session `setup` du Free inchangée.
- **Garde `inclusive`** (`stripe_service.controler_prix_pour_tva`) : prix lu une fois par processus au premier checkout,
  erreur journalisée à chaque checkout sur un prix `inclusive` ; ne bloque pas l'achat.
- **Webhook des packs** : HT contrôlé comme avant ; total ≠ HT + `total_details.amount_tax` → réconciliation ; TVA et
  TTC tracés dans la note de la transaction `topup`. Pas de migration.
- Tests : `tests/test_stripe_tax_1_tva.py` (12 rouges → verts, 3 contrôles négatifs). Suite complète : référence
  `70eca33` `4 failed, 2297 passed` → `4 failed, 2312 passed` (mêmes 4 échecs connus, +15 nouveaux). Aucun appel
  Stripe, Anthropic ni Spark.

## 2026-12-15 — Consentement Opus en deux temps ; packs perdus à la résiliation

Branche `credits/consentement-deux-temps-20261215` (non poussée, non fusionnée). Fiche :
`docs/missions/MISSION_CONSENTEMENT_2_TEMPS.md` ; rapport : `docs/missions/RAPPORT_CONSENTEMENT_DEUX_TEMPS.md` ;
preuves : `docs/missions/preuves-consentement/`.

- **Consentement en deux temps (migration 036)** : au lancement, Sophie et Olivia (Team 1 403 crédits au plus ; Pro
  0, accord de principe) ; après Olivia, au premier appel Opus d'Emma ou de Marcus, proposition dans le fil et sur la
  carte existante : jetons mesurés par agent × UC (`deliverable_items` `ba`/`use_case`, ≈ 99 crédits / UC en Team,
  ≈ 65 en Pro) + réserve du juge (1 322). Aucun appel Opus d'Emma, de Marcus ni du juge avant l'accord ; refus ou sans
  réponse → Sonnet, annoncé. Textes `gl22-v4-20261215` (écran) et `gl22-v4-t2-20261215` (carte). Consentements
  antérieurs (`deux_temps` faux) inchangés. Jamais sous la demande sur 182-199 (+0 % à +149 %).
- **Packs perdus à la résiliation** : quand le palier dérivé passe à Free (`customer.subscription.deleted`,
  `canceled`, grâce échue), les crédits restants des packs valides sont retirés (`motif_retrait = 'resiliation'`,
  ligne `topup_retrait`), sous le verrou du solde, une fois. Chemin « gelé » retiré. Règle dite sur la page Tarifs.
- Suite complète : référence `be4f202` `4 failed, 2297 passed` → `73ccde1` `4 failed, 2320 passed` (4 échecs connus identiques). Aucun appel Anthropic, Spark ni
  Stripe. Migration 036 appliquée à `dh_ui_correctifs` seulement, après sauvegarde.

## 2026-12-14 (soir) — Packs de recharge, estimation Opus mesurée, rubrique d'Elena en section 11

Branche `credits/packs-estimation-20261214` (non poussée, non fusionnée). Fiche : `docs/missions/MISSION_PACKS_ESTIMATION.md` ;
rapport : `docs/missions/RAPPORT_PACKS_ESTIMATION.md` ; preuves : `docs/missions/preuves-packs/`.

- **Packs de recharge (migration 035)** : 1 500 / 10 €, 5 000 / 30 €, 20 000 / 110 € HT, Pro et Team avec abonnement
  actif ; catalogue `config/packs_credits.yaml`, prix Stripe `STRIPE_PRICE_ID_PACK_*` (pack sans prix montré
  indisponible, achat refusé en 503) ; `GET /api/billing/packs`, `POST /api/billing/packs/{pack}/checkout` (session
  `payment`) ; webhook `checkout.session.completed` / `async_payment_succeeded` vérifiant prix, montant HT, devise et
  compte, idempotent (`stripe_events` + session unique) ; inclus du mois d'abord puis packs (premier à expirer
  d'abord), validité 12 mois, remise mensuelle sans effet ; `charge.refunded` / `charge.dispute.created` retirent le
  non consommé ; `verify_ledger` vérifie les packs ; solde, compteur et bloc d'achat de la page Tarifs. Aucun appel Stripe.
- **Estimation Opus mesurée (GL-22)** : parts par agent servi par Opus selon le routage effectif (jetons demandés sur
  la 199, tarifés par `model_pricing`) + réserve du juge : Team 8 384, Pro 4 843 crédits (avant : 4 010 pour tous).
  Texte du consentement `gl22-v3-20261214`. Erreur mesurée sur 182-199 au rapport (−31 % sur la 198 à +284 % sur la 182) ;
  proposition d'un second temps après Olivia, non implémentée.
- **Section 11 du SDS** : sous-section 11.7 « Comportements hors conception » (rubrique d'Elena), phrase sobre si vide,
  rien si le livrable ne la porte pas.
- Suite complète : référence `071ed58` `4 failed, 2250 passed` → `5 failed, 2296 passed` (4 échecs connus identiques +
  la garde B7 sur `Pricing.tsx`, introduite par ce lot et corrigée ensuite). Aucun appel Anthropic, Spark ni Stripe.

## 2026-12-14 — Elena teste la conception ; le WBS couvre Agentforce et les modèles de prompt

Branche `correctifs/elena-wbs-agentforce-20261214` (non poussée, non fusionnée). Fiche :
`docs/missions/MISSION_ELENA_WBS_AGENTFORCE.md` ; rapport : `docs/missions/RAPPORT_ELENA_WBS_AGENTFORCE.md` ;
preuves hors ligne : `docs/missions/preuves-elena-wbs-agentforce/` ; fixture `tests/fixtures/arvelle_ctx199.json.gz`.

- **Elena (lots et complément)** : tables `remplace` des AD-xx en tête, identiques à l'octet d'un lot à l'autre,
  suivies de `MARQUEUR_CACHE` (12 368 caractères sur la 199) ; `design_details` : flows, Apex, modèles de prompt et
  agents cités par la traçabilité des UC du lot ; consigne « tester la conception » et rubrique
  `behaviours_not_in_design` (assemblée, lots qui l'omettent comptés). Lots de 6, concurrence 3, ordre inchangés.
  199 : 57 896-66 505 → 88 871-112 098 caractères par lot (sans RAG).
- **WBS** : `automation_design.agentforce_agents` (agents, sujets, actions) et `prompt_templates` inventoriés, au
  lot `agentforce` (après Apex et flows, avant l'interface) ; complétude couverte. 1262 : 0 → 24 éléments,
  2 lots « AI and Agentforce ». Sans ces sections : lots identiques à l'octet à ceux d'avant.
- Preuve : 11 tests rouges sur `c345461` (6 garde-fous et contrôles négatifs verts), 17 verts après ; références à
  l'octet du WBS vertes sans recapture. Suite complète : référence `c345461` `4 failed, 2199 passed` → `6 failed, 2214 passed` (4 échecs connus identiques + 2 tests à temporisation, rouges aussi sur la référence sous la même charge). Aucun appel Anthropic ni Spark.

## 2026-12-14 — Barème des crédits aligné (1 crédit = 0,002 $), remise mensuelle, réserve du juge

Branche `credits/bareme-aligne-20261214` (non poussée, non fusionnée). Fiche : `docs/missions/MISSION_BAREME_CREDITS.md` ;
rapport : `docs/missions/RAPPORT_BAREME_CREDITS.md` ; preuves hors ligne : `docs/missions/preuves-bareme/`.

- **Barème (migration 032)** : Sonnet 5.5 1 / 5 / 0,05 / 1,25 / 2, Opus 5.5 2 / 10 / 0,1 / 2,5 / 4 crédits pour 1 000
  jetons (entrée / sortie / lecture du cache / écriture 5 min / 1 h) ; locaux du Spark 0,2 / 1 ; Haiku, anciennes
  versions, ModelArk et anciens modèles locaux désactivés (pas supprimés). Avant : Opus 5 / 25, 2,5 fois plus cher au
  dollar que Sonnet.
- **Cache dans le débit (migration 033)** : tarif du modèle au lieu de × 1,25 / × 0,10 ; écriture 5 min et 1 h
  distinguées et enregistrées ; agent de l'appel au grand livre ; réflexion débitée en sortie (vérifié).
- **Test de garde** `test_bareme_1_tarifs.py` : tout modèle actif et le débit suivent « 1 crédit = 0,002 $ ».
- **Remise mensuelle** : tâche ARQ quotidienne ; elle n'existait que via le webhook Stripe (admin non remis depuis
  le 26/04).
- **Réserve du juge (migration 034)** : comprise dans le montant Opus proposé (4 010 = 2 688 + 1 322 au nouveau
  barème) ; les autres appels Opus ne l'entament pas ; texte du consentement `gl22-v2-20261214`.
- **Rapprochement** : 182, 185, 196, 198, 199 — chaque appel a une charge, une seule ; l'écart de la 185 venait de
  `llm_interactions.tokens_output` (total) avant `7949931`.
- **Recalcul** : 199 de 27 915 à 18 200 crédits pour 36,33 $ (501 crédits par dollar).
- **Packs de recharge** : aucun mécanisme existant ; spécification dans le rapport, rien construit.
- `dh_ui_correctifs` migrée (032-034).

---

## 2026-12-14 — Correctifs du SDS après le test Arvelle (exécution 199)

Branche `correctifs/sds-arvelle-20261214` (non poussée, non fusionnée). Fiche :
`docs/missions/MISSION_CORRECTIFS_SDS_ARVELLE.md` ; rapport : `docs/missions/RAPPORT_CORRECTIFS_SDS_ARVELLE.md` ;
preuves hors ligne : `docs/missions/preuves-correctifs-arvelle/`.

- **1 — juge par le routeur** : plus d'`httpx.post` direct ; journalisé (`llm_interactions`, `juge_qualite`), débité,
  coût de la grille (Opus 5.5 à 4 $ / 20 $), compté dans le montant Opus accepté. Sur la 199, il aurait atteint le
  plafond → repli Sonnet annoncé : **décision de Sam** (rapport, point 1). Le routeur accepte les outils (Anthropic seul).
- **2 — couverture** : sections intégrations / modèles de prompt / agents lues, mentions typées dans le texte,
  préfixes de convention, renommage dérivé d'une fusion, statut « remplace » vérifié. 199 hors ligne : 86,4 % → 91,0 %,
  36 → 21 manques.
- **3 — annexe A retirée** (noms d'avant l'architecture, hors des tables AD) : 4 appels de moins par exécution.
- **4 — périmètre du gap** : tous les UC et une ligne « Scope: N use cases, M business requirements » ; chemin de
  reprise avec digest et exigences. 199 : 76 UC / 31 BR dans le prompt.
- **5 — WBS** : lots Apex avant les flows ; événements de plateforme avec le modèle de données.
- **6 — section 1.2** : les besoins en lignes sous « Besoins : » sont restitués (199 : 3 → 11 lignes).
- **7 — UC du dernier lot de BR** : `parent_br` complété (lot d'une exigence, ou identifiant cohérent) ; 3.1 : 71 → 76 UC.
- **9 — assemblage** : 7.4 et 10.4 sans colonnes vides, statut « EN RELECTURE » en phase 5, identifiants Mermaid
  assainis (12.1, 12.3, 9.8).
- **8 — non implémenté** : diagnostic et proposition pour Sam (Elena ne voit ni les tables AD ni le détail des flows).
- Preuve : 33 tests rouges sur la base `d6044b5` (7 contrôles négatifs verts), 42 verts après ; suite complète
  `4 failed, 2162 passed` (référence mesurée) → `5 failed, 2198 passed` (4 échecs connus identiques + 1 test de
  concurrence instable, 5/5 vert seul). Références à l'octet du WBS recapturées après preuve ; 5 tests de la section 3
  retirés (chemin supprimé). Aucun appel Anthropic ni Spark, aucune exécution lancée.

---

## 2026-12-11 — Deux correctifs avant le test de bout en bout (section 3 d'Emma, prix des lectures de cache)

Branche `perf/parallele-sds-20261209` (non fusionnée). Fiche : `docs/missions/MISSION_CORRECTIFS_AVANT_TEST_1112.md` ;
rapport : `docs/missions/RAPPORT_PARALLELE_SDS.md`, partie « Correctifs du 11/12 ».

- **A — contexte du projet de la section 3** : l'orchestrateur passait `project_context` à plat (`name`,
  `description`…) alors que `generate_uc_section_batched` lit `project` et `business_requirements` : le bloc
  `PROJECT CONTEXT` était toujours vide (198 : 25 prompts sur 25 sans contexte ni `MARQUEUR_CACHE`). L'appelant passe
  désormais la structure attendue (`_contexte_projet_section3` : mêmes champs projet, BR de l'exécution en base).
  Chaque lot porte le contexte puis le marqueur (partie commune mise en cache 1 h) ; la section 3 part avec
  l'amorce « début » quand cette partie existe (décision de Sam du 09/12). Reste du prompt inchangé à l'octet.
- **B — prix des lectures de cache** : `CACHE_LECTURE_X = 0.10` pour tous → table par model_id
  (`LECTURE_CACHE_X_PAR_MODELE`) : 0,05 × pour Opus 5.5 et Sonnet 5.5, 0,1 × pour Haiku 4.5 ; modèle absent :
  0,1 × annoncé dans le journal. Écritures inchangées. Crédits (`credit_service`, `model_pricing`) **non modifiés**
  (décision de Sam à venir).
- Preuve : 11 tests rouges sur le code d'avant (contrôles négatifs verts), 17 verts après ; suite complète
  `2 failed, 2147 passed` → `2 failed, 2164 passed` (mêmes échecs connus `test_f1_5_chat_ancre` ×2). Aucune
  référence à l'octet modifiée. Aucun appel Anthropic, aucun rejeu Spark.

---

## 2026-12-09 — Parallélisme à l'intérieur des phases du SDS

Branche `perf/parallele-sds-20261209` (non fusionnée ; décision de Sam après vérification). Rapport :
`docs/missions/RAPPORT_PARALLELE_SDS.md`.

- **Mécanisme commun** `backend/app/services/parallele.py` : plafond par phase (`DH_CONCURRENCE_UC`,
  `DH_CONCURRENCE_WBS`, `DH_CONCURRENCE_SECTIONS`, défaut 4 ; 1 = série à l'identique ; valeur invalide refusée au
  démarrage du worker et en tête de `execute_workflow`), amorce (premier appel seul), résultats et sauvegardes dans
  l'ordre d'entrée, échec tracé par tâche, arrêt des tâches en attente sur troncature ou échec fatal.
- **Parallélisé** : lots de BR d'Olivia (phase 2), lots de conception du WBS (3.5), sous-lots de la section 3
  d'Emma (5). **Restent en série** : passes par destinataire du WBS et compléments (dépendance réelle).
- Preuve : requêtes identiques à l'octet au plafond 1, même ensemble au plafond 4, sortie identique
  (`tests/test_parallele_sds_requetes_reference.py`, référence capturée avant modification).

---

## 2026-12-08 — Compteur de crédits : le consommé, plus le restant

Branche `ui/compteur-credits-consommes`. Preuves : `docs/missions/preuves-compteur-credits/`.

- **En-tête** (`CreditCounter`) : affiche « Crédits consommés 5 412 / 100 000 » et une barre au consommé, au lieu
  du restant (« 94 711 / 100 000 », lu comme une consommation proche du plafond). Le restant est donné au survol.
  Palier Free : consommé du jour sur le plafond du jour. Un dépassement accordé agrandit le quota. Calcul isolé et
  testé dans `compteurCredits.ts`.

---

## 2026-12-08 — Intégration dans le studio et première publication de `ui/interface-adaptative`

- **Intégration** : `correctifs/vauclerc-20261207` puis `fix/sonde-rag-vetuste` fusionnées dans
  `ui/interface-adaptative` ; suite complète : 2 040 passés, 2 échecs (les deux `test_f1_5_chat_ancre`, déjà
  connus).
- **Mot de passe retiré de l'historique** (dépôt public) : `backend/scripts/atelier/parcours_sds.py` lit le mot de
  passe des comptes de test dans `DH_PARCOURS_MOT_DE_PASSE` (environnement ou fichier d'environnement de
  l'instance), arrêt dit s'il manque. Les commits postérieurs au 06/12 ont été réécrits avant publication ; les
  identifiants cités plus bas et dans les rapports sont les anciens : table de correspondance dans
  `docs/missions/REECRITURE_HISTORIQUE_20261208.md`.

---

## 2026-12-08 — Sonde RAG : plus de 503 « stale » au premier /health après une inactivité

Branche `fix/sonde-rag-vetuste` (partie de `4f8f544`), non poussée, non déployée. Preuves :
`docs/missions/preuves-sonde-rag/`.

- **Sonde RAG** : le recomptage n'est lancé que par `/health`. Après plus d'une heure sans appel, le premier
  appel rendait « stale » (503) alors que Chroma était sain. Désormais il sert le dernier comptage réussi en
  disant son âge et lance le recomptage ; « stale » seulement si ce recomptage est en vol depuis plus de
  `blocage_s` (`delai_s` + 60 s, `DH_RAG_SONDE_BLOCAGE_S`) ; un recomptage en échec rend `down` aussitôt.

---

## 2026-12-08 — Correctifs issus du test Vauclerc (exécution 198), session autonome

Branche `correctifs/vauclerc-20261207`, non poussée, non déployée. Rapport :
`docs/missions/RAPPORT_CORRECTIFS_VAUCLERC.md`. Preuves : `docs/missions/preuves-correctifs-vauclerc/`.

- **Lot A** (`3c7357f`) : JSON des livrables de Jordan, Aisha et Lucas analysé par une fonction commune
  (`sortie_json.lire_sortie_json`), réparations sans perte seulement, sinon `SortieIllisibleError` nommée ; le
  SDS lit les deux formes ; prompt de Jordan : `testing_strategy` et `release_schedule` obligatoires (12.7 / 12.8
  étaient vides parce que jamais demandées).
- **Lot B** (`5e8fb66`) : un extrait par expert (`extraits_experts`) ; au-delà de la limite, un résumé déclaré
  remplace l'entrée, jamais une coupe ; volumes, reprise et risques ajoutés au contexte commun.
- **Lot C** (`8ac5c86`) : jeton d'annulation vérifié par la barrière du routeur (aucun appel après délai ou
  annulation) ; lots d'Elena en parallèle (3, `DH_ELENA_LOTS_CONCURRENCE`) et enveloppe proportionnelle ; expert
  en échec dit dans le fil, la couverture et la section du SDS.
- **Lot D** (`41ef808`) : fiche projet relue en base à chaque appel d'agent (`fiche_projet`) ; SDS : produit de
  la fiche, section 5 « pas d'org existante » en greenfield ; `_load_existing_artifacts` trié par id, patchs
  ignorés, conception/couverture/WBS par `version_en_vigueur` seule.
- **Lot E** : non codé ; analyse et plan dans le rapport (pause du consentement Opus, quatre délais imbriqués,
  paramètres à fixer par Sam).
- **Suite du 08/12, B bis** : mesuré sur l'exécution 198 réelle (fixture `vauclerc_ctx198.json.gz`). Aisha reçoit
  en détail les règles, champs et types d'enregistrement rangés hors des objets (`automation_design`) ; réduction
  graduée des extraits (conception résumée d'abord), et les critères d'acceptation de Lucas ne sont jamais résumés.
- **Suite du 08/12, alignement** : les 20 tests qui attendaient le WBS sur Bolt et un lot à 64 000 vérifient le
  fournisseur déclaré dans la config (Sonnet, décision durable de Sam) avec contrôles négatifs ; lot à 128 000.
- **Suite du 08/12, lot E** : au plafond Opus, l'appel d'un agent attend la réponse du client (15 min, relance dans le
  fil, 15 min, puis Sonnet « sans réponse du client ») au lieu de basculer aussitôt (`pause_opus`) ; carte dans le
  fil et marque `pause_consentement_opus` lue par `consommation-opus` ; supplément proposé ≥ appel en attente ;
  enveloppe d'agent, `complete_sync` et échéance du job ARQ tiennent compte de la pause ; annulation pendant la
  pause : sortie immédiate ; hors agent : inchangé, journalisé.
- **Suite du 08/12, isolation des tests** : `db_session` (conftest) vide le cache nom → `agents.id`
  d'`agent_pk_resolver` à la création et à la destruction de la base ; `test_f42_orchestrateur_injecte_et_trace_les_lecons`
  n'échoue plus selon l'ordre des fichiers (défaut antérieur à la branche).

---

## 2026-12-07 — Mission WBS : passes par destinataire dans le WBS par lots (session autonome)

Branche `wbs/passes-par-destinataire` (partie de `f160f72`), non poussée, non déployée. Rapport :
`docs/missions/RAPPORT_WBS_PASSES.md`. Preuves : `docs/missions/preuves-wbs/`.

- **Passes transverses** (`500d569`) : le lot `transverse` unique est remplacé par des passes Jordan, Aisha, Elena
  (découpée en sous-passes de 12 Apex au plus), Lucas, Marcus ; contrôle transverse par script (test_unit par
  classe/trigger Apex, déploiement par phase du BUILD, socle, reprise, docs), un complément puis `WbsIncompletError` ;
  modes morts `wbs_squelette` / `wbs_lot` supprimés.
- **Enveloppe du WBS** (`57af60c`) : 2 520 s pour toute la chaîne → délai du job (7 200 s en cloud).
- **Prompt de passe et garde-fou** (`15a2ed3`) : la passe ne réécrit plus le WBS ; tâche d'un autre destinataire →
  redemandée une fois, puis arrêt nommé.
- **Journalisation** (`29eea0f`) : modes des passes ≤ 20 caractères (`llm_interactions.agent_mode`).
- **Reprise d'un appel coupé** (`ba08d46`) : chaque appel du WBS (lot, passe, complément) coupé à son plafond est
  rejoué une fois avec la même entrée (mode `_r`, compté dans `metadata["reprises"]`), puis `WbsIncompletError` nommant
  l'appel ; plafond de sortie par appel dans `llm_routing.yaml` (`plafond_sortie` : lot 64 000, passe 40 000), validé
  au démarrage, sans repli dans le code.
- **Rejeu 196 sur Bolt** : 345 tâches (G2 : 195), Elena 91 (31 test_unit), Jordan 43, Lucas 15 ; 4 148 s ; 0 troncature ;
  contrôles 5 catégories et transverse complets. 2 essais précédents arrêtés proprement (troncatures).
- **Tests** : 1 931 passés, 2 échecs d'environnement identiques à la référence (OpenUI sans `node_modules`).
- **Complément Jordan** (`bc02010`, décision de Sam) : Jordan = connexion de l'org + 1 déploiement par phase du BUILD,
  plafond 1 + phases + 1 contrôlé (passe ou lot fautif redemandé une fois, puis arrêt) ; lots sans tâche Jordan.
  Passe Jordan rejouée seule sur Bolt (contexte réel de l'essai 3) : 7 tâches en 67 s ; contrôle transverse complet.
- **Coût Anthropic** : 0 $.

---

## 2026-12-06 — Mission FUSION : atelier/finition-sds dans la branche du studio (session autonome)

Branche `fusion/atelier-dans-ui` (partie de `22f7510`), non poussée, non déployée. Rapport :
`docs/missions/RAPPORT_FUSION_ATELIER.md`. Preuves : `docs/missions/preuves-fusion/`.

- **Fusion** (`d8554c1`) : `git merge --no-ff` des 29 commits de l'atelier ; 20 conflits arbitrés (WBS du studio
  rebranché, git ayant pris celui de l'atelier en silence ; coffre unique avec `DH_CONNAISSANCE=coffre+rag` ;
  routage par tâche + délai de transport ; partie variable du système plus écrasée par le cache de l'atelier).
- **Alembic** (`85cd0b1`) : `029_pricing_inkling` repris, `031_fusion_atelier_studio` → une seule tête.
- **Config / tests** (`1fc2566`, `d6ecd56`, `9f49a11`) : profil `atelier_inkling` ; préchargement RAG réglable,
  porte de qualité coupée en test ; tests de garde de la fusion (l'atelier n'en avait aucun).
- **Correctifs** (`6625851`, `8ca6913`) : enveloppe du WBS sur Bolt alignée sur son délai de transport (2 520 s) ;
  `DH_BUDGET_EXECUTION_USD` illisible refusé.
- **Export SDS** (`6e280ee`) : phase 6 = .docx structuré du studio (F1.7a, plus récent) ; `/sds-editable` de l'atelier
  le sert ; PDF par `/sds-pdf`.
- **Parcours** (`8d265db`, `b51dae5`) : `parcours_sds.py` et `briefs.json` repris à l'identique ; `--instance studio`.
- **Coût Anthropic** : 0 $.

---

## 2026-12-06 — Mission G : intégration, prêt pour le test complet (session autonome)

Branche `ui/interface-adaptative`, non poussée, non déployée. Rapport : `docs/missions/RAPPORT_MISSION_G.md`.
Preuves : `docs/missions/preuves-g/`.

- **G0** (`d3b6520`, `0ab65bc`) : fusion de `ui/studio-chat` ; migration 030s appliquée à dh_ui_db ; le complément
  de consentement relève ou coupe le plafond Opus du routeur.
- **G1** (`1a96a29`, `3efae68`, `ca32045`) : chat rattaché à l'exécution, facturé, journalisé ; demandes de
  changement proposées dans le fil (carte valider / refuser), CR créée seulement à la validation ; registre du projet.
- **G2** (`594ebfd`, `c5088a4`, `5ba64ef`) : `routage_par_tache` (marcus/wbs → Bolt par la configuration) ; lot
  illisible redemandé une fois puis `WbsIncompletError` ; rejeu 196 sur Bolt : 195 tâches, contrôle COMPLET.
- **G3** (`d27078a`, `2879f36`, `d130073`, `7eec7f1`) : délai propre au modèle local (2 400 s) ; Jordan/Lucas
  64 000 (décision prise seul, voir rapport) ; Elena découpée (socle + lots de 10 UC, complétude par script) ;
  rejeu Bolt : 57/57 UC, 214 cas, 0 section vide.
- **G4** (`834cf49`, `4a05f29`) : écarts confirmés en tête, écarts levés par citation repliés avec la citation ;
  calcul de F2 inchangé.
- **G5** (`60875a6`) : mesure Olivia Bolt / Sonnet pour le Free, rien appliqué.
- **G6** (`927d259`, `e602836`, `49d175c`) : famille du modèle servie par le routeur (plus de version affichée) ;
  rôles depuis `agents_registry.yaml` ; inventaire des modèles au démarrage avec alerte admin, sans bascule ;
  tarifs `pricing` à jour (Opus 5.5 4/20, Sonnet 5.5 2/10, vérifiés en ligne) ; « Repli : … » retiré du fil.
- **G7** (`02574b3`, `78a4c8a`) : plus de repli silencieux vers OpenAI / Anthropic direct ; prompt complet au
  journal ; fournisseur réel journalisé.
- **Coût Anthropic** : 0,9155 $.

---

## 2026-12-06 — Mission F5 : worker et reprise robustes, experts en parallèle, gabarit SDS en français (session autonome)

Branche `ui/interface-adaptative`, non poussée, non déployée. Rapport : `docs/missions/RAPPORT_F5_WORKER.md`.
Preuves : `docs/missions/preuves-f5/`.

- **CAL-01** (`d0718ae`) : délai par type de tâche (`delai_tache`, `DH_JOB_TIMEOUT_<TYPE>_SECONDS`). SDS, architecture
  et BUILD : 7 200 s en cloud, 21 600 s en local ; maintenance : 600 s. Un type inconnu est refusé.
- **CAL-02** (`038078d`) : délai dépassé → FAILED avec code `job_timeout`, message au client servi par
  `failure_reason`, alerte admin. Arrêt du worker → `job_interrompu`. Le journal `logs` reste une liste JSON.
- **CAL-11** (`d0718ae`, `038078d`) : `max_tries=1` (un job interrompu n'est jamais relancé ni refacturé par ARQ) ;
  battement Redis par job ; au démarrage et chaque minute, seule une exécution au battement expiré passe en
  FAILED (`worker_disparu`).
- **CAL-02, crédits** (`8e59456`) : une exécution orpheline close rend ses réservations de crédits en cours.
- **CAL-03** (`d8e1a0d`) : un checkpoint inconnu est refusé (409 / échec motivé), plus de rejeu depuis le début.
- **CAL-07** (`324b8a3`) : la file mémorisée n'est reprise que si un worker la sert ; `start-build` passe par
  `enfiler_execution`.
- **CAL-10** (`59a0ff2`, `79e6cb5`) : experts de la phase 4 en parallèle sous `DH_EXPERTS_CONCURRENCE` (défaut 4) ;
  après une troncature, aucun expert en attente ne démarre. Bolt, jeu 196 : 1 299 s en série, 531 s à 4.
- **GL-12** (`ac50147`) : SDS sans langue de projet rendu en français.
- **GL-26** (`2a43292`, `2c5d3ca`) : test du rôle annoncé contre `agents_registry.yaml` ; prompts de Marcus, Diego
  et Zara corrigés.
- **Coût Anthropic** : 0 $.

## 2026-12-05 — Mission F4 : questions entre agents et savoir-faire validé (session autonome)

Branche `ui/interface-adaptative`, non poussée, non déployée ; services dh-ui non redémarrés. Rapport :
`docs/missions/RAPPORT_F4_SAVOIR_FAIRE.md`. Preuves : `docs/missions/preuves-f4/`.

- **F4.1** (`d3836d1`, `37cecca`) : Emma pose une question groupée à Marcus (mode `answer_question`) par un
  médiateur que pose l'orchestrateur. Plafonds : 2 tours, 600 crédits, 600 s. Pas d'échange entre projets.
  L'échange est inscrit dans le fil (`project_conversations`) des deux agents. Une réponse tronquée est refusée,
  sans arrêter la tâche d'Emma. Rejeu des 29 écarts du 05/12 sur Sonnet : 25 levés, avec citation vérifiée par
  script.
- **F2.5 corrigé** (`adf7e58`) : une citation réduite au nom de l'élément ne lève plus un écart.
- **F4.2** (`08c9a22`, `dbf2e2b`, `42bb721`) : savoir-faire validé (`app/services/savoir_faire.py`).
  - Origine vérifiée en base.
  - Généralité contrôlée par script.
  - Validateur Opus sur critères fixes, avec une citation du coffre vérifiée par script. La décision est prise
    par le script. Le validateur est un réglage (`modele` | `humain` | `les_deux_si_fort_impact`) et est facturé
    au compte plateforme.
  - Non-régression par rejeu sans puis avec la leçon ; un témoin instable donne « non concluant ».
  - Format agentskills.io versionné et réversible. Chargement par agent, mode et mots clés, avec traçage dans les
    métadonnées du livrable.
- **Leçon admise** : `statut-ferme-isclosed` (validée par Opus ; non-régression sur Sonnet : 1222 améliore, 1128
  et 697 neutres). Leçon nuisible de contrôle : refusée (« degrade »).
- **Coût Anthropic** : 2,003 $.

## 2026-12-05 — Mission F2 : un calcul de couverture qui dit vrai (session autonome)

Branche `ui/interface-adaptative`, non poussée, non déployée ; services dh-ui non redémarrés. Rapport :
`docs/missions/RAPPORT_CHAINE_F2.md`. Preuves : `docs/missions/preuves-f2/`.

- **F2.1** (`bec1cb8`) : référentiel officiel tiré du coffre en lecture seule (`tools/construire_referentiel_sf.py`
  → `backend/app/data/referentiel_sf.json` : 1 703 objets, 984 types, 5 familles d'objets associés, empreinte du
  coffre ; `--verifier`). Complété par les objets de l'org du projet.
- **F2.2 à F2.5** (`24f96a1`) : inventaire de la conception par section (`couverture_typee.py`), champ `remplace` dans
  les décisions de Marcus, `sf_needs` typés côté Olivia, comparaison type à type déterministe (nom inconnu = erreur
  signalée, fusion = correspondance), un seul appel au modèle sous 95 % pour citer ou corriger, citations vérifiées
  telles quelles par script, gravité = priorité de l'exigence d'origine.
- **Rejeu sur 196** : 1217 passe de 73,0 % à 91,5 % (programme), puis à 95,2 % après 6 citations vérifiées sur Sonnet ;
  1222 passe de 74,8 % à 99,4 %. Aucune fusion AD-06 n'est comptée comme manque. Contrôle négatif : sans `DH_Draft_Reply`,
  l'écart apparaît (high, MUST).
- **Suite complète** : 1 échec, 1 643 passés, 29 ignorés, 7 xfail. L'échec est un test de chronométrage
  (`test_vague2_b_ops01_sonde_rag.py`, seuil de 0,3 s) qui échoue aussi sur `dc1511a` quand on le rejoue seul.
- **Coût Anthropic** : 0,357 $ (un appel Sonnet).

## 2026-12-05 — Mission F1 : la chaîne ne perd plus rien (session autonome)

Branche `ui/interface-adaptative`, non poussée, non déployée ; les services dh-ui n'ont pas été redémarrés. Rapport :
`docs/missions/RAPPORT_CHAINE_F1.md`. Preuves : `docs/missions/preuves-f1/`.

- **F1.8** (`be3efb0`) : un 401 sur `/api/auth/login` affiche « Identifiants incorrects » ; seul un 401 sur une
  route authentifiée renvoie vers `/login`.
- **F1.7(c)** (`d2c7891`) : visionneuse `sandbox="allow-scripts allow-modals"` sans `allow-same-origin`. Les
  diagrammes s'affichent, le bouton imprime, et le document n'accède ni au `localStorage` ni aux cookies (Playwright).
- **F1.6** (`7949931`) : `tokens_output` exact. 16 sites passaient le total entrée + sortie, ce qui explique les
  269 181 jetons de l'appel 2370. Le routeur refuse tout appel d'exécution sans son `execution_id`.
- **F1.1** (`87fc485`, `464a4f4`) : une réponse tronquée arrête l'exécution, avec message et alerte admin. Le WBS est
  produit par lots de sections, puis contrôlé par script (`tools/controle_wbs.py`). Le rédacteur SDS travaille par
  lots de 20 UC.
- **F1.3** (`e6b4cb5`) : une seule règle donne la conception en vigueur (`version_en_vigueur`). Le SDS inclut le WBS.
- **F1.2** (`cae4545`) : les entrées des experts sont bornées par une règle écrite par sujet, et ce qui est omis est
  déclaré (`entree_bornee`). Elles passaient de 25 000 caractères aveugles à 116 000–315 000 caractères choisis.
- **F1.4** (`3a56431`) : registre des faits établis du projet (fusions, réintroductions, versions, état), lu par
  tous les agents. Une réintroduction non déclarée est tracée et signalée.
- **F1.5** (`b633e3e`, `4484e28`) : chat ancré pour les 11 agents, avec l'état réel, les faits établis, la consigne
  « je ne sais pas » et le rapport de couverture réel pour Emma, Sophie et Marcus.
- **F1.7(a)(b)** (`5b23686`) : .docx produit depuis le HTML structuré par pandoc, sans balise ; PDF produit côté
  serveur par Chrome (130 pages) ; route `/sds-pdf`.
- **F1.1 (suite)** (`feaf73a`) : un appel LLM en échec ne devient plus un livrable vide « réussi » (constat du
  rejeu Bolt : l'expert QA était vide et marqué réussi). `exiger_reponse` est appelé après les 17 appels LLM des agents.
- **Rejeux sur 196** : sur Bolt, le code refuse d'assembler le WBS (lot 2 mal formé, issue c) ; réparé à la main hors
  production, le WBS fait 168 tâches et passe le contrôle (55/55). Sur Sonnet : 2 lots Agentforce complets, et Jordan
  complet, sans section vide.
- **Suite complète** : `1618 passed, 29 skipped, 7 xfailed`. Référence `d97ba1d` : `1 failed, 1512 passed`.
- **Coût Anthropic** : ≤ 1,82 $ (1,7116 $ mesurés, plus une borne de 0,11 $ pour deux tours de chat non tracés).

## 2026-12-05 — Le studio devient une interface de conversation (mission UI-S, session autonome)

Branche `ui/studio-chat`, non poussée, non déployée. Rapport : `docs/missions/RAPPORT_UI_STUDIO_CHAT.md`.

- **S1–S3** (`da7b6c8`, `7fead2a`) : `/execution/:id/monitor` devient un fil de conversation central. Il comporte
  une seule colonne d'actes cliquable, un en-tête mince, des lignes d'activité réelles, et une saisie toujours
  ouverte (@ des 11 agents, pièce jointe). L'ancien écran reste sur `/execution/:id/theatre`.
- **S2 / S7 serveur** (`31e52c7`, `5e308e5`) : `GET /api/studio/executions/{id}/activite` (appels journalisés,
  livrables, transitions, agents en cours ; le RAG est déclaré non observable). Lecture de la consommation Opus et
  consentement complémentaire tracé (table `opus_consent_complements`, migration `030s` **non appliquée** : 503 dit
  tant qu'elle manque).
- **S4–S6** : les livrables arrivent dans le fil comme écrans construits sur le livrable réel, avec un repli dit comme
  tel. L'atelier (tableau filtrable, gestes envoyés à l'agent) s'ouvre sur demande. La salle s'ouvre aux portes BR et
  architecture (`ArchitectureReviewPanel`, `ElementReview`).
- **S7** : la carte de consentement Opus est dans le fil, sans bandeau. La pause d'exécution et la lecture du
  supplément par le routeur sont décrites, pas branchées.
- **S8** : `/projects/new` commence par Sophie. Le formulaire est prérempli depuis le brief, chaque valeur avec la
  phrase source, et les contradictions sont relevées (cas du 05/12 : « org existante » enregistrée en greenfield ; cause
  préexistante : `wizardPayload.ts` code `organization_type` en dur).
- **Preuve** :
  - 13 captures sur 3023 (`docs/missions/captures-studio/`) : 0 erreur console, polices seules en externe ;
  - `node --test` 118/118 (référence 92) ;
  - `tsc` 0 ;
  - ESLint identique à la référence (75/5) ;
  - pytest `1528 passed, 29 skipped, 7 xfailed` (référence `6760703` : `1485 / 57 / 7` ; écart expliqué dans le rapport,
    dont une régression de ma part sur le test de descente de 023c, corrigée en `8874bd9`).
- **0 $ Anthropic** : la seule génération est passée par `nemotron-bolt`.

## 2026-12-05 — Le coffre Salesforce derrière un interrupteur, comparé au RAG (session autonome)

Branche `ui/interface-adaptative`, non poussée, non déployée. Rapport : `docs/missions/RAPPORT_COFFRE_INTERRUPTEUR.md`.

- **K2** (`14997aa`) : `DH_SOURCE_CONNAISSANCE` = `rag` (défaut, identique à l'octet) | `coffre` | `mixte`. Une
  valeur inconnue, ou un coffre absent ou vide, arrête le démarrage du backend et du worker. Index BM25 du coffre
  (`coffre_service.py`), construit une fois en tâche de fond. Chaque extrait cite sa source (`coffre:<fiche>`,
  `projet:…`, `rag:…`), et la non-couverture est dite dans le prompt. Les documents privés du projet restent
  cloisonnés. Aucun agent n'est modifié.
- **K3** (`690a460`, `14997aa`) : référence à l'octet de 112 contextes RAG capturée avant toute modification ;
  28 tests rouges d'abord (24 échecs) ; 10 mutations détectées. Suite complète : `1513 passed, 29 skipped,
  7 xfailed` (référence `8129f2e` : `1455 / 57 / 7`, écart expliqué).
- **K4** (Bolt génère, Inkling juge à l'aveugle, à titre indicatif) : égalité en vue réaliste (26 contre 26) ; le RAG
  devant en vue potentiel (61 contre 31) ; avec des extraits de 6 000 caractères, le coffre repasse devant sur
  l'Apex (29 contre 9). Le script Sonnet/Opus est prêt et n'a pas été lancé.
- **K5** : Marcus en mode coffre (exécution 194) puis en mode rag (exécution 195) sur des copies de 186 ; la source
  est citée dans le prompt tracé. L'environnement est remis à `rag`.
- **Recommandation** : garder `rag` le 05/12.
- **Aucun appel de génération Anthropic.**

## 2026-12-04 — Chat OpenUI : cache d'une heure et contexte du projet mis en cache (décision de Sam)

Branche `ui/interface-adaptative`, non déployée, derrière `DH_OPENUI_CHAT` (désactivé par défaut).

- **Décision de Sam (04/12)** : cache d'une heure pour le chat, et le contexte du projet mis en cache aussi.
- **Routeur** (`llm_router_service.py`) : les tours de chat à deux parties prennent `prompt_caching.ttl_chat`
  (nouveau, `"1h"` dans `llm_routing.yaml`) ; le pipeline garde `ttl` (`"5m"`). La partie variable (contexte du
  projet, langue) reçoit un second point de cache. Le coût d'une écriture est compté au tarif de la durée de l'appel
  (×2 à 1 h). Une valeur inconnue de `ttl_chat` arrête le routeur au démarrage.
- **Preuve** : tests rouges d'abord (`docs/missions/preuves-cache-1h/tests_rouges_avant.txt`, 5 échecs), puis
  lots B et B2 verts (56/56) ; contrôle négatif : la référence à l'octet des requêtes du pipeline reste verte ;
  suite complète `1483 passed, 29 skipped, 7 xfailed` (`suite_complete.txt`).
- **Ouvert (tarifs, non modifiés)** : les crédits client comptent une écriture en cache à ×1,25 (Anthropic facturera ×2
  sur le chat) et une lecture à ×0,10 (×0,05 sur les modèles 5.5 selon la documentation lue le 03/12).

## 2026-12-03 — UI adaptative, lot B2 : contexte du projet, langues, réponses réaffichées et cache des prompts dans le dialogue OpenUI

Branche `ui/interface-adaptative`, non poussée, non déployée. Tout reste derrière `DH_OPENUI_CHAT` (désactivé par défaut). Rapport : `docs/missions/RAPPORT_UI_LOT_B2.md`.

- **F1** (`e769bad`) : Sophie reçoit le brief et les BR (identifiant, priorité, titre), Marcus les BR et le résumé de sa conception. Le contexte est borné, mesuré, et sa troncature est dite. Passage réel : les questions qui redemandent le brief passent de 4 sur 5 (lot B) à 3 sur 10 en français et 1 sur 10 en anglais.
- **F4** (`7626795`, `e769bad`) : le prompt est en partie fixe (profil générique et prompt OpenUI, mise en cache), puis en partie variable (projet, contexte, langue), dans un second bloc Anthropic. Le palier est résolu pour les tours OpenUI. `prompt_caching.ttl` est ajouté à `llm_routing.yaml` (laissé à `5m`). Les requêtes du pipeline restent identiques à l'octet (référence capturée avant modification). Le script de mesure Anthropic est prêt et n'a pas été lancé (`backend/scripts/mesure_cache_chat_anthropic.py`). Sur Bolt, le cache de préfixe est inopérant pour ces tailles : blocs de 4 544 jetons, 0 jeton trouvé sur 3 passes.
- **F2** (`81bf495`) : les composants OpenUI sont bilingues (`useLang`). Le contenu écrit par le modèle suit la langue, vérifié en anglais et en français sur Bolt.
- **F3** (`e769bad`, `81bf495`) : après rechargement, les réponses sont réaffichées en lecture seule et marquées, l'option retenue est encadrée, et la bulle du client résume ce qu'il a répondu.
- **Défauts trouvés au passage réel** (`cd92c4a`) :
  - les corrections OpenUI n'étaient jamais tracées dans `llm_interactions`. `agent_mode` faisait 22 caractères pour un `varchar(20)` : c'est un défaut du lot B ;
  - la langue des tours d'action était perdue ;
  - les libellés des questions étaient recopiés du brief en français.
- **Ouvert** : durée de vie de 5 min contre 1 h (arbitrage chiffré au rapport) ; second point de cache sur la partie variable ; agent qui redessine une interface après une décision ; multiplicateur de lecture du cache du routeur (0,10 contre 0,05 documenté pour les modèles 5.5).

## 2026-12-03 — UI adaptative, lot C : vues interactives (use cases d'Olivia, schéma de Marcus, couverture d'Emma)

Branche `ui/vues-interactives`, non poussée, non fusionnée, non déployée. Frontend seulement : aucun fichier backend modifié. Rapport complet : `docs/missions/RAPPORT_UI_LOT_C.md`.

- **Page `/execution/:id/vues`**, ouverte depuis le bouton « Vues interactives » du visualiseur de livrables (phases 2 et 3). Lecture seule, routes existantes. L'état (vue, filtres, objet, écart) est dans l'URL.
- **C1, carte des use cases** : une tuile par BR, filtres acteur / objet / BR, recherche, indicateurs (UC lus, non structurés, écart annoncé/lu). Clic sur un UC : rendu A1 dans un panneau latéral.
- **C2, schéma cliquable** : clic ou Entrée sur un objet de l'ERD. Le panneau montre relations, automatisations, UC qui le citent (lien vers la carte filtrée) et champs. Mermaid reste en `securityLevel: 'strict'`, sans directive `click` : délégation d'événements React sur les nœuds `g.node`, retrouvés par leur identifiant.
- **C3, couverture** : score, verdict, scores par section, tableau par BR (les plus graves en tête), écarts d'Emma et de Marcus triés. Clic sur un écart : liens vers BR, UC, objets et section.
- **Logique pure** `frontend/src/components/vues/modele.ts` : 19 tests `node --test`, rouges d'abord. Six mutations, toutes tuées. Rejouée sur 91 exécutions extraites de `dh_ui_db` : 0 exception.
- **Preuves** : tsc 0 erreur ; eslint sans nouvelle erreur ; captures Playwright EN/FR × 1440/768 sur l'exécution 187, plus 5 formes rejouées. Console : 0 erreur (`docs/missions/captures-lot-c/`).
- Commits : `d76d66b` (logique), `87d0397` (sections F2/F3), `e173e3d` (vues), `faf29f9` (schéma non cliquable signalé), puis le rapport.

---

## 2026-12-03 — UI adaptative, lot B : Sophie et Marcus répondent en interface (OpenUI) dans le chat d'exécution

Branche `ui/interface-adaptative`, non poussée, non déployée. **Désactivé par défaut** (`DH_OPENUI_CHAT`). Rapport complet : `docs/missions/RAPPORT_UI_LOT_B.md`.

- **B0** (bac à sable, hors dépôt) : 45 générations, avec 3 modèles, 5 situations et 3 essais. Validité mesurée par l'analyseur officiel :
  - Bolt : 14/15 du premier coup, 15/15 après un renvoi ;
  - Inkling : 15/15 ;
  - Sonnet : 11/15, puis 15/15. Il a fallu 19 appels Anthropic, pour 0,71 $.

  **Bolt est retenu** : même validité après renvoi, et 1,8 fois plus rapide qu'Inkling.
- **Catalogue** (`6fb6e2a`) : carte de décision, formulaire de questions et tableau d'état (`frontend/src/openui/`).
  - Le prompt est généré par la CLI OpenUI et versionné dans `backend/app/prompts/openui/`, avec sa commande de régénération.
  - Le validateur `frontend/scripts/openui-valider.mjs` utilise `@openuidev/lang-core` 1.2.0 et n'ouvre aucun accès réseau.
- **Backend** (`25432db`, `c476f74`) :
  - le chat d'exécution (`hitl_routes`) ajoute le prompt OpenUI pour Sophie et Marcus seulement. Interrupteur coupé, le prompt est identique à l'octet (test sur une référence capturée avant modification) ;
  - un programme invalide est renvoyé une fois au modèle ; s'il reste invalide, il est affiché en texte avec une mention visible et une trace en journal ;
  - nouvelle route `POST /executions/{id}/chat/action` : la décision ou les réponses de formulaire sont envoyées en événement structuré. Elle applique le cloisonnement, la matrice d'accès et le refus d'une interface déjà répondue ;
  - les tours OpenUI sont tracés dans `llm_interactions` ;
  - 25 tests, dont 17 rouges avant.
- **Frontend** (`55f5eb6`) : `ChatSidebarStudio` rend les messages OpenUI avec le `Renderer`, et les verrouille une fois répondus, y compris après rechargement. tsc et eslint n'ont aucune nouvelle erreur.
- **Passage réel** (exécution 189, Bolt) :
  - formulaire de Sophie, puis carte de décision de Marcus ;
  - les réponses structurées arrivent dans le prompt suivant (`llm_interactions` 2309, 2311) ;
  - l'historique est réaffiché après rechargement ;
  - aucun appel vers Thesys ni openui.com (journal réseau du navigateur, échantillonneur `ss` du backend).
- **À savoir pour un déploiement** : installer avec `npm install --ignore-scripts`. Le `postinstall` de `lang-core` envoie une télémétrie PostHog.
- **Ouvert** : le chat d'exécution ne donne pas les données du projet à l'agent ; la matrice d'accès manque sur les messages texte (préexistant) ; les réponses ne sont pas réaffichées dans le formulaire.

## 2026-12-03 — UI adaptative, correctifs du lot A : compteurs de revue, modèle de données lisible, interface bilingue

Branche `ui/correctifs-lot-a`, non poussée, non déployée, frontend seul. Rapport : `docs/missions/RAPPORT_UI_CORRECTIFS_A.md`.

- **D1** (`a8e7f40`) — page des exigences en mode revue :
  - les compteurs du haut disent la revue : « N OK · N à modifier · N sans avis · N éditée(s) ». Avant, la barre affichait le statut serveur (« 29 validated ») et la ligne d'aide la revue, avec les mêmes mots ;
  - une BR annotée puis supprimée ne compte plus et son annotation ne part plus dans `/resume`. Avant, elle partait, constaté en navigateur ;
  - hors mode revue, le rendu est identique au pixel ;
  - test `tests/brReviewCounts.test.ts` : rouge avant, 5/5 après.
- **D2** (`f1f2c3e`) — modèle de données de Marcus :
  - cause : la largeur minimale du tableau (682 px pour 506 disponibles) venait des noms d'API insécables et de six colonnes. Le défilement existait, mais sa barre était hors de vue ;
  - le tableau tient maintenant dans la largeur à 1440 et à 768 px. Les noms d'API se coupent aux `_` et le rôle se lit en entier ;
  - les deux ERD sont rendus à l'échelle 1 (contre 0,21 à 0,52 avant), avec un plein écran « Agrandir / Enlarge » ;
  - le recouvrement par la barre de navigation n'est pas confirmé : c'est un artefact de capture.
- **D3** (`74f3933`) — neuf composants de livrables et de revue passent par `t(en, fr)`. Chaînes visibles en dur, mesurées par l'arbre syntaxique : 259 avant, 0 après, avec des exceptions justifiées.
- **Ouvert** :
  - le libellé de porte « Expert Specifications Review » vient du backend ;
  - la page des exigences déborde à 768 px (déjà le cas avant) ;
  - la spécification QA s'affiche en JSON brut (repli antérieur).

## 2026-12-02 — UI adaptative, lot A : livrables d'Olivia et de Marcus lisibles, retour du client relu par l'agent qui relance

Branche `ui/interface-adaptative`, non poussée, non déployée. Rapport complet : `docs/missions/RAPPORT_UI_LOT_A.md`.

- **A3 backend** (`5c5f9dd`) : les annotations d'une validation peuvent être structurées (`element_id`, `type_livrable`, `statut`, `commentaire`). Le texte libre reste accepté. Elles sont stockées dans `validation_history`, y compris pour les validations BR et architecture faites par `/resume`, qui n'y laissaient aucune trace. Elles sont ensuite **réinjectées dans le prompt** de l'agent qui relance : Olivia par BR, Marcus par section (une section commentée est révisée même sans écart d'Emma), Elena, Jordan, Aisha et Lucas. Ce que personne ne relirait est refusé avec un 400 : section SDS (assemblée sans LLM), use case (aucun chemin ne relance Olivia), approbation portant des éléments « à modifier ». Tests : 18 rouges avant, 31 verts après, dont les contrôles négatifs (prompt identique à l'octet sans annotation).
- **A1** (`5beda07`, `026ac75`) : route `GET /api/deliverables/executions/{id}/use-cases`. `ba_use_cases` n'était qu'un pointeur vers `deliverable_items`. Les UC sont rendus par BR, une carte par UC, et le digest d'Emma est lisible.
- **A2** (`026ac75`) : la conception de Marcus est rendue avec le modèle de données en tableau, un `erDiagram` généré depuis le JSON, les automatisations, intégrations, décisions et risques. L'as-is et le WBS sont lisibles. Un repli lisible remplace le JSON brut.
- **A3 frontend** (`37d33e6`, `d864c12`) :
  - contrôle « OK / À modifier » + commentaire par BR, par section et par objet d'architecture, par spécification d'expert ;
  - le « Revision feedback » de l'architecture, jamais envoyé jusqu'ici, est maintenant transmis ;
  - les portes SDS et BUILD avertissent qu'aucun agent ne relit le commentaire.
- **Passage réel** (environnement de test, Bolt, copies de l'exécution 186) : le rejet commenté de `security_model` arrive dans le prompt du patch de Marcus, et `DH_Support_Supervisor` est ajouté. Le commentaire de BR-001 arrive dans le lot BR-001/002 d'Olivia et pas dans le lot BR-003/004.
- **Ouvert** :
  - l'enum `executionstatus` (copie de production) n'a pas `WAITING_EXPERT/SDS/BUILD_VALIDATION`, donc les portes configurables ne peuvent pas mettre une exécution en pause ;
  - les `client_notes` des BR ne sont relues par aucun agent ;
  - l'annulation laisse finir les appels LLM déjà partis (le statut `FAILED` est voulu).

## 2026-12-02 — Portes de validation configurables : les trois statuts manquent en base (migration préparée, non appliquée)

Constat du lot A (interface adaptative), vérifié en lecture sur `digital_humans_db` le 02/12 : l'enum PostgreSQL `executionstatus` ne contient ni `WAITING_EXPERT_VALIDATION`, ni `WAITING_SDS_VALIDATION`, ni `WAITING_BUILD_VALIDATION`. Ces membres existent dans `ExecutionStatus` depuis les portes configurables (P2-Full), mais aucune migration ne les a ajoutés. Une porte `after_expert_specs`, `after_sds_generation` ou `after_build_code` activée ne peut pas mettre l'exécution en pause : PostgreSQL refuse le statut. Défaut latent : aucun des 92 projets de production n'active ces portes au 02/12.

- **Migration `029_statuts_portes_validation`** : `ALTER TYPE executionstatus ADD VALUE IF NOT EXISTS` pour les trois noms (SQLAlchemy stocke le nom du membre), dans un bloc autocommit. Descente volontairement vide (PostgreSQL ne retire pas une valeur d'enum).
- **Preuve** (base jetable `dh_enum_essai`, schéma de `dh_ui_db`, copie de la production ; script `/tmp/essai_enum/essai.sh`) : avant migration, les trois statuts sont refusés (`InvalidTextRepresentation`) ; `alembic upgrade head` passe 028 → 029 ; après, les trois sont acceptés ; rejouée depuis 028, la migration repasse sans erreur (12 valeurs, pas de doublon) ; la descente revient à 028. Base jetable supprimée.
- Le type appartient au rôle de l'application (`digital_humans`) : `alembic upgrade head` depuis le backend de production suffit. **Non appliquée en production** : décision de Sam.

## 2026-11-25 — Chat du site : Sophie ne montre plus son bloc META, s'appuie sur le RAG, et ses prospects vont dans Salesforce

Modifications du 25/11, en production depuis le redémarrage du backend (25/11 15:58 UTC), commitées le 02/12/2026.

- **META visible (retour de Sam)** : `sophie_concierge_service.py` — avec `max_tokens: 500` les réponses étaient coupées et le bloc `[META]` tronqué apparaissait brut au visiteur. Tout ce qui suit le marqueur est retiré, même tronqué ; les champs complets (intent, email, next_action) sont récupérés un par un. `max_tokens` passe à 1 200. Test `tests/test_sophie_concierge_meta.py` (4 cas) : sur le code de `ba84714`, 2 échecs (bloc tronqué, marqueur coupé) et 2 réussites (contrôles négatifs) ; sur le correctif, 4 réussites (exécution isolée de la fonction le 02/12 ; la suite complète n'a pas pu tourner, mot de passe du rôle `dh_test` introuvable).
- **Prompt concierge** (`sophie_pm.yaml`) : vouvoiement, phrases toujours terminées, disponibilité (studio pas encore ouvert, liste d'accès anticipé), conduite à tenir sur un produit Salesforce, contexte RAG `{{salesforce_context}}` (recherche bornée à 8 s, 6 000 caractères ; un RAG lent ne bloque jamais le chat).
- **Prospects du site** (décision Sam) : migration `028_prospects_site` (appliquée) et `backend/scripts/prospects_site.py` — chaque email laissé au chat devient un lead dans l'org Production (`Source_DH__c` = « Concierge Sophie »), l'échange en tâche ; récapitulatif quotidien sur Telegram, alerte seulement en cas d'urgence (Enterprise, rendez-vous). Cron `/etc/cron.d/dh-prospects-site` : `sync` toutes les 15 min, `recap` à 18:00.

## 2026-11-22 — Nemotron 3.5 Bolt remplace Lightning sur le Spark (Free et plateforme locale)

Comparatif du comité du 22/11 (`claude/COMPARATIF_MODELES_COMITE_2026-11-22.md` dans le projet) : Lightning n'a pas tenu une séance de comité (contexte débordé), Bolt 74B-A9B oui. Accord Sam le 22/11.

- **Spark** : `~/lancer-bolt.sh` sert `nemotron-bolt` sur le port 8001 (tunnel VPS 18084) ; 8 requêtes, contexte 131 072, 60 % de la mémoire, `--enforce-eager` (plantage au rejeu des graphes CUDA avec l'image `cf5cea2`). Lightning arrêté, fichiers conservés.
- **Routage** (commité le 02/12/2026) : `backend/config/llm_routing.yaml`, `gpu_nemotron.models.nemotron.model_id` → `nemotron-bolt` (clé `nemotron` inchangée, `reasoning: false` conservé). Sauvegarde : `llm_routing.yaml.pre-bolt`.
- **Tarif** (commité le 02/12/2026) : migration `027_pricing_nemotron_bolt` — `nemotron-bolt` reprend le tarif et les paliers de `nemotron-lightning` (0,2 / 1,0 crédit pour 1 000 jetons, free,pro,team). Sans elle, la réservation de crédits aurait refusé le modèle. Appliquée ; la ligne Lightning reste active (retour arrière par le seul YAML).
- **Incident levé** : le Free était indisponible depuis le 22/11 10:33 UTC (modèle `nemotron-lightning` absent du Spark pendant les tests de modèles). Backend et worker redémarrés (aucune exécution en cours).
- **À faire** : test du Free sur Bolt (qualité Sophie/Olivia, 8 à 16 utilisateurs) ; repli distant si le modèle local tombe ; nouvelle tentative sans `--enforce-eager`.

## 2026-11-15 (soir) — Smoke de bout en bout SDS + BUILD réel sur `sandbox-build` (exécutions 184 à 186)

Rapport complet : `docs/smoke/SMOKE_20261115_SDS_BUILD.md`.

- **Client Anthropic par boucle** (`62d7166`) : un client async par boucle d'événements (le client partagé entre boucles provoquait « Event loop is closed » : lots d'Olivia perdus, as-is de Marcus vide — exec 183 annulée) ; Emma tolère les champs Salesforce rendus en objet.
- **Crédits et cache** (`1eaaaa2`) : les jetons écrits en cache (×1,25) et lus (×0,10) sont décomptés des crédits du client comme le reste (décision Sam). Constat : 0 jeton en cache sur les SDS du jour, les prompts système sont trop courts pour être mis en cache.
- **Génération XML de Raj** (`bfcb6b4`) : échappement XML de tous les textes libres (formule `Score__c < 0`) ; plus de suffixe `__c` ajouté aux objets standards (`Lead__c`, `Opportunity__c`) ni aux `__mdt`/`__e`/`__b`/`__x` ; champs d'activité sur `Activity` ; XML dédié aux types de métadonnées personnalisées (`fieldManageability`) ; génération des enregistrements `CustomMetadata` et des onglets ; opération inconnue tracée au lieu d'être abandonnée. Vérifié par validation à blanc Salesforce : 53/53 composants, 0 erreur. Jordan sans dépôt Git : versionnement sauté, plus d'ECHEC.
- **Plafond de sortie** (`25a0e63`) : 32 000 jetons pour Diego et Zara (à 16 000, les classes de test produites en dernier disparaissaient).
- **Reprise de BUILD** (`50353d7`) : une phase déjà déployée n'est plus régénérée à la relance (Raj non déterministe → « Duplicate label: Économie ») ; son registre est conservé dans `build_phase_executions.deploy_result.registre` et rechargé. Le contexte transmis à Diego montre aussi les champs ajoutés aux objets standards.
- **Résultat** : SDS 122 (10,23 $) et SDS 125 support client (12,18 $) terminés ; BUILD 122 phase 1 réellement déployée dans `sandbox-build` (3 objets, 36 champs, 2 règles de validation) ; phase 2 Apex refusée 3 fois par Elena (défauts réels). Arrêt sur décision de Sam.
- **Clôture** : `DH_SALESFORCE_WRITES_ENABLED` retiré de `backend/.env` (garde vérifiée fermée), backend et worker redémarrés, smoke@ remis en Pro 15 000 / 6 999. SDS 184 (greenfield, doublon) annulé à 4,51 $.
- **Constats ouverts** : voir la section « À reprendre » du rapport (retry Diego non ciblé, estimation Opus trop basse, projet bloqué en `build_in_progress` après échec, reprise ARQ automatique au redémarrage, appels Emma sans `execution_id`, Marcus remplace les champs existants, doublon `Market_Signal__c`/`Signal_Marche__c`, CLI `sfdx` 2.113 dans le worker, Haiku figé en 4.5).

## 2026-11-15 — Lot de finition avant le smoke de bout en bout

- **Emma** (`1aa69fb`) : une validation de couverture en échec technique marque l'exécution dégradée (`coverage_unverified`) et alerte l'admin (décision Sam, option 2). Le test structurel est remplacé par des tests de comportement.
- **Cache Anthropic** (`4025a09`) : jetons lus/écrits persistés sur `credit_transactions` (migration 026) et comptés dans le coût USD (×1,25 écriture, ×0,10 lecture).
- **Retry** (`b588bc7`) : le checkpoint commande le point de reprise, comme `/resume`.
- **Exigences** (`016bc01`) : liste, compteurs, « tout valider », export et ordre limités à la dernière exécution du projet ; exigence manuelle rattachée à l'exécution courante.
- **Inscription** (`5fda198`) : règle du mot de passe visible en permanence et liée au champ.
- **Mot de passe oublié** (`b27a3a2`, `6f21f85`) : demande anti-énumération et limitée, lien signé 30 min à usage unique (empreinte du mot de passe courant), pages Studio FR/EN. Un jeton à usage dédié (inscription, réinitialisation) n'ouvre plus jamais de session.
- **Exploitation** : alertes admin du backend vers Telegram (bot du comité, accord Sam ; envoi réel vérifié) ; projets 107 et 108 réalignés sur l'org de test `sandbox-build` (ils pointaient l'instance du CRM).
- **Décision ouverte (Sam)** : les crédits facturés au client ignorent encore les jetons du cache (seul le coût interne les compte).

## 2026-11-05 (soir) — Correctifs issus du smoke de bout en bout (exécutions 180 à 182)

- **Alias CLI Salesforce** (`38d887a`) : `SalesforceConfig.from_project` passait l'org id au CLI `sf`, qui ne le résout pas (NamedOrgNotFoundError) ; l'analyse d'org de Marcus échouait. Alias = nom d'utilisateur.
- **Garde d'écriture Salesforce** (`705b184`) : la garde lit elle-même la preuve dans l'org (`SELECT Id, IsSandbox FROM Organization`) et accepte une Developer Edition seulement si son identifiant figure dans `DH_SALESFORCE_TEST_ORG_IDS` (sandbox-build déclarée, CRM non). Écritures toujours fermées (`DH_SALESFORCE_WRITES_ENABLED` absent).
- **Modèles 5.5** (`4b74bec`) : Opus 5 → 5.5, Sonnet 5 → 5.5 (décision Sam) ; migration 025 (tarifs crédits identiques, opt-in GL-22 conservé) ; test : tout modèle routé doit avoir un tarif.
- **Marcus as-is** (`56c5c94`) : le contexte d'org était coupé à 15 000 caractères dans le catalogue `metadata_types` ; les champs existants n'arrivaient jamais. Catalogue remplacé par son effectif, plafond 60 000, coupe dite dans le texte.
- **Reprise après annulation** (`37c35f8`) : la demande d'annulation précédente est effacée à chaque nouvel enfilage (la reprise s'auto-annulait en 0,3 s).
- **Tests** (`5fef75a`) : 30 échecs obsolètes réglés (testeur d'agents démonté : 27 tests ignorés tant qu'il l'est ; test_auth). Reste 1 échec : règle Emma → WBS (décision : mode dégradé + alerte, à implémenter).
- **Dépendances** (`c001663`) : transformers 4.57.3, sentence-transformers 5.2.0, tokenizers, huggingface-hub, torch épinglés ; transformers 5.x cassait l'encodeur Nomic (RAG apex/lwc hors service de 18h51 à 20h55, exécution 182 marquée dégradée).
- **Constats ouverts** : Telegram non configuré côté backend (les alertes admin ne sortent pas du journal) ; tokens lus en cache non persistés ; point de reprise auto de `retry` (repartait après Marcus) ; doublons d'exigences à la relance d'un projet ; Marcus a créé `Detail_Calcul_Score__c` au lieu de réutiliser `Detail_Score__c`.

## 2026-11-05 — Déploiement vague 2 (A RAG/données, B exploitation, C produit Pro) en production

Tags : `avant-deploiement-vague2-20261105` (388299a) → `apres-deploiement-vague2-20261105` (ea12de1). Sauvegardes : `/root/backups/deploiement-20261105/` (base pg_dump, copie Chroma v2 4,1 Go, app-studio, watchdog, drop-in retiré).

- **Code** : fusion A×B×C (PR #16, #17, #18) + migration de fusion `024_fusion_vague2` ; migrations appliquées 022 → 023a, 023c → 024.
- **Hook post-commit** (`c556f63`) : ne publie la doc que depuis le dossier de production ; les worktrees d'agents ne publient plus de branches non relues. Vérifié : refus affiché au commit suivant dans `wt-fusion`.
- **Cache Anthropic** (`ea12de1`) : éligibilité lue dans `llm_routing.yaml` (`prompt_caching`), étendue à tous les agents des paliers Pro/Team/Enterprise (avant : en dur, Marcus seul). Test rouge au parent, vert à HEAD. Suite : 1319 passés, mêmes 31 échecs préexistants.
- **Environnement Python** : nouveau venv aligné paquet par paquet sur le venv testé (FastAPI 0.162, Starlette 1.10) ; ancien conservé en `backend/venv.avant-20261105`.
- **RAG** : 161 856 fragments de `chromadb_v2` classés `visibility=public` (aucun fragment de projet client) — prérequis SEC-04.
- **Exploitation** : watchdog réinstallé (OPS-08) ; drop-in `profil-test.conf` du worker retiré (inerte depuis le 10/08, la `.env` imposait déjà `cloud`) ; front Studio reconstruit (vite 6, tests 68/68) et publié dans `/var/www/app-studio`.
- **Vérifications** : `/health` 200 (base, Redis, Chroma), worker up avec battement, `smoke_test.sh` 6/6, doc régénérée (smoke HTTP 302 OK).
- **Constats ouverts** : pins de modèles en retard (Opus 5 / Sonnet 5 épinglés, 5.5 disponibles — bascule manuelle, décision Sam) ; écritures Salesforce fermées et chemin de preuve d'org non câblé (BUILD impossible, décision Sam) ; la doc compte encore 91 866 fragments (lit l'ancien Chroma, pas `chromadb_v2`).

## 2026-07-15 — BUILD v2 phase 1 : review / génération / deploy débloqués (exec 165, projet 107)

Contexte : exec 165 (projet 107 « CRM Digital·Humans ») plantait en phase 1 BUILD, laissant le projet coincé en `BUILD_IN_PROGRESS` (bouton grisé).

- **FIX-REVIEW-MAXTOKENS** (commit `e3ac72e`) : review Elena `max_tokens` 4000→16000 + guard troncature. La review d'un plan de 234 opérations (~102K car.) était tronquée (`stop_reason=max_tokens`) → `_parse_review_json` retombait sur un FAIL générique (issues/feedback vides) → 3 retries identiques → phase 1 failed. Le guard marque désormais une review tronquée comme problème d'infra, pas comme faux FAIL QA. `salesforce_qa_tester.py` (backup `.pre-fix-review-maxtokens`).
- **FEEDBACK-LOOP retry non-aveugle** (commits `f11e911` executor + `3150d65` admin) : le `feedback_for_developer` d'Elena est propagé `generate_phase_batches` → `_generate_single_batch` → `generate_build_v2(previous_feedback=…)` et injecté dans le prompt Raj. Avant, sur FAIL le retry régénérait à l'identique (feedback ignoré). Backups `.pre-feedback-loop`.
- **FIX-BUILDV2-MAXTOKENS** (commit `3150d65`) : Raj `generate_build_v2` `max_tokens` 8000→16000 (troncatures STREAM-001 sur les gros plans phase 1), aligné sur les générateurs frères (`generate_build`, spec déjà à 16000).
- **Validation** : rerun exec 165 → review Elena **verdict PASS** (85 s, 0 troncature) ; génération Raj **0 STREAM-001**. Le pipeline va proprement jusqu'à la review.
- **CONFIG projet 107 — câblage org Salesforce** : 107 avait été créé sans org (106, premier essai, abandonné). Renseigné `sf_username=<org-salesforce>`, `sf_instance_url=…orgfarm-2b37d18797-dev-ed…`, `sf_org_id=00Dfj00000VIwy9EAD`. Vérifié : `create_sf_admin_service(107)` OK, `jordan.sf_admin_service`/`sfdx_service` OK, org `connectedStatus: Connected ». Débloque « SF Admin service not initialized ». ⚠️ `git_service` reste None (`git_repo_url`/`GIT_TOKEN` à câbler pour phases 2-6).
- **Non bloquant identifié** : LLM logger casse sur `task_id > varchar(50)` (log-only, pollue les logs à chaque batch) — backlog.

## 2026-07-12 — RAG V2 / anti-obsolescence (session Gates 0, 0bis, 1-pilote)

- **Gate 0** : golden set 50 queries + baseline retrieval v1 (hit@5 92% global, APEX 83%, ARCH 75%) → kill switch : ré-ingestion complète abandonnée, pipeline v2 recentré sur contenu neuf (~9 270 pages Summer 26 / API 67)
- **Gate 0bis (mergé badf5b8)** : platform_state.yaml + injection PLATFORM STATE dans llm_service (sync+async, pattern FEAT-LANG-001) — scopes full/review/short par agent_type ; test réel Sonnet 5 : `with sharing` généré. ⚠️ restart backend requis pour activation.
- **Gate 1 pilote** : PARSE = docling (53 tables reconstruites, 0 header intercalé vs pypdf 31 ; 2,3 s/page CPU) ; Zparse clos ; qualité Haiku validée pour METADATA/SCORE ; 3 fixes identifiés (métadonnées multi-signaux, cache ≥2 048 tokens, seuil drop <3) ; plan coût full run <10 € (contexte déterministe 77% du volume, appel combiné, Batch API)
- **Régularisations** : commit rétroactif mod41 (Sonnet 5, 972c09d) ; golden set versionné docs/ (5bd942f) ; journal RAG V2 (docs/RAG_V2_JOURNAL.md)
- **Infra** : bundle CA DigiCert pour CDN Salesforce (sf_watcher/) ; venv pipeline docling (/opt/.../pipeline_venv, ⚠️ torch CUDA 5,5 Go à remplacer par CPU-only dans l image container) ; découverte : digital-humans.fr sert dh-preview (bascule GOOD-mod33), fallback SPA intercepte les URLs de fichiers inconnues (backlog nginx)


## [2026-05-01] Session consolidation — Sprint 1+2 marketing + tier-routing complete + merges main

Tag : `v2026.05-may-1-consolidation` (post-merge main)

### Marketing site Sprints pre-launch (Mods 28-30)
- **Mod 28 — Sprint 1** (commit `cf86231`) : footer mailto live, CTAs pricing fonctionnels (Free → /signup, Pro/Team grisés "Bientôt"), 3 nouvelles routes SPA `/cgv` `/legal` `/privacy` avec contenu juridique boilerplate FR+EN (~3000 lignes, 10 sections CGV). Module legal.jsx (UUID `a1b2c3d4-...`, +12KB compressé) injecté dans le bundle preview.
- **Mod 29 — Sprint 2** (commit `3366d29`) : 700+ lignes CSS responsive mobile `<= 720px`, color contrast WCAG AA (`--bone-4: #76716A` → `#9A938A`), tap targets 44×44px, focus visible brass 2px, ARIA `role="tab"` aux seq-dot, SEO meta + OG + Twitter Card. **Lighthouse mobile : a11y 86→100, SEO 91→100, TBT −66%** (16690→5620ms).
- **Mod 30 — favicon SVG inline** (commit `18698e5`) : fix console error 404 `/favicon.ico`, "DH" italic Georgia brass sur ink rounded 4px en data URI, +341 bytes. **Best Practices 100/100**.

### Tier-based LLM routing (3 étapes)
- **Étape 1** (commit `19c53f9`) : Pro 49€ downgrade orchestrators (Sophie/Olivia/Emma en Sonnet, Marcus reste Opus pour quality SDS).
- **Étape 2** (commit `c1e1a17`) : auto-resolution tier via `_resolve_tier_for_execution(execution_id)` avec `lru_cache(512)`, helper `invalidate_tier_cache()` exposé. Branché dans webhook Stripe (`stripe_service._handle_subscription_change` + `_handle_subscription_deleted`). **Tests E2E 6/6 + 4/4**.
- **Étape 3** (commit `73fe8c5`) : Anthropic prompt caching auto-activé pour agents architectes (`marcus`/`architect`/`solution_architect`) sur tier paying. Format system block list avec `cache_control:ephemeral`, fallback string si <4096 chars. `LLMRequest.cache_system: bool`, `LLMResponse.cache_read_input_tokens` + `cache_creation_input_tokens`. **Tests E2E 5/5**. Économie ~$1+/SDS.
- Tag `v2026.05-tier-routing-complete` posé après tests.

### SignupPage refondue (parcours libre du bug du 1er mai)
- Premier essai (commit `8665b58`, **REVERTED**) : SignupPage créée sur feature/tier-based-routing en clonant le pattern LoginPage actuel de cette branche, qui était la version legacy purple/cyan. Le déploiement a écrasé le studio refondu en prod (rsync --delete sur /var/www/app-studio).
- Restauration immédiate depuis backup `/var/www/app-studio.pre-signup-page` (Apr 28 build = studio refondu intact).
- **Recréation propre sur feat/platform-studio** (commit `9dab8cb`) : 355 lignes, layout 2-col cover/form respect du pattern A5.1 Foundation, Cormorant italic H1 "Open your studio", JetBrains Mono eyebrows, palette ink/bone/brass strict, validation client visuelle, i18n FR/EN via LangProvider, workflow register+auto-login. Tests E2E backend OK (user 9 créé, JWT obtenu, cleanup OK).
- LoginPage modifiée : mailto "Request access" remplacé par `Link to="/signup"` ("Open your studio →"), mailto enterprise conservé en plus discret.
- Revert (commit `c363584`) : annulation du commit 8665b58 sur tier-based-routing.

### Bench LLM locaux 30 avril (R&D self-hosted)
- Commit `8f8370e` : 30 fichiers, 18,435 lignes, 3 MB dans `docs/benchmarks/local-llm-bench-2026-04-30/`. Test de modèles open-weights sur VPS Hostinger KVM 8 (8 vCPU AMD EPYC, 32 GB RAM, sans GPU).
- **Conclusion** : sur CPU 8 cœurs, **seuls les modèles MoE sont viables** pour des prompts longs. `gemma4:26b` (3.8B actifs) OK 23min Marcus / 7min Diego. `qwen3.5:27b`, `qwen3.6:27b`, `magistral:24b`, `devstral:24b`, `ministral-3:14b` tous KO timeout 1h (prefill trop long).
- À refaire sur Mac M-series (Metal + mémoire unifiée 5-10× plus rapide) ou VPS GPU (Hetzner GEX44 RTX 4000 SFF 20GB ~180-220€/mo).

### Tech debt — F823 + F402 lint fixes
- Commit `1281e9a` : audit ruff complet sur `app/` + `agents/`. **0 F821 confirmé** (les 22 du 18 avril ont été fixées entre-temps). 2 vrais bugs latents fixés :
  - **F823** dans `execution_routes.py:289` : faux positif sur closure async, fix défensif (pré-init `use_notifications=False` + `# noqa: F823` documenté).
  - **F402** dans `sf_admin_service.py:591` : variable de loop `field` shadowait `dataclasses.field`. Renommage `field` → `field_name` (3 occurrences).
- Reste cosmétique : F541 (56), F841 (21), F401 (4), zéro risque runtime.

### Merges main (consolidation totale)
- **Merge `feat/platform-studio` → `main`** (commit `8bc569c`, tag `v2026.05-platform-studio-merged`) : 99 fichiers, +9272 / −5521 lignes, **0 conflit auto-merge**. La refonte Studio Sprint A5.1 → A5.4 + suite est désormais dans main. Pricing.tsx A5.4 retenu (405 lignes, 4 tiers + FAQ + ZDR), strictement plus riche que la Mod 23 sur main (250 lignes).
- **Rebase `feature/tier-based-routing` sur le nouveau main** : 10 commits → 8 commits propres (drop des 2 commits SignupPage legacy + revert qui s'annulaient mutuellement) via `GIT_SEQUENCE_EDITOR` automatisé. 0 conflit lors du replay.
- **Fix `frontend_pages.yaml`** (commit `48ae96a`) : ajout SignupPage + AppShell post-merge platform-studio (le hook post-commit qui rebuild la doc admin plantait sur `BuildError: Composants présents dans App.tsx mais absents`). Description Pricing mise à jour (legacy "Starter/Pro/Enterprise" → "Free/Pro/Team/Enterprise + FAQ + ZDR").
- **Merge `feature/tier-based-routing` → `main`** (commit `2f72f5c`, tag `v2026.05-may-1-consolidation`) : 45 fichiers, +54072 / −183 lignes (gros volumes = audits Lighthouse JSON + bench LLM outputs + contenu juridique CGV).

### Effet structurel
Le code source du studio refondu est maintenant **DANS main**. Toute future branche feature partira d'un main brand-coherent. Le bug du 1er mai (commit basé sur du code legacy) ne peut plus se reproduire.


## [2026-04-29] Session — Stripe Phase 3 S3.3 + fin Sprint A5 marketing

### Stripe billing backend (Phase 3 S3.3)
- Commit `b8e4f82` : `stripe_service.py` avec checkout sessions, customer portal, webhook handlers (subscription.created/updated/deleted, invoice.payment_succeeded/failed). Routes `/billing/checkout`, `/billing/portal`, `/billing/webhook`. Hook signup pour créer customer Stripe automatiquement.
- Commit `c801873` : timeline doc refonte mise à jour.
- Commit `3ae9425` : fin de session avec Stripe webhook E2E validé.

### Marketing site finalisation pricing
- Commit `d679652` : **Mod 23 — Section prix UI** (3 colonnes Free/Pro/Team + Enterprise band). Section narrative `№ 04 · The pact / Le pacte` ajoutée dans le bundle preview entre OurWork et CTA. CTA renuméroté №04 → №05.
- Commit `12ec705` : timeline doc.

### Pro tier ajustements
- Commit `4bc1875` : bump quota Pro 2k→15k crédits, Opus allowed_tiers étendu à 'pro,team'.
- Commit `0e88784` : doc Pro tier nuance — Marcus en Opus + 2 SDS/mois inclus.


## [2026-04-28] Session — Refactor freemium 4-tier + concierge Sophie public

### Freemium realignment
- Commit `e538605` : refactor 3-tier (free/premium/enterprise) → **4-tier (free/pro/team/enterprise)**. Modifs sur subscription model, llm_routing.yaml, allowed_tiers, quota_credits, etc.
- Commit `32223f6` : merge feature/freemium-realignment dans main.

### Concierge Sophie public
- Commit `6bbc643` : widget chat public Sophie sur le marketing site. Nouveau service `sophie_concierge_service.py` (avec `func.coalesce(...)` pour limite quotidienne). Endpoint `/api/public/concierge/talk` accessible sans auth. Intégré dans le bundle preview.

### Marketing site
- Commit `a41c240` : nouvelles sections (marketing-site + pricing-billing) ajoutées à la doc refonte.
- Commit `d1fb657` : timeline 28-29 avril — Mods 17-22 + pricing finalisé + Stripe.


## [2026-04-27] Session — Refonte Studio Sprint A5 + features connexes

### Sprint A5 Platform Studio (refonte complète frontend)
- Commit `eab203f` : **A5.1 Foundation** — design tokens (`tokens.css` ink/bone/brass + 5 acte accents), AppShell + StudioHeader + StudioFooter + StudioPlaceholderCover, LoginPage refondue (Cormorant italic, AUTONOMOUS STUDIO MMXXV), Dashboard refondu ("Welcome back, Admin." + № 01 STUDIO + № 02 REPERTOIRE + cards productions GD/L/SC).
- Commit `928aed5` : **A5.2 Casting** — ProjectWizard 5-act, NewProject welcome page, BR validation Studio, StudioInput/Select/Tabs/Stepper/Textarea/RadioGroup/Timeline, WizardActHeader.
- Commit `1abb6d8` + `03d554c` : **A5.3 Theatre** — ExecutionMonitoringPage refondue (AgentStage, AgentLivePreview, CurtainOverlay, EnsembleDisplay, ExecutionMetricsStudio, ChatSidebarStudio).
- Commit `4979cd2` : **A5.4 Pages connexes** — Projects, ProjectDetail, AgentTester, Pricing refondus + composants projects/ (ChangeRequestCard, ChangeRequestModal, DeliverableCard, ProjectActivityFeed, ProjectHealthCard) + cleanup legacy (Navbar.tsx, App.jsx, main.jsx, pmService.js supprimés au profit de AppShell, App.tsx, main.tsx, pmService.ts).
- Commit `25598be` : **perf** — route-level React.lazy, bundle initial **1.46 MB → 269 KB (-82%)**.
- Commits `c7d0777`, `8832ce5`, `f10c91a` : avatars regen (1024 sources), fix monitoring revisionCount, wizard Healthcare + Agentforce options.
- Commits `a35f7b6`, `3ff7e6a`, `56a7924`, `db171e9`, `b0ee6dc` : deliverable download redirect SDS HTML, admin link /admin/, JWT cookie auth_request nginx, deploy script, agent photos chat.

### BUILD pipeline fixes
- Commit `de52d0b` : fix state-machine + build unblock BUILD pipeline post-SDS.
- Commit `018f34e` : fix initialize PhasedBuildExecutor before execute_build.

### SDS templating
- Commit `0d05d25` : fix sds-templates replace LogiFleet hardcodes with dynamic context.

### Doc admin
- Commit `30f6ea2` : deploy doc admin to `/var/www/app-docs/` accessible via app.digital-humans.fr/admin/docs/.
- Commits `f42bfef`, `4ecc177`, `10fe2cb`, `0fc1708` : briefs A5 (Round 3 + Foundation + cleanup).

---


## [Unreleased] — Session 3 refonte · Agent A (Backend Bloquants)

Runtime bugs that prevented BUILD from running, plus P0/P7/P11 stabilization.

| ID | Description | Files |
|----|-------------|-------|
| A-1 | Elena `generate_test`: fix `response` used before assignment, replace broken `getattr(self, ...)` cost lookup, add defensive `criteria_text` fallback (non-list input), switch to `agent_type="qa_tester"` routing, default verdict → FAIL on parse anomaly | `agents/roles/salesforce_qa_tester.py` |
| A-2 | `QATesterAgent.run()` now dispatches `"test"` mode (was silently returning None) | `agents/roles/salesforce_qa_tester.py` |
| A-3 | Aisha: new module-level `generate_build()` so `phased_build_executor` can dispatch data-migration BUILD work, plus `run()` handles `"build"` | `agents/roles/salesforce_data_migration.py` |
| A-4 | `phased_build_executor._elena_review` no longer fail-opens on crash: Elena exception → verdict=FAIL with structured issue (was silently PASS) | `app/services/phased_build_executor.py` |
| A-5 | F821 fixes Diego / Zara / Raj: `self._total_cost`/`getattr(self, ...)` in module functions replaced with local `cost_usd`; Zara `model_used = response.get(...)` before call reordered | `salesforce_developer_apex.py`, `salesforce_developer_lwc.py`, `salesforce_admin.py` |
| A-6 | F821 services: `import time` added in `sfdx_service.py`; `ChangeRequest` / `SDSVersion` imported; stale `sf_cfg` reference replaced with global `salesforce_config`. Pre-existing f-string nested-quote SyntaxError fixed (file no longer compiled on 3.11) | `sfdx_service.py`, `pm_orchestrator_service_v2.py` |
| A-7 | P0 execution_routes: `start_execution` + `resume_execution` keep `async` for Redis enqueue but offload sync ORM work via `asyncio.to_thread(...)`; SSE and worker health remain async (allowlisted) | `app/api/routes/orchestrator/execution_routes.py` |
| A-8 | P0 batch: converted 36 event-loop-blocking `async def` routes to `def` across 7 files; `projects.test-sf` and `projects.test-git` keep `async` for `httpx` but DB ops are now `asyncio.to_thread`'d | `change_requests.py`, `projects.py`, `business_requirements.py`, `sds_versions.py`, `wizard.py`, `environments.py`, `analytics.py` |
| A-9 | P7 `BudgetService.record_cost()` now commits by default (opt-out via `commit=False`). Previously the auto-created session in `generate_llm_response` never committed, so `executions.total_cost` stayed at 0 | `app/services/budget_service.py` |
| A-10 | P11 RAG health: new `rag_health_check()` probes ChromaDB at startup and logs `[RAG HEALTH] OK — N chunks` or ERROR on empty/failure; silent RAG query failures promoted from `warning` to `error` | `app/services/rag_service.py`, `app/main.py` |
| A-11 | Hygiene: removed 12 redundant imports / shadowed names in `pm_orchestrator_service_v2.py` (F401/F811) | `app/services/pm_orchestrator_service_v2.py` |

**Breaking for regressions**: Elena QA review now defaults to FAIL (not PASS) when Elena crashes or returns an unparseable verdict. Expected and desired — callers that relied on the silent fail-open must surface FAIL to HITL.

**F821 baseline**: 22 → 0 across `agents/` and `app/services/`.

## [Unreleased] — Session 3 refonte · Agent C (LLM Modernization multi-profile)

### Context
Consolidation de l'architecture LLM autour de 2 tiers logiques (orchestrator /
worker) et 3 deployment profiles (cloud / on-premise / freemium). Source de
vérité unique : `config/llm_routing.yaml`.

### TASKs deployed
| TASK | Description | Findings resolved |
|------|-------------|-------------------|
| C-1  | `llm_routing.yaml` refondu en format multi-profile (3 × 2 tiers)  | N21, N22, N42, N43 |
| C-1b | `LLMRouterService` profile-aware + `is_build_enabled` / `get_active_profile` | N23, N28, N31 |
| C-2  | Fallback chain scoped au profile actif — pas de fallback cloud depuis on-premise/freemium | N33 |
| C-3  | Continuation CRIT-02 (auto-continue sur `stop_reason=max_tokens`) portée dans le Router V3 | — |
| C-5  | `MODEL_PRICING` chargé depuis YAML (double-index par alias + model_id). Prix Opus réels : $15 in / $75 out | — |
| C-0  | Classe `LLMService` V1 (752 LOC) supprimée → `llm_service.py` réécrit en thin wrapper (212 LOC). Callers directs (`sophie_chat_service`, `change_request_service`, `hitl_routes`, `agent_tester`) migrés vers `generate_llm_response` | N45, N86, N41 |
| C-4  | `BuildEnabledMiddleware` bloque les endpoints BUILD en freemium (HTTP 403 `build_disabled`) + `GET /api/config/capabilities` expose profile actif | N35, N41 |

### Files touched
- `backend/config/llm_routing.yaml` (rewritten)
- `backend/app/services/llm_router_service.py` (rewritten — profile-aware + continuation)
- `backend/app/services/llm_service.py` (752 → 212 LOC thin wrapper)
- `backend/app/services/budget_service.py` (pricing from YAML)
- `backend/app/services/sophie_chat_service.py` (migrated away from LLMService())
- `backend/app/services/change_request_service.py` (migrated)
- `backend/app/api/routes/hitl_routes.py` (migrated)
- `backend/app/api/routes/agent_tester.py` (/llm/status uses router)
- `backend/app/api/routes/config.py` (new — /api/config/capabilities)
- `backend/app/middleware/build_enabled.py` (new — BuildEnabledMiddleware)
- `backend/app/middleware/__init__.py`
- `backend/app/main.py` (wire middleware + config route)
- `backend/tests/test_full_flow.py` (test_05 uses router)

### Behavior changes
- `DH_DEPLOYMENT_PROFILE=cloud|on-premise|freemium` switches routing entirely.
- In `freemium`, `POST /api/projects/{id}/start-build` returns HTTP 403 with code `build_disabled`.
- In `on-premise`, LLM errors are not masked by a cloud fallback (confidentiality).
- Continuations are logged via `continuations` field on `LLMResponse`.

## [Unreleased] — Session 3 refonte · Agent B (Contracts)

### Context
Six overlapping Python dicts (`AGENT_CONFIG`, `AGENT_COLLECTIONS`,
`CATEGORY_AGENT_MAP`, `agent_artifact_needs`, `AGENT_CHAT_PROFILES`,
`AGENT_COSTS`) consolidated into a single YAML registry. Each agent declaration
now carries every piece of metadata the rest of the backend needs, accessed via
one Python accessor (`app.services.agents_registry`).

### TASKs deployed
| TASK | Description | Finding |
|------|-------------|---------|
| B-1 | `backend/config/agents_registry.yaml` — new, 11 agents with canonical ids + aliases | — |
| B-2 | `app.services.agents_registry` accessor (YAML loader, Pydantic validation, cache) | — |
| B-3 | 6 legacy dicts removed; callers migrated to `agents_registry.get_agent()` / `resolve_agent_id()` | — |
| B-4 | HITL contracts in `app/schemas/hitl_*.py` aligned with the registry | — |
| B-5 | Regression test suite `tests/session3_regression/agent_b/` — guards against drift back into code | — |

### Files touched
- `backend/config/agents_registry.yaml` (new)
- `backend/app/services/agents_registry.py` (new)
- `backend/app/services/pm_orchestrator_service_v2.py` (AGENT_CONFIG removed)
- `backend/app/services/rag_service.py` (AGENT_COLLECTIONS removed)
- `backend/app/services/change_request_service.py` (CATEGORY_AGENT_MAP + AGENT_COSTS removed)
- `backend/app/services/artifact_service.py` (agent_artifact_needs removed)
- `backend/app/api/routes/hitl_routes.py` (AGENT_CHAT_PROFILES removed)

### Behavior changes
- Agent aliases (`pm`, `architect`, `apex_developer`, …) continue to resolve to canonical ids.
- Adding a 12th agent now requires one YAML block + one script + one prompt pack — no service edits.

## [Unreleased] — Session 3 refonte · Agent D (Hygiene & Cleanup)

### Context
Maintenance debt consolidation around the refonte: hardcoded paths made
env-driven, logs unified, secrets rotation playbook shipped, dead fallback
prompts removed, F401 lint baseline at zero, backup files purged from git,
onboarding docs + ADRs for sessions A/B/C choices.

### TASKs deployed
| TASK | Description | Finding |
|------|-------------|---------|
| D-1a | `app/config.py` rewritten with env-driven paths (`DH_PROJECT_ROOT`, `DH_OUTPUT_DIR`, `DH_CHROMA_PATH`, `DH_LLM_CONFIG_PATH`, `DH_LOG_FORMAT`, …). Defaults derive from `__file__`. | P2 |
| D-2  | `logging_config.py` refactored with JSON/plain formatter toggle; new `ExecutionContextMiddleware` injects `execution_id` / `agent_id` / `request_id` into every log line via `contextvars`. Preserves A-10 `rag_health_check` at startup. | P5, N72 |
| D-3a | `docs/operations/secrets-rotation.md` — inventory + procedure for 6 critical secrets (Anthropic, OpenAI, Postgres, JWT, GitHub PAT, Salesforce JWT). | P8 |
| D-3b | `scripts/rotate_anthropic_key.sh` — interactive rotation with live smoke call, auto-rollback on failure, systemd restart + health check. | P8 |
| D-4  | **SDS V3 Mistral PASS 1 pipeline removed in full** — option 1 / max cleanup per Sam decision. Tag `legacy/sds_v3_synthesis_before_removal` applied first; then deleted: `sds_synthesis_service.py` (528 LOC), `sds_docx_generator_v3.py`, `uc_analyzer_service.py`, `sds_v3_routes.py` (8 endpoints). Frontend: `SDSv3Generator.tsx`, `generateSDSv3` / `downloadSDSv3` / `getSDSv3Preview` API helpers, conditional render in `ExecutionMonitoringPage.tsx`. The `UCRequirementSheet` ORM model + table are intentionally left in place — drop in a follow-up migration when orphan data is no longer needed. | Décision Sam |
| D-5a | 78 backup files removed (`frontend-backup-working-20251125_120110/`, `.backup-pre-avatars`). Tag `legacy/backup-files-20260418` applied. | Méta-3 |
| D-5b | `.gitignore` now excludes `archives/CONTEXT_*.md`; 14 tracked CONTEXT files untracked. | Méta-5 |
| D-5c | N19a dead `# FALLBACK: original f-string prompt` blocks removed from Lucas trainer (232 LOC). | N19a |
| D-5d | `docs/architecture.md`, `docs/agents.md`, `docs/deployment.md`, ADR-001, ADR-002 — new onboarding docs. | Méta-2 |
| D-5f | `ruff.toml` at repo root + 162 auto-fixed F401 across 69 files. `ruff check --select F401 …` = all passed. | Méta-4 |

### Files touched
- `backend/app/config.py` (paths refactor)
- `backend/app/logging_config.py` (refactor)
- `backend/app/middleware/execution_context.py` (new)
- `backend/app/middleware/__init__.py` (export)
- `backend/app/main.py` (wire middleware)
- `backend/agents/roles/salesforce_trainer.py` (dead code removed)
- `backend/app/services/agent_executor.py` (F401 noqa for RAG probe)
- `ruff.toml` (new)
- `.gitignore` (archives)
- `docs/architecture.md`, `docs/agents.md`, `docs/deployment.md` (new)
- `docs/ADR-001-llm-strategy.md`, `docs/ADR-002-agents-registry.md` (new)
- `docs/operations/secrets-rotation.md` (new)
- `scripts/rotate_anthropic_key.sh` (new)
- 69 files across `backend/` (F401 trim)

### Behavior changes
- `DH_LOG_FORMAT=plain` switches away from JSON logs for local dev.
- Execution context (`execution_id`, `request_id`, `agent_id`) now appears in every log line when present.
- No more `/root/workspace/...` literals in `backend/app` — the backend boots on any host without patching.

### Tags applied
- `legacy/backup-files-20260418` — snapshot before `git rm` of the 78 backup files.
- `legacy/sds_v3_synthesis_before_removal` — snapshot before D-4 SDS V3 deletion (8 endpoints + 3 services + frontend component).

---

## [2026-02-11] Session E2E #142 — First Complete Run

### Context
E2E #142 is the first execution to complete all 5 SDS phases (P1→P5).
Preceded by E2E #140 (P0+P1 only) and E2E #141 (crashed P5 on BUG-011/012).

### Fixes Deployed Before Run
| ID | Description | Commit | Impact |
|----|-------------|--------|--------|
| BUG-012 | Async LLM path for Phase 5 | e02f102 | Phase 5 no longer crashes |
| BUG-011 | phase3_complete transition in resume | e02f102 | Resume flow works |
| PROMPT-V4 | Enriched Marcus design/WBS prompts | e7f1451 | Better architecture quality |
| ARCH-001 | Revision feedback loop for Marcus | e7f1451 | Marcus gets revision context |
| BUG-006 | flush→commit DB fix | 86aa448 | DB state consistency |
| BUG-008 | Ghost job guard | 86aa448 | Prevents duplicate workers |
| BUG-010 | Auto-resume checkpoints | 86aa448 | Granular resume support |

### Fixes Applied During Run
| ID | Description | Commit | Status |
|----|-------------|--------|--------|
| ARCH-002 | Pass uc_digest + previous_design to Marcus revision | 84b33e0 | ✅ Deployed |
| ARCH-002b | Truncation limit 12K→40K for previous_design | 84b33e0 | ✅ Deployed |
| BUG-013 | HITL instead of crash when coverage < 70% | 84b33e0 | ✅ Deployed + validated |

### Fixes Identified, Committed Post-Run (not yet active in E2E #142)
| ID | Description | Commit | Status |
|----|-------------|--------|--------|
| BUG-015 | uc_digest extraction: `.get("digest")` → `.get("content")` directly | fe0cb64 | Committed, needs deploy |
| BUG-016 | Section writer max_tokens 16K→16384 | f225baf | Committed, needs deploy |
| BUG-007 | Accumulate LLM cost on execution | 861d24d | Committed, needs deploy |
| BUG-014 | Granular progress updates Phase 5 | 61fb0f2 | Committed, needs deploy |

### Bugs Discovered (Backlog)
| ID | Description | Severity | Status |
|----|-------------|----------|--------|
| BUG-014b | Resume phase3 replays Phase 2 (checkpoint_map not checked) | MEDIUM | Backlog |
| BUG-016b | Gap analysis mode uses 16K max_tokens (not in 32K list) | MEDIUM | Backlog |
| UX-003 | Coverage gaps show only severity, no detail text | MINOR | Backlog |
| UX-004 | Active Agent uses .find() — only shows 1 agent in parallel | MINOR | Backlog |
| COST-001 | Cost counter always $0.00 (tokens_used=0 everywhere) | MINOR | Backlog |
| COST-002 | Budget $50 hardcoded | MINOR | Backlog |
| PROMPT-001 | Emma recommends Einstein Bots (hallucination) | MINOR | Backlog |
| ROUTER-001 | Phase 4 experts mix models (Haiku/Sonnet4/Sonnet4.5) | MINOR | Backlog |

### Results
- **Status**: COMPLETED (sds_complete, 98%)
- **SDS**: 2,884 paragraphs, 0 tables, 0 placeholders
- **Coverage score**: 61.2% (approved via HITL)
- **API cost**: ~$13.59 (Feb 11 total)
- **Duration**: ~2h40 (10:18→12:57 UTC)

---

## [2026-02-10] E2E #141 — Phase 4 Pass, Phase 5 Crash

### Fixes Applied
| ID | Description | Commit |
|----|-------------|--------|
| BUG-009 | TypeError in coverage gap join | bc38da1 |
| BUG-005 | _map_to_legacy_status returns enum | 860993e |

### Results
- Phase 4 experts all completed successfully
- Phase 5 crashed: BUG-011 (phase3_complete missing) + BUG-012 (sync LLM in async)
- Coverage: 62% (same ceiling as E2E #140)
- State documented in docs/e2e-tests/E2E_141_STATE.json

---

## [2026-02-10] E2E #140 — First Post-Refactoring Test

### Context
First execution after Horizons 2+3 merge (10 parallel streams).

### Results
- Phase 0+1 completed successfully
- State documented in docs/e2e-tests/E2E_140_STATE.json

---

## [2026-02-09 → 2026-02-10] Sprint H — Horizons 2+3 Merge

### Major Changes
Merged 10 parallel development streams into main:

| Stream | Description | Commit |
|--------|-------------|--------|
| Sprint 0 | P0 async fix + P1 dead code + P2 path centralization | 0559a76 |
| Sprint 1 | P3 subprocess→import (11/11 agents) | 943a8c2 |
| Sprint 2 | P4 fat controller split + P7 atomic transactions | f0eeafd |
| Sprint 3 | P5 logging + P6 LLM router bridge + P8 secrets | c80e942 |
| I1.1+I1.3 | ARQ workers for async execution | 708d32e |
| I1.2 | State machine (24 states, 45 tests) | 6324165 |
| P1.1+P1.2 | BudgetService + CircuitBreaker | 4c28752 |
| I1.4+I2 | Frontend async state + BUILD ARQ | 7840844 |
| P1.3+P1.4 | Static analysis PMD+ESLint | c099ff5 |
| P2-Full | Configurable validation gates | ccfe3d9 |
| P3 | RAG dynamic isolation | 85aad21 |
| UX1 | Timeline stepper + deliverable viewer | e8372c6 |

---

## [2026-02-08] Sprint I — E2E Preparation

### Changes
- H1+H2+H15+H21: Orchestrator data quality + progress + zombie cleanup
- H13: UCs moved to Annexe A with sub-batching
- H12: Coverage score display + auto-revision loop
- H14+H17: Service cleanup + greenfield template
- H15-FE: Phase 5 progress + HITL polish

---

## [2026-02-07] Pre-E2E Wiring

### Changes
- State Machine integration (25 transitions)
- Budget tracking (11 agents)
- CircuitBreaker activation
- UC_BATCH_SIZE 35→100


## [2026-02-12] E2E #144 Analysis + Plan V2

### Analysis
- E2E #144 revealed 30 bugs: SDS docx empty (wrong key), cost 262% under-reported, safe_content() truncated 93-96%, 13 hardcoded models, WBS parse errors
- Root causes mapped to 9 backend + 6 frontend + 6 mixed issues

### Changes
- fix: SDS key `document` → `raw_markdown` (commit 6cf0798)
- fix: agent_complexity_map + Marcus max_tokens 64K (commit 7b07ca0)
- plan: Consolidated V2 — 3 parallel tracks + 2 sequential sprints + E2E #145

---

## [2026-02-13] Track A+B+C + Sprint 4+5

### Track A — Backend Cleanup (commit baeaed3)
- B2+B3: Fix 4 key mismatches orchestrator→Emma (qa_specs→qa_plan, devops_specs→devops_plan, training_specs→training_plan, data_specs→data_migration_plan) + add gap_analysis
- B4: Increase safe_content() limits (archi 10K→60K, wbs 6K→30K, experts 3K→15K) + Emma max_tokens 16K→32K
- B5: Fix MODEL_PRICING (Opus $15/$75→$5/$25, Haiku $0.25/$1.25→$1/$5) + add claude-opus-4-6
- B6: Remove ALL 13 hardcoded claude-sonnet-4-20250514 from 8 agents → all use YAML agent_type routing
- B8: Anti-markdown-in-JSON rules in Marcus prompts (design, gap, wbs, fix_gaps)

### Track B — Architecture Viewer (commit 767efd1)
- Rewrite ArchitectureReviewPanel: parse Marcus JSON directly (not Markdown headings)
- Generate ERD Mermaid diagrams from data_model.custom_objects + relationships
- Generate flowchart Mermaid from automation_design.flows with expandable accordions
- Connect WBS JSON phases/tasks to GanttChart component
- Security tab: OWD/sharing model summary, MasterDetail vs Lookup counts
- Display gap descriptions (what_is_missing) instead of just [severity]

### Track C — Deliverable Viewer (commit 28121aa)
- New StructuredRenderer: routes JSON to type-specific UI (BRs→table, coverage→grid, gaps→collapsible, QA→table, DevOps→pipeline, Training→table, Data→mapping)
- DeliverableViewer detects JSON vs Markdown vs Mermaid and routes accordingly

### Sprint 4 — Multi-Agent Chat (commit cc74168)
- Backend: extend /executions/{id}/chat with agent_id param, 9 AGENT_CHAT_PROFILES with role-specific system prompts
- Auto-load agent's own deliverables as context
- Per-agent conversation history (agent_id column added to project_conversations)
- New endpoints: GET /agents (available list), GET /chat/history?agent_id=
- Frontend: ChatSidebar with agent picker dropdown, color-coded per agent

### Sprint 5 — Revision Fix (commit 4d89129)
- B9: Revision now uses mode='fix_gaps' instead of mode='design' (incremental, not full regen)
- get_fix_gaps_prompt: format gaps with what_is_missing + fix_instruction
- solution_json limit 15K→50K chars
- Both auto-revision loop AND manual resume paths fixed

### Files Modified (19 total)
- 8 agent files, pm_orchestrator_service_v2.py, budget_service.py, llm_routing.yaml, marcus_architect.yaml
- hitl_routes.py, project_conversation.py (model)
- ArchitectureReviewPanel.tsx (rewrite), StructuredRenderer.tsx (new), DeliverableViewer.tsx, ChatSidebar.tsx (rewrite)


## [2026-02-14] Pre-E2E #145 Bug Fixes

### P3 — Subprocess → Direct Import (commit 7aa5db9)
- Replace `_run_agent` subprocess (`asyncio.create_subprocess_exec`) with direct class import
- Uses `MIGRATED_AGENTS` registry from `agent_executor.py` (all 11 agents)
- `asyncio.to_thread(agent_instance.run, task_data)` for blocking LLM calls
- Eliminates 3-5s overhead per agent call, no more temp file I/O
- Added "pm" alias to MIGRATED_AGENTS for orchestrator compatibility

### COST-001 — Full Cost Tracking (commit 7aa5db9)
- All 10 agents now propagate `cost_usd` from LLM router (Marcus already had it)
- `self._total_cost` accumulated across multiple LLM calls per agent
- Orchestrator `_track_agent_cost` now gets real cost instead of heuristic for all agents

### H4 — Standard Object Names in DOCX (commit 7aa5db9)
- `document_generator.py` now checks `label → api_name → object → name` (was only `object`)
- Marcus outputs `api_name` + `label` per YAML template; generator now matches

### P1-b — Dead Scripts Removed (commit 7aa5db9)
- Deleted 4 unreferenced debug scripts: direct_wbs.py, fix_wbs.py, gen_wbs.py, gen_wbs_direct.py
