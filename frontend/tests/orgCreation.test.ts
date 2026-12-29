/**
 * Mission parcours org / mention IA (19/12/2026), §5 — décision de Sam (14 h 01-14 h 18) : la
 * connexion de l'org doit pouvoir se faire à la création du projet, avant le lancement.
 *
 * Étape « Org Salesforce (facultatif) » du wizard. Au lancement : projet créé, identifiants
 * enregistrés (`PUT /projects/{id}/settings`), connexion testée (`POST /projects/{id}/test-
 * salesforce`) ; si le test échoue, le SDS ne part pas, le projet est conservé.
 *
 *   node --experimental-strip-types --test frontend/tests/orgCreation.test.ts
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  SAISIE_ORG_VIDE,
  TEXTES_ORG,
  brouillonWizard,
  erreurSaisieOrg,
  ligneRecapOrg,
  preparerProjetEtOrg,
  type DependancesOrg,
} from '../src/lib/orgCreation.ts';

const URL_ORG = 'https://acme.my.salesforce.com';
const CLE = '3MVG-CLE';
const SECRET = 'SECRET-NE-DOIT-JAMAIS-ETRE-ECRIT';
const SAISIE = { url: URL_ORG, cle: CLE, secret: SECRET };

function fausses(options: { test?: { success: boolean; message?: string; avertissement?: string | null }; creer?: () => Promise<number> } = {}) {
  const appels: [string, ...unknown[]][] = [];
  const deps: DependancesOrg = {
    creerProjet: options.creer ?? (async () => { appels.push(['creer']); return 42; }),
    enregistrer: async (pid, corps) => { appels.push(['enregistrer', pid, corps]); },
    tester: async (pid) => { appels.push(['tester', pid]); return options.test ?? { success: true, message: 'Connected via OAuth!' }; },
    effacer: async (pid) => { appels.push(['effacer', pid]); },
  };
  return { deps, appels };
}

test('saisie : choix obligatoire ; en OAuth, URL My Domain, clé et secret requis', () => {
  assert.equal(erreurSaisieOrg(null, SAISIE_ORG_VIDE), TEXTES_ORG.choixRequis.fr);
  assert.equal(erreurSaisieOrg('sans', SAISIE_ORG_VIDE), null);
  assert.match(erreurSaisieOrg('avec', { ...SAISIE, url: ' ' }) ?? '', /URL My Domain/);
  assert.match(erreurSaisieOrg('avec', { ...SAISIE, cle: '' }) ?? '', /clé client/);
  assert.match(erreurSaisieOrg('avec', { ...SAISIE, secret: '' }) ?? '', /secret client/);
  assert.equal(erreurSaisieOrg('avec', SAISIE), null);
});

test('récapitulatif : « Org connectée : <URL> » ou « Sans org (projet neuf) »', () => {
  assert.equal(ligneRecapOrg('avec', SAISIE, true, 'fr'), `Org connectée : ${URL_ORG}`);
  assert.equal(ligneRecapOrg('sans', SAISIE_ORG_VIDE, false, 'fr'), 'Sans org (projet neuf)');
  // pas encore testée : on ne dit pas « connectée »
  assert.equal(ligneRecapOrg('avec', SAISIE, false, 'fr'), `Org à connecter au lancement : ${URL_ORG}`);
  assert.equal(ligneRecapOrg('avec', SAISIE, true, 'en'), `Connected org: ${URL_ORG}`);
});

test('lancement avec org : créer, enregistrer, tester — dans cet ordre', async () => {
  const { deps, appels } = fausses();
  const r = await preparerProjetEtOrg(deps, { projetId: null, choix: 'avec', saisie: SAISIE, orgEnregistree: false });
  assert.deepEqual(r, { ok: true, projetId: 42, orgEnregistree: true, testee: true });
  assert.deepEqual(appels, [
    ['creer'],
    ['enregistrer', 42, { sf_instance_url: URL_ORG, sf_consumer_key: CLE, sf_consumer_secret: SECRET }],
    ['tester', 42],
  ]);
});

test('test échoué : pas de lancement, projet conservé, message clair', async () => {
  const { deps } = fausses({ test: { success: false, message: 'Salesforce a refusé le jeton OAuth (HTTP 400, invalid_client)' } });
  const r = await preparerProjetEtOrg(deps, { projetId: null, choix: 'avec', saisie: SAISIE, orgEnregistree: false });
  assert.equal(r.ok, false);
  assert.equal(r.projetId, 42, 'le projet créé est conservé');
  assert.equal(r.orgEnregistree, true);
  assert.equal(r.message, TEXTES_ORG.echecTest.fr('Salesforce a refusé le jeton OAuth (HTTP 400, invalid_client).'));
  assert.match(r.message ?? '', /SDS n’a pas démarré/);
  assert.match(r.message ?? '', /Continuer sans org/);
  assert.ok(!(r.message ?? '').includes(SECRET));
});

test('nouvel essai : le projet déjà créé est réutilisé, pas recréé', async () => {
  const { deps, appels } = fausses();
  const r = await preparerProjetEtOrg(deps, { projetId: 42, choix: 'avec', saisie: SAISIE, orgEnregistree: true });
  assert.equal(r.ok, true);
  assert.ok(!appels.some((a) => a[0] === 'creer'));
});

test('sans org : aucun identifiant envoyé ; ceux d’un essai raté sont effacés', async () => {
  const neuf = fausses();
  const r1 = await preparerProjetEtOrg(neuf.deps, { projetId: null, choix: 'sans', saisie: SAISIE, orgEnregistree: false });
  assert.deepEqual(r1, { ok: true, projetId: 42, orgEnregistree: false, testee: false });
  assert.deepEqual(neuf.appels, [['creer']]);

  const apresEchec = fausses();
  const r2 = await preparerProjetEtOrg(apresEchec.deps, { projetId: 42, choix: 'sans', saisie: SAISIE, orgEnregistree: true });
  assert.equal(r2.ok, true);
  assert.deepEqual(apresEchec.appels, [['effacer', 42]]);
});

test('création refusée : aucun identifiant envoyé', async () => {
  const { deps, appels } = fausses({ creer: async () => { throw new Error('Le projet n’a pas été créé'); } });
  const r = await preparerProjetEtOrg(deps, { projetId: null, choix: 'avec', saisie: SAISIE, orgEnregistree: false });
  assert.equal(r.ok, false);
  assert.equal(r.projetId, null);
  assert.deepEqual(appels, []);
});

test('saisie invalide : ni création ni envoi', async () => {
  const { deps, appels } = fausses();
  const r = await preparerProjetEtOrg(deps, { projetId: null, choix: 'avec', saisie: { ...SAISIE, secret: '' }, orgEnregistree: false });
  assert.equal(r.ok, false);
  assert.deepEqual(appels, []);
});

test('brouillon du wizard : ni secret ni clé, même si on les y glissait', () => {
  const donnees = { name: 'Projet', industry: 'retail', agreed_terms: true,
    sf_consumer_secret: SECRET, secret: SECRET, cle: CLE, sf_consumer_key: CLE, org: SAISIE } as Record<string, unknown>;
  const s = brouillonWizard(donnees);
  assert.ok(!s.includes(SECRET), s);
  assert.ok(!s.includes(CLE), s);
  assert.deepEqual(JSON.parse(s), { name: 'Projet', industry: 'retail', agreed_terms: true });
});

test('206 : une Developer Edition se connecte, et l’avertissement arrive jusqu’à l’écran', async () => {
  const etat = { projetId: null, choix: 'avec' as const, saisie: SAISIE, orgEnregistree: false };
  const avec = await preparerProjetEtOrg(fausses({ test: { success: true, avertissement: 'Developer Edition' } }).deps, etat);
  assert.equal(avec.ok, true);
  assert.equal(avec.avertissement, 'Developer Edition');
  const sans = await preparerProjetEtOrg(fausses({ test: { success: true, avertissement: null } }).deps, etat);
  assert.equal(sans.avertissement, undefined);
});
