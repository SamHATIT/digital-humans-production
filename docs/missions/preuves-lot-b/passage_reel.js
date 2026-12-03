// Passage réel B1 : Sophie (formulaire), Marcus (carte de décision), rechargement. Journal réseau du navigateur.
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'http://127.0.0.1:3022';
const OUT = process.argv[2]; const EXEC = process.argv[3];
const MSG_SOPHIE = "Avant d'aller plus loin sur le support client, pose-moi tes questions de cadrage pour préciser le périmètre.";
const MSG_MARCUS = "Pour l'exigence BR-027 (conservation trois ans puis anonymisation des requêtes clôturées), j'hésite entre un traitement planifié en Apex (Batch Apex planifié) et un Flow planifié. Présente-moi l'arbitrage pour que je choisisse.";
(async () => {
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token; if (!tok) throw new Error('login ' + r.status);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1500, height: 1600 } });
  const reseau = []; const externes = []; const consoleErr = [];
  page.on('request', (q) => { const u = new URL(q.url()); reseau.push(`${q.method()} ${u.host}${u.pathname}`); if (!['127.0.0.1', 'localhost'].includes(u.hostname)) externes.push(q.url()); });
  page.on('console', (m) => { if (m.type() === 'error') consoleErr.push(m.text()); });
  await page.addInitScript(t => localStorage.setItem('token', t), tok);
  const ouvrirChat = async () => {
    await page.goto(`${BASE}/execution/${EXEC}/monitor`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(1500);
    await page.getByRole('button', { name: /^Chat$/ }).first().click();
    await page.waitForTimeout(1500);
  };
  const choisirAgent = async (nom) => {
    await page.locator('aside header button').first().click();
    await page.locator('aside').getByText(nom, { exact: false }).last().click();
    await page.waitForTimeout(1500);
  };
  const envoyer = async (texte) => {
    await page.locator('aside textarea').last().fill(texte);
    await page.locator('aside footer button').click();
  };
  const attendreReponse = async (n) => { // n messages d'agent attendus
    await page.waitForFunction((n) => !document.querySelector('aside .animate-spin') &&
      document.querySelectorAll('aside img[class*="shrink-0"]').length >= n, n, { timeout: 300000 });
    await page.waitForTimeout(1000);
  };
  const etapes = {};
  // 1. Sophie
  await ouvrirChat();
  // Le chat s'ouvre sur l'agent actif de l'exécution (Emma sur une exécution terminée) :
  // on choisit Sophie explicitement (erreur du premier passage).
  await choisirAgent('Sophie');
  etapes.agent_affiche_1 = await page.locator('aside header span.font-serif').first().innerText();
  await envoyer(MSG_SOPHIE);
  await attendreReponse(1);
  await page.screenshot({ path: `${OUT}/b1_1a_sophie_formulaire.png` });
  const form = page.locator('[data-testid=openui-question-form]').last();
  etapes.sophie_formulaire = await form.count();
  if (etapes.sophie_formulaire) {
    const fs_ = form.locator('fieldset');
    for (let i = 0; i < await fs_.count(); i++) {
      const f = fs_.nth(i);
      if (await f.locator('input[type=checkbox]').count()) await f.locator('input[type=checkbox]').first().check();
      else if (await f.locator('input[type=radio]').count()) await f.locator('input[type=radio]').first().check();
      else if (await f.locator('input[type=number]').count()) await f.locator('input[type=number]').fill('4');
      else if (await f.locator('textarea').count()) await f.locator('textarea').fill("Réponse saisie pendant le passage réel : à confirmer avec le responsable du support.");
    }
    await page.screenshot({ path: `${OUT}/b1_1b_sophie_formulaire_rempli.png` });
    await form.locator('[data-testid=openui-envoyer]').click();
    await attendreReponse(2);
    await page.screenshot({ path: `${OUT}/b1_1c_sophie_reponse_apres_envoi.png` });
  }
  // 2. Marcus
  await choisirAgent('Marcus');
  etapes.agent_affiche_2 = await page.locator('aside header span.font-serif').first().innerText();
  await envoyer(MSG_MARCUS);
  await attendreReponse(1);
  await page.screenshot({ path: `${OUT}/b1_2a_marcus_carte_decision.png` });
  const carte = page.locator('[data-testid=openui-decision-card]').last();
  etapes.marcus_carte = await carte.count();
  if (etapes.marcus_carte) {
    const boutons = carte.locator('button[data-testid^=openui-choisir-]');
    etapes.marcus_options = await boutons.count();
    await boutons.first().click();
    await attendreReponse(2);
    await page.screenshot({ path: `${OUT}/b1_2b_marcus_reponse_apres_choix.png` });
  }
  // 3. Rechargement : historique de Sophie puis de Marcus
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);
  await page.getByRole('button', { name: /^Chat$/ }).first().click();
  await page.waitForTimeout(1500);
  await choisirAgent('Sophie');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT}/b1_3a_historique_sophie_apres_rechargement.png` });
  etapes.historique_sophie_repondu = await page.locator('[data-testid=openui-deja-repondu]').count();
  await choisirAgent('Marcus');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT}/b1_3b_historique_marcus_apres_rechargement.png` });
  etapes.historique_marcus_repondu = await page.locator('[data-testid=openui-deja-repondu]').count();
  fs.writeFileSync(`${OUT}/_journal_reseau_navigateur.json`, JSON.stringify({ requetes_externes: externes, erreurs_console: consoleErr, etapes, requetes: reseau }, null, 1));
  console.log(JSON.stringify({ etapes, externes: externes.length, requetes: reseau.length, consoleErr: consoleErr.length }));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
