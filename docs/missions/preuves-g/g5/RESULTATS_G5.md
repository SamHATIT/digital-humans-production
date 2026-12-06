# G5 — Olivia pour le Free : Bolt ajusté contre Sonnet ajusté (mesure, rien d'appliqué)

Date : 06/12/2026. Worktree `wt-ui-adaptative`, branche `ui/interface-adaptative`. Rien n'est modifié hors de
`docs/missions/preuves-g/g5/`. Aucun routage changé. **La décision revient à Sam.**

## 1. Tableau comparatif (mesuré, `evaluer_g5.py` → `evaluation_g5.md`)

14 appels `olivia/generate_uc` de l'exécution 196, prompts utilisateur identiques au 05/12.

| | Opus 5.5 (réf., 05/12) | Bolt brut (F3) | **Bolt ajusté (G5)** | **Sonnet ajusté (G5)** |
|---|---|---|---|---|
| JSON valides | 14/14 | 13/14 | **14/14** | **13/14** (2349 : accolade en trop en fin de réponse) |
| UC produits | 57 | 47 | **42** | **49** (sur 13 réponses valides ; Opus en a 53 sur ces 13) |
| titres en français | 57/57 | 0/47 | **42/42** | **49/49** |
| critères au format G/W/T, liste ≤ 4 (UC conformes) | 57/57 | 0/47 | **40/42** | **49/49** |
| critères par UC (moy.) | 3,65 | 2,06 | **1,86** | **3,02** |
| acteur « administrateur » (indice, pas preuve) | 8 | 12 | 1 | 0 |
| objets Salesforce, recouvrement avec Opus (Jaccard moyen par BR) | — | 0,25 | **0,30** | **0,49** |
| jetons de sortie (somme) | 55 195 | 16 357 | 15 151 | 49 621 (réflexion comprise) |
| durée par appel, somme / médiane | 1 070 s / 72 s | 489 s / 31 s | 354 s / 24 s | 319 s / 23 s |
| coût API des 14 appels | 1,19 $ | 0 $ | **0 $** | **0,5472 $** |

Contrôle du script : les colonnes Opus et Bolt brut redonnent les chiffres de F3 (57/57 et 0/47 titres
français, 2,06 critères par UC, Jaccard 0,25, 13/14 JSON).

**Lecture humaine (jugement, pas une métrique) — appels 2339, 2345, 2357 de chaque jeu :**

- **Bolt ajusté** : la consigne a porté. Les UC sont en français et décrits du côté d'un acteur métier
  (« Rattachement automatique de la requête au contact et au compte client », acteur « Agent du support » ;
  « L'agent humain valide la réponse proposée par l'agent IA »). Ce ne sont plus des procédures de paramétrage,
  sauf en 2345/BR-010 (« L'administrateur configure les heures ouvrées », acteur Administrateur : défendable,
  le BR porte sur le calendrier). Mais le rendu est **mince** : un seul UC par BR la plupart du temps, 3-4
  étapes, un critère par UC (1,86 en moyenne), aucun cas alternatif de fond (pas de réponse sur un fil
  existant, pas d'expéditeur inconnu en 2339), des étapes qui paraphrasent le BR. 2357 mélange
  « GIVEN … QUAND … THEN ». Moins d'UC qu'avant (42 contre 47 brut et 57 Opus).
- **Sonnet ajusté** : cas d'usage métier au niveau d'Opus d'après ma lecture. Titres orientés but
  (« Obtenir une première réponse en 4 h, 7j/7 pour un incident bloquant Enterprise »), acteurs différenciés
  (client Free/Pro/Team contre Enterprise, responsable du support), cas limites traités (2339 : réponse sur
  un fil existant, expéditeur inconnu ou ambigu sans doublon), critères chiffrés et vérifiables
  (« un Case Pro créé le vendredi à 17h… décompté à partir du lundi 9h »). En 2357 il regroupe les KPI du
  tableau de bord en un UC là où Bolt en fait trois : choix de découpage, pas un défaut. Un défaut réel :
  1 JSON invalide sur 14 (2349). Je n'ai pas vérifié si la production répare ce JSON.

## 2. Coût par SDS du Free (`cout_par_sds_free.py` → `cout_par_sds_free_sortie.md`)

| | Olivia sur Bolt ajusté | Olivia sur Sonnet ajusté |
|---|---|---|
| **Périmètre Free (Sophie + Olivia), coût API d'un SDS** | **0 $** | **0,55 $** (0,5472 $ mesuré) |
| crédits débités au client pour les 14 appels d'Olivia | ≈ 18 | ≈ 274 |
| comparé au plafond Free de 50 crédits/jour | tient dans une journée | ≈ 5,5 jours de plafond |
| hypothèse « le Free déroule tout le SDS de 196 » | 0 $ | 0,55 $ |

Méthode et hypothèses :

- **Mesuré** : jetons et coût des 14 appels (Sonnet : `usage` de l'API × 2 $ / 10 $ par million, sans cache :
  `cache_*` = 0 sur les 14 ; Bolt : `usage` du serveur, 0 $ API).
- **Lu** : le routage du Free, `llm_routing.yaml`, profil `cloud`, `tier_overrides.free` =
  `orchestrator_default` et `worker_default` sur `gpu_nemotron/nemotron` (Bolt) : tous les agents du Free
  sont sur Bolt, donc 0 $ API hors Olivia si elle passe sur Sonnet. Les tarifs en crédits viennent des
  migrations (014 : 0,2 / 1,0 crédit pour 1 000 jetons, recopié pour Bolt par 027 ; 016/025 : Sonnet 5.5 à
  1,0 / 5,0, `allowed_tiers` = `pro,team`) et du plafond de 50/jour (015). **Je n'ai pas vérifié ces valeurs
  en base.** Les crédits Bolt sont calculés sur le tokenizer de Bolt.
- **Repris sans remesure** : la ventilation par tâche de l'exécution 196 (F3, `etude_sortie.md`), utilisée
  seulement pour la colonne de référence de l'hypothèse « tout le SDS ».
- **Non compté** : le coût d'exploitation du Spark ; les jetons de Sophie sur Bolt (0 $ API de toute façon).
- Estimation F3 d'Olivia sur Sonnet (jetons d'Opus × prix Sonnet) : 0,59 $. Mesuré : 0,5472 $.

