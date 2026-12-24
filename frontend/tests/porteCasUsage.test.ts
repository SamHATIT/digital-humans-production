/**
 * Mission porte des cas d'usage (20/12/2026) — l'écran de la porte « Revue des cas d'usage ».
 * `node --test --experimental-strip-types tests/porteCasUsage.test.ts`
 *
 * Avant (b56a100) : « Valider les cas d'usage » envoyait « Je valide les N cas d'usage. » au chat
 * d'Olivia, sans porte ; l'atelier « cas » n'était jamais en mode décision ; la carte « Passer sur
 * Sonnet » ne nommait aucun agent (exécution 202 : Olivia, Emma et Marcus ont basculé sans le dire).
 * Les chiffres viennent du serveur (`GET …/revue-cas-usage`), jamais recalculés ici.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';

import {
  TEXTES_PORTE, carteRevueCas, corpsValidation, phraseCout, phraseCoutRepli, refusValidation,
  texteBascule, texteSecondTempsPorte, type RevueCasUsage,
} from '../src/studio/logique/revueCas.ts';
import { modeAtelier } from '../src/studio/logique/atelier.ts';
import { choisirMode } from '../src/studio/logique/mode.ts';
import { acteDeEtat, construireActes } from '../src/studio/logique/actes.ts';
import { messagesDeReponseChat } from '../src/studio/logique/propositions.ts';
import { carteConsentement, type ConsommationOpus } from '../src/studio/logique/consentement.ts';

const fr = (n: number) => n.toLocaleString('fr-FR');

function revue(p: Partial<RevueCasUsage> = {}): RevueCasUsage {
  return {
    execution_id: 9, porte_ouverte: true, porte_franchie: false, revue_ouverte: true,
    uc_initiaux: 6, uc_retenus: 5,
    cas: [
      { id: 'UC-001-01', br: 'BR-001', brs: ['BR-001'], titre: 'Créer une session', acteur: 'Gestionnaire', parse_success: true, statut: 'retenu', fusion: null, fusion_de: null, commentaires: [] },
      { id: 'UC-001-02', br: 'BR-001', brs: ['BR-001'], titre: 'Dupliquer une session', acteur: 'Gestionnaire', parse_success: true, statut: 'retire', fusion: null, fusion_de: null, commentaires: [] },
    ],
    estimation: {
      choix: 'opus',
      retenue: { uc: 5, credits: 1448, parts: { emma: 100, marcus: 200, juge: 300, wbs: 200, elena: 500, autres_experts: 148 }, modeles: {}, credits_par_uc: 230, variante: 'opus' },
      repli: null,
    },
    estimation_indisponible: null, brs_sans_cas: [], fusion_en_attente: null,
    second_temps: null, second_temps_indisponible: null, journal: [],
    ...p,
  };
}

test('coût en tête : « N cas d’usage → environ X crédits pour la suite (Emma, Marcus, Elena, juge) »', () => {
  assert.equal(phraseCout(revue(), 'fr'), `5 cas d’usage → environ ${fr(1448)} crédits pour la suite (Emma, Marcus, Elena, juge)`);
  assert.equal(phraseCout(revue(), 'en'), '5 use cases → about 1,448 credits for the next steps (Emma, Marcus, Elena, judge)');
  // Le juge n'est pas nommé quand sa part est nulle (porte de qualité coupée).
  const sansJuge = revue();
  sansJuge.estimation!.retenue.parts.juge = 0;
  assert.equal(phraseCout(sansJuge, 'fr'), `5 cas d’usage → environ ${fr(1448)} crédits pour la suite (Emma, Marcus, Elena)`);
  // Contrôle négatif : une estimation indisponible n'est jamais un zéro.
  const ko = revue({ estimation: null, estimation_indisponible: "modèle 'x' sans tarif" });
  assert.equal(phraseCout(ko, 'fr'), "5 cas d’usage → coût de la suite indisponible : modèle 'x' sans tarif");
  assert.ok(!phraseCout(ko, 'fr').includes('0 crédits'));
});

test('second temps à décider : la variante Sonnet est dite, sinon rien', () => {
  const r = revue({ estimation: { ...revue().estimation!, choix: 'a_decider', repli: { uc: 5, credits: 812, parts: { juge: 90 }, modeles: {}, credits_par_uc: 144, variante: 'repli' } } });
  assert.equal(phraseCoutRepli(r, 'fr'), `Avec Sonnet pour Emma, Marcus et le juge : environ ${fr(812)} crédits.`);
  assert.equal(phraseCoutRepli(r, 'en'), 'With Sonnet for Emma, Marcus and the judge: about 812 credits.');
  assert.equal(phraseCoutRepli(revue(), 'fr'), null);
});

test('valider : corps de /resume, refus nommés avant tout envoi', () => {
  assert.deepEqual(corpsValidation(revue(), { confirmerBrs: false, secondTemps: null }), { corps: { action: 'approve_use_cases' } });
  // Fusion en attente : bloquant.
  const f = corpsValidation(revue({ fusion_en_attente: { sources: ['UC-001-01', 'UC-002-01'], cas: { title: 'X' }, id_prevu: 'UC-001-04', explication: '', modele: null, at: null } }), { confirmerBrs: true, secondTemps: null });
  assert.ok('erreur' in f && f.erreur.fr.includes('fusion'));
  // Aucun cas retenu : bloquant.
  assert.ok('erreur' in corpsValidation(revue({ uc_retenus: 0 }), { confirmerBrs: true, secondTemps: null }));
  // BR sans UC : confirmation explicite exigée, puis portée par le corps.
  const sans = revue({ brs_sans_cas: [{ id: 'BR-003', titre: 'Exporter' }] });
  const nonConfirme = corpsValidation(sans, { confirmerBrs: false, secondTemps: null });
  assert.ok('erreur' in nonConfirme && nonConfirme.erreur.fr.includes('BR-003'));
  assert.deepEqual(corpsValidation(sans, { confirmerBrs: true, secondTemps: null }),
    { corps: { action: 'approve_use_cases', confirmer_brs_sans_cas: true } });
  // Second temps proposé : un choix est exigé ; montant et version du texte repris tels quels.
  const st = revue({ second_temps: { uc: 5, agents: ['emma', 'marcus'], parts_agents: { emma: 600, marcus: 700 }, credits_agents: 1300, credits_reserve_juge: 751, credits: 2051, credits_repli: 260, modele: 'claude-opus', modele_repli: 'claude-sonnet', texte_version: 'gl22-v5-porte-uc-20261220', agents_concernes: ['emma', 'marcus', 'juge'] } });
  assert.ok('erreur' in corpsValidation(st, { confirmerBrs: false, secondTemps: null }));
  assert.deepEqual(corpsValidation(st, { confirmerBrs: false, secondTemps: 'opus' }), { corps: { action: 'approve_use_cases',
    second_temps: { decision: 'supplement_accepte', credits: 2051, texte_version: 'gl22-v5-porte-uc-20261220' } } });
  assert.deepEqual(corpsValidation(st, { confirmerBrs: false, secondTemps: 'sonnet' }), { corps: { action: 'approve_use_cases',
    second_temps: { decision: 'bascule_sonnet', credits: 0, texte_version: 'gl22-v5-porte-uc-20261220' } } });
  // Contrôle négatif : sans second temps servi, un choix éventuel n'est pas envoyé.
  assert.deepEqual(corpsValidation(revue(), { confirmerBrs: false, secondTemps: 'opus' }), { corps: { action: 'approve_use_cases' } });
});

test('refus du serveur (409) : codes traduits, message du serveur sinon', () => {
  assert.equal(refusValidation({ code: 'second_temps_perime', message: 'montant 2051 ≠ 1900' }, 'fr'),
    TEXTES_PORTE.refus.second_temps_perime.fr);
  assert.equal(refusValidation({ code: 'inconnu', message: 'autre chose' }, 'fr'), 'autre chose');
  assert.equal(refusValidation(null, 'en'), null);
});

test('second temps à la porte : agents nommés, montant sur la liste finale', () => {
  const t = texteSecondTempsPorte({ uc: 5, agents: ['emma', 'marcus'], parts_agents: { emma: 600, marcus: 700 }, credits_agents: 1300, credits_reserve_juge: 751, credits: 2051, credits_repli: 260, modele: 'm', modele_repli: 'n', texte_version: 'v', agents_concernes: ['emma', 'marcus', 'juge'] }, 'fr');
  assert.equal(t, `Pour les 5 cas d’usage retenus : Emma et Marcus sur Opus, ${fr(1300)} crédits au plus (Emma 600, Marcus 700), et 751 crédits réservés à la relecture du SDS par le juge de qualité. Total : ${fr(2051)} crédits. Sinon, Emma, Marcus et le juge de qualité passent sur Sonnet, sans supplément Opus.`);
});

test('carte de bascule : les agents qui passent sur Sonnet sont nommés (exécution 202)', () => {
  assert.equal(texteBascule(['olivia', 'emma', 'marcus', 'juge'], null, 'fr'), 'Olivia, puis Emma, Marcus et le juge de qualité passeront sur Sonnet.');
  assert.equal(texteBascule(['olivia', 'emma', 'marcus', 'juge'], null, 'en'), 'Olivia, then Emma, Marcus and the quality judge will switch to Sonnet.');
  assert.equal(texteBascule(['emma'], null, 'fr'), 'Emma passera sur Sonnet.');
  assert.equal(texteBascule(['marcus', 'juge'], null, 'fr'), 'Marcus, puis le juge de qualité passeront sur Sonnet.');
  assert.equal(texteBascule([], null, 'fr'), 'Aucun agent restant n’est servi par Opus : rien ne change.');
  // Contrôle négatif : une liste illisible est dite, pas devinée.
  assert.equal(texteBascule(null, 'routage illisible', 'fr'), 'Les agents qui passeraient sur Sonnet ne peuvent pas être lus : routage illisible.');
  const conso = { consentement: { decision: 'accepte', modele: 'claude-opus' }, plafond: 1000, consommes: 950, reste: 50, credits_par_appel: 100,
    alerte: true, bascule_sonnet: false, supplement_propose: 400, texte_version: 'v', agents_bascule: ['olivia', 'emma'], agents_bascule_indisponible: null } as ConsommationOpus;
  assert.deepEqual(carteConsentement(conso)?.agentsBascule, ['olivia', 'emma']);
});

test('atelier : « cas » en mode décision seulement porte des cas d’usage ouverte', () => {
  assert.equal(modeAtelier('cas', { architecture: false, casUsage: true }), 'decision');
  assert.equal(modeAtelier('conception', { architecture: true, casUsage: false }), 'decision');
  // Contrôles négatifs : chaque document a sa porte.
  assert.equal(modeAtelier('cas', { architecture: true, casUsage: false }), 'remarque');
  assert.equal(modeAtelier('conception', { architecture: false, casUsage: true }), 'remarque');
  assert.equal(modeAtelier('exigences', { architecture: true, casUsage: true }), 'remarque');
});

test('statut de la porte : acte « cas » à la porte, fil (pas de salle)', () => {
  assert.equal(acteDeEtat('waiting_use_case_validation'), 'cas');
  assert.deepEqual(choisirMode({ status: 'waiting_use_case_validation' }), { mode: 'fil' });
  const actes = construireActes({ status: 'waiting_use_case_validation', execution_state: 'waiting_use_case_validation' },
    [{ at: '2026-12-20T10:00:00Z', de: 'sds_phase2_running', vers: 'sds_phase2_complete' },
      { at: '2026-12-20T10:00:01Z', de: 'sds_phase2_complete', vers: 'waiting_use_case_validation' }]);
  assert.equal(actes.find((a) => a.cle === 'cas')?.etat, 'porte');
  assert.equal(actes.find((a) => a.cle === 'cas')?.portes, 1);
});

test('proposition d’Olivia dans le chat : carte « proposition_uc », pas une demande de changement', () => {
  const p = { type: 'revue_cas_usage', message_id: 41, statut: 'a_valider', demande_client: 'regroupe la facturation',
    explication: 'Deux cas décrivent la même facture.', retraits: [{ id: 'UC-003-01', titre: 'Exporter', motif: 'doublon' }],
    fusions: [{ sources: ['UC-001-01', 'UC-002-01'], titres: ['A', 'B'], cas: { title: 'Facturer une session' } }],
    ecartees: ['retrait de UC-9 : cas inconnu ou déjà retiré'],
    gain: { uc_avant: 6, uc_apres: 4, credits_avant: 1604, credits_apres: 1291, credits_economises: 313 }, modele: 'claude-sonnet' };
  const m = messagesDeReponseChat({ response: 'Voici', message_id: 40, proposition: p }, 'olivia', 't', (x) => x);
  assert.equal(m[1].format, 'proposition_uc');
  const c = carteRevueCas(p);
  assert.ok(c);
  assert.equal(c.messageId, 41);
  assert.equal(c.decidable, true);
  assert.deepEqual(c.fusions[0], { sources: ['UC-001-01', 'UC-002-01'], titre: 'Facturer une session' });
  assert.equal(c.gain.creditsEconomises, 313);
  assert.equal(carteRevueCas({ ...p, statut: 'acceptee' })?.decidable, false);
  // Contrôles négatifs : une proposition de CR garde son format ; une carte illisible n'est pas montrée.
  const cr = messagesDeReponseChat({ response: 'x', proposition: { message_id: 3, titre: 'CR' } }, 'pm', 't', (x) => x);
  assert.equal(cr[1].format, 'proposition_cr');
  assert.equal(carteRevueCas({ ...p, message_id: undefined }), null);
  assert.equal(carteRevueCas({ ...p, statut: 'peut-etre' }), null);
});

test('S9 : à la porte, le second accord Opus attend la case ; Sonnet et un modèle sans notice restent libres', () => {
  const st = (modele: string) => revue({ second_temps: { uc: 5, agents: ['emma'], parts_agents: { emma: 600 }, credits_agents: 600, credits_reserve_juge: 751, credits: 1351, credits_repli: 260, modele, modele_repli: 'claude-sonnet-5-6', texte_version: 'v', agents_concernes: ['emma', 'juge'] } });
  const r = st('claude-opus-5-6');
  assert.deepEqual(corpsValidation(r, { confirmerBrs: false, secondTemps: 'opus' }), { erreur: TEXTES_PORTE.refus.notice_non_lue });
  assert.ok('corps' in corpsValidation(r, { confirmerBrs: false, secondTemps: 'opus', compris: true }));
  assert.ok('corps' in corpsValidation(r, { confirmerBrs: false, secondTemps: 'sonnet' }));
  assert.ok('corps' in corpsValidation(st('claude-opus'), { confirmerBrs: false, secondTemps: 'opus' }));
});
