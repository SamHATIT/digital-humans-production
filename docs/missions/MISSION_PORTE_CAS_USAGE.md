# Mission — Point d'arrêt « Revue des cas d'usage » après Olivia, avec coût estimé et élagage (20/12/2026)

Session Claude Code autonome, sans humain pour répondre. Worktree `/root/workspace/wt-porte-uc`, branche `feature/porte-cas-usage-20261220`, partie du studio `ui/interface-adaptative` à `dcd5eb6`. Skill **dh-discipline-de-preuve** obligatoire. Une exécution SDS (202, projet 142) tourne dans le studio pendant ta mission : tu n'y touches pas.

## 0. Décisions de Sam (20/12, 15 h 53 – 16 h 04)
Constat : le bouton « Valider les cas d'usage » (`frontend/src/studio/Ecrans.tsx`) n'envoie qu'un message au chat d'Olivia ; aucune porte n'existe après les UC (`validation_gate_service.DEFAULT_VALIDATION_GATES` : `after_br_extraction`, `after_architecture` seules actives) ; Emma démarre aussitôt. Olivia, dans le chat, propose de reprendre ses UC, mais rien ne modifie la liste enregistrée (`retour_client.py`, bloc « hors d'atteinte » : aucun chemin de reprise d'Olivia). Or le nombre d'UC pilote le coût (exécution 201 : 65 UC, 202 : 82 UC pour 30 BR).
Sam valide la proposition suivante, « parfaite » : « on dit au client qu'il a la main à chaque étape principale ; compte tenu de l'impact du nombre d'UC sur le prix, il est normal de le formaliser. »

1. **Porte après Olivia** : l'exécution s'arrête sur « Revue des cas d'usage » (comme la revue des BR). Emma, Marcus et la suite ne partent qu'après validation. **La seconde demande d'accord Opus (second temps) est intégrée à cette porte** : un seul arrêt, montant calculé sur la liste finale. Si le palier/le client n'a pas d'Opus en jeu, la porte existe quand même (coût en crédits Sonnet).
2. **Coût estimé en tête de l'écran** : « N cas d'usage → environ X crédits pour la suite (Emma, Marcus, Elena, juge) », recalculé à chaque cas retiré ou fusionné. Formule fondée sur les mesures : constantes par UC du consentement en deux temps (Emma, Marcus, réserve du juge — `consentement_opus_service`) + coût d'Elena et des autres experts par UC mesuré sur le grand livre des exécutions 200, 201 et 202 (`credit_transactions`, `dh_ui_db` lecture seule) + WBS. Dis la formule, ses sources et son erreur sur 200/201/202. Pas de chiffre inventé.
3. **Gestes** :
   - **Boutons en bout de ligne** : *Retirer* (sans IA, immédiat, gratuit), *Fusionner avec…* (sélection de 2 cas ou plus → Olivia rédige le cas fusionné, montré avant application ; accepter/refuser), *Commenter* (remarque structurée relue si Olivia reprend).
   - **Chat** pour les demandes larges (« regroupe tous les cas de facturation ») : Olivia répond par une **proposition structurée** (liste des retraits/fusions, gain en crédits) que le client accepte ou refuse d'un clic ; seule l'acceptation modifie la liste. Réutilise le mécanisme existant des propositions (`propositions_cr.py`, marqueurs `]]>dh:`), adapté aux UC.