Trois constats lus dans le code, qui pèsent sur la décision :

1. `TIER_FEATURES` du Free (`backend/app/models/subscription.py`) a `uc_generation = False`,
   `br_extraction = False`, `sds_document = False` : aujourd'hui le Free ne produit pas de SDS, il donne le chat
   avec Sophie et Olivia. « Coût par SDS du Free » est donc un coût hypothétique (ou celui des UC qu'Olivia
   produirait en conversation).
2. Le tarif de Sonnet n'autorise que `pro,team` (migration 016, recopié par 025) : passer Olivia sur Sonnet au
   Free demande aussi une décision de tarif. Sans cela la réservation de crédits refuse l'appel (d'après le
   commentaire du YAML, pas vérifié par un essai).
3. `routage_par_tache` (YAML) passe avant le palier, pour tous les paliers. Il ne permet donc pas de router
   Olivia sur Sonnet pour le Free seulement : il faudrait une entrée dans `tier_overrides.free` ou un routage
   par tâche qui tienne compte du palier.

## 3. Consigne utilisée (`consigne_ajustee.txt`, à l'identique pour Bolt et Sonnet)

Prompt système envoyé = prompt réel d'Olivia (`salesforce_business_analyst.py`, `SYSTEM_PROMPT`) + deux sauts de
ligne + le texte ci-dessous :

> LANGUE (obligatoire) : rédige tout le texte des cas d'usage — title, actor, trigger, main_flow, alt_flows, acceptance_criteria — en français, la langue des Business Requirements. Seuls les noms d'API Salesforce (objets, champs, types d'automatisation) restent tels quels.
>
> CAS D'USAGE MÉTIER, PAS PROCÉDURE DE PARAMÉTRAGE : chaque cas d'usage décrit un acteur métier (client, agent du support, commercial, responsable…) qui poursuit un but métier, et la réponse du système. N'écris pas de procédure de paramétrage Salesforce (« Configurer le champ… », « Créer le flow… », « L'administrateur ajoute… ») : le paramétrage nécessaire figure uniquement dans sf_objects, sf_fields et sf_automation. L'acteur n'est un administrateur que si le Business Requirement décrit lui-même une tâche d'administration. Le titre énonce le but métier, vu de l'acteur.
>
> CRITÈRES D'ACCEPTATION : une liste JSON de 1 à 4 chaînes, chacune de la forme « GIVEN … WHEN … THEN … », rédigée en français autour des mots-clés GIVEN / WHEN / THEN, vérifiable par un testeur métier.

