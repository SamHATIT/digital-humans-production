// Lot 5 (23/12/2026) — S6 (org dans le parcours de Sophie), S9 (notice du modèle), S14 (Word). Serveur simulé.
import { chromium } from '/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs';

let ko = 0;
const verifier = (ok, libelle) => { console.log(ok ? 'OK ' : 'KO ', libelle); if (!ok) ko++; };
const b = await chromium.launch();
const BRIEF = 'Projet Fontanel : Service Cloud pour le suivi des réparations. Les comptes existent déjà dans l’org du client.';
const ESTIMATION = { requis: true, modele: 'claude-opus-5-6', modele_repli: 'claude-sonnet-5-6', deux_temps: true, agents_opus: ['marcus'],
  agents_premier_temps: [], parts_agents: {}, credits_agents_estimes: 0, credits_reserve_juge: 0, credits_estimes: 0, credits_repli_estimes: 0,
  agents_second_temps: ['marcus'], credits_par_uc: 33, credits_repli_par_uc: 10, reserve_juge_second_temps: 0, executions_mesurees: [], texte_version: 'v', raison: '' };

async function ouvrir(vue, { lang = 'fr', estimation = ESTIMATION, word = 200, extra = '' } = {}) {
  const p = await b.newPage({ viewport: { width: 1200, height: 1000 }, acceptDownloads: true });
  const etat = { appels: [], testOk: false, erreurs: [] };
  p.on('pageerror', (e) => etat.erreurs.push(e.message));
  await p.addInitScript((l) => window.localStorage.setItem('studio.lang', l), lang);
  await p.route('**/api/**', async (route) => {
    const r = route.request();
    const chemin = new URL(r.url()).pathname;
    const corps = r.postData() ? JSON.parse(r.postData()) : null;
    if (r.method() !== 'GET') etat.appels.push([r.method(), chemin, corps]);
    const json = (o, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(o) });
    if (chemin.endsWith('/opus-estimate')) return json(estimation);
    if (chemin.endsWith('/test-salesforce')) return json(etat.testOk ? { success: true } : { success: false, message: 'invalid_client' });
    if (chemin.endsWith('/sds-editable')) {
      etat.appels.push(['GET', chemin]);
      return word === 200 ? route.fulfill({ status: 200, contentType: 'application/octet-stream', body: 'PK' }) : json({ detail: 'x' }, word);
    }
    if (r.method() === 'POST' && /\/projects\/?$/.test(chemin)) return json({ id: 77 });
    if (r.method() === 'POST' && /\/execute\/?$/.test(chemin)) return json({ execution_id: 88 });
    return json({});
  });
  await p.goto(`http://127.0.0.1:8199/?vue=${vue}${extra}`);
  return { p, etat };
}
async function jusquAuLancement(p) {
  await p.fill('#brief', BRIEF);
  await p.getByRole('button', { name: 'Lire le brief' }).click();
  await p.getByLabel('Nom du projet').fill('Fontanel');
  await p.locator('form select').selectOption({ index: 1 });
  await p.getByRole('button', { name: 'Org existante' }).click();
  await p.getByRole('button', { name: 'Confirmer le cadrage' }).click();
  await p.getByTestId('etape-org').waitFor({ timeout: 6000 });
}
const remplir = async (p) => {
  await p.getByRole('radio', { name: /Connecter une org/ }).click();
  await p.getByTestId('org-url').fill('https://fontanel.my.salesforce.com');
  await p.getByTestId('org-cle').fill('CLE-1');
  await p.getByTestId('org-secret').fill('SECRET-1');
};
const lances = (e) => e.appels.filter(([m, c]) => m === 'POST' && /\/execute\/?$/.test(c)).length;