4. **Garde-fous** : identifiants stables (un cas retiré est marqué, pas renuméroté ; un cas fusionné garde la trace de ses sources) ; un BR qui n'aurait plus aucun UC est signalé avant la validation ; tout est tracé et rattaché à l'exécution (journal des gestes). Emma, Marcus, Elena et le SDS ne lisent que les UC **retenus**.
5. **Carte de bascule Sonnet** (constat du 20/12, exécution 202) : le choix « un supplément, ou la suite sur Sonnet » a fait passer Olivia, Emma, Marcus (et le second temps n'a pas été proposé) sur Sonnet sans que le client le sache. La carte doit **nommer les agents** qui basculent (« Olivia, puis Emma, Marcus et le juge passeront sur Sonnet »), comme la carte du second temps. Vérifie ce qui arrive au juge dans ce cas et dis-le.
6. Le bouton « Valider les cas d'usage » devient le vrai bouton de la porte. L'Atelier « cas » passe en mode décision pendant la porte (comme la conception, mission Fontanel §4) ; hors porte, remarques.
7. C'est la première brique du « parcours par étape » (fiche `claude/FICHE_PARCOURS_PAR_ETAPE_2026-12-14.md` dans le projet, non accessible ici : retiens qu'un client pourra s'arrêter à cette porte avec BR + UC comme livrable — ne le construis pas, mais ne ferme pas la porte à cette suite).

## 1. Travail
- **Lis d'abord** : la porte BR (`after_br_extraction`, statut `WAITING_BR_VALIDATION`, routes et écran de revue des BR), la porte d'architecture (`after_architecture`, `resume_architecture_task`, `revue_atelier`, migration 037), le consentement en deux temps (`consentement_opus_service`, `pause_opus`, `studio_consentement`, carte `CarteConsentement`, `opus_consent_complements`), la reprise (`SDS_RESUME_POINTS`, `point_de_reprise_execution`, `CHECKPOINT_TO_RESUME_POINT`), les UC (`deliverable_items` `use_case`, livrable `ba_use_cases`), les lecteurs des UC (Emma digest/couverture, Marcus, Elena par lots, WBS, SDS). Dis ce qui sert tel quel.
- Conçois au plus simple : nouveau statut (migration si l'enum PostgreSQL l'exige), porte `after_use_cases` **active par défaut**, route de décision, reprise à Emma (`phase2_5`) après validation. Une exécution en cours ou ancienne sans porte continue comme avant.
- Fusion par Olivia : appel LLM via le routeur (`routage_par_tache`, tâche dédiée, modèle de la phase d'Olivia selon le consentement), facturé au grand livre ; dans la mission, **faux routeur** uniquement.
- Reprise après panne pendant la porte : l'état de la liste (retraits, fusions) survit à un redémarrage du worker.
- Textes FR/EN exacts de l'écran, des boutons, de la proposition d'Olivia, de la carte de bascule.

## 2. Tests
Rouges puis verts, avec contrôles négatifs, notamment :
- l'exécution s'arrête après Olivia ; aucun appel d'Emma ni de Marcus avant la décision (faux routeur qui compte) ;
- retirer un cas → le coût estimé baisse du bon montant ; Emma/Marcus/Elena/SDS ne voient plus le cas ; l'identifiant des autres ne change pas ;
- fusionner → cas fusionné accepté, sources tracées ; refus → rien ne change ;
- proposition du chat acceptée → la liste change ; refusée → rien ; un message de chat ordinaire ne modifie jamais la liste ;
- BR sans UC → avertissement bloquant ou confirmation explicite (décide et dis) ;
- second temps : montant calculé sur la liste finale ; refus → Sonnet, annoncé en nommant les agents ;
- carte de bascule du premier temps : agents nommés ;
- reprise après redémarrage pendant la porte ; exécution ancienne sans porte inchangée.
- Frontend : tests node, `tsc -b`, `vite build`, harnais Chromium pour l'écran de revue (voir `frontend/tests/harness/README.md` ; `--config vite.config.ts`, serveur `python3 -m http.server 8199 --bind 127.0.0.1`, Playwright de `/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs`, Chromium `/root/.cache/ms-playwright/chromium-1243/chrome-linux64/chrome`), `npm ci --ignore-scripts` dans **ce** worktree.

## 3. Preuves et rapport
- Suite complète backend avant (référence : 2 échecs connus `test_vauclerc_b_extraits_experts` ×2 avec `node_modules` — remesure) et après. `TEST_DATABASE_URL=$(cat /root/workspace/dh-ui-env/test_db_url) DH_ENV_FILE=.env.test`, venv `/root/workspace/digital-humans-production/backend/venv/bin/python3`. Jamais deux suites en même temps.
- Migration éventuelle : sur `dh_ui_correctifs` seulement, après sauvegarde ; dis-le en tête du rapport.
- Rapport `docs/missions/RAPPORT_PORTE_CAS_USAGE.md` : fait (preuve), infirmé, ouvert, non fait et pourquoi ; **textes FR exacts** vus par le client ; formule du coût avec ses mesures ; procédure de déploiement au studio ; ce qu'il faudra regarder au prochain test de bout en bout.
- Commits en français (défaut, cause, correctif, preuve) ; entrée au CHANGELOG.

## 4. Interdits
- Ne pousse rien, ne fusionne rien.
- Ne touche ni à `/root/workspace/wt-ui-adaptative` (le studio, exécution 202 en cours), ni aux autres worktrees, ni à `/root/workspace/digital-humans-production` (venv en lecture), ni à `/root/workspace/dh-ui-env/`, ni au coffre, ni au site public.
- Bases : seule `dh_ui_correctifs` est écrite ; `dh_ui_db` en lecture seule ; aucune autre base. Ne déchiffre aucun identifiant.
- **Aucun appel Anthropic, Stripe ni Salesforce**, aucune exécution SDS ou BUILD, aucune unité redémarrée, aucun appel au Spark.
- Si tu es bloqué, écris-le dans le rapport et arrête-toi proprement.
