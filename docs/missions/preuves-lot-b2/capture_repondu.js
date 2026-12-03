// Capture de l'interface RÉPONDUE (la première) et de la bulle du client qui la suit, après rechargement.
// Usage : node capture_repondu.js <EXEC> <en|fr> <agent> <fichier>
const { chromium } = require('playwright'); const fs = require('fs');
const [EXEC, LANG, AGENT, FICHIER] = process.argv.slice(2); const BASE = 'http://127.0.0.1:3022';
(async () => {
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token; if (!tok) throw new Error('login ' + r.status);
  const b = await chromium.launch(); const page = await b.newPage({ viewport: { width: 1500, height: 1600 } });
  await page.addInitScript(([t, l]) => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', l); }, [tok, LANG]);
  await page.goto(`${BASE}/execution/${EXEC}/monitor`, { waitUntil: 'networkidle' }); await page.waitForTimeout(1500);
  await page.getByRole('button', { name: /^Chat$/ }).first().click(); await page.waitForTimeout(1500);
  await page.locator('aside header button').first().click(); await page.locator('aside').getByText(AGENT, { exact: false }).last().click(); await page.waitForTimeout(2000);
  const repondu = page.locator('[data-testid=openui-deja-repondu]').first();
  await repondu.evaluate((e) => e.scrollIntoView({ block: 'center' })); await page.waitForTimeout(500);
  await page.screenshot({ path: FICHIER });
  console.log(JSON.stringify({ resume: await page.locator('[data-testid=openui-resume-reponse] li').allInnerTexts() }));
  await b.close();
})().catch((e) => { console.error(e); process.exit(1); });