{ // sans org : facultatif
  const { p, etat } = await ouvrir('cadrage');
  await jusquAuLancement(p);
  verifier(await p.getByTestId('sans-org').getAttribute('aria-checked') === 'true', 'S6 : « sans org » par défaut');
  verifier(/au moins 30 jours/.test(await p.getByTestId('notice-modele').innerText()), 'S9 : notice d’Opus 5.6 au lancement');
  await p.getByRole('button', { name: 'Accepter et lancer' }).click();
  await p.getByTestId('arrivee').waitFor({ timeout: 5000 });
  verifier(lances(etat) === 1 && !etat.appels.some(([, c]) => /settings|test-salesforce/.test(c)), 'S6 : un projet sans org se lance, sans appel à l’org');
  verifier(!etat.erreurs.length, `aucune erreur de page ${etat.erreurs}`);
  await p.close();
}
{ // org refusée puis acceptée
  const { p, etat } = await ouvrir('cadrage', { estimation: { ...ESTIMATION, requis: false } });
  await jusquAuLancement(p);
  verifier(await p.getByTestId('notice-modele').count() === 0, 'S9 : pas de notice quand Opus n’est pas proposé');
  await remplir(p);
  await p.getByRole('button', { name: 'Lancer', exact: true }).click();
  await p.getByTestId('resultat-test-org').waitFor();
  verifier(/invalid_client/.test(await p.getByTestId('resultat-test-org').innerText()) && lances(etat) === 0, 'S6 : org refusée, cause affichée, SDS non lancé');
  etat.testOk = true;
  await p.getByTestId('tester-org').click();
  await p.getByText('Connexion réussie.').waitFor();
  verifier(lances(etat) === 0, 'S6 : tester ne lance rien');
  await p.getByTestId('org-url').fill('https://autre.my.salesforce.com');
  verifier(await p.getByText('Connexion réussie.').count() === 0, 'S6 : modifier l’adresse annule le test réussi');
  const avant = etat.appels.filter(([, c]) => /test-salesforce/.test(c)).length;
  await p.getByRole('button', { name: 'Lancer', exact: true }).click();
  await p.getByTestId('arrivee').waitFor({ timeout: 5000 });
  verifier(etat.appels.filter(([, c]) => /test-salesforce/.test(c)).length === avant + 1 && lances(etat) === 1, 'S6 : la nouvelle adresse est retestée avant le lancement');
  verifier(etat.appels.filter(([m, c]) => m === 'POST' && /\/projects\/?$/.test(c)).length === 1, 'S6 : un seul projet créé');
  verifier(!(await p.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))).includes('SECRET-1'), 'S6 : secret absent du navigateur');
  await p.close();
}
{ // essai raté puis sans org
  const { p, etat } = await ouvrir('cadrage', { estimation: { ...ESTIMATION, requis: false } });
  await jusquAuLancement(p);
  await remplir(p);
  await p.getByTestId('tester-org').click();
  await p.getByTestId('resultat-test-org').waitFor();
  await p.getByTestId('sans-org').click();
  await p.getByRole('button', { name: 'Lancer', exact: true }).click();
  await p.getByTestId('arrivee').waitFor({ timeout: 5000 });
  verifier(etat.appels.some(([, , c]) => c?.sf_oauth_effacer === true) && lances(etat) === 1, 'S6 : identifiants de l’essai raté effacés, puis lancement');
  await p.close();
}
for (const [modele, lang, attendu] of [['claude-opus-5-6', 'en', /at least 30 days/], ['claude-opus-5-5', 'fr', null]]) {
  const { p } = await ouvrir('consentement', { lang, extra: `&modele=${modele}` });
  await p.getByTestId('opus-consent-dialog').waitFor();
  const n = p.getByTestId('notice-modele');
  verifier(attendu ? attendu.test(await n.innerText()) : (await n.count()) === 0, `S9 : écran de consentement, ${modele} en ${lang}`);
  await p.close();
}
{ // Word
  const { p, etat } = await ouvrir('ecran_sds');
  const [dl] = await Promise.all([p.waitForEvent('download'), p.getByRole('button', { name: 'Word modifiable' }).click()]);
  verifier(dl.suggestedFilename() === 'SDS_203_editable.docx' && etat.appels.some(([, c]) => c === '/api/pm-orchestrator/execute/203/sds-editable'), 'S14 : le Word de la 203 est téléchargé');
  await p.close();
  const e = await ouvrir('ecran_sds', { word: 404 });
  await e.p.getByRole('button', { name: 'Word modifiable' }).click();
  verifier(/n’est pas disponible/.test(await e.p.getByRole('alert').innerText()), 'S14 : absence du fichier dite clairement');
  await e.p.close();
}
await b.close();
console.log(ko ? `${ko} contrôle(s) en échec` : 'Tous les contrôles passent');
process.exit(ko ? 1 : 0);
