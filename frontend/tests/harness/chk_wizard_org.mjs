// Contrôle de l'étape « Org Salesforce (facultatif) » du ProjectWizard (19/12/2026, §5).
// Le vrai composant ; toutes les requêtes /api/ sont interceptées et comptées ici (aucun backend).
//
// Parcours 1 : org saisie, test refusé au lancement → aucun POST /execute, projet conservé, retour
//              à l'étape, message clair. Puis « Continuer sans org » → identifiants effacés, même
//              projet (pas de second POST /projects), lancement.
// Parcours 2 : « Tester la connexion » réussi dans l'étape → récapitulatif « Org connectée : <URL> »,
//              lancement sans recréer le projet.
// Les deux : ni la clé ni le secret dans localStorage, ni dans la console.
import { chromium } from '/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs';
import { mkdirSync } from 'node:fs';
mkdirSync('/tmp/parcours-captures', { recursive: true });

const URL_ORG = 'https://acme.my.salesforce.com';
const CLE = '3MVG-CLE-HARNAIS-0001';
const SECRET = 'SECRET-HARNAIS-NE-DOIT-JAMAIS-ETRE-ECRIT';
const REFUS = "Salesforce a refusé le jeton OAuth (HTTP 400, invalid_client : invalid client credentials) — la clé client (Consumer Key) ou le secret client (Consumer Secret) est incorrect.";

let ko = 0;
// Attend (≤ 5 s) qu'un texte soit visible : l'acte précédent sort en animation.
const visible = (p, texte) => p.getByText(texte).waitFor({ timeout: 5000 }).then(() => true, () => false);
const verifier = (ok, libelle) => { console.log(ok ? 'OK ' : 'KO ', libelle); if (!ok) ko++; };

async function ouvrir(b, testReussit) {
  const p = await b.newPage({ viewport: { width: 1300, height: 1000 }, locale: 'fr-FR' });
  const appels = [];
  const consoles = [];
  p.on('console', (m) => consoles.push(m.text()));
  p.on('pageerror', (e) => consoles.push(`pageerror ${e.message}`));
  await p.route('**/api/**', async (route) => {
    const r = route.request();
    const chemin = new URL(r.url()).pathname;
    const corps = r.postData() ? JSON.parse(r.postData()) : null;
    appels.push([r.method(), chemin, corps]);
    const json = (o, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(o) });
    if (chemin === '/api/auth/me') return json({ id: 77, email: 'harnais@example.test' });
    if (chemin === '/api/billing/balance') return json({ tier: 'pro', available: 5000, included_credits: 5000 });
    if (r.method() === 'POST' && chemin === '/api/pm-orchestrator/projects') return json({ id: 501 });
    if (r.method() === 'PUT' && chemin === '/api/pm-orchestrator/projects/501') return json({ id: 501 });
    if (r.method() === 'PUT' && chemin === '/api/projects/501/settings') return json({ success: true });
    if (r.method() === 'POST' && chemin === '/api/projects/501/test-salesforce') {
      return json(testReussit() ? { success: true, message: 'Connected via OAuth!' } : { success: false, message: REFUS });
    }
    if (r.method() === 'POST' && chemin === '/api/pm-orchestrator/execute') return json({ execution_id: 909 });
    appels.push(['INATTENDU', chemin]);
    return json({ detail: 'inattendu' }, 500);
  });
  await p.goto('http://127.0.0.1:8199/index.html?vue=wizard');
  return { p, appels, consoles };
}

async function remplirJusquALOrg(p) {
  await p.getByLabel('Nom du projet').fill('Atelier Fontanel');
  await p.getByLabel('Secteur').selectOption('retail');
  await p.getByRole('button', { name: 'Continuer' }).click();
  await p.getByLabel('Description du projet').fill('Gestion des réparations de vélos en atelier, de la prise en charge à la facture.');
  await p.getByLabel('Objectifs business').fill('Réduire les délais de réparation.');
  await p.getByRole('button', { name: 'Continuer' }).click();
  await p.getByRole('button', { name: 'Continuer' }).click(); // III
  await p.getByRole('button', { name: 'Continuer' }).click(); // IV
  await p.getByTestId('etape-org').waitFor();
}

async function saisirOrg(p) {
  await p.getByRole('radio', { name: 'Connecter une org (OAuth)' }).click();
  await p.getByTestId('org-url').fill(URL_ORG);
  await p.getByTestId('org-cle').fill(CLE);
  await p.getByTestId('org-secret').fill(SECRET);
}

async function rien(p, consoles, libelle, brouillonAttendu = true) {
  const stockage = await p.evaluate(() => JSON.stringify({ ...window.localStorage }));
  verifier(!stockage.includes(SECRET) && !stockage.includes(CLE), `${libelle} : ni secret ni clé dans localStorage (${stockage.length} car.)`);
  if (brouillonAttendu) verifier(stockage.includes('wizard-draft-77') && stockage.includes('Atelier Fontanel'), `${libelle} : le brouillon existe bien (contrôle : on regarde le bon endroit)`);
  verifier(!consoles.some((c) => c.includes(SECRET) || c.includes(CLE)), `${libelle} : ni secret ni clé dans la console (${consoles.length} lignes)`);
}

const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });

