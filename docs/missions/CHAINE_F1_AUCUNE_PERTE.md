# Mission F1 — La chaîne ne perd plus rien : troncatures, bonne version, entrées complètes, exports

Rédigée le 05/12/2026 après l'essai de bout en bout sur Anthropic (exécution 196, projet 135, `dh_ui_db`). Accord de Sam
le 05/12. Constats de référence : `/root/workspace/essai-anthropic-20261205/CONSTATS_ESSAI_20261205.md` (n° 10, 11, 16,
17, 19, 20, 21, 22, 3) et les sauvegardes du même dossier (conception avant et après révision, WBS, réponses brutes, SDS
HTML et .docx). Branche `ui/interface-adaptative`, répertoire `/root/workspace/wt-ui-adaptative`, partie de `d97ba1d`.

## 0. Cadre
- Le cadre des lots UI s'applique (`UI_ADAPTATIVE_LOT_B2.md` §0) : interdits `/root/workspace/digital-humans-production`,
  `digital_humans_db`, unités `digital-humans-*`, `git push`, écriture Salesforce ; environnement de test `env.sh`
  (profil `test_gpu_complet` = Bolt) ; skill `dh-discipline-de-preuve` ; référence de tests re-mesurée sur une extraction
  propre de `d97ba1d` ; tests rouges d'abord ; commits atomiques en français avec la preuve ; entrée dans `CHANGELOG.md`.
- Anthropic : 3 $ au plus pour tout le lot, réservés au passage réel final (§3). Le reste sur Bolt / Inkling ou en
  simulé. Les données de l'exécution 196 servent d'entrées réelles rejouables (lecture seule de `dh_ui_db`, ou copie).
- Règle 5 : cartographie des appelants avant de concevoir ; règle 6 : jamais de repli silencieux.

## 1. Les défauts, mesurés le 05/12
1. **Troncature acceptée** : `STREAM-001` n'est qu'un avertissement de journal. WBS coupé à 64 000 (23 tâches sur 3 phases,
   agent Agentforce absent), Lucas et Jordan à 16 000 (sections formation et déploiement à « 0 »), un appel de rédaction
   à 32 000. Le pipeline a continué.
2. **Entrées coupées en silence** : les experts (Elena l'écrit dans son livrable : « entrée tronquée : UC, gaps, fin du
   modèle de données, security_model ») et `emma/fix_instructions` (affirme « sans définition » des flows définis)
   reçoivent une conception tronquée sans le savoir.
3. **Mauvaise version transmise** : après la révision (livrable `architect_solution_design_revised`, id 1222), le SDS
   reprend la conception d'avant (id 1217 : « 9 objets », « 23 relations », « 33 manques » du premier tour). Le WBS
   n'apparaît pas dans le SDS.
4. **Comptage** : `llm_interactions` 2370 (WBS) porte `tokens_output = 269 181` pour une réponse coupée à 64 000 ; un
   appel « research » sans `execution_id` (17:47 UTC) n'apparaît pas dans le journal de l'exécution — non tracé, non
   facturé, Opus refusé faute d'exécution.