Paramètres d'appel :
- **Bolt** : `nemotron-bolt`, `enable_thinking=false`, max_tokens 8000, température 0,4 (valeurs du code), 4 appels en parallèle.
- **Sonnet** : `claude-sonnet-5-5`, comme le routeur de production (`_call_anthropic`) : en flux, max_tokens 8000,
  sans `temperature` (`supports_temperature: false`), sans paramètre `thinking` (réflexion adaptative par
  défaut : 10 réponses sur 14 contiennent un bloc `thinking`, facturé dans `output_tokens`). 3 appels en parallèle.

## 4. Dépense Anthropic

**0,5472 $** (0,547158 $) pour 14 appels, aucun refusé par le plafond de 0,80 $ : 25 474 jetons d'entrée et
49 621 de sortie, sans cache (`usage.json`). Prix : 2 $ / 10 $ par million, table « Current Models » du guide
claude-api embarqué (cache du 2026-11-03), identique au chiffre de F3. C'est un calcul `usage` × prix
publics : **je n'ai pas consulté la facture ni la console Anthropic.** Le plafond était appliqué avant chaque
appel (dépensé + réservé + pire cas ≤ 0,80 $).

## 5. Commandes exécutées

```
git archive f3/routeur-par-tache docs/missions/preuves-f3 | tar -x -C /tmp/f3src     # F3 commit b9b639d, sans checkout
# copie des 14 entrées generate_uc + sorties Opus/Bolt brut vers entrees/ et sorties/reference/ (provenance en tête)
cd docs/missions/preuves-g/g5
/root/workspace/digital-humans-production/backend/venv/bin/python3 essai_g5.py bolt   | tee console_bolt.txt
/root/workspace/digital-humans-production/backend/venv/bin/python3 essai_g5.py sonnet | tee console_sonnet.txt
python3 -I evaluer_g5.py > evaluation_g5.md
/root/workspace/digital-humans-production/backend/venv/bin/python3 -I cout_par_sds_free.py > cout_par_sds_free_sortie.md
```

Adaptations d'`evaluer.py` (F3) dans `evaluer_g5.py`, dites en tête du fichier : quatre jeux au lieu de deux ;
« titres en français » ajouté (F3 ne le calcule dans aucun script versionné : règle sur les mots outils,
contrôlée sur 57/57 et 0/47) ; « critères par UC » (un objet {GIVEN, WHEN, THEN} compte pour 1, ce qui redonne
le 2,06 de F3) ; « acteur administrateur » ; coût par appel. Le reste est repris à l'identique.

## 6. Ce qui n'est pas confirmé

- Un seul passage par modèle (température 0,4 sur Bolt, adaptatif sur Sonnet) : la variance d'un rejeu à
  l'autre n'est pas mesurée. 14 appels d'un seul projet (support client).
- Le jugement « métier ou procédure » repose sur ma lecture de 3 réponses par jeu et sur un indice faible
  (acteur administrateur : Opus en a 8, donc ce n'est pas un défaut en soi).
- Que la production répare ou non le JSON invalide de Sonnet (2349).
- Les tarifs en crédits et l'interdiction de Sonnet au Free : lus dans les migrations et le YAML, pas en base.
- Le YAML lu par `cout_par_sds_free.py` est celui du worktree, qu'une autre tâche (G2) modifie en ce moment
  (non commité). La section `tier_overrides.free` lue est la même que celle que j'ai lue au départ.
- Sophie sur Bolt (`extract_br`) n'a pas été rejouée : son rendu au Free n'est pas mesuré ici.

## 7. Fichiers

- `consigne_ajustee.txt` — la consigne ajoutée.
- `essai_g5.py` — rejeu Bolt et Sonnet (plafond, usage). `console_bolt.txt`, `console_sonnet.txt` — sorties console.
- `entrees/interactions_196_olivia.json` — 14 prompts et réponses Opus (copie F3, provenance incluse).
- `sorties/reference/` — Opus et Bolt brut (copie F3, `PROVENANCE.txt`).
- `sorties/bolt_ajuste/`, `sorties/sonnet_ajuste/` — réponses et métadonnées par appel.
- `usage.json` — `usage` et coût de chaque appel Sonnet, dépense totale.
- `evaluer_g5.py` → `evaluation_g5.md` (tableau par appel, totaux, tous les titres).
- `cout_par_sds_free.py` → `cout_par_sds_free_sortie.md`.
