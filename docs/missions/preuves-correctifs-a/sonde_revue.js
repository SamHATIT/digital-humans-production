const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'http://127.0.0.1:3023';
(async () => {
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token;
  const b = await chromium.launch();
  for (let i = 0; i < 4; i++) {
    const page = await b.newPage({ viewport: { width: 1440, height: 1000 } });
    await page.addInitScript(t => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', 'en'); }, tok);
    await page.route('**/api/pm-orchestrator/execute/188/progress', async (route) => { const resp = await route.fetch(); const j = await resp.json(); j.status = 'waiting_architecture_validation'; await route.fulfill({ response: resp, json: j }); });
    await page.goto(`${BASE}/execution/188/monitor`, { waitUntil: 'networkidle' });
    const out = [];
    for (const ms of [1000, 3000, 6000]) {
      await page.waitForTimeout(ms === 1000 ? 1000 : ms - out.length * 0);
      out.push(await page.evaluate(() => [...document.querySelectorAll('svg[id^="mermaid"]')].map(s => `${s.id}:${s.getAttribute('width')}/${Math.round(s.viewBox.baseVal.width)}`).join(' ')));
    }
    console.log(i, JSON.stringify(out));
    await page.close();
  }
  await b.close();
})();
