// usage: node capture_b0.js <outDir> name1 name2 ... ; journalise toutes les requêtes réseau hors 127.0.0.1
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const [out, ...names] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1000, height: 900 } });
  const externes = []; const erreurs = [];
  page.on('request', (r) => { const u = new URL(r.url()); if (u.hostname !== '127.0.0.1') externes.push(r.url()); });
  page.on('console', (m) => { if (m.type() === 'error') erreurs.push(m.text()); });
  const bilan = {};
  for (const n of names) {
    erreurs.length = 0;
    await page.goto(`http://127.0.0.1:3091/?f=${n}`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${out}/${n}.png`, fullPage: true });
    bilan[n] = { texte: (await page.innerText('body')).length, erreurs_console: [...erreurs],
      composants: await page.evaluate(() => ['decision-card','question-form','status-board'].filter(t => document.querySelector(`[data-testid=${t}]`))) };
  }
  // essai d'action sur une carte de décision et un formulaire (premier de chaque)
  bilan._externes = externes;
  fs.writeFileSync(`${out}/_bilan_captures.json`, JSON.stringify(bilan, null, 1));
  await browser.close();
  console.log('captures', names.length, 'requetes externes', externes.length);
})().catch(e => { console.error(e); process.exit(1); });
