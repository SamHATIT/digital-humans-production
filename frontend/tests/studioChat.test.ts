/**
 * Mission UI-S (05/12/2026) — logique du studio en conversation.
 * `node --test --experimental-strip-types tests/studioChat.test.ts`
 *
 * Données : formes mesurées sur l'exécution 196 (dh_ui_db, lecture seule) :
 * state_history réel, modes de `llm_interactions`, catégories des 28 BR.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';

import { ACTES, construireActes, acteDeEtat, type Transition } from '../src/studio/logique/actes.ts';
import { choisirMode } from '../src/studio/logique/mode.ts';
import { lignesParActe, libelleMode, libelleLivrable, modeleEnTete, type EvenementActivite } from '../src/studio/logique/activite.ts';
import { analyserMention, suggestionsMention, destinataire } from '../src/studio/logique/mentions.ts';
import { carteConsentement } from '../src/studio/logique/consentement.ts';
import { preremplirCadrage, contradictionsCadrage } from '../src/studio/logique/cadrage.ts';
import { ecranExigences, ecranCouverture, ecranDecisions, ecranEcartsEmma } from '../src/studio/logique/ecrans.ts';
import { construireFil } from '../src/studio/logique/fil.ts';

// state_history de l'exécution 196, tel qu'en base.
const H196: Transition[] = [
  ['2026-12-05T16:04:01', 'draft', 'queued'], ['2026-12-05T16:04:02', 'queued', 'sds_phase1_running'],
  ['2026-12-05T16:05:33', 'sds_phase1_running', 'sds_phase1_complete'],
  ['2026-12-05T16:05:33.9', 'sds_phase1_complete', 'waiting_br_validation'],
  ['2026-12-05T16:07:15', 'waiting_br_validation', 'queued'], ['2026-12-05T16:07:15.9', 'queued', 'sds_phase2_running'],
  ['2026-12-05T16:25:09', 'sds_phase2_running', 'sds_phase2_complete'],
  ['2026-12-05T16:25:09.6', 'sds_phase2_complete', 'sds_phase2_5_running'],
  ['2026-12-05T16:28:24', 'sds_phase2_5_running', 'sds_phase2_5_complete'],
  ['2026-12-05T16:28:24.1', 'sds_phase2_5_complete', 'sds_phase3_running'],
  ['2026-12-05T16:46:21', 'sds_phase3_running', 'waiting_architecture_validation'],
  ['2026-12-05T17:02:25', 'waiting_architecture_validation', 'sds_phase3_running'],
  ['2026-12-05T17:28:38', 'sds_phase3_running', 'sds_phase3_complete'],
  ['2026-12-05T17:28:38.2', 'sds_phase3_complete', 'sds_phase4_running'],
  ['2026-12-05T17:44:17', 'sds_phase4_running', 'sds_phase4_complete'],
  ['2026-12-05T17:44:17.5', 'sds_phase4_complete', 'sds_phase5_running'],
  ['2026-12-05T17:48:46', 'sds_phase5_running', 'sds_complete'],
].map(([at, de, vers]) => ({ at, de, vers }));

// ------------------------------------------------------------------ actes

test('acteDeEtat : sds_phase2_5 est l’analyse d’Emma, pas les cas d’usage', () => {
  assert.equal(acteDeEtat('sds_phase2_running'), 'cas');
  assert.equal(acteDeEtat('sds_phase2_5_running'), 'analyse');
  assert.equal(acteDeEtat('waiting_br_validation'), 'brief');
  assert.equal(acteDeEtat('waiting_architecture_validation'), 'architecture');
  assert.equal(acteDeEtat('sds_complete'), 'sds');
  assert.equal(acteDeEtat('queued'), null);
  assert.equal(acteDeEtat('etat_inconnu'), null);
});

test('construireActes : exécution terminée, six actes faits avec leurs heures réelles', () => {
  const a = construireActes({ status: 'completed', execution_state: 'sds_complete' }, H196);
  assert.deepEqual(a.map((x) => x.cle), ['brief', 'cas', 'analyse', 'architecture', 'experts', 'sds']);
  assert.ok(a.every((x) => x.etat === 'fait'));
  const archi = a.find((x) => x.cle === 'architecture')!;
  assert.equal(archi.debut, '2026-12-05T16:28:24.1');
  assert.equal(archi.fin, '2026-12-05T17:28:38');
  // La porte de validation compte dans l’acte (16:46 → 17:02 attendu côté client).
  assert.equal(archi.portes, 1);
  const cas = a.find((x) => x.cle === 'cas')!;
  assert.equal(cas.dureeS, 17 * 60 + 53.1); // 16:07:15,9 → 16:25:09
});

test('construireActes : en cours sur l’architecture, la suite est à venir', () => {
  const h = H196.slice(0, 10);
  const a = construireActes({ status: 'running', execution_state: 'sds_phase3_running' }, h);
  assert.deepEqual(a.map((x) => x.etat), ['fait', 'fait', 'fait', 'en_cours', 'a_venir', 'a_venir']);
  assert.equal(a[3].fin, null);
});

test('construireActes : porte d’architecture et échec', () => {
  const p = construireActes({ status: 'waiting_architecture_validation', execution_state: 'waiting_architecture_validation' }, H196.slice(0, 11));
  assert.equal(p[3].etat, 'porte');
  const f = construireActes({ status: 'failed', execution_state: 'failed' },
    [...H196.slice(0, 6), { at: '2026-12-05T16:10:00', de: 'sds_phase2_running', vers: 'failed' }]);
  assert.deepEqual(f.map((x) => x.etat), ['fait', 'echec', 'a_venir', 'a_venir', 'a_venir', 'a_venir']);
});

// ------------------------------------------------------------------ mode

test('choisirMode : la salle aux deux portes, l’atelier à la demande, le fil par défaut', () => {
  assert.deepEqual(choisirMode({ status: 'running' }), { mode: 'fil' });
  assert.deepEqual(choisirMode({ status: 'running', atelier: 'cas' }), { mode: 'atelier', document: 'cas' });
  assert.deepEqual(choisirMode({ status: 'waiting_br_validation' }), { mode: 'salle', document: 'exigences' });
  assert.deepEqual(choisirMode({ status: 'waiting_architecture_validation', atelier: 'cas' }),
    { mode: 'salle', document: 'architecture' });
  // Le client peut quitter la salle pour revenir au fil (la porte reste signalée dans la colonne).
  assert.deepEqual(choisirMode({ status: 'waiting_architecture_validation', salleQuittee: true }), { mode: 'fil' });
  // Contrôle négatif : les autres portes ne sont pas des salles (panneau de porte générique dans le fil).
  assert.deepEqual(choisirMode({ status: 'waiting_expert_validation' }), { mode: 'fil' });
});

// ------------------------------------------------------------------ activité

const EV: EvenementActivite[] = [
  { type: 'etat', at: '2026-12-05T16:28:24.1', de: 'sds_phase2_5_complete', vers: 'sds_phase3_running' },
  { type: 'appel', agent: 'architect', agent_brut: 'marcus', mode: 'design', objet: 'DESIGN FOCUS: CORE ARCHITECTURE ONLY',
    modele: 'claude-opus-5-5', famille: { fr: 'Opus', en: 'Opus' }, jetons_entree: 30098, jetons_sortie: 84229, duree_s: 438.2,
    debut: '2026-12-05T16:28:24', fin: '2026-12-05T16:35:42', succes: true, erreur: null },
  { type: 'appel', agent: 'pm', agent_brut: 'sophie', mode: 'chat_openui', objet: null, modele: 'claude-sonnet-5-5',
    jetons_entree: 1, jetons_sortie: 1, duree_s: 9, debut: '2026-12-05T16:30:00', fin: '2026-12-05T16:30:09', succes: true, erreur: null },
  { type: 'appel', agent: null, agent_brut: 'robot', mode: 'mystere', objet: null, modele: 'x',
    jetons_entree: 1, jetons_sortie: 1, duree_s: 1, debut: '2026-12-05T16:31:00', fin: '2026-12-05T16:31:01', succes: false, erreur: 'boom' },
  { type: 'livrable', agent: 'architect', livrable: 'architect_solution_design', at: '2026-12-05T16:44:56', id: 1217 },
];

test('lignesParActe : appels et livrables rangés dans l’acte de leur heure ; les tours de chat ne sont pas de l’activité', () => {
  const groupes = lignesParActe(EV, H196, []);
  const archi = groupes.filter((g) => g.acte === 'architecture');
  assert.equal(archi.length, 2); // Marcus + l’agent inconnu
  const marcus = archi.find((g) => g.agent === 'architect')!;
  assert.equal(marcus.lignes.length, 2);
  assert.match(marcus.lignes[0].texte, /Conçoit l’architecture/);
  // G6 : la famille servie par le routeur, jamais le numéro de version (charte).
  assert.match(marcus.lignes[0].detail!, /Opus/);
  assert.doesNotMatch(marcus.lignes[0].detail!, /5\.5/);
  assert.match(marcus.lignes[0].detail!, /7 min 18 s/);
  assert.equal(marcus.lignes[1].signe, 'fait');
  assert.match(marcus.lignes[1].texte, /architect_solution_design|conception/i);
  // Les tours de chat de Sophie sont des messages du fil, pas des lignes d’activité.
  assert.ok(!groupes.some((g) => g.agent === 'pm'));
  // Agent inconnu : valeur brute, échec signalé, rien de deviné.
  const inconnu = archi.find((g) => g.agent === null)!;
  assert.equal(inconnu.agentBrut, 'robot');
  assert.equal(inconnu.lignes[0].signe, 'echec');
  assert.match(inconnu.lignes[0].texte, /mystere/);
});

test('lignesParActe : la progression en cours devient la dernière ligne, en cours', () => {
  const groupes = lignesParActe(EV.slice(0, 2), H196.slice(0, 10),
    [{ agent: 'architect', message: 'Patching automation_design', progression: 40, depuis: '2026-12-05T16:36:00' }]);
  const m = groupes.find((g) => g.agent === 'architect')!;
  assert.equal(m.lignes.at(-1)!.signe, 'en_cours');
  assert.equal(m.lignes.at(-1)!.texte, 'Patching automation_design');
});

test('libelleMode : modes connus traduits, inconnu rendu tel quel', () => {
  assert.equal(libelleMode('generate_uc', 'fr'), 'Rédige des cas d’usage');
  assert.equal(libelleMode('generate_uc', 'en'), 'Writes use cases');
  assert.equal(libelleMode('nouveau_mode', 'fr'), 'nouveau_mode');
  assert.equal(libelleMode(null, 'fr'), 'Appel au modèle');
});

// ------------------------------------------------------------------ mentions

test('analyserMention : @prénom n’importe où, insensible à la casse et aux accents', () => {
  assert.deepEqual(analyserMention('@Marcus tu confirmes ?'), { agent: 'architect', texte: 'tu confirmes ?', inconnue: null });
  assert.deepEqual(analyserMention('Question pour @elena : les tests ?'), { agent: 'qa', texte: 'Question pour : les tests ?', inconnue: null });
  assert.deepEqual(analyserMention('@Éléna ok'), { agent: 'qa', texte: 'ok', inconnue: null });
  assert.deepEqual(analyserMention('sans mention'), { agent: null, texte: 'sans mention', inconnue: null });
  // Inconnu : signalé, jamais redirigé en silence.
  assert.deepEqual(analyserMention('@Bob salut'), { agent: null, texte: '@Bob salut', inconnue: 'Bob' });
  // Une adresse email n’est pas une mention.
  assert.deepEqual(analyserMention('écrire à support@digital-humans.fr'), { agent: null, texte: 'écrire à support@digital-humans.fr', inconnue: null });
});

test('suggestionsMention et destinataire', () => {
  assert.deepEqual(suggestionsMention('ma').map((a) => a.id), ['architect']);
  assert.equal(suggestionsMention('').length, 11);
  assert.equal(destinataire('@Lucas bonjour', 'architect'), 'trainer');
  assert.equal(destinataire('bonjour', 'architect'), 'architect');
  assert.equal(destinataire('bonjour', null), 'pm');
});

// ------------------------------------------------------------------ consentement

test('carteConsentement : seulement sur alerte, avec les chiffres servis', () => {
  const conso = { consentement: { decision: 'accepte', modele: 'claude-opus-5-5' }, plafond: 6720, consommes: 5884,
    reste: 836, credits_par_appel: 960, alerte: true, bascule_sonnet: false, supplement_propose: 1920,
    texte_version: 'uis-s7-v1-20261205' };
  const c = carteConsentement(conso)!;
  assert.equal(c.consommes, 5884);
  assert.equal(c.plafond, 6720);
  assert.equal(c.supplement, 1920);
  assert.equal(c.pourcentage, 88);
  assert.equal(c.indisponible, null);
  assert.match(carteConsentement({ ...conso, complements_indisponibles: 'table absente : migration 030s' })!.indisponible!, /030s/);
  assert.equal(carteConsentement({ ...conso, alerte: false }), null);
  assert.equal(carteConsentement(null), null);
});

test('carteConsentement : pendant la pause (lot E), l\'appel en attente et son estimation', () => {
  const conso = { consentement: { decision: 'accepte', modele: 'claude-opus-5-5' }, plafond: 7000, consommes: 6900,
    reste: 100, credits_par_appel: 1000, alerte: true, bascule_sonnet: false, supplement_propose: 2200,
    texte_version: 'uis-s7-v1-20261205',
    pause: { etat: 'relance', depuis: '2026-12-08T09:00:00+00:00', echeance: '2026-12-08T09:30:00+00:00',
      relance_le: '2026-12-08T09:15:00+00:00', agent: 'architect', estimation_appel: 2300, plafond: 7000,
      consommes: 6900, manque: 2200 } };
  const c = carteConsentement(conso)!;
  assert.equal(c.enPause, true);
  assert.equal(c.relancee, true);
  assert.equal(c.parAppel, 2300);          // l'appel réellement en attente, pas la moyenne
  assert.equal(c.supplement, 2200);
  assert.equal(c.echeance, '2026-12-08T09:30:00+00:00');
  // Contrôle : sans pause, la carte d'approche reste celle d'avant.
  const sans = carteConsentement({ ...conso, pause: null })!;
  assert.equal(sans.enPause, false);
  assert.equal(sans.parAppel, 1000);
});
// Consentement en deux temps (15/12/2026) : après Olivia, la carte présente le second temps servi
// par le serveur (UC, parts d'Emma et de Marcus, réserve du juge, montant) ; rien n'est recalculé.
test('carteConsentement : le second temps proposé dans le fil', () => {
  const proposition = { modele: 'claude-opus-5-5', modele_repli: 'claude-sonnet-5-5', uc: 76,
    agents: ['emma', 'marcus'], parts_agents: { emma: 2617, marcus: 4905 }, credits_agents: 7522,
    credits_reserve_juge: 1322, credits: 8844, credits_repli: 3770, texte_version: 'gl22-v4-t2-20261215' };
  const conso = { consentement: { decision: 'accepte', modele: 'claude-opus-5-5' }, plafond: 1403, consommes: 1200,
    reste: 203, credits_par_appel: 200, alerte: true, bascule_sonnet: false, supplement_propose: 8844,
    texte_version: 'gl22-v4-t2-20261215', second_temps: { statut: 'propose', proposition },
    pause: { etat: 'en_attente', depuis: 't0', echeance: '2026-12-15T10:15:00Z', relance_le: null, agent: 'research_analyst',
      estimation_appel: 384, plafond: 1403, consommes: 1200, manque: 8844, objet: 'second_temps' } };
  const c = carteConsentement(conso)!;
  assert.deepEqual(c.secondTemps, { uc: 76, agents: ['emma', 'marcus'], parts: { emma: 2617, marcus: 4905 },
    creditsAgents: 7522, reserveJuge: 1322, credits: 8844, creditsRepli: 3770 });
  assert.equal(c.supplement, 8844);
  assert.equal(c.texteVersion, 'gl22-v4-t2-20261215');
  assert.equal(c.enPause, true);
  // Contrôle négatif : une carte de plafond ordinaire n'a pas de second temps.
  assert.equal(carteConsentement({ ...conso, second_temps: { statut: 'accepte', proposition: null } })!.secondTemps, null);
  assert.equal(carteConsentement({ ...conso, second_temps: null })!.secondTemps, null);
});

test('carte du second temps : le texte nomme les UC, les agents et la réserve du juge', async () => {
  const { texteSecondTemps } = await import('../src/studio/logique/consentement.ts');
  const st = { uc: 76, agents: ['emma', 'marcus'], parts: { emma: 2617, marcus: 4905 }, creditsAgents: 7522,
    reserveJuge: 1322, credits: 8844, creditsRepli: 3770 };
  const fr = texteSecondTemps(st, 'fr');
  assert.match(fr, /Olivia a rédigé 76 cas d’usage/);
  assert.match(fr, /Emma et Marcus sur Opus : 7\s522 crédits au plus \(Emma 2\s617, Marcus 4\s905\)/);
  assert.match(fr, /1\s322 crédits réservés à la relecture du SDS par le juge de qualité/);
  assert.match(fr, /Total : 8\s844 crédits/);
  assert.match(fr, /Avec Sonnet : 3\s770 crédits au plus/);
  const pro = texteSecondTemps({ ...st, agents: ['marcus'], parts: { marcus: 4905 }, creditsAgents: 4905 }, 'fr');
  assert.match(pro, /Marcus sur Opus : 4\s905/);
  assert.doesNotMatch(pro, /Emma|\(Marcus/);
  assert.match(texteSecondTemps(st, 'en'), /Olivia wrote 76 use cases/);
});


// ------------------------------------------------------------------ cadrage

const BRIEF_135 = `Digital·Humans vend une plateforme SaaS.
## Contexte
- Secteur : Agentforce
- Produit Salesforce : Service Cloud
- Édition Salesforce : Unlimited
## Données et existant
- Les comptes clients et contacts existent déjà dans l'org ; le champ indiquant l'offre souscrite doit être réutilisé.
## Contraintes
- Livraison sur sandbox uniquement.`;

test('preremplirCadrage : chaque valeur pré-remplie cite son extrait ; l’inconnu reste vide', () => {
  const c = preremplirCadrage(BRIEF_135);
  assert.equal(c.produit.valeur, 'Service Cloud');
  assert.match(c.produit.extrait!, /Produit Salesforce : Service Cloud/);
  assert.equal(c.depart.valeur, 'existante');
  assert.match(c.depart.extrait!, /existent déjà dans l'org/);
  assert.equal(c.edition.valeur, 'Unlimited');
  assert.equal(c.org.valeur, null); // aucune org nommée dans le brief
  assert.equal(c.depart.valeur === 'greenfield', false);
});

test('contradictionsCadrage : cas du 05/12, brief « org existante » saisi en greenfield', () => {
  const x = contradictionsCadrage(BRIEF_135, { depart: 'greenfield' });
  assert.equal(x.length, 1);
  assert.equal(x[0].champ, 'depart');
  assert.equal(x[0].proposition, 'existante');
  assert.match(x[0].extrait, /existent déjà dans l'org/);
  // Contrôles négatifs : pas de contradiction si la saisie suit le brief, ni si le brief ne dit rien.
  assert.deepEqual(contradictionsCadrage(BRIEF_135, { depart: 'existante' }), []);
  assert.deepEqual(contradictionsCadrage('Un projet neuf sans précision.', { depart: 'greenfield' }), []);
  // Brief greenfield explicite, saisi en existante.
  assert.equal(contradictionsCadrage('Nous partons de zéro : nouvelle org Salesforce.', { depart: 'existante' })[0].proposition, 'greenfield');
});

// ------------------------------------------------------------------ écrans

test('ecranExigences : comptes par catégorie depuis le livrable de Sophie', () => {
  const e = ecranExigences({ business_requirements: [
    { id: 'BR-001', title: 'A', category: 'INTEGRATION', priority: 'MUST_HAVE' },
    { id: 'BR-002', title: 'B', category: 'AUTOMATION', priority: 'SHOULD_HAVE' },
    { id: 'BR-003', title: 'C', category: 'AUTOMATION' },
  ] });
  assert.equal(e.total, 3);
  assert.deepEqual(e.categories, [{ cle: 'AUTOMATION', n: 2 }, { cle: 'INTEGRATION', n: 1 }]);
  assert.equal(e.exigences[0].id, 'BR-001');
});

test('ecranCouverture : les exigences sans cas sont les trous, rien n’est déduit du nom', () => {
  const ucs = [
    { id: 'UC-001-01', br: 'BR-001', titre: 't', acteur: 'a', objets: [], parse: true, contenu: null, brut: null },
    { id: 'UC-001-02', br: 'BR-001', titre: 't', acteur: 'a', objets: [], parse: true, contenu: null, brut: null },
    { id: 'UC-003-01', br: '', titre: 't', acteur: 'a', objets: [], parse: true, contenu: null, brut: null },
  ];
  const c = ecranCouverture(ucs, ['BR-001', 'BR-002', 'BR-003']);
  assert.equal(c.couvertes, 1);
  assert.deepEqual(c.trous, ['BR-002', 'BR-003']); // UC-003-01 sans BR parente : ne couvre pas BR-003
  assert.equal(c.totalCas, 3);
  assert.equal(c.sansExigence, 1);
});

test('ecranDecisions : décisions d’architecture de Marcus, telles qu’écrites', () => {
  const d = ecranDecisions({ data_model: { architecture_decisions: [
    { id: 'AD-01', topic: 'Modèle d’offre', decision: 'Le champ existant est réutilisé.' },
  ] }, risks: [{ risk: 'R', impact: 'High', probability: 'Medium', mitigation: 'M' }] });
  assert.deepEqual(d.decisions, [{ id: 'AD-01', sujet: 'Modèle d’offre', decision: 'Le champ existant est réutilisé.' }]);
  assert.equal(d.risques.length, 1);
  assert.deepEqual(ecranDecisions(null), { decisions: [], risques: [] });
});

test('ecranEcartsEmma : score, verdict et écarts triés par sévérité', () => {
  const e = ecranEcartsEmma({ overall_coverage_score: 74.8, verdict: 'NEEDS_REVISION', critical_gaps: [
    { id: 'GAP-2', category: 'automation', severity: 'medium', what_is_missing: 'b' },
    { id: 'GAP-1', category: 'automation', severity: 'high', what_is_missing: 'a' },
  ] });
  assert.equal(e.score, 74.8);
  assert.equal(e.verdict, 'NEEDS_REVISION');
  assert.deepEqual(e.ecarts.map((x) => x.id), ['GAP-1', 'GAP-2']);
});

// ------------------------------------------------------------------ fil

test('construireFil : séparateur par acte commencé, livrables et messages à leur heure', () => {
  const fil = construireFil({
    transitions: H196.slice(0, 10),
    statut: { status: 'running', execution_state: 'sds_phase3_running' },
    livrables: [
      { id: 1213, type: 'pm_br_extraction', at: '2026-12-05T16:05:33' },
      { id: 1214, type: 'ba_use_cases', at: '2026-12-05T16:25:09' },
      { id: 1217, type: 'architect_solution_design', at: '2026-12-05T16:44:56' },
      { id: 1219, type: 'architect_solution_design_revised_patch_data_model', at: '2026-12-05T17:06:00' },
    ],
    messages: [
      { id: 7, role: 'user', agent: 'architect', contenu: 'Agent Script ?', at: '2026-12-05T16:40:00' },
      { id: 8, role: 'assistant', agent: 'architect', contenu: 'Oui.', at: '2026-12-05T16:40:30' },
    ],
    activite: [],
  });
  const types = fil.map((e) => `${e.type}:${e.acte}`);
  assert.deepEqual(types, [
    'separateur:brief', 'livrable:brief',
    'separateur:cas', 'livrable:cas',
    'separateur:analyse',
    'separateur:architecture', 'message:architecture', 'message:architecture', 'livrable:architecture',
  ]);
  // Les patchs de section sont intermédiaires : la conception révisée qui les assemble est montrée, pas eux.
  assert.equal((fil.at(-1) as { livrableType: string }).livrableType, 'architect_solution_design');
  assert.ok(!fil.some((e) => e.type === 'livrable' && e.livrableType.includes('_patch_')));
  // Pas de séparateur pour un acte non commencé.
  assert.ok(!fil.some((e) => e.acte === 'experts'));
});

test('les heures sans fuseau (state_history) sont lues en UTC, comme celles de llm_interactions', async () => {
  const { instant } = await import('../src/studio/logique/actes.ts');
  assert.equal(instant('2026-12-05T16:28:24'), Date.parse('2026-12-05T16:28:24Z'));
  assert.equal(instant('2026-12-05T16:28:24+00:00'), Date.parse('2026-12-05T16:28:24Z'));
  assert.equal(instant('2026-12-05T17:28:24+01:00'), Date.parse('2026-12-05T16:28:24Z'));
  // Rangement : un appel d’Olivia fini à 16:20:00+00:00 reste dans les cas d’usage (16:07 → 16:25 UTC) même si le
  // navigateur est à Paris ; lu en heure locale, l’historique glisserait d’une heure et l’appel tomberait en architecture.
  const { lignesParActe: l } = await import('../src/studio/logique/activite.ts');
  const tzAvant = process.env.TZ;
  process.env.TZ = 'Europe/Paris';
  try {
    const appel = { ...EV[1], agent: 'ba', agent_brut: 'olivia', mode: 'generate_uc', debut: '2026-12-05T16:19:00+00:00', fin: '2026-12-05T16:20:00+00:00' } as EvenementActivite;
    const g = l([appel], H196, []);
    assert.equal(g[0].acte, 'cas');
  } finally { process.env.TZ = tzAvant; }
});

test('etatsAtelier : l’état d’une ligne vient des messages envoyés à l’agent, le dernier geste gagne', async () => {
  const { etatsAtelier, phraseGeste } = await import('../src/studio/logique/atelier.ts');
  const m = (contenu: string, at: string, role: 'user' | 'assistant' = 'user', agent = 'ba') => ({ role, agent, contenu, at });
  const e = etatsAtelier([
    m(phraseGeste('valider', 'UC-015-01', 'fr'), '2026-12-05T17:00:00'),
    m(phraseGeste('annoter', 'UC-016-01', 'fr') + ' trop vague', '2026-12-05T17:01:00'),
    m(phraseGeste('reprendre', 'UC-018-01', 'fr') + ' fusionner avec 02', '2026-12-05T17:02:00'),
    m(phraseGeste('annoter', 'UC-015-01', 'fr') + ' finalement', '2026-12-05T17:03:00'),
    // Contrôles négatifs : réponse d’agent, autre agent, simple citation sans geste.
    m(phraseGeste('valider', 'UC-019-01', 'fr'), '2026-12-05T17:04:00', 'assistant'),
    m(phraseGeste('valider', 'UC-019-02', 'fr'), '2026-12-05T17:04:00', 'user', 'architect'),
    m('UC-019-03 me semble bien', '2026-12-05T17:05:00'),
  ], 'ba');
  assert.equal(e.get('UC-015-01'), 'annote');
  assert.equal(e.get('UC-016-01'), 'annote');
  assert.equal(e.get('UC-018-01'), 'reprise');
  assert.equal(e.get('UC-019-01'), undefined);
  assert.equal(e.get('UC-019-02'), undefined);
  assert.equal(e.get('UC-019-03'), undefined);
  assert.equal(phraseGeste('valider', 'UC-1', 'en'), 'I validate UC-1.');
});

test('en-tête : le modèle affiché est celui du dernier appel LLM, pas une étape sans LLM ni un chat', () => {
  const appel = (id: number, modele: string | null, mode: string, fin: string) =>
    ({ type: 'appel', id, agent: 'research_analyst', agent_brut: 'emma', mode, objet: null, modele,
      jetons_entree: 1, jetons_sortie: 1, duree_s: 1, debut: fin, fin, succes: true, erreur: null }) as EvenementActivite;
  // Exécution 196 : le dernier enregistrement est « build_sds (no LLM) ».
  const evts = [
    appel(1, 'claude-opus-5-5', 'write_sds', '2026-12-04T16:55:00'),
    appel(2, 'claude-sonnet-5-5', 'chat_openui', '2026-12-04T16:56:00'),
    appel(3, 'build_sds (no LLM)', 'build', '2026-12-04T16:57:00'),
  ];
  assert.equal(modeleEnTete(evts), 'claude-opus-5-5');
  // Contrôle positif : un vrai modèle plus récent l'emporte.
  assert.equal(modeleEnTete([...evts, appel(4, 'claude-sonnet-5-5', 'spec', '2026-12-04T16:58:00')]), 'claude-sonnet-5-5');
  assert.equal(modeleEnTete([]), null);
});

test('livrables des experts : un libellé lisible, jamais le type brut ; inconnu dit comme tel', () => {
  // Types réels de l'exécution 196.
  assert.equal(libelleLivrable('qa_qa_specifications', 'fr'), 'Spécifications de test remises');
  assert.equal(libelleLivrable('devops_devops_specifications', 'fr'), 'Spécifications de déploiement remises');
  assert.equal(libelleLivrable('data_data_specifications', 'fr'), 'Spécifications de données remises');
  assert.equal(libelleLivrable('trainer_trainer_specifications', 'en'), 'Training specifications delivered');
  // Contrôle : un type inconnu reste visible tel quel (pas de libellé deviné).
  assert.equal(libelleLivrable('zz_inconnu', 'fr'), 'Livrable remis : zz_inconnu');
});

test('lignes d’activité : un agent en cours sans message affiché reste visible (« Travaille »)', () => {
  const tr: Transition[] = [
    { at: '2026-12-05T16:28:24', de: 'sds_phase2_5_complete', vers: 'sds_phase3_running' },
  ];
  const g = lignesParActe([], tr, [{ agent: 'architect', message: null, progression: null, depuis: '2026-12-05T16:35:42' }], 'fr');
  const l = g.flatMap((x) => x.lignes).filter((x) => x.signe === 'en_cours');
  assert.equal(l.length, 1);
  assert.equal(l[0].texte, 'Travaille');
  // Contrôle : le message servi est gardé tel quel quand il existe.
  const g2 = lignesParActe([], tr, [{ agent: 'architect', message: 'Rédige les décisions', progression: 40, depuis: '2026-12-05T16:35:42' }], 'fr');
  assert.equal(g2.flatMap((x) => x.lignes)[0].texte, 'Rédige les décisions');
});

test('cadrage : l’extrait cité est la phrase qui fonde la proposition, pas tout le paragraphe', () => {
  // Brief en un seul paragraphe, comme celui du projet 135.
  const brief = 'Nous vendons une plateforme SaaS (offres Free, Pro, Team, Enterprise). Aujourd’hui, les demandes arrivent sur support@exemple.fr et sont traitées à la main. Nous voulons gérer tout le support dans Service Cloud, sur l’org existante qui porte déjà les comptes clients et les leads. Le lancement est prévu en mars.';
  const c = preremplirCadrage(brief);
  assert.equal(c.depart.valeur, 'existante');
  assert.equal(c.depart.extrait, 'Nous voulons gérer tout le support dans Service Cloud, sur l’org existante qui porte déjà les comptes clients et les leads.');
  // Produit cité en clair, une seule fois : pré-rempli, avec la même phrase.
  assert.equal(c.produit.valeur, 'Service Cloud');
  assert.match(c.produit.extrait!, /^Nous voulons gérer tout le support dans Service Cloud/);
});

test('cadrage : plusieurs produits cités en clair, rien n’est choisi à la place du client', () => {
  const c = preremplirCadrage('Le support passe sur Service Cloud. Les commerciaux restent sur Sales Cloud.');
  assert.equal(c.produit.valeur, null);
  // « platform » (mot courant) n'est pas lu comme le produit Platform.
  assert.equal(preremplirCadrage('Our SaaS platform needs a support desk.').produit.valeur, null);
});

test('actes : numéros romains uniques, dans l’ordre de la colonne (I à VI)', () => {
  assert.deepEqual(ACTES.map((a) => a.numero), ['I', 'II', 'III', 'IV', 'V', 'VI']);
});
