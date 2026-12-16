// Contrôle du panneau Détail (16/12/2026) : le contenu ne déborde pas horizontalement.
import { chromium } from '/root/workspace/wt-site-fusion/node_modules/playwright/index.mjs';
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
const p = await b.newPage({ viewport: { width: 1400, height: 900 } });
await p.goto('http://127.0.0.1:8199/index.html?vue=detail');
await p.waitForSelector('[data-testid=panneau-detail] dd');
const r = await p.$eval('[data-testid=panneau-detail]', (e) => ({ scroll: e.scrollWidth, client: e.clientWidth }));
console.log(JSON.stringify(r), r.scroll <= r.client ? 'OK : aucun débordement' : 'DEBORDEMENT');
await b.close();
process.exit(r.scroll <= r.client ? 0 : 1);