5. **Exports** : le .docx contient le code source HTML (l'exporteur lit `raw_markdown`, qui contient du HTML) ; la
   visionneuse SDS du studio (`frontend/src/services/api.ts`, `openAuthenticated`, iframe `sandbox=""` posé par SEC-10)
   n'exécute aucun script : bouton Imprimer · PDF inopérant, diagrammes Mermaid absents, accordéons fermés.
6. **Connexion** : un 401 sur `/api/auth/login` recharge `/login` sans message (`apiCall` traite tout 401 comme une
   session expirée).

## 2. Objectifs
**F1.1 — Aucune troncature acceptée.** Une réponse arrêtée par la limite de sortie (`stop_reason` ou équivalent) n'est
jamais passée à l'étape suivante. Pour chaque tâche, l'une de trois issues, choisie et testée : (a) découpage prévu à
l'avance (le WBS par phase ou par section de la conception, les experts par section), (b) continuation explicite avec
assemblage contrôlé, (c) arrêt de l'exécution avec un message clair au client et une alerte admin. Jamais (d) « on
continue ». Mesure les tailles de sortie réelles par tâche dans `llm_interactions` avant de fixer les limites.

**F1.2 — Entrées complètes ou déclarées.** Un agent ne reçoit jamais une entrée coupée sans le savoir : soit l'entrée
tient, soit elle est réduite par une règle écrite (sections utiles à sa tâche, résumé structuré de ce qui est omis) et
le prompt dit ce qui manque et comment le demander. Rapport : taille réelle des entrées par agent sur l'exécution 196.

**F1.3 — La version en vigueur, partout.** Une seule fonction donne « la conception en vigueur » (la révisée si elle
existe) ; tous les consommateurs (WBS, experts, Emma, SDS, BUILD) passent par elle — cartographie des lectures directes
de `agent_deliverables` par type. Le SDS inclut le WBS. Test : sur les données de l'exécution 196, le SDS reconstruit
contient les 11 objets et 26 relations de la conception révisée et la règle `Case_Closed_Requires_Resolution`.

**F1.4 — Mémoire de projet (première brique).** Un registre par projet des faits établis, lu par tous les agents et par
le chat : décisions et fusions de Marcus (ex. AD-06 : `Offer_SLA_Setting__mdt` remplace `Offer_Priority__mdt` et
`Parametre_SLA__mdt`), réponses du client aux questions de clarification, corrections validées, version en vigueur de
chaque livrable, état de l'exécution. Cloisonné par projet ; écrit seulement par des événements tracés ; jamais de
donnée d'un client dans le registre d'un autre. Test : la révision de Marcus ne peut plus réintroduire un élément qu'il
a lui-même déclaré fusionné sans le dire.

**F1.5 — Chat ancré.** Tous les agents du chat d'exécution reçoivent l'état réel de l'exécution et le contexte projet
borné (pas seulement Sophie et Marcus) ; consigne : dire « je ne sais pas » ou « je n'ai pas cette information » plutôt
que déduire. Test : la question « pas de souci majeur ? » posée à Emma pendant l'architecture ne produit plus d'état
inventé.

**F1.6 — Comptage et traçabilité.** `tokens_output` exact (comprendre l'écart de l'appel 2370 avant de corriger) ; tout
appel lié à une exécution porte son `execution_id`, y compris la rédaction du SDS. Un appel sans exécution qui
concerne une exécution est une erreur, pas un cas toléré.

**F1.7 — Exports.** (a) .docx construit à partir du contenu structuré (ou du HTML converti proprement), jamais du code
source : test qui échoue s'il trouve `<!DOCTYPE` ou `<style` dans le texte du .docx ; (b) export PDF côté serveur
(Chrome sans interface, feuille d'impression du SDS — référence : le PDF de 79 pages produit le 05/12 depuis
`SDS_Exec196.html`) ; (c) visionneuse : `sandbox="allow-scripts allow-modals"` **sans** `allow-same-origin` (l'origine
reste opaque, ce que SEC-10 exige) — test : le document affiché n'accède ni au `localStorage` ni aux cookies du studio,
le bouton imprime, les diagrammes s'affichent.

**F1.8 — Connexion.** Un 401 sur `/api/auth/login` affiche « identifiants incorrects » ; seul un 401 sur une route
authentifiée renvoie vers `/login`.

## 3. Preuves exigées
Tests rouges puis verts pour chaque objectif ; rejeu des étapes WBS, experts et SDS sur les entrées réelles de
l'exécution 196 (Bolt pour le volume, puis un passage réel limité sur Sonnet dans le budget) montrant : WBS complet
(chaque flow, classe Apex, modèle de prompt, LWC et métadonnée Agentforce de la conception révisée a sa tâche — contrôle
par script), experts sans section à « 0 » faute de place, SDS sur la conception révisée, .docx et PDF lisibles
(captures), visionneuse fonctionnelle (Playwright). Suite complète verte comparée à la référence.

## 4. Hors périmètre
Calcul de couverture (mission F2), routeur par tâche (F3), nouvelle interface, savoir-faire validé, déploiement en
production.

## 5. Rapport
`docs/missions/RAPPORT_CHAINE_F1.md` : fait (preuve exécutée), non confirmé, ouvert, non fait et pourquoi, décisions
prises seul, erreurs commises, coût Anthropic.
