const { chromium } = require('playwright'); const fs = require('fs');
const BASE = 'http://127.0.0.1:3022'; const [OUT, EXEC] = process.argv.slice(2);
(async () => {
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const tok = (await (await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) })).json()).access_token;
  const browser = await chromium.launch(); const page = await browser.newPage({ viewport: { width: 1500, height: 1600 } });
  const externes = []; page.on('request', (q) => { const h = new URL(q.url()).hostname; if (!['127.0.0.1','localhost'].includes(h)) externes.push(h); });
  await page.addInitScript(t => localStorage.setItem('token', t), tok);
  await page.goto(`${BASE}/execution/${EXEC}/monitor`, { waitUntil: 'networkidle' }); await page.waitForTimeout(1500);
  await page.getByRole('button', { name: /^Chat$/ }).first().click(); await page.waitForTimeout(1500);
  const res = {};
  for (const [nom, f] of [['Sophie', 'b1_3a_historique_sophie_apres_rechargement'], ['Marcus', 'b1_3b_historique_marcus_apres_rechargement']]) {
    await page.locator('aside.fixed header button').first().click(); await page.locator('aside.fixed').getByText(nom).last().click(); await page.waitForTimeout(2500);
    const ui = page.locator('[data-openui-root], [data-testid=openui-question-form], [data-testid=openui-decision-card]').first();
    await ui.scrollIntoViewIfNeeded(); await page.waitForTimeout(500);
    await page.locator('aside.fixed').screenshot({ path: `${OUT}/${f}.png` });
    res[nom] = { deja_repondu: await page.locator('[data-testid=openui-deja-repondu]').allInnerTexts(),
      boutons_actifs: await page.locator('aside.fixed button[data-testid^=openui-]:not([disabled])').count(),
      messages_openui: await page.locator('[data-testid=openui-message]').count() };
  }
  res.externes = [...new Set(externes)]; console.log(JSON.stringify(res)); await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
