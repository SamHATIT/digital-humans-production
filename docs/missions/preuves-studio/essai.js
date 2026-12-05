// Essai rapide : une page, une capture, console et réseau. Usage :
// node essai.js <url-chemin> <sortie.png> [largeur] [hauteur] [instant] [status] [execution_state] [fullPage]
const { chromium } = require('playwright');
const fs = require('fs');
const { installer } = require('./rejeu');
const BASE = 'http://127.0.0.1:3023';
(async () => {
  const [chemin, sortie, w = '1440', h = '1000', instant, status, etat, plein] = process.argv.slice(2);
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token;
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: +w, height: +h }, colorScheme: 'dark' });
  const erreurs = []; const externes = [];
  page.on('console', (m) => { if (m.type() === 'error') erreurs.push(m.text()); });
  page.on('pageerror', (e) => erreurs.push(String(e)));
  page.on('request', (q) => { const x = new URL(q.url()); if (!['127.0.0.1', 'localhost'].includes(x.hostname)) externes.push(x.host); });
  await page.addInitScript((t) => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', 'fr'); }, tok);
  const journal = await installer(page, { instant: instant || undefined, statut: status ? { status, execution_state: etat } : undefined });
  await page.goto(BASE + chemin, { waitUntil: 'networkidle' });
  await page.waitForTimeout(2500);
  await page.screenshot({ path: sortie, fullPage: plein === 'plein' });
  console.log(JSON.stringify({ erreurs, externes: [...new Set(externes)], nonServis: journal.nonServis, ecritures: journal.ecritures }, null, 1));
  await browser.close();
})();
