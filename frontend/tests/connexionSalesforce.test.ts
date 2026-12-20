/**
 * Mission OAuth My Domain (19/12/2026, décision de Sam à 14 h 01) — modale Paramètres du projet,
 * onglet Salesforce, méthode OAuth.
 *
 * Le jeton du Client Credentials Flow se demande au My Domain de l'org : l'URL de l'org est donc
 * obligatoire en OAuth, et son libellé doit dire laquelle. Avant : « Instance URL * », astérisque
 * sans contrôle (la requête partait vide et le serveur répondait en anglais).
 *
 *   node --experimental-strip-types --test frontend/tests/connexionSalesforce.test.ts
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

import {
  LIBELLE_URL_MY_DOMAIN,
  CONSIGNE_APPLICATION_OAUTH,
  urlMyDomainManquante,
} from '../src/lib/connexionSalesforce.ts';

test('le libellé nomme l’URL My Domain et où la trouver', () => {
  assert.equal(LIBELLE_URL_MY_DOMAIN, 'URL My Domain de votre org (Setup → My Domain)');
});

test('la consigne nomme le Client Credentials Flow et l’utilisateur Run As', () => {
  assert.match(CONSIGNE_APPLICATION_OAUTH, /Client Credentials Flow/);
  assert.match(CONSIGNE_APPLICATION_OAUTH, /Run As/);
});

test('en OAuth, une URL vide bloque le test de connexion avec un message clair', () => {
  for (const vide of ['', '   ', undefined, null]) {
    const msg = urlMyDomainManquante('oauth', vide as string);
    assert.ok(msg && msg.includes('URL My Domain'), String(msg));
  }
});

test('contrôle négatif : URL saisie, ou méthode SFDX → rien ne bloque côté navigateur', () => {
  assert.equal(urlMyDomainManquante('oauth', 'https://acme.my.salesforce.com'), null);
  assert.equal(urlMyDomainManquante('sfdx', ''), null);
});

test('la modale utilise le libellé et le contrôle (pas un texte recopié)', () => {
  const src = readFileSync(new URL('../src/components/ProjectSettingsModal.tsx', import.meta.url), 'utf8');
  assert.match(src, /LIBELLE_URL_MY_DOMAIN/);
  assert.match(src, /urlMyDomainManquante\(/);
  assert.match(src, /CONSIGNE_APPLICATION_OAUTH/);
  assert.doesNotMatch(src, />Instance URL \*</);
});

// Mission parcours org (19/12/2026), §3 : un secret enregistré n'est jamais renvoyé ; la fenêtre
// dit qu'il l'est, qu'il n'est à ressaisir que pour le changer, et que le test l'utilise.
import { secretEnregistreAide, methodeInitiale } from '../src/lib/connexionSalesforce.ts';

test('secret enregistré : le dire, sans le montrer', () => {
  assert.equal(secretEnregistreAide(true),
    'Un secret est enregistré (il n’est jamais affiché). Ne le ressaisissez que pour le changer : « Test Connection » utilise le secret enregistré si ce champ est vide.');
  assert.equal(secretEnregistreAide(false), null);
});

test('la fenêtre s’ouvre sur la méthode des identifiants enregistrés', () => {
  assert.equal(methodeInitiale('oauth'), 'oauth');
  assert.equal(methodeInitiale('sfdx'), 'sfdx');
  // contrôle : rien d'enregistré → méthode par défaut ; valeur inconnue → pas de devinette OAuth
  assert.equal(methodeInitiale(null), 'sfdx');
  assert.equal(methodeInitiale('jwt'), 'sfdx');
});
