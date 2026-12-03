// Vérifie l'avertissement « schéma non cliquable » : cas normal (absent) et cas négatif
// (identDepuisIdNoeud ne reconnaît plus rien : module modele.ts servi modifié par interception).
const { chromium } = require('playwright');
const fs = require('fs');
const BASE = 'http://127.0.0.1:3024';
(async () => {
  const pwd = fs.readFileSync('/tmp/lotA_scripts/mdp', 'utf8').trim();
  const tok = (await (await fetch(BASE + '/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'lot-a-ui@example.com', password: pwd }) })).json()).access_token;
  const b = await chromium.launch();
  for (const negatif of [false, true]) {
    const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 } });
    const page = await ctx.newPage();
    const err = []; page.on('console', m => { if (m.type() === 'error') err.push(m.text()); });
    await page.addInitScript(t => { localStorage.setItem('token', t); localStorage.setItem('studio.lang', 'fr'); }, tok);
    if (negatif) await page.route(/\/src\/components\/vues\/modele\.ts/, async rt => {
      const r = await rt.fetch(); let body = await r.text();
      const avant = body; body = body.replace('-entity-([A-Za-z0-9_]+)', '-entite-([A-Za-z0-9_]+)');
      if (avant === body) throw new Error('motif introuvable dans le module servi');
      await rt.fulfill({ response: r, body });
    });
    await page.goto(BASE + '/execution/187/vues?vue=schema', { waitUntil: 'networkidle' });
    await page.locator('[data-schema-erd] svg.erDiagram').waitFor(); await page.waitForTimeout(800);
    const avert = await page.locator('[data-schema-non-cliquable]').count();
    const cliquables = await page.locator('[data-schema-erd] g.node[role="button"]').count();
    console.log(`${negatif ? 'négatif' : 'normal '} : avertissement=${avert}, nœuds cliquables=${cliquables}, erreurs console=${err.length}`);
    if (negatif) await page.screenshot({ path: '/root/workspace/wt-ui-vues/docs/missions/captures-lot-c/garde_fou_schema_non_cliquable.png' });
    await ctx.close();
  }
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
