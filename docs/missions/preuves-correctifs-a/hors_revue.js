// Contrôle négatif D1 : page des exigences HORS mode revue (sans executionId), base vs correctif.
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const [base, tag, outDir] = process.argv.slice(2);
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const r = await fetch(base + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) });
  const tok = (await r.json()).access_token;
  const b = await chromium.launch();
  for (const lang of ['en', 'fr']) for (const width of [1440, 768]) {
    const page = await b.newPage({ viewport: { width, height: 1000 } });
    await page.addInitScript(([t, l]) => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', l); }, [tok, lang]);
    await page.goto(`${base}/br-validation/129`, { waitUntil: 'networkidle' }); await page.waitForTimeout(2500);
    await page.screenshot({ path: `${outDir}/${tag}_br_hors_revue_${lang}_${width}.png`, fullPage: true });
    await page.close();
  }
  await b.close();
})();