// ── Parcours 1 ──
{
  let reussit = false;
  const { p, appels, consoles } = await ouvrir(b, () => reussit);
  await remplirJusquALOrg(p);
  // Sans choix, on n'avance pas.
  await p.getByRole('button', { name: 'Continuer' }).click();
  verifier(await visible(p, 'Choisissez : connecter une org, ou continuer sans org.'), 'sans choix : message, on reste');
  await saisirOrg(p);
  await p.screenshot({ path: '/tmp/parcours-captures/wizard-1-etape-org.png', fullPage: true });
  await p.getByRole('button', { name: 'Continuer' }).click();
  const recap = await visible(p, `Org à connecter au lancement : ${URL_ORG}`);
  verifier(recap, 'récapitulatif avant test : « Org à connecter au lancement : <URL> »');
  await p.screenshot({ path: '/tmp/parcours-captures/wizard-2-recap-avant-test.png', fullPage: true });
  await rien(p, consoles, 'avant lancement');
  await p.locator('label:has-text("J\'accepte les conditions")').click();
  await p.getByRole('button', { name: /Lever le rideau/ }).click();
  await p.getByTestId('resultat-test-org').waitFor();
  const msg = await p.getByTestId('resultat-test-org').textContent();
  verifier(msg.includes('La connexion à l’org a échoué') && msg.includes('le SDS n’a pas démarré') && msg.includes('Continuer sans org'),
    `test refusé : message — « ${msg} »`);
  verifier(!appels.some(([m, c]) => c === '/api/pm-orchestrator/execute'), 'test refusé : aucun POST /execute');
  const ordre = appels.filter(([m]) => m !== 'GET').map(([m, c]) => `${m} ${c}`);
  verifier(JSON.stringify(ordre) === JSON.stringify([
    'POST /api/pm-orchestrator/projects', 'PUT /api/projects/501/settings', 'POST /api/projects/501/test-salesforce']),
  `ordre : ${ordre.join(' → ')}`);
  const put = appels.find(([m, c]) => m === 'PUT' && c === '/api/projects/501/settings')[2];
  verifier(put.sf_instance_url === URL_ORG && put.sf_consumer_key === CLE && put.sf_consumer_secret === SECRET,
    'PUT settings : URL, clé et secret envoyés au serveur (route existante)');
  await p.screenshot({ path: '/tmp/parcours-captures/wizard-3-test-refuse.png', fullPage: true });
  await rien(p, consoles, 'après refus');

  // « Continuer sans org »
  await p.getByTestId('sans-org').click();
  await p.getByRole('button', { name: 'Continuer' }).click();
  verifier(await visible(p, 'Sans org (projet neuf)'), 'récapitulatif : « Sans org (projet neuf) »');
  await p.screenshot({ path: '/tmp/parcours-captures/wizard-4-recap-sans-org.png', fullPage: true });
  const avant = appels.length;
  await p.getByRole('button', { name: /Lever le rideau/ }).click();
  await p.getByTestId('arrivee').waitFor();
  const suite = appels.slice(avant).filter(([m]) => m !== 'GET').map(([m, c, corps]) => `${m} ${c}${corps?.sf_oauth_effacer ? ' (effacer)' : ''}`);
  verifier(JSON.stringify(suite) === JSON.stringify([
    'PUT /api/pm-orchestrator/projects/501', 'PUT /api/projects/501/settings (effacer)', 'POST /api/pm-orchestrator/execute']),
  `sans org : ${suite.join(' → ')}`);
  verifier(appels.filter(([m, c]) => m === 'POST' && c === '/api/pm-orchestrator/projects').length === 1, 'un seul projet créé');
  verifier((await p.getByTestId('arrivee').textContent()) === '/execution/909/monitor', 'navigation vers le suivi de l’exécution');
  verifier(!appels.some(([m]) => m === 'INATTENDU'), 'aucune requête inattendue');
  await rien(p, consoles, 'fin parcours 1', false);
  await p.close();
}

// ── Parcours 2 ──
{
  const { p, appels, consoles } = await ouvrir(b, () => true);
  await remplirJusquALOrg(p);
  await saisirOrg(p);
  await p.getByTestId('tester-org').click();
  await p.getByText('Connexion réussie.').waitFor();
  verifier(!appels.some(([m, c]) => c === '/api/pm-orchestrator/execute'), 'test dans l’étape : rien n’est lancé');
  await p.getByRole('button', { name: 'Continuer' }).click();
  verifier(await visible(p, `Org connectée : ${URL_ORG}`), 'récapitulatif après test réussi : « Org connectée : <URL> »');
  await p.screenshot({ path: '/tmp/parcours-captures/wizard-5-recap-org-connectee.png', fullPage: true });
  await p.locator('label:has-text("J\'accepte les conditions")').click();
  await p.getByRole('button', { name: /Lever le rideau/ }).click();
  await p.getByTestId('arrivee').waitFor();
  verifier(appels.filter(([m, c]) => m === 'POST' && c === '/api/pm-orchestrator/projects').length === 1, 'parcours 2 : un seul projet créé');
  verifier(appels.filter(([m, c]) => c === '/api/projects/501/test-salesforce').length === 2, 'parcours 2 : testé dans l’étape puis au lancement');
  verifier(!appels.some(([m]) => m === 'INATTENDU'), 'parcours 2 : aucune requête inattendue');
  await rien(p, consoles, 'fin parcours 2', false);
  await p.close();
}

await b.close();
console.log(ko ? `${ko} contrôle(s) en échec` : 'tous les contrôles passent');
process.exit(ko ? 1 : 0);
