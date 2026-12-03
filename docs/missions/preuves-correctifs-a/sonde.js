// Sonde : largeurs de colonnes du tableau des objets (187) et effet de retirer line-clamp / max-w.
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'http://127.0.0.1:3023';
(async () => {
  const width = Number(process.argv[2] || 1440);
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token;
  const b = await chromium.launch(); const page = await b.newPage({ viewport: { width, height: 1000 } });
  await page.addInitScript(t => localStorage.setItem('token', t), tok);
  await page.goto(`${BASE}/execution/187/monitor`, { waitUntil: 'networkidle' }); await page.waitForTimeout(1500);
  await page.getByText(/^acte? ii · architecture$/i).first().click(); await page.waitForTimeout(1500);
  const card = page.locator('h4', { hasText: 'Architect Solution Design' }).locator('xpath=ancestor::div[contains(@class,"rounded-xl")][1]');
  await card.getByRole('button', { name: /View details|Voir le détail/ }).click(); await page.waitForTimeout(2500);
  const res = await page.locator('[data-section="data_model"] table').first().evaluate((t) => {
    const col = () => [...t.querySelectorAll('thead th')].map(th => Math.round(th.getBoundingClientRect().width));
    const out = { avant: { table: Math.round(t.getBoundingClientRect().width), cols: col() } };
    t.querySelectorAll("thead th").forEach(th => th.style.whiteSpace = "normal");
    out.sans_clamp = { table: Math.round(t.getBoundingClientRect().width), cols: col() };
    return out;
  });
  console.log(JSON.stringify(res));
  await b.close();
})();
