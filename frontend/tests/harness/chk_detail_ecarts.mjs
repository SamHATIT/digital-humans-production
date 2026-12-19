// Contrôle du panneau Détail (19/12/2026) : une liste d'écarts ne déborde nulle part horizontalement.
import { chromium } from '/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs';
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const p = await b.newPage({ viewport: { width: 1400, height: 900 } });
await p.goto('http://127.0.0.1:8199/index.html?vue=detail_ecarts');
await p.waitForSelector('[data-testid=panneau-detail]');
await p.waitForTimeout(500);
const r = await p.$eval('[data-testid=panneau-detail]', (aside) => {
  const pires = [];
  for (const e of [aside, ...aside.querySelectorAll('*')]) {
    if (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX !== 'visible') pires.push(`${e.tagName}.${(e.className||'').toString().slice(0,30)} ${e.scrollWidth}>${e.clientWidth}`);
  }
  const visible = aside.innerText.includes('GAP-001-04') && aside.innerText.includes('Vehicule__c');
  return { pires, visible };
});
console.log(JSON.stringify(r), r.pires.length === 0 && r.visible ? 'OK : aucun débordement' : 'DEBORDEMENT');
await b.close();
process.exit(r.pires.length === 0 && r.visible ? 0 : 1);
