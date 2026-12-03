// D1 — une BR annotée puis supprimée : compte-t-elle encore, part-elle à l'envoi ?
// usage : node br_suppression.js <tag> <outDir>
// Aucune écriture : DELETE, validate-all et resume sont interceptés (fulfill local) ;
// la liste après suppression est la liste réelle moins BR-001.
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'http://127.0.0.1:3023';
const RX_MODIF = /À modifier|To change/;
const RX_OK = /^\s*OK\s*$/;

async function scenario(browser, tok, supprimer) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const erreurs = [];
  page.on('pageerror', e => erreurs.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') erreurs.push(m.text()); });
  page.on('dialog', d => d.accept());
  await page.addInitScript(t => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', 'en'); }, tok);
  let supprimee = false;
  const envois = { delete: [], validate_all: 0, resume: [] };
  await page.route(/\/api\/br\/129(\?.*)?$/, async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const resp = await route.fetch(); const j = await resp.json();
    if (supprimee) {
      j.brs = j.brs.filter(b => b.br_id !== 'BR-001');
      j.deleted = (j.deleted || 0) + 1; j.total = j.brs.length;
    }
    await route.fulfill({ response: resp, json: j });
  });
  await page.route(/\/api\/br\/item\/\d+$/, async (route) => {
    if (route.request().method() !== 'DELETE') return route.continue();
    envois.delete.push(route.request().url()); supprimee = true;
    await route.fulfill({ json: { message: 'deleted (simulé)' } });
  });
  await page.route('**/api/br/129/validate-all', route => { envois.validate_all++; return route.fulfill({ json: { validated: 0 } }); });
  await page.route('**/api/pm-orchestrator/execute/190/resume', route => {
    envois.resume.push(route.request().postDataJSON()); return route.fulfill({ json: { status: 'resumed (simulé)' } });
  });
  await page.goto(`${BASE}/br-validation/129?executionId=190`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);
  const carte = (id) => page.locator('article').filter({ hasText: id }).first();
  await carte('BR-001').locator('[data-review-element="BR-001"] button').filter({ hasText: RX_MODIF }).click();
  await carte('BR-001').locator('[data-review-element="BR-001"] textarea').fill('Also handle billing@ (correctifs A).');
  await carte('BR-002').locator('[data-review-element="BR-002"] button').filter({ hasText: RX_OK }).click();
  const lire = async () => ({
    barre: (await page.locator('div.border-y').first().innerText()).replace(/\s+/g, ' ').replace(/^.*Modified /, ''),
    aide: (await page.locator('[data-revue-br]').innerText()).replace(/\s+/g, ' '),
  });
  const avantSuppression = await lire();
  let apresSuppression = null;
  if (supprimer) {
    await carte('BR-001').hover();
    await carte('BR-001').getByRole('button', { name: /^(Delete|Supprimer)$/ }).click({ force: true });
    await page.waitForTimeout(1500);
    apresSuppression = await lire();
    apresSuppression.br001_affichee = await page.locator('article').filter({ hasText: 'BR-001' }).count();
  }
  await page.getByRole('button', { name: /Approve and continue|Approuver et continuer/ }).click();
  await page.waitForTimeout(1500);
  await page.close();
  return { supprimer, avantSuppression, apresSuppression, envois, erreurs };
}

(async () => {
  const [tag, outDir] = process.argv.slice(2);
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token;
  const browser = await chromium.launch();
  const out = { avec_suppression: await scenario(browser, tok, true), controle_sans_suppression: await scenario(browser, tok, false) };
  fs.writeFileSync(`${outDir}/${tag}_D1_suppression.json`, JSON.stringify(out, null, 2));
  console.log(JSON.stringify(out, null, 2));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
