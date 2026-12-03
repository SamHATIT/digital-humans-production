// Passage réel lot B2 (Bolt, interrupteur activé) : cadrage de Sophie et arbitrage de Marcus,
// dans la langue d'interface donnée. Journal réseau du navigateur.
// Usage : node passage_reel_b2.js <dossier_captures> <EXEC> <en|fr> <prefixe>
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'http://127.0.0.1:3022';
const [OUT, EXEC, LANG, PREFIXE] = process.argv.slice(2);
const MSG = {
  fr: {
    // Mêmes messages qu'au lot B (preuves-lot-b/passage_reel.js), pour comparer.
    sophie: "Avant d'aller plus loin sur le support client, pose-moi tes questions de cadrage pour préciser le périmètre.",
    marcus: "Pour l'exigence BR-027 (conservation trois ans puis anonymisation des requêtes clôturées), j'hésite entre un traitement planifié en Apex (Batch Apex planifié) et un Flow planifié. Présente-moi l'arbitrage pour que je choisisse.",
    texte: "Réponse saisie pendant le passage réel : à confirmer avec le responsable du support.",
  },
  en: {
    sophie: "Before we go further on customer support, ask me your scoping questions to clarify the scope.",
    marcus: "For requirement BR-027 (keep closed cases three years, then anonymise them), I am hesitating between a scheduled Batch Apex job and a scheduled Flow. Show me the trade-off so that I can choose.",
    texte: "Answer typed during the real run: to be confirmed with the support manager.",
  },
}[LANG];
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
  await page.addInitScript(([t, l]) => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', l); }, [tok, LANG]);
  await page.goto(`${BASE}/execution/${EXEC}/monitor`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);
  await page.getByRole('button', { name: /^Chat$/ }).first().click();
  await page.waitForTimeout(1500);
  const choisirAgent = async (nom) => {
    await page.locator('aside header button').first().click();
    await page.locator('aside').getByText(nom, { exact: false }).last().click();
    await page.waitForTimeout(1500);
  };
  const envoyer = async (texte) => {
    await page.locator('aside textarea').last().fill(texte);
    await page.locator('aside footer button').click();
  };
  const attendreReponse = async (n) => {
    await page.waitForFunction((n) => !document.querySelector('aside .animate-spin') &&
      document.querySelectorAll('aside img[class*="shrink-0"]').length >= n, n, { timeout: 300000 });
    await page.waitForTimeout(1000);
  };
  const montrer = async (loc) => { if (await loc.count()) await loc.evaluate((e) => e.scrollIntoView({ block: 'start' })); await page.waitForTimeout(400); };
  const etapes = {};
  // 1. Sophie : formulaire de cadrage
  await choisirAgent('Sophie');
  etapes.agent_1 = await page.locator('aside header span.font-serif').first().innerText();
  await envoyer(MSG.sophie);
  await attendreReponse(1);
  const form = page.locator('[data-testid=openui-question-form]').last();
  etapes.sophie_formulaire = await form.count();
  await montrer(form);
  await page.screenshot({ path: `${OUT}/${PREFIXE}_1a_sophie_formulaire.png` });
  if (etapes.sophie_formulaire) {
    etapes.sophie_questions = await form.locator('legend').allInnerTexts();
    const fs_ = form.locator('fieldset');
    for (let i = 0; i < await fs_.count(); i++) {
      const f = fs_.nth(i);
      if (await f.locator('input[type=checkbox]').count()) await f.locator('input[type=checkbox]').first().check();
      else if (await f.locator('input[type=radio]').count()) await f.locator('input[type=radio]').first().check();
      else if (await f.locator('input[type=number]').count()) await f.locator('input[type=number]').fill('3');
      else if (await f.locator('textarea').count()) await f.locator('textarea').fill(MSG.texte);
    }
    etapes.sophie_bouton = await form.locator('[data-testid=openui-envoyer]').innerText();
    await montrer(form);
    await page.screenshot({ path: `${OUT}/${PREFIXE}_1b_sophie_formulaire_rempli.png` });
    await form.locator('[data-testid=openui-envoyer]').click();
    await attendreReponse(2);
    await page.screenshot({ path: `${OUT}/${PREFIXE}_1c_sophie_reponse_apres_envoi.png` });
  } else {
    etapes.sophie_texte = (await page.locator('aside').innerText()).slice(-1500);
  }
  // 2. Marcus : carte de décision
  await choisirAgent('Marcus');
  etapes.agent_2 = await page.locator('aside header span.font-serif').first().innerText();
  await envoyer(MSG.marcus);
  await attendreReponse(1);
  const carte = page.locator('[data-testid=openui-decision-card]').last();
  etapes.marcus_carte = await carte.count();
  await montrer(carte);
  await page.screenshot({ path: `${OUT}/${PREFIXE}_2a_marcus_carte_decision.png` });
  if (etapes.marcus_carte) {
    const boutons = carte.locator('button[data-testid^=openui-choisir-]');
    etapes.marcus_options = await boutons.count();
    etapes.marcus_libelles_boutons = await boutons.allInnerTexts();
    await boutons.first().click();
    await attendreReponse(2);
    await page.screenshot({ path: `${OUT}/${PREFIXE}_2b_marcus_reponse_apres_choix.png` });
  } else {
    etapes.marcus_texte = (await page.locator('aside').innerText()).slice(-1500);
  }
  fs.writeFileSync(`${OUT}/${PREFIXE}_journal_reseau_navigateur.json`, JSON.stringify({ requetes_externes: externes, erreurs_console: consoleErr, etapes, requetes: reseau }, null, 1));
  console.log(JSON.stringify({ etapes, externes: [...new Set(externes.map((u) => new URL(u).host))], requetes: reseau.length, consoleErr }));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
